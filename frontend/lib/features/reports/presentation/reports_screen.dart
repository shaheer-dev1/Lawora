import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../app/theme/app_theme.dart';
import '../../../core/errors/api_exception.dart';
import '../../../core/utils/date_time_utils.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../../cases/data/models/case_models.dart';
import '../../cases/presentation/providers/cases_provider.dart';
import '../data/models/report_models.dart';
import 'providers/reports_provider.dart';

/// Phase 8 Reports & PDF Generation screen:
/// Allows selecting a case & report type, previewing actual rendered PDF pages
/// prior to saving, storing privately in Supabase Storage, and downloading.
class ReportsScreen extends ConsumerStatefulWidget {
  const ReportsScreen({super.key, this.initialCaseId});

  final String? initialCaseId;

  @override
  ConsumerState<ReportsScreen> createState() => _ReportsScreenState();
}

class _ReportsScreenState extends ConsumerState<ReportsScreen> {
  final _titleCtrl = TextEditingController();
  final _notesCtrl = TextEditingController();

  String? _selectedCaseId;
  String _reportType = 'case_summary';
  String _visibility = 'firm';
  bool _includeDocuments = true;
  bool _includeAiAnalysis = true;
  bool _includeResearch = true;

  bool _loadingPreview = false;
  bool _savingReport = false;
  String? _actionError;
  ReportPreviewResult? _preview;
  int _activePageIndex = 0;

  static const List<(String, String, String)> _reportTypes = [
    (
      'case_summary',
      'Complete Case Dossier',
      'Case details, client info, parties, hearing history, task progress, timeline, documents & AI analysis.',
    ),
    (
      'hearing_digest',
      'Hearing & Court Digest',
      'Upcoming and past court hearings, judges, courtrooms, outcomes, and related deadlines.',
    ),
    (
      'client_update',
      'Client Status Update Brief',
      'Clean client-ready progress overview, upcoming dates, open tasks, and timeline.',
    ),
    (
      'research_brief',
      'Legal Research & Citations Brief',
      'Case research sessions, retrieved statutory provisions, and verified citations.',
    ),
    (
      'firm_activity',
      'Firm Activity Summary (Admin)',
      'Workspace-wide summary of active cases, hearings, and task progress (owner/admin only).',
    ),
    (
      'custom',
      'Custom Report',
      'Customizable combination of notes and selected case modules.',
    ),
  ];

  @override
  void initState() {
    super.initState();
    _selectedCaseId = widget.initialCaseId;
    if (_selectedCaseId == null) {
      _reportType = 'case_summary';
    }
  }

  @override
  void dispose() {
    _titleCtrl.dispose();
    _notesCtrl.dispose();
    super.dispose();
  }

  Map<String, dynamic> _buildRequestPayload() {
    final map = <String, dynamic>{
      'report_type': _reportType,
      'visibility': _visibility,
      'include_documents': _includeDocuments,
      'include_ai_analysis': _includeAiAnalysis,
      'include_research': _includeResearch,
    };
    if (_selectedCaseId != null && _selectedCaseId!.isNotEmpty) {
      map['case_id'] = _selectedCaseId;
    }
    final title = _titleCtrl.text.trim();
    if (title.isNotEmpty) map['title'] = title;
    final notes = _notesCtrl.text.trim();
    if (notes.isNotEmpty) map['custom_notes'] = notes;
    return map;
  }

  Future<void> _previewPdf() async {
    if (_loadingPreview || _savingReport) return;
    setState(() {
      _loadingPreview = true;
      _actionError = null;
    });
    try {
      final result = await ref
          .read(reportRepositoryProvider)
          .previewReport(_buildRequestPayload());
      if (!mounted) return;
      setState(() {
        _preview = result;
        _activePageIndex = 0;
      });
    } on ApiException catch (err) {
      if (mounted) setState(() => _actionError = err.message);
    } catch (err) {
      if (mounted) setState(() => _actionError = err.toString());
    } finally {
      if (mounted) setState(() => _loadingPreview = false);
    }
  }

  Future<void> _generateAndSavePdf() async {
    if (_savingReport || _loadingPreview) return;
    setState(() {
      _savingReport = true;
      _actionError = null;
    });
    try {
      final created = await ref
          .read(reportRepositoryProvider)
          .generateReport(_buildRequestPayload());
      ref.invalidate(reportsListProvider);
      if (created.caseId != null) {
        ref.invalidate(caseReportsProvider(created.caseId!));
      }
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Report "${created.title}" saved to private Storage.'),
          action: SnackBarAction(
            label: 'Download',
            onPressed: () => _downloadReport(created.id),
          ),
        ),
      );
    } on ApiException catch (err) {
      if (mounted) setState(() => _actionError = err.message);
    } catch (err) {
      if (mounted) setState(() => _actionError = err.toString());
    } finally {
      if (mounted) setState(() => _savingReport = false);
    }
  }

  Future<void> _downloadReport(String reportId) async {
    try {
      final info = await ref
          .read(reportRepositoryProvider)
          .getDownloadUrl(reportId);
      final launched = await launchUrl(
        Uri.parse(info.signedUrl),
        mode: LaunchMode.externalApplication,
      );
      if (!launched && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('Could not open download link on this device.'),
          ),
        );
      }
    } on ApiException catch (err) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(err.message)));
      }
    }
  }

  Future<void> _openSavedPreviewDialog(GeneratedReportItem item) async {
    await showDialog<void>(
      context: context,
      builder: (_) => _SavedReportPreviewDialog(
        report: item,
        onDownload: () => _downloadReport(item.id),
      ),
    );
  }

  Future<void> _confirmDeleteReport(GeneratedReportItem item) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Report?'),
        content: Text(
          'Permanently delete "${item.title}" from Supabase Storage?',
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
    if (confirmed != true || !mounted) return;
    try {
      await ref.read(reportRepositoryProvider).deleteReport(item.id);
      ref.invalidate(reportsListProvider);
      if (item.caseId != null) {
        ref.invalidate(caseReportsProvider(item.caseId!));
      }
    } on ApiException catch (err) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(err.message)));
      }
    }
  }

  String _formatBytes(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  }

  @override
  Widget build(BuildContext context) {
    final casesAsync = ref.watch(casesListProvider);
    final reportsAsync = ref.watch(reportsListProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    final selectedTypeDesc = _reportTypes
        .firstWhere(
          (e) => e.$1 == _reportType,
          orElse: () => _reportTypes.first,
        )
        .$3;

    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const LaworaAppBarTitle(title: 'Reports & PDF Export'),
          bottom: const TabBar(
            tabs: [
              Tab(
                icon: Icon(Icons.picture_as_pdf_outlined),
                text: 'Generate & Preview',
              ),
              Tab(icon: Icon(Icons.folder_shared_outlined), text: 'Saved Reports'),
            ],
          ),
        ),
        bottomNavigationBar: const LaworaBottomNav(currentIndex: 4),
        body: SafeArea(
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 880),
              child: TabBarView(
                children: [
                  // ---------------------------------------------------------
                  // Tab 1: Report Builder + Live PDF Page Preview
                  // ---------------------------------------------------------
                  ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Text(
                                'Configure Case Report',
                                style: theme.textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              const SizedBox(height: 12),
                              casesAsync.when(
                                loading: () => const LinearProgressIndicator(),
                                error: (e, _) => Text(
                                  'Unable to load cases: ${e is ApiException ? e.message : e}',
                                ),
                                data: (cases) {
                                  final hasSelected =
                                      _selectedCaseId != null &&
                                      cases.any((c) => c.id == _selectedCaseId);
                                  final effectiveCaseId = _selectedCaseId;
                                  final items = <DropdownMenuItem<String?>>[
                                    const DropdownMenuItem<String?>(
                                      value: null,
                                      child: Text(
                                        'Workspace-wide (No single case)',
                                      ),
                                    ),
                                    ...cases.map(
                                      (CaseSummary c) =>
                                          DropdownMenuItem<String?>(
                                            value: c.id,
                                            child: Text(
                                              c.caseNumber != null &&
                                                      c.caseNumber!.isNotEmpty
                                                  ? '${c.caseNumber} — ${c.title}'
                                                  : c.title,
                                              overflow: TextOverflow.ellipsis,
                                            ),
                                          ),
                                    ),
                                  ];
                                  if (_selectedCaseId != null && !hasSelected) {
                                    items.add(
                                      DropdownMenuItem<String?>(
                                        value: _selectedCaseId,
                                        child: Text(
                                          'Selected Case ($_selectedCaseId)',
                                        ),
                                      ),
                                    );
                                  }
                                  return DropdownButtonFormField<String?>(
                                    initialValue: effectiveCaseId,
                                    isExpanded: true,
                                    decoration: const InputDecoration(
                                      labelText: 'Target Case',
                                      border: OutlineInputBorder(),
                                    ),
                                    items: items,
                                    onChanged: (v) =>
                                        setState(() => _selectedCaseId = v),
                                  );
                                },
                              ),
                              const SizedBox(height: 14),
                              const LaworaSectionLabel('Report Type'),
                              const SizedBox(height: 8),
                              Column(
                                children: [
                                  for (var i = 0; i < _reportTypes.length; i += 2) ...[
                                    if (i > 0) const SizedBox(height: 8),
                                    IntrinsicHeight(
                                      child: Row(
                                        crossAxisAlignment:
                                            CrossAxisAlignment.stretch,
                                        children: [
                                          for (var j = 0; j < 2; j++) ...[
                                            if (j > 0) const SizedBox(width: 8),
                                            Expanded(
                                              child: (i + j) < _reportTypes.length
                                                  ? Builder(
                                                      builder: (context) {
                                                        final entry =
                                                            _reportTypes[i + j];
                                                        final selected =
                                                            _reportType ==
                                                            entry.$1;
                                                        final isDark =
                                                            theme.brightness ==
                                                            Brightness.dark;
                                                        final bg = selected
                                                            ? (isDark
                                                                  ? LaworaColors
                                                                        .darkGoldSoft
                                                                  : LaworaColors
                                                                        .goldSoft
                                                                        .withValues(
                                                                          alpha:
                                                                              0.45,
                                                                        ))
                                                            : scheme.surface;
                                                        final border = selected
                                                            ? (isDark
                                                                  ? LaworaColors
                                                                        .darkGoldText
                                                                  : LaworaColors
                                                                        .navy)
                                                            : scheme
                                                                  .outlineVariant;
                                                        final icon =
                                                            switch (entry.$1) {
                                                              'case_summary' =>
                                                                Icons
                                                                    .folder_copy_outlined,
                                                              'hearing_digest' =>
                                                                Icons
                                                                    .gavel_outlined,
                                                              'client_update' =>
                                                                Icons
                                                                    .person_outline,
                                                              'research_brief' =>
                                                                Icons
                                                                    .menu_book_outlined,
                                                              'firm_activity' =>
                                                                Icons
                                                                    .analytics_outlined,
                                                              _ =>
                                                                Icons
                                                                    .tune_outlined,
                                                            };
                                                        return InkWell(
                                                          borderRadius:
                                                              BorderRadius.circular(
                                                                12,
                                                              ),
                                                          onTap: () => setState(
                                                            () => _reportType =
                                                                entry.$1,
                                                          ),
                                                          child: Container(
                                                            padding:
                                                                const EdgeInsets.symmetric(
                                                                  horizontal:
                                                                      11,
                                                                  vertical: 10,
                                                                ),
                                                            decoration:
                                                                BoxDecoration(
                                                                  color: bg,
                                                                  borderRadius:
                                                                      BorderRadius.circular(
                                                                        12,
                                                                      ),
                                                                  border: Border.all(
                                                                    color:
                                                                        border,
                                                                    width:
                                                                        selected
                                                                        ? 1.4
                                                                        : 1,
                                                                  ),
                                                                ),
                                                            child: Column(
                                                              crossAxisAlignment:
                                                                  CrossAxisAlignment
                                                                      .start,
                                                              mainAxisAlignment:
                                                                  MainAxisAlignment
                                                                      .center,
                                                              children: [
                                                                Icon(
                                                                  icon,
                                                                  size: 18,
                                                                  color: selected
                                                                      ? (isDark
                                                                            ? LaworaColors.darkGoldText
                                                                            : LaworaColors.navy)
                                                                      : scheme
                                                                            .onSurfaceVariant,
                                                                ),
                                                                const SizedBox(
                                                                  height: 6,
                                                                ),
                                                                Text(
                                                                  entry.$2,
                                                                  maxLines: 2,
                                                                  overflow:
                                                                      TextOverflow
                                                                          .ellipsis,
                                                                  style: theme
                                                                      .textTheme
                                                                      .labelSmall
                                                                      ?.copyWith(
                                                                        color: scheme
                                                                            .onSurface,
                                                                        fontWeight:
                                                                            selected
                                                                            ? FontWeight.w700
                                                                            : FontWeight.w600,
                                                                        fontSize:
                                                                            11.5,
                                                                        height:
                                                                            1.25,
                                                                      ),
                                                                ),
                                                              ],
                                                            ),
                                                          ),
                                                        );
                                                      },
                                                    )
                                                  : const SizedBox.shrink(),
                                            ),
                                          ],
                                        ],
                                      ),
                                    ),
                                  ],
                                ],
                              ),
                              const SizedBox(height: 8),
                              Text(
                                selectedTypeDesc,
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: scheme.onSurfaceVariant,
                                ),
                              ),
                              const SizedBox(height: 12),
                              DropdownButtonFormField<String>(
                                initialValue: _visibility,
                                decoration: const InputDecoration(
                                  labelText: 'Report Visibility',
                                  border: OutlineInputBorder(),
                                ),
                                items: const [
                                  DropdownMenuItem(
                                    value: 'firm',
                                    child: Text('Workspace / Firm Shared'),
                                  ),
                                  DropdownMenuItem(
                                    value: 'private',
                                    child: Text('Private (Only Me)'),
                                  ),
                                ],
                                onChanged: (v) {
                                  if (v != null) {
                                    setState(() => _visibility = v);
                                  }
                                },
                              ),
                              const SizedBox(height: 12),
                              TextField(
                                controller: _titleCtrl,
                                decoration: const InputDecoration(
                                  labelText: 'Custom Report Title (Optional)',
                                  border: OutlineInputBorder(),
                                ),
                              ),
                              const SizedBox(height: 10),
                              TextField(
                                controller: _notesCtrl,
                                minLines: 2,
                                maxLines: 4,
                                decoration: const InputDecoration(
                                  labelText:
                                      'Counsel Notes / Executive Instructions (Optional)',
                                  border: OutlineInputBorder(),
                                ),
                              ),
                              const SizedBox(height: 8),
                              Wrap(
                                spacing: 8,
                                runSpacing: 4,
                                children: [
                                  FilterChip(
                                    label: const Text('Documents'),
                                    selected: _includeDocuments,
                                    onSelected: (v) =>
                                        setState(() => _includeDocuments = v),
                                  ),
                                  FilterChip(
                                    label: const Text('AI Analysis'),
                                    selected: _includeAiAnalysis,
                                    onSelected: _includeDocuments
                                        ? (v) => setState(
                                            () => _includeAiAnalysis = v,
                                          )
                                        : null,
                                  ),
                                  FilterChip(
                                    label: const Text('Legal Research'),
                                    selected: _includeResearch,
                                    onSelected: (v) =>
                                        setState(() => _includeResearch = v),
                                  ),
                                ],
                              ),
                              if (_actionError != null) ...[
                                const SizedBox(height: 12),
                                Container(
                                  padding: const EdgeInsets.all(10),
                                  decoration: BoxDecoration(
                                    color: scheme.errorContainer,
                                    borderRadius: BorderRadius.circular(8),
                                  ),
                                  child: Text(
                                    _actionError!,
                                    style: TextStyle(
                                      color: scheme.onErrorContainer,
                                    ),
                                  ),
                                ),
                              ],
                              const SizedBox(height: 14),
                              Wrap(
                                spacing: 10,
                                runSpacing: 8,
                                children: [
                                  FilledButton.tonalIcon(
                                    onPressed: (_loadingPreview || _savingReport)
                                        ? null
                                        : _previewPdf,
                                    icon: const Icon(Icons.preview_outlined),
                                    label: Text(
                                      _loadingPreview
                                          ? 'Rendering Preview...'
                                          : 'Preview PDF',
                                    ),
                                  ),
                                  FilledButton.icon(
                                    onPressed: (_loadingPreview || _savingReport)
                                        ? null
                                        : _generateAndSavePdf,
                                    icon: const Icon(
                                      Icons.cloud_upload_outlined,
                                    ),
                                    label: Text(
                                      _savingReport
                                          ? 'Saving PDF...'
                                          : 'Generate & Save PDF',
                                    ),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                      if (_loadingPreview || _savingReport)
                        const Padding(
                          padding: EdgeInsets.only(top: 12),
                          child: LinearProgressIndicator(),
                        ),
                      if (_preview != null) ...[
                        const SizedBox(height: 16),
                        _PdfPreviewPanel(
                          preview: _preview!,
                          activeIndex: _activePageIndex,
                          onPageChanged: (idx) =>
                              setState(() => _activePageIndex = idx),
                          formatBytes: _formatBytes,
                        ),
                      ],
                    ],
                  ),
                  // ---------------------------------------------------------
                  // Tab 2: Saved Reports Archive (Preview, Signed Download, Delete)
                  // ---------------------------------------------------------
                  RefreshIndicator(
                    onRefresh: () async {
                      ref.invalidate(reportsListProvider);
                      await ref.read(reportsListProvider.future);
                    },
                    child: reportsAsync.when(
                      loading: () =>
                          const Center(child: CircularProgressIndicator()),
                      error: (e, _) => Center(
                        child: Text(
                          e is ApiException ? e.message : e.toString(),
                        ),
                      ),
                      data: (reports) {
                        if (reports.isEmpty) {
                          return ListView(
                            padding: const EdgeInsets.all(24),
                            children: [
                              const SizedBox(height: 40),
                              Icon(
                                Icons.picture_as_pdf_outlined,
                                size: 48,
                                color: scheme.outline,
                              ),
                              const SizedBox(height: 12),
                              Text(
                                'No generated reports saved yet. Configure a report on the first tab to preview and save it to private Storage.',
                                textAlign: TextAlign.center,
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: scheme.onSurfaceVariant,
                                ),
                              ),
                            ],
                          );
                        }
                        return ListView.builder(
                          padding: const EdgeInsets.all(16),
                          itemCount: reports.length,
                          itemBuilder: (context, idx) {
                            final r = reports[idx];
                            return Card(
                              margin: const EdgeInsets.only(bottom: 10),
                              child: Padding(
                                padding: const EdgeInsets.all(14),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Icon(
                                          Icons.picture_as_pdf,
                                          color: scheme.primary,
                                        ),
                                        const SizedBox(width: 10),
                                        Expanded(
                                          child: Text(
                                            r.title,
                                            style: theme.textTheme.titleSmall
                                                ?.copyWith(
                                                  fontWeight: FontWeight.w600,
                                                ),
                                          ),
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 6),
                                    if (r.caseTitle != null)
                                      Text(
                                        'Case: ${r.caseNumber != null ? '${r.caseNumber} • ' : ''}${r.caseTitle}',
                                        style: theme.textTheme.bodySmall,
                                      ),
                                    Text(
                                      'Generated ${DateTimeUtils.formatShortTimestamp(r.createdAt)}'
                                      '${r.generatedByName != null ? ' by ${r.generatedByName}' : ''}',
                                      style: theme.textTheme.bodySmall
                                          ?.copyWith(
                                            color: scheme.onSurfaceVariant,
                                          ),
                                    ),
                                    const SizedBox(height: 8),
                                    Wrap(
                                      spacing: 6,
                                      runSpacing: 4,
                                      children: [
                                        StatusBadge(
                                          label: r.reportTypeLabel,
                                          tone: StatusTone.info,
                                        ),
                                        StatusBadge(
                                          label: r.visibility == 'private'
                                              ? 'Private'
                                              : 'Firm Shared',
                                          tone: r.visibility == 'private'
                                              ? StatusTone.warning
                                              : StatusTone.success,
                                        ),
                                        StatusBadge(
                                          label: _formatBytes(r.fileSizeBytes),
                                          tone: StatusTone.info,
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 10),
                                    Wrap(
                                      spacing: 8,
                                      runSpacing: 6,
                                      children: [
                                        OutlinedButton.icon(
                                          onPressed: () =>
                                              _openSavedPreviewDialog(r),
                                          icon: const Icon(
                                            Icons.visibility_outlined,
                                            size: 18,
                                          ),
                                          label: const Text('Preview'),
                                        ),
                                        FilledButton.tonalIcon(
                                          onPressed: () =>
                                              _downloadReport(r.id),
                                          icon: const Icon(
                                            Icons.download_outlined,
                                            size: 18,
                                          ),
                                          label: const Text('Download PDF'),
                                        ),
                                        IconButton(
                                          tooltip: 'Delete report',
                                          onPressed: () =>
                                              _confirmDeleteReport(r),
                                          icon: const Icon(
                                            Icons.delete_outline,
                                            size: 20,
                                          ),
                                        ),
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                            );
                          },
                        );
                      },
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _PdfPreviewPanel extends StatelessWidget {
  const _PdfPreviewPanel({
    required this.preview,
    required this.activeIndex,
    required this.onPageChanged,
    required this.formatBytes,
  });

  final ReportPreviewResult preview;
  final int activeIndex;
  final ValueChanged<int> onPageChanged;
  final String Function(int) formatBytes;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final safeIdx = preview.pages.isEmpty
        ? 0
        : activeIndex.clamp(0, preview.pages.length - 1);
    final page = preview.pages.isNotEmpty ? preview.pages[safeIdx] : null;
    final m = preview.metrics;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 8,
              runSpacing: 6,
              alignment: WrapAlignment.spaceBetween,
              children: [
                const StatusBadge(
                  label: 'Live PDF Preview (Not Saved Yet)',
                  tone: StatusTone.info,
                  icon: Icons.preview,
                ),
                StatusBadge(
                  label:
                      '${preview.pageCount} page(s) • ${formatBytes(preview.fileSizeBytes)}',
                  tone: StatusTone.success,
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              preview.title,
              style: theme.textTheme.titleSmall?.copyWith(
                fontWeight: FontWeight.w600,
              ),
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 6,
              runSpacing: 4,
              children: [
                Chip(
                  label: Text('${m.hearingsCount} hearings'),
                  visualDensity: VisualDensity.compact,
                ),
                Chip(
                  label: Text('${m.tasksDone}/${m.tasksTotal} tasks done'),
                  visualDensity: VisualDensity.compact,
                ),
                Chip(
                  label: Text('${m.documentsCount} docs (${m.analysesCount} AI)'),
                  visualDensity: VisualDensity.compact,
                ),
                Chip(
                  label: Text('${m.eventsCount} events'),
                  visualDensity: VisualDensity.compact,
                ),
              ],
            ),
            if (page != null && page.imageBytes.isNotEmpty) ...[
              const SizedBox(height: 12),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  OutlinedButton.icon(
                    onPressed: safeIdx > 0
                        ? () => onPageChanged(safeIdx - 1)
                        : null,
                    icon: const Icon(Icons.chevron_left),
                    label: const Text('Prev'),
                  ),
                  Text(
                    'Page ${safeIdx + 1} of ${preview.pages.length}',
                    style: theme.textTheme.labelMedium?.copyWith(
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  OutlinedButton.icon(
                    onPressed: safeIdx < preview.pages.length - 1
                        ? () => onPageChanged(safeIdx + 1)
                        : null,
                    icon: const Icon(Icons.chevron_right),
                    label: const Text('Next'),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  border: Border.all(color: scheme.outlineVariant),
                  borderRadius: BorderRadius.circular(8),
                ),
                padding: const EdgeInsets.all(8),
                child: InteractiveViewer(
                  minScale: 1.0,
                  maxScale: 3.0,
                  child: Image.memory(
                    page.imageBytes,
                    fit: BoxFit.contain,
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _SavedReportPreviewDialog extends ConsumerStatefulWidget {
  const _SavedReportPreviewDialog({
    required this.report,
    required this.onDownload,
  });

  final GeneratedReportItem report;
  final VoidCallback onDownload;

  @override
  ConsumerState<_SavedReportPreviewDialog> createState() =>
      _SavedReportPreviewDialogState();
}

class _SavedReportPreviewDialogState
    extends ConsumerState<_SavedReportPreviewDialog> {
  late final Future<ReportPreviewResult> _future;
  int _pageIndex = 0;

  @override
  void initState() {
    super.initState();
    _future = ref
        .read(reportRepositoryProvider)
        .previewSavedReport(widget.report.id);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.report.title, maxLines: 2, overflow: TextOverflow.ellipsis),
      content: SizedBox(
        width: 620,
        height: 520,
        child: FutureBuilder<ReportPreviewResult>(
          future: _future,
          builder: (context, snap) {
            if (snap.connectionState == ConnectionState.waiting) {
              return const Center(child: CircularProgressIndicator());
            }
            if (snap.hasError || !snap.hasData) {
              return Center(
                child: Text('Unable to load PDF preview: ${snap.error}'),
              );
            }
            final res = snap.data!;
            if (res.pages.isEmpty) {
              return const Center(child: Text('No preview pages available.'));
            }
            final safeIdx = _pageIndex.clamp(0, res.pages.length - 1);
            final pg = res.pages[safeIdx];
            return Column(
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    TextButton.icon(
                      onPressed: safeIdx > 0
                          ? () => setState(() => _pageIndex = safeIdx - 1)
                          : null,
                      icon: const Icon(Icons.chevron_left),
                      label: const Text('Prev'),
                    ),
                    Text('Page ${safeIdx + 1} of ${res.pages.length}'),
                    TextButton.icon(
                      onPressed: safeIdx < res.pages.length - 1
                          ? () => setState(() => _pageIndex = safeIdx + 1)
                          : null,
                      icon: const Icon(Icons.chevron_right),
                      label: const Text('Next'),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Expanded(
                  child: InteractiveViewer(
                    minScale: 1.0,
                    maxScale: 3.0,
                    child: Image.memory(pg.imageBytes, fit: BoxFit.contain),
                  ),
                ),
              ],
            );
          },
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('Close'),
        ),
        FilledButton.icon(
          onPressed: () {
            Navigator.pop(context);
            widget.onDownload();
          },
          icon: const Icon(Icons.download_outlined, size: 18),
          label: const Text('Download PDF'),
        ),
      ],
    );
  }
}
