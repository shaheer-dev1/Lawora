import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../app/theme/app_theme.dart';
import '../../../core/errors/api_exception.dart';
import '../../../core/utils/date_time_utils.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../../documents/presentation/widgets/case_documents_section.dart';
import '../../schedule/presentation/widgets/case_hearings_section.dart';
import '../data/models/case_models.dart';
import 'providers/cases_provider.dart';
import 'widgets/case_planning_panel.dart';

/// Case Details screen with editing, deletion, parties, and timeline events.
class CaseDetailScreen extends ConsumerWidget {
  const CaseDetailScreen({required this.caseId, super.key});

  final String caseId;

  Future<void> _confirmDeleteCase(BuildContext context, WidgetRef ref) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Case?'),
        content: const Text(
          'This permanently deletes the case along with its parties and timeline events.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(ctx).colorScheme.error,
              foregroundColor: Theme.of(ctx).colorScheme.onError,
            ),
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (confirmed != true || !context.mounted) return;

    try {
      await ref.read(caseRepositoryProvider).deleteCase(caseId);
      ref.invalidate(casesListProvider);
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('Case deleted.')));
        context.go(AppRoutes.cases);
      }
    } on ApiException catch (error) {
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.message)));
      }
    }
  }

  Future<void> _showEditCaseDialog(
    BuildContext context,
    WidgetRef ref,
    CaseSummary summary,
  ) async {
    final updated = await showDialog<bool>(
      context: context,
      builder: (_) => _EditCaseDialog(summary: summary),
    );
    if (updated == true) {
      ref.invalidate(caseDetailProvider(caseId));
      ref.invalidate(casesListProvider);
    }
  }

  Future<void> _showAddPartyDialog(BuildContext context, WidgetRef ref) async {
    final added = await showDialog<bool>(
      context: context,
      builder: (_) => _AddPartyDialog(caseId: caseId),
    );
    if (added == true) {
      ref.invalidate(caseDetailProvider(caseId));
    }
  }

  Future<void> _showAddEventDialog(
    BuildContext context,
    WidgetRef ref,
    String defaultVisibility,
  ) async {
    final added = await showDialog<bool>(
      context: context,
      builder: (_) => _AddEventDialog(
        caseId: caseId,
        defaultVisibility: defaultVisibility,
      ),
    );
    if (added == true) {
      ref.invalidate(caseDetailProvider(caseId));
    }
  }

  Future<void> _removeParty(
    BuildContext context,
    WidgetRef ref,
    CasePartyRecord party,
  ) async {
    try {
      await ref
          .read(caseRepositoryProvider)
          .deleteCaseParty(caseId, party.id);
      ref.invalidate(caseDetailProvider(caseId));
    } on ApiException catch (error) {
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final detailAsync = ref.watch(caseDetailProvider(caseId));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Case Details'),
        actions: [
          detailAsync.maybeWhen(
            data: (detail) => Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  tooltip: 'Export Case Report PDF',
                  onPressed: () =>
                      context.push(AppRoutes.reportsForCase(caseId)),
                  icon: const Icon(Icons.picture_as_pdf_outlined),
                ),
                IconButton(
                  tooltip: 'Edit case',
                  onPressed: () =>
                      _showEditCaseDialog(context, ref, detail.summary),
                  icon: const Icon(Icons.edit_outlined),
                ),
                IconButton(
                  tooltip: 'Delete case',
                  onPressed: () => _confirmDeleteCase(context, ref),
                  icon: const Icon(Icons.delete_outline),
                ),
              ],
            ),
            orElse: () => const SizedBox.shrink(),
          ),
        ],
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 800),
            child: detailAsync.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(20),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const StatusBadge(
                            label: 'Unable to load case',
                            tone: StatusTone.error,
                            icon: Icons.error_outline,
                          ),
                          const SizedBox(height: 12),
                          Text(
                            error is ApiException
                                ? error.message
                                : error.toString(),
                            textAlign: TextAlign.center,
                          ),
                          const SizedBox(height: 16),
                          FilledButton.icon(
                            onPressed: () =>
                                ref.invalidate(caseDetailProvider(caseId)),
                            icon: const Icon(Icons.refresh),
                            label: const Text('Retry'),
                          ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
              data: (detail) {
                final c = detail.summary;
                return RefreshIndicator(
                  onRefresh: () async {
                    ref.invalidate(caseDetailProvider(caseId));
                    await ref.read(caseDetailProvider(caseId).future);
                  },
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 8,
                                runSpacing: 6,
                                children: [
                                  StatusBadge(
                                    label: CaseConstants.formatLabel(c.status),
                                    tone: StatusTone.success,
                                  ),
                                  StatusBadge(
                                    label: CaseConstants.formatLabel(
                                      c.priority,
                                    ),
                                    tone: c.priority == 'urgent'
                                        ? StatusTone.error
                                        : StatusTone.info,
                                  ),
                                  StatusBadge(
                                    label: CaseConstants.formatLabel(
                                      c.visibility,
                                    ),
                                    tone: c.visibility == 'private'
                                        ? StatusTone.warning
                                        : StatusTone.info,
                                    icon: c.visibility == 'private'
                                        ? Icons.lock_outline
                                        : Icons.groups_outlined,
                                  ),
                                ],
                              ),
                              const SizedBox(height: 12),
                              Text(
                                c.title,
                                style: theme.textTheme.headlineSmall?.copyWith(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              if (c.caseNumber != null &&
                                  c.caseNumber!.isNotEmpty) ...[
                                const SizedBox(height: 4),
                                SelectableText(
                                  c.caseNumber!,
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    fontFamily: 'monospace',
                                    color: scheme.onSurfaceVariant,
                                  ),
                                ),
                              ],
                              const Divider(height: 24),
                              _InfoRow(
                                label: 'Type',
                                value: CaseConstants.formatLabel(c.caseType),
                              ),
                              if (detail.primaryClient != null)
                                _InfoRow(
                                  label: 'Primary Client',
                                  value: detail.primaryClient!.fullName,
                                ),
                              if (c.courtName != null)
                                _InfoRow(label: 'Court', value: c.courtName!),
                              if (c.courtLocation != null)
                                _InfoRow(
                                  label: 'Location',
                                  value: c.courtLocation!,
                                ),
                              if (c.jurisdiction != null)
                                _InfoRow(
                                  label: 'Jurisdiction',
                                  value: c.jurisdiction!,
                                ),
                              if (c.judgeName != null)
                                _InfoRow(label: 'Judge', value: c.judgeName!),
                              if (c.filingDate != null)
                                _InfoRow(
                                  label: 'Filing Date',
                                  value:
                                      '${c.filingDate!.year}-${c.filingDate!.month.toString().padLeft(2, '0')}-${c.filingDate!.day.toString().padLeft(2, '0')}',
                                ),
                              if (c.description != null &&
                                  c.description!.isNotEmpty) ...[
                                const SizedBox(height: 10),
                                Text(
                                  c.description!,
                                  style: theme.textTheme.bodyMedium,
                                ),
                              ],
                              const SizedBox(height: 14),
                              Wrap(
                                spacing: 10,
                                runSpacing: 8,
                                children: [
                                  OutlinedButton.icon(
                                    onPressed: () =>
                                        _showEditCaseDialog(context, ref, c),
                                    icon: const Icon(
                                      Icons.edit_outlined,
                                      size: 18,
                                    ),
                                    label: const Text('Edit Case Details'),
                                  ),
                                  FilledButton.tonalIcon(
                                    onPressed: () => context.push(
                                      AppRoutes.reportsForCase(caseId),
                                    ),
                                    icon: const Icon(
                                      Icons.picture_as_pdf_outlined,
                                      size: 18,
                                    ),
                                    label: const Text('Generate PDF Report'),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      // Parties Section
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 8,
                                runSpacing: 8,
                                alignment: WrapAlignment.spaceBetween,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Text(
                                    'Case Parties (${detail.parties.length})',
                                    style: theme.textTheme.titleMedium
                                        ?.copyWith(fontWeight: FontWeight.w600),
                                  ),
                                  TextButton.icon(
                                    onPressed: () =>
                                        _showAddPartyDialog(context, ref),
                                    icon: const Icon(
                                      Icons.person_add_outlined,
                                      size: 18,
                                    ),
                                    label: const Text('Add Party'),
                                  ),
                                ],
                              ),
                              const Divider(height: 20),
                              if (detail.parties.isEmpty)
                                Text(
                                  'No parties recorded yet.',
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                )
                              else
                                ...detail.parties.map(
                                  (party) => ListTile(
                                    contentPadding: EdgeInsets.zero,
                                    leading: LaworaMonogramAvatar(
                                      name: party.fullName,
                                      isGold: party.partyRole == 'client',
                                      radius: 20,
                                    ),
                                    title: Text(party.fullName),
                                    subtitle: Text(
                                      [
                                        CaseConstants.formatLabel(
                                          party.partyRole,
                                        ),
                                        if (party.advocateName != null)
                                          'Adv: ${party.advocateName}',
                                        if (party.contactPhone != null)
                                          party.contactPhone!,
                                      ].join(' • '),
                                    ),
                                    trailing: IconButton(
                                      tooltip: 'Remove party',
                                      onPressed: () =>
                                          _removeParty(context, ref, party),
                                      icon: const Icon(Icons.close, size: 18),
                                    ),
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 16),
                      // Hearings Section (Phase 5)
                      CaseHearingsSection(caseId: caseId),
                      const SizedBox(height: 16),
                      // Documents Section (Phase 4)
                      CaseDocumentsSection(
                        caseId: caseId,
                        defaultVisibility: c.visibility,
                      ),
                      const SizedBox(height: 16),
                      // Case Planning & Drafting Agent (Phase 6)
                      CasePlanningPanel(caseId: caseId),
                      const SizedBox(height: 16),
                      // Timeline Events Section
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                spacing: 8,
                                runSpacing: 8,
                                alignment: WrapAlignment.spaceBetween,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                children: [
                                  Text(
                                    'Timeline (${detail.events.length})',
                                    style: theme.textTheme.titleMedium
                                        ?.copyWith(fontWeight: FontWeight.w600),
                                  ),
                                  TextButton.icon(
                                    onPressed: () => _showAddEventDialog(
                                      context,
                                      ref,
                                      c.visibility,
                                    ),
                                    icon: const Icon(
                                      Icons.add_comment_outlined,
                                      size: 18,
                                    ),
                                    label: const Text('Add Event'),
                                  ),
                                ],
                              ),
                              const Divider(height: 20),
                              if (detail.events.isEmpty)
                                Text(
                                  'No timeline entries yet.',
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                )
                              else
                                ...detail.events.map(
                                  (ev) => Padding(
                                    padding: const EdgeInsets.only(bottom: 14),
                                    child: Row(
                                      crossAxisAlignment:
                                          CrossAxisAlignment.start,
                                      children: [
                                        Padding(
                                          padding: const EdgeInsets.only(
                                            top: 4,
                                          ),
                                          child: Column(
                                            children: [
                                              Container(
                                                width: 10,
                                                height: 10,
                                                decoration: BoxDecoration(
                                                  color:
                                                      ev.eventType == 'hearing'
                                                      ? LaworaColors.gold
                                                      : scheme.primary,
                                                  shape: BoxShape.circle,
                                                ),
                                              ),
                                              Container(
                                                width: 1.5,
                                                height: 36,
                                                color: scheme.outlineVariant,
                                              ),
                                            ],
                                          ),
                                        ),
                                        const SizedBox(width: 12),
                                        Expanded(
                                          child: Column(
                                            crossAxisAlignment:
                                                CrossAxisAlignment.start,
                                            children: [
                                              Text(
                                                ev.title,
                                                style: theme
                                                    .textTheme
                                                    .titleSmall
                                                    ?.copyWith(
                                                      fontWeight:
                                                          FontWeight.w600,
                                                    ),
                                              ),
                                              if (ev.description != null &&
                                                  ev.description!.isNotEmpty)
                                                Padding(
                                                  padding:
                                                      const EdgeInsets.only(
                                                        top: 2,
                                                      ),
                                                  child: Text(
                                                    ev.description!,
                                                    style: theme
                                                        .textTheme
                                                        .bodyMedium,
                                                  ),
                                                ),
                                              const SizedBox(height: 3),
                                              Text(
                                                [
                                                  CaseConstants.formatLabel(
                                                    ev.eventType,
                                                  ),
                                                  if (ev.eventAt != null)
                                                    DateTimeUtils.formatShortTimestamp(
                                                      ev.eventAt!,
                                                    ),
                                                  if (ev.visibility ==
                                                      'private')
                                                    'Private',
                                                ].join(' • '),
                                                style: theme.textTheme.bodySmall
                                                    ?.copyWith(
                                                      color: scheme
                                                          .onSurfaceVariant,
                                                    ),
                                              ),
                                            ],
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                                ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 112,
            child: Text(
              label,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
                fontWeight: FontWeight.w500,
              ),
            ),
          ),
          Expanded(
            child: SelectableText(value, style: theme.textTheme.bodyMedium),
          ),
        ],
      ),
    );
  }
}

class _EditCaseDialog extends ConsumerStatefulWidget {
  const _EditCaseDialog({required this.summary});

  final CaseSummary summary;

  @override
  ConsumerState<_EditCaseDialog> createState() => _EditCaseDialogState();
}

class _EditCaseDialogState extends ConsumerState<_EditCaseDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _titleController;
  late final TextEditingController _caseNumberController;
  late final TextEditingController _courtNameController;
  late final TextEditingController _judgeNameController;
  late final TextEditingController _descriptionController;
  late String _status;
  late String _priority;
  late String _visibility;
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    final s = widget.summary;
    _titleController = TextEditingController(text: s.title);
    _caseNumberController = TextEditingController(text: s.caseNumber ?? '');
    _courtNameController = TextEditingController(text: s.courtName ?? '');
    _judgeNameController = TextEditingController(text: s.judgeName ?? '');
    _descriptionController = TextEditingController(text: s.description ?? '');
    _status = s.status;
    _priority = s.priority;
    _visibility = s.visibility;
  }

  @override
  void dispose() {
    _titleController.dispose();
    _caseNumberController.dispose();
    _courtNameController.dispose();
    _judgeNameController.dispose();
    _descriptionController.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(caseRepositoryProvider).updateCase(widget.summary.id, {
        'title': _titleController.text.trim(),
        'case_number': _caseNumberController.text.trim().isEmpty
            ? null
            : _caseNumberController.text.trim(),
        'court_name': _courtNameController.text.trim().isEmpty
            ? null
            : _courtNameController.text.trim(),
        'judge_name': _judgeNameController.text.trim().isEmpty
            ? null
            : _judgeNameController.text.trim(),
        'description': _descriptionController.text.trim().isEmpty
            ? null
            : _descriptionController.text.trim(),
        'status': _status,
        'priority': _priority,
        'visibility': _visibility,
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Edit Case'),
      content: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
              TextFormField(
                controller: _titleController,
                decoration: const InputDecoration(
                  labelText: 'Title *',
                  border: OutlineInputBorder(),
                ),
                validator: (v) =>
                    (v == null || v.trim().isEmpty) ? 'Required.' : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _caseNumberController,
                decoration: const InputDecoration(
                  labelText: 'Case Number',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _status,
                decoration: const InputDecoration(
                  labelText: 'Status',
                  border: OutlineInputBorder(),
                ),
                items: CaseConstants.statuses
                    .map(
                      (s) => DropdownMenuItem(
                        value: s,
                        child: Text(CaseConstants.formatLabel(s)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (v) {
                  if (v != null) setState(() => _status = v);
                },
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _priority,
                decoration: const InputDecoration(
                  labelText: 'Priority',
                  border: OutlineInputBorder(),
                ),
                items: CaseConstants.priorities
                    .map(
                      (p) => DropdownMenuItem(
                        value: p,
                        child: Text(CaseConstants.formatLabel(p)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (v) {
                  if (v != null) setState(() => _priority = v);
                },
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _visibility,
                decoration: const InputDecoration(
                  labelText: 'Visibility',
                  border: OutlineInputBorder(),
                ),
                items: CaseConstants.visibilities
                    .map(
                      (v) => DropdownMenuItem(
                        value: v,
                        child: Text(CaseConstants.formatLabel(v)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (v) {
                  if (v != null) setState(() => _visibility = v);
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _courtNameController,
                decoration: const InputDecoration(
                  labelText: 'Court Name',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _judgeNameController,
                decoration: const InputDecoration(
                  labelText: 'Judge Name',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _descriptionController,
                maxLines: 3,
                decoration: const InputDecoration(
                  labelText: 'Description',
                  border: OutlineInputBorder(),
                ),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.pop(context, false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Saving...' : 'Save'),
        ),
      ],
    );
  }
}

class _AddPartyDialog extends ConsumerStatefulWidget {
  const _AddPartyDialog({required this.caseId});

  final String caseId;

  @override
  ConsumerState<_AddPartyDialog> createState() => _AddPartyDialogState();
}

class _AddPartyDialogState extends ConsumerState<_AddPartyDialog> {
  final _formKey = GlobalKey<FormState>();
  final _nameController = TextEditingController();
  final _advocateController = TextEditingController();
  final _phoneController = TextEditingController();
  String _role = 'opposing_counsel';
  bool _saving = false;
  String? _error;

  @override
  void dispose() {
    _nameController.dispose();
    _advocateController.dispose();
    _phoneController.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    final payload = <String, dynamic>{
      'party_role': _role,
      'full_name': _nameController.text.trim(),
    };
    if (_advocateController.text.trim().isNotEmpty) {
      payload['advocate_name'] = _advocateController.text.trim();
    }
    if (_phoneController.text.trim().isNotEmpty) {
      payload['contact_phone'] = _phoneController.text.trim();
    }
    try {
      await ref
          .read(caseRepositoryProvider)
          .addCaseParty(widget.caseId, payload);
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Add Case Party'),
      content: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
              DropdownButtonFormField<String>(
                initialValue: _role,
                decoration: const InputDecoration(
                  labelText: 'Role',
                  border: OutlineInputBorder(),
                ),
                items: CaseConstants.partyRoles
                    .map(
                      (r) => DropdownMenuItem(
                        value: r,
                        child: Text(CaseConstants.formatLabel(r)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (v) {
                  if (v != null) setState(() => _role = v);
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _nameController,
                decoration: const InputDecoration(
                  labelText: 'Full Name *',
                  border: OutlineInputBorder(),
                ),
                validator: (v) =>
                    (v == null || v.trim().isEmpty) ? 'Required.' : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _advocateController,
                decoration: const InputDecoration(
                  labelText: 'Advocate Name (optional)',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _phoneController,
                keyboardType: TextInputType.phone,
                decoration: const InputDecoration(
                  labelText: 'Phone (optional)',
                  border: OutlineInputBorder(),
                ),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.pop(context, false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Adding...' : 'Add'),
        ),
      ],
    );
  }
}

class _AddEventDialog extends ConsumerStatefulWidget {
  const _AddEventDialog({
    required this.caseId,
    required this.defaultVisibility,
  });

  final String caseId;
  final String defaultVisibility;

  @override
  ConsumerState<_AddEventDialog> createState() => _AddEventDialogState();
}

class _AddEventDialogState extends ConsumerState<_AddEventDialog> {
  final _formKey = GlobalKey<FormState>();
  final _titleController = TextEditingController();
  final _descController = TextEditingController();
  String _eventType = 'note';
  late String _visibility;
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _visibility = widget.defaultVisibility;
  }

  @override
  void dispose() {
    _titleController.dispose();
    _descController.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    final payload = <String, dynamic>{
      'event_type': _eventType,
      'title': _titleController.text.trim(),
      'visibility': _visibility,
    };
    if (_descController.text.trim().isNotEmpty) {
      payload['description'] = _descController.text.trim();
    }
    try {
      await ref
          .read(caseRepositoryProvider)
          .addCaseEvent(widget.caseId, payload);
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Add Timeline Event'),
      content: SingleChildScrollView(
        child: Form(
          key: _formKey,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Text(
                    _error!,
                    style: TextStyle(
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
              DropdownButtonFormField<String>(
                initialValue: _eventType,
                decoration: const InputDecoration(
                  labelText: 'Event Type',
                  border: OutlineInputBorder(),
                ),
                items: CaseConstants.eventTypes
                    .map(
                      (t) => DropdownMenuItem(
                        value: t,
                        child: Text(CaseConstants.formatLabel(t)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (v) {
                  if (v != null) setState(() => _eventType = v);
                },
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _titleController,
                decoration: const InputDecoration(
                  labelText: 'Title *',
                  border: OutlineInputBorder(),
                ),
                validator: (v) =>
                    (v == null || v.trim().isEmpty) ? 'Required.' : null,
              ),
              const SizedBox(height: 12),
              TextFormField(
                controller: _descController,
                maxLines: 3,
                decoration: const InputDecoration(
                  labelText: 'Description (optional)',
                  border: OutlineInputBorder(),
                ),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: _visibility,
                decoration: const InputDecoration(
                  labelText: 'Visibility',
                  border: OutlineInputBorder(),
                ),
                items: CaseConstants.visibilities
                    .map(
                      (v) => DropdownMenuItem(
                        value: v,
                        child: Text(CaseConstants.formatLabel(v)),
                      ),
                    )
                    .toList(growable: false),
                onChanged: (v) {
                  if (v != null) setState(() => _visibility = v);
                },
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.pop(context, false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Adding...' : 'Add'),
        ),
      ],
    );
  }
}
