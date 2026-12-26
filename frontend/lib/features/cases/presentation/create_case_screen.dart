import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../core/errors/api_exception.dart';
import '../data/models/case_models.dart';
import 'providers/cases_provider.dart';

enum _ClientMode { none, existing, createNew }

/// Create Case screen supporting selecting an existing client or creating one inline.
class CreateCaseScreen extends ConsumerStatefulWidget {
  const CreateCaseScreen({super.key});

  @override
  ConsumerState<CreateCaseScreen> createState() => _CreateCaseScreenState();
}

class _CreateCaseScreenState extends ConsumerState<CreateCaseScreen> {
  final _formKey = GlobalKey<FormState>();
  final _titleController = TextEditingController();
  final _caseNumberController = TextEditingController();
  final _caseTypeController = TextEditingController(text: 'civil');
  final _courtNameController = TextEditingController();
  final _courtLocationController = TextEditingController();
  final _jurisdictionController = TextEditingController();
  final _judgeNameController = TextEditingController();
  final _descriptionController = TextEditingController();

  final _newClientNameController = TextEditingController();
  final _newClientEmailController = TextEditingController();
  final _newClientPhoneController = TextEditingController();

  String _status = 'open';
  String _priority = 'medium';
  String _visibility = 'firm';
  DateTime? _filingDate;

  _ClientMode _clientMode = _ClientMode.none;
  String? _selectedClientId;
  String _newClientType = 'individual';

  bool _isSubmitting = false;
  String? _errorMessage;

  @override
  void dispose() {
    _titleController.dispose();
    _caseNumberController.dispose();
    _caseTypeController.dispose();
    _courtNameController.dispose();
    _courtLocationController.dispose();
    _jurisdictionController.dispose();
    _judgeNameController.dispose();
    _descriptionController.dispose();
    _newClientNameController.dispose();
    _newClientEmailController.dispose();
    _newClientPhoneController.dispose();
    super.dispose();
  }

  Future<void> _pickFilingDate() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _filingDate ?? now,
      firstDate: DateTime(1950),
      lastDate: DateTime(now.year + 5),
    );
    if (picked != null && mounted) {
      setState(() => _filingDate = picked);
    }
  }

  String _formatDateIso(DateTime d) {
    final m = d.month.toString().padLeft(2, '0');
    final day = d.day.toString().padLeft(2, '0');
    return '${d.year}-$m-$day';
  }

  Future<void> _submit() async {
    FocusScope.of(context).unfocus();
    if (!_formKey.currentState!.validate()) return;

    if (_clientMode == _ClientMode.existing && _selectedClientId == null) {
      setState(
        () => _errorMessage =
            'Select an existing client or switch client mode.',
      );
      return;
    }

    setState(() {
      _isSubmitting = true;
      _errorMessage = null;
    });

    final payload = <String, dynamic>{
      'title': _titleController.text.trim(),
      'case_type': _caseTypeController.text.trim().isEmpty
          ? 'general'
          : _caseTypeController.text.trim(),
      'status': _status,
      'priority': _priority,
      'visibility': _visibility,
    };

    void putOptional(String key, String raw) {
      final cleaned = raw.trim();
      if (cleaned.isNotEmpty) payload[key] = cleaned;
    }

    putOptional('case_number', _caseNumberController.text);
    putOptional('court_name', _courtNameController.text);
    putOptional('court_location', _courtLocationController.text);
    putOptional('jurisdiction', _jurisdictionController.text);
    putOptional('judge_name', _judgeNameController.text);
    putOptional('description', _descriptionController.text);

    if (_filingDate != null) {
      payload['filing_date'] = _formatDateIso(_filingDate!);
    }

    if (_clientMode == _ClientMode.existing && _selectedClientId != null) {
      payload['primary_client_id'] = _selectedClientId;
    } else if (_clientMode == _ClientMode.createNew) {
      final newClient = <String, dynamic>{
        'client_type': _newClientType,
        'full_name': _newClientNameController.text.trim(),
      };
      if (_newClientEmailController.text.trim().isNotEmpty) {
        newClient['email'] = _newClientEmailController.text.trim();
      }
      if (_newClientPhoneController.text.trim().isNotEmpty) {
        newClient['phone'] = _newClientPhoneController.text.trim();
      }
      payload['new_client'] = newClient;
    }

    try {
      final created = await ref
          .read(caseRepositoryProvider)
          .createCase(payload);
      ref.invalidate(casesListProvider);
      ref.invalidate(clientsListProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Case created successfully.')),
      );
      context.pushReplacement(AppRoutes.caseDetailPath(created.summary.id));
    } on ApiException catch (error) {
      if (mounted) {
        setState(() => _errorMessage = error.message);
      }
    } catch (_) {
      if (mounted) {
        setState(() => _errorMessage = 'Failed to create case.');
      }
    } finally {
      if (mounted) {
        setState(() => _isSubmitting = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final clientsAsync = ref.watch(clientsListProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Create Case')),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: Form(
              key: _formKey,
              child: ListView(
                padding: const EdgeInsets.all(20),
                children: [
                  if (_errorMessage != null) ...[
                    Container(
                      margin: const EdgeInsets.only(bottom: 16),
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: scheme.errorContainer,
                        borderRadius: BorderRadius.circular(12),
                      ),
                      child: Text(
                        _errorMessage!,
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: scheme.onErrorContainer,
                        ),
                      ),
                    ),
                  ],
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(18),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            'Case Information',
                            style: theme.textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 16),
                          TextFormField(
                            controller: _titleController,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Case Title *',
                              hintText: 'e.g., Khan v. Capital Authority',
                              border: OutlineInputBorder(),
                            ),
                            validator: (v) =>
                                (v == null || v.trim().isEmpty)
                                ? 'Enter a case title.'
                                : null,
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            controller: _caseNumberController,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Case Number (optional)',
                              hintText: 'e.g., WP-104/2026',
                              border: OutlineInputBorder(),
                            ),
                          ),
                          const SizedBox(height: 14),
                          DropdownButtonFormField<String>(
                            initialValue:
                                CaseConstants.suggestedCaseTypes.contains(
                                  _caseTypeController.text,
                                )
                                ? _caseTypeController.text
                                : 'general',
                            decoration: const InputDecoration(
                              labelText: 'Case Type',
                              border: OutlineInputBorder(),
                            ),
                            items: CaseConstants.suggestedCaseTypes
                                .map(
                                  (t) => DropdownMenuItem(
                                    value: t,
                                    child: Text(CaseConstants.formatLabel(t)),
                                  ),
                                )
                                .toList(growable: false),
                            onChanged: (v) {
                              if (v != null) _caseTypeController.text = v;
                            },
                          ),
                          const SizedBox(height: 14),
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
                          const SizedBox(height: 14),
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
                          const SizedBox(height: 14),
                          DropdownButtonFormField<String>(
                            initialValue: _visibility,
                            decoration: const InputDecoration(
                              labelText: 'Visibility',
                              border: OutlineInputBorder(),
                              helperText:
                                  'Private cases remain hidden from other workspace members.',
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
                          const SizedBox(height: 14),
                          OutlinedButton.icon(
                            onPressed: _pickFilingDate,
                            icon: const Icon(Icons.calendar_today_outlined),
                            label: Text(
                              _filingDate == null
                                  ? 'Select Filing Date (optional)'
                                  : 'Filing Date: ${_formatDateIso(_filingDate!)}',
                            ),
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            controller: _courtNameController,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Court Name (optional)',
                              border: OutlineInputBorder(),
                            ),
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            controller: _courtLocationController,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Court Location (optional)',
                              border: OutlineInputBorder(),
                            ),
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            controller: _jurisdictionController,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Jurisdiction (optional)',
                              border: OutlineInputBorder(),
                            ),
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            controller: _judgeNameController,
                            textInputAction: TextInputAction.next,
                            decoration: const InputDecoration(
                              labelText: 'Judge Name (optional)',
                              border: OutlineInputBorder(),
                            ),
                          ),
                          const SizedBox(height: 14),
                          TextFormField(
                            controller: _descriptionController,
                            maxLines: 3,
                            decoration: const InputDecoration(
                              labelText: 'Description / Notes (optional)',
                              border: OutlineInputBorder(),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
                  Card(
                    child: Padding(
                      padding: const EdgeInsets.all(18),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Text(
                            'Primary Client',
                            style: theme.textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: 12),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: [
                              ChoiceChip(
                                label: const Text('None'),
                                selected: _clientMode == _ClientMode.none,
                                onSelected: (_) => setState(() {
                                  _clientMode = _ClientMode.none;
                                  _selectedClientId = null;
                                }),
                              ),
                              ChoiceChip(
                                label: const Text('Existing Client'),
                                selected: _clientMode == _ClientMode.existing,
                                onSelected: (_) => setState(
                                  () => _clientMode = _ClientMode.existing,
                                ),
                              ),
                              ChoiceChip(
                                label: const Text('Create New Client'),
                                selected: _clientMode == _ClientMode.createNew,
                                onSelected: (_) => setState(() {
                                  _clientMode = _ClientMode.createNew;
                                  _selectedClientId = null;
                                }),
                              ),
                            ],
                          ),
                          if (_clientMode == _ClientMode.existing) ...[
                            const SizedBox(height: 14),
                            clientsAsync.when(
                              loading: () => const Padding(
                                padding: EdgeInsets.all(12),
                                child: Center(
                                  child: CircularProgressIndicator(),
                                ),
                              ),
                              error: (err, _) => Text(
                                err is ApiException
                                    ? err.message
                                    : 'Failed to load clients.',
                                style: TextStyle(color: scheme.error),
                              ),
                              data: (clients) {
                                if (clients.isEmpty) {
                                  return Text(
                                    'No clients yet. Choose "Create New Client" above to add one with this case.',
                                    style: theme.textTheme.bodySmall?.copyWith(
                                      color: scheme.onSurfaceVariant,
                                    ),
                                  );
                                }
                                final validId =
                                    clients.any(
                                      (c) => c.id == _selectedClientId,
                                    )
                                    ? _selectedClientId
                                    : null;
                                return DropdownButtonFormField<String>(
                                  initialValue: validId,
                                  isExpanded: true,
                                  decoration: const InputDecoration(
                                    labelText: 'Select Client *',
                                    border: OutlineInputBorder(),
                                  ),
                                  items: clients
                                      .map(
                                        (c) => DropdownMenuItem(
                                          value: c.id,
                                          child: Text(
                                            c.fullName,
                                            overflow: TextOverflow.ellipsis,
                                          ),
                                        ),
                                      )
                                      .toList(growable: false),
                                  onChanged: (v) =>
                                      setState(() => _selectedClientId = v),
                                );
                              },
                            ),
                          ],
                          if (_clientMode == _ClientMode.createNew) ...[
                            const SizedBox(height: 14),
                            DropdownButtonFormField<String>(
                              initialValue: _newClientType,
                              decoration: const InputDecoration(
                                labelText: 'Client Type',
                                border: OutlineInputBorder(),
                              ),
                              items: CaseConstants.clientTypes
                                  .map(
                                    (t) => DropdownMenuItem(
                                      value: t,
                                      child: Text(CaseConstants.formatLabel(t)),
                                    ),
                                  )
                                  .toList(growable: false),
                              onChanged: (v) {
                                if (v != null) {
                                  setState(() => _newClientType = v);
                                }
                              },
                            ),
                            const SizedBox(height: 12),
                            TextFormField(
                              controller: _newClientNameController,
                              decoration: const InputDecoration(
                                labelText: 'Client Full Name *',
                                border: OutlineInputBorder(),
                              ),
                              validator: (v) {
                                if (_clientMode == _ClientMode.createNew &&
                                    (v == null || v.trim().isEmpty)) {
                                  return 'Enter the client name.';
                                }
                                return null;
                              },
                            ),
                            const SizedBox(height: 12),
                            TextFormField(
                              controller: _newClientEmailController,
                              keyboardType: TextInputType.emailAddress,
                              decoration: const InputDecoration(
                                labelText: 'Client Email (optional)',
                                border: OutlineInputBorder(),
                              ),
                            ),
                            const SizedBox(height: 12),
                            TextFormField(
                              controller: _newClientPhoneController,
                              keyboardType: TextInputType.phone,
                              decoration: const InputDecoration(
                                labelText: 'Client Phone (optional)',
                                border: OutlineInputBorder(),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(height: 20),
                  FilledButton.icon(
                    onPressed: _isSubmitting ? null : _submit,
                    icon: _isSubmitting
                        ? const SizedBox(
                            height: 18,
                            width: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.check),
                    label: Text(_isSubmitting ? 'Creating...' : 'Create Case'),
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
