import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../core/errors/api_exception.dart';
import '../../../cases/presentation/providers/cases_provider.dart';
import '../../data/models/schedule_models.dart';
import '../providers/schedule_provider.dart';

Future<DateTime?> _pickDateTime(
  BuildContext context, {
  DateTime? initial,
}) async {
  final seed = (initial ?? DateTime.now().add(const Duration(hours: 2)))
      .toLocal();
  final date = await showDatePicker(
    context: context,
    initialDate: seed,
    firstDate: DateTime(2020),
    lastDate: DateTime(2035),
  );
  if (date == null || !context.mounted) return null;
  final time = await showTimePicker(
    context: context,
    initialTime: TimeOfDay.fromDateTime(seed),
  );
  if (time == null) return null;
  return DateTime(date.year, date.month, date.day, time.hour, time.minute);
}

Future<bool> showCreateOrEditHearingDialog(
  BuildContext context, {
  String? fixedCaseId,
  HearingRecord? existing,
}) async {
  final result = await showDialog<bool>(
    context: context,
    builder: (_) =>
        _HearingFormDialog(fixedCaseId: fixedCaseId, existing: existing),
  );
  return result == true;
}

class _HearingFormDialog extends ConsumerStatefulWidget {
  const _HearingFormDialog({this.fixedCaseId, this.existing});

  final String? fixedCaseId;
  final HearingRecord? existing;

  @override
  ConsumerState<_HearingFormDialog> createState() => _HearingFormDialogState();
}

class _HearingFormDialogState extends ConsumerState<_HearingFormDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _titleCtrl;
  late final TextEditingController _courtCtrl;
  late final TextEditingController _courtroomCtrl;
  late final TextEditingController _judgeCtrl;
  late final TextEditingController _outcomeCtrl;

  String? _caseId;
  late String _hearingType;
  late String _status;
  String? _assignedLawyerId;
  late DateTime _scheduledAt;
  DateTime? _endAt;
  DateTime? _nextHearingAt;
  bool _saving = false;
  String? _error;

  bool get _isEdit => widget.existing != null;

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    _caseId = e?.caseId ?? widget.fixedCaseId;
    _titleCtrl = TextEditingController(text: e?.title ?? '');
    _courtCtrl = TextEditingController(text: e?.courtName ?? '');
    _courtroomCtrl = TextEditingController(text: e?.courtroom ?? '');
    _judgeCtrl = TextEditingController(text: e?.judgeName ?? '');
    _outcomeCtrl = TextEditingController(text: e?.outcomeSummary ?? '');
    _hearingType = e?.hearingType ?? 'general';
    _status = e?.status ?? 'scheduled';
    _assignedLawyerId = e?.assignedLawyerId;
    _scheduledAt =
        (e?.scheduledAt ?? DateTime.now().add(const Duration(days: 1)))
            .toLocal();
    _endAt = e?.endAt?.toLocal();
    _nextHearingAt = e?.nextHearingAt?.toLocal();
  }

  @override
  void dispose() {
    _titleCtrl.dispose();
    _courtCtrl.dispose();
    _courtroomCtrl.dispose();
    _judgeCtrl.dispose();
    _outcomeCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    if (!_isEdit && (_caseId == null || _caseId!.isEmpty)) {
      setState(() => _error = 'Please select a case.');
      return;
    }
    if (_endAt != null && _endAt!.isBefore(_scheduledAt)) {
      setState(() => _error = 'End time must be after scheduled time.');
      return;
    }

    setState(() {
      _saving = true;
      _error = null;
    });
    final payload = <String, dynamic>{
      if (!_isEdit) 'case_id': _caseId,
      'title': _titleCtrl.text.trim(),
      'hearing_type': _hearingType,
      'court_name': _courtCtrl.text.trim().isEmpty
          ? null
          : _courtCtrl.text.trim(),
      'courtroom': _courtroomCtrl.text.trim().isEmpty
          ? null
          : _courtroomCtrl.text.trim(),
      'judge_name': _judgeCtrl.text.trim().isEmpty
          ? null
          : _judgeCtrl.text.trim(),
      'assigned_lawyer_id': _assignedLawyerId,
      'scheduled_at': _scheduledAt.toUtc().toIso8601String(),
      'end_at': _endAt?.toUtc().toIso8601String(),
      'status': _status,
      'outcome_summary': _outcomeCtrl.text.trim().isEmpty
          ? null
          : _outcomeCtrl.text.trim(),
      'next_hearing_at': _nextHearingAt?.toUtc().toIso8601String(),
    };

    try {
      final repo = ref.read(scheduleRepositoryProvider);
      if (_isEdit) {
        await repo.updateHearing(widget.existing!.id, payload);
      } else {
        await repo.createHearing(payload);
      }
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final casesAsync = widget.fixedCaseId == null && !_isEdit
        ? ref.watch(casesListProvider)
        : null;
    final membersAsync = ref.watch(workspaceMembersProvider);

    return AlertDialog(
      title: Text(_isEdit ? 'Edit / Reschedule Hearing' : 'Schedule Hearing'),
      content: SizedBox(
        width: 440,
        child: SingleChildScrollView(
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
                if (casesAsync != null) ...[
                  casesAsync.when(
                    loading: () => const LinearProgressIndicator(),
                    error: (e, _) => Text('Unable to load cases: $e'),
                    data: (cases) => DropdownButtonFormField<String>(
                      initialValue: _caseId,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        labelText: 'Case *',
                        border: OutlineInputBorder(),
                      ),
                      items: cases
                          .map(
                            (c) => DropdownMenuItem(
                              value: c.id,
                              child: Text(
                                c.title,
                                overflow: TextOverflow.ellipsis,
                              ),
                            ),
                          )
                          .toList(growable: false),
                      onChanged: (v) => setState(() => _caseId = v),
                      validator: (v) =>
                          v == null || v.isEmpty ? 'Select a case.' : null,
                    ),
                  ),
                  const SizedBox(height: 12),
                ],
                TextFormField(
                  controller: _titleCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Title *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().isEmpty) ? 'Required.' : null,
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: ScheduleConstants.hearingTypes.contains(
                        _hearingType,
                      )
                      ? _hearingType
                      : 'general',
                  decoration: const InputDecoration(
                    labelText: 'Hearing Type',
                    border: OutlineInputBorder(),
                  ),
                  items: ScheduleConstants.hearingTypes
                      .map(
                        (t) => DropdownMenuItem(
                          value: t,
                          child: Text(ScheduleConstants.formatLabel(t)),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (v) {
                    if (v != null) setState(() => _hearingType = v);
                  },
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _status,
                  decoration: const InputDecoration(
                    labelText: 'Status',
                    border: OutlineInputBorder(),
                  ),
                  items: ScheduleConstants.hearingStatuses
                      .map(
                        (s) => DropdownMenuItem(
                          value: s,
                          child: Text(ScheduleConstants.formatLabel(s)),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (v) {
                    if (v != null) setState(() => _status = v);
                  },
                ),
                const SizedBox(height: 12),
                OutlinedButton.icon(
                  onPressed: () async {
                    final picked = await _pickDateTime(
                      context,
                      initial: _scheduledAt,
                    );
                    if (picked != null) setState(() => _scheduledAt = picked);
                  },
                  icon: const Icon(Icons.event_outlined, size: 18),
                  label: Text(
                    'Scheduled: ${ScheduleConstants.formatLocalDateTime(_scheduledAt)}',
                  ),
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  onPressed: () async {
                    final picked = await _pickDateTime(
                      context,
                      initial:
                          _endAt ?? _scheduledAt.add(const Duration(hours: 1)),
                    );
                    if (picked != null) setState(() => _endAt = picked);
                  },
                  icon: const Icon(Icons.schedule_outlined, size: 18),
                  label: Text(
                    _endAt == null
                        ? 'Set End Time (Optional)'
                        : 'End: ${ScheduleConstants.formatLocalDateTime(_endAt!)}',
                  ),
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _courtCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Court Name',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _courtroomCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Courtroom',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _judgeCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Judge Name',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                membersAsync.when(
                  loading: () => const SizedBox.shrink(),
                  error: (_, _) => const SizedBox.shrink(),
                  data: (members) => DropdownButtonFormField<String?>(
                    initialValue: members.any(
                          (m) => m.userId == _assignedLawyerId,
                        )
                        ? _assignedLawyerId
                        : null,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      labelText: 'Assigned Lawyer (Optional)',
                      border: OutlineInputBorder(),
                    ),
                    items: [
                      const DropdownMenuItem<String?>(
                        value: null,
                        child: Text('Unassigned'),
                      ),
                      ...members.map(
                        (m) => DropdownMenuItem<String?>(
                          value: m.userId,
                          child: Text(m.fullName),
                        ),
                      ),
                    ],
                    onChanged: (v) => setState(() => _assignedLawyerId = v),
                  ),
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _outcomeCtrl,
                  maxLines: 3,
                  decoration: const InputDecoration(
                    labelText: 'Outcome Summary',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  onPressed: () async {
                    final picked = await _pickDateTime(
                      context,
                      initial:
                          _nextHearingAt ??
                          _scheduledAt.add(const Duration(days: 14)),
                    );
                    if (picked != null) setState(() => _nextHearingAt = picked);
                  },
                  icon: const Icon(Icons.next_plan_outlined, size: 18),
                  label: Text(
                    _nextHearingAt == null
                        ? 'Next Hearing Date (Optional)'
                        : 'Next: ${ScheduleConstants.formatLocalDateTime(_nextHearingAt!)}',
                  ),
                ),
              ],
            ),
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

Future<bool> showCreateOrEditTaskDialog(
  BuildContext context, {
  String? fixedCaseId,
  String? fixedHearingId,
  TaskRecord? existing,
}) async {
  final result = await showDialog<bool>(
    context: context,
    builder: (_) => _TaskFormDialog(
      fixedCaseId: fixedCaseId,
      fixedHearingId: fixedHearingId,
      existing: existing,
    ),
  );
  return result == true;
}

class _TaskFormDialog extends ConsumerStatefulWidget {
  const _TaskFormDialog({
    this.fixedCaseId,
    this.fixedHearingId,
    this.existing,
  });

  final String? fixedCaseId;
  final String? fixedHearingId;
  final TaskRecord? existing;

  @override
  ConsumerState<_TaskFormDialog> createState() => _TaskFormDialogState();
}

class _TaskFormDialogState extends ConsumerState<_TaskFormDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _titleCtrl;
  late final TextEditingController _descCtrl;

  String? _caseId;
  String? _hearingId;
  String? _assignedTo;
  late String _status;
  late String _priority;
  late String _visibility;
  DateTime? _dueAt;
  bool _saving = false;
  String? _error;

  bool get _isEdit => widget.existing != null;

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    _caseId = e?.caseId ?? widget.fixedCaseId;
    _hearingId = e?.hearingId ?? widget.fixedHearingId;
    _assignedTo = e?.assignedTo;
    _titleCtrl = TextEditingController(text: e?.title ?? '');
    _descCtrl = TextEditingController(text: e?.description ?? '');
    _status = e?.status ?? 'todo';
    _priority = e?.priority ?? 'medium';
    _visibility = e?.visibility ?? 'firm';
    _dueAt = e?.dueAt?.toLocal();
  }

  @override
  void dispose() {
    _titleCtrl.dispose();
    _descCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    final payload = <String, dynamic>{
      'case_id': _caseId,
      'hearing_id': _hearingId,
      'assigned_to': _assignedTo,
      'title': _titleCtrl.text.trim(),
      'description': _descCtrl.text.trim().isEmpty
          ? null
          : _descCtrl.text.trim(),
      'status': _status,
      'priority': _priority,
      'visibility': _visibility,
      'due_at': _dueAt?.toUtc().toIso8601String(),
    };
    try {
      final repo = ref.read(scheduleRepositoryProvider);
      if (_isEdit) {
        await repo.updateTask(widget.existing!.id, payload);
      } else {
        await repo.createTask(payload);
      }
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final casesAsync = widget.fixedCaseId == null
        ? ref.watch(casesListProvider)
        : null;
    final hearingsAsync = _caseId != null && widget.fixedHearingId == null
        ? ref.watch(caseHearingsProvider(_caseId!))
        : null;
    final membersAsync = ref.watch(workspaceMembersProvider);

    return AlertDialog(
      title: Text(_isEdit ? 'Edit Task' : 'New Task'),
      content: SizedBox(
        width: 440,
        child: SingleChildScrollView(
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
                  controller: _titleCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Title *',
                    border: OutlineInputBorder(),
                  ),
                  validator: (v) =>
                      (v == null || v.trim().isEmpty) ? 'Required.' : null,
                ),
                const SizedBox(height: 12),
                TextFormField(
                  controller: _descCtrl,
                  maxLines: 2,
                  decoration: const InputDecoration(
                    labelText: 'Description',
                    border: OutlineInputBorder(),
                  ),
                ),
                const SizedBox(height: 12),
                if (casesAsync != null) ...[
                  casesAsync.when(
                    loading: () => const LinearProgressIndicator(),
                    error: (_, _) => const SizedBox.shrink(),
                    data: (cases) => DropdownButtonFormField<String?>(
                      initialValue: cases.any((c) => c.id == _caseId)
                          ? _caseId
                          : null,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        labelText: 'Link to Case (Optional)',
                        border: OutlineInputBorder(),
                      ),
                      items: [
                        const DropdownMenuItem<String?>(
                          value: null,
                          child: Text('General firm task'),
                        ),
                        ...cases.map(
                          (c) => DropdownMenuItem<String?>(
                            value: c.id,
                            child: Text(
                              c.title,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                      onChanged: (v) => setState(() {
                        _caseId = v;
                        _hearingId = null;
                      }),
                    ),
                  ),
                  const SizedBox(height: 12),
                ],
                if (hearingsAsync != null) ...[
                  hearingsAsync.when(
                    loading: () => const SizedBox.shrink(),
                    error: (_, _) => const SizedBox.shrink(),
                    data: (hearings) => DropdownButtonFormField<String?>(
                      initialValue: hearings.any((h) => h.id == _hearingId)
                          ? _hearingId
                          : null,
                      isExpanded: true,
                      decoration: const InputDecoration(
                        labelText: 'Link to Hearing (Optional)',
                        border: OutlineInputBorder(),
                      ),
                      items: [
                        const DropdownMenuItem<String?>(
                          value: null,
                          child: Text('No linked hearing'),
                        ),
                        ...hearings.map(
                          (h) => DropdownMenuItem<String?>(
                            value: h.id,
                            child: Text(
                              h.title,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        ),
                      ],
                      onChanged: (v) => setState(() => _hearingId = v),
                    ),
                  ),
                  const SizedBox(height: 12),
                ],
                DropdownButtonFormField<String>(
                  initialValue: _priority,
                  decoration: const InputDecoration(
                    labelText: 'Priority',
                    border: OutlineInputBorder(),
                  ),
                  items: ScheduleConstants.taskPriorities
                      .map(
                        (p) => DropdownMenuItem(
                          value: p,
                          child: Text(ScheduleConstants.formatLabel(p)),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (v) {
                    if (v != null) setState(() => _priority = v);
                  },
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _status,
                  decoration: const InputDecoration(
                    labelText: 'Status',
                    border: OutlineInputBorder(),
                  ),
                  items: ScheduleConstants.taskStatuses
                      .map(
                        (s) => DropdownMenuItem(
                          value: s,
                          child: Text(ScheduleConstants.formatLabel(s)),
                        ),
                      )
                      .toList(growable: false),
                  onChanged: (v) {
                    if (v != null) setState(() => _status = v);
                  },
                ),
                const SizedBox(height: 12),
                membersAsync.when(
                  loading: () => const SizedBox.shrink(),
                  error: (_, _) => const SizedBox.shrink(),
                  data: (members) => DropdownButtonFormField<String?>(
                    initialValue: members.any((m) => m.userId == _assignedTo)
                        ? _assignedTo
                        : null,
                    decoration: const InputDecoration(
                      labelText: 'Assignee (Optional)',
                      border: OutlineInputBorder(),
                    ),
                    items: [
                      const DropdownMenuItem<String?>(
                        value: null,
                        child: Text('Unassigned'),
                      ),
                      ...members.map(
                        (m) => DropdownMenuItem<String?>(
                          value: m.userId,
                          child: Text(m.fullName),
                        ),
                      ),
                    ],
                    onChanged: (v) => setState(() => _assignedTo = v),
                  ),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<String>(
                  initialValue: _visibility,
                  decoration: const InputDecoration(
                    labelText: 'Visibility',
                    border: OutlineInputBorder(),
                  ),
                  items: const [
                    DropdownMenuItem(value: 'firm', child: Text('Firm')),
                    DropdownMenuItem(value: 'private', child: Text('Private')),
                  ],
                  onChanged: (v) {
                    if (v != null) setState(() => _visibility = v);
                  },
                ),
                const SizedBox(height: 10),
                OutlinedButton.icon(
                  onPressed: () async {
                    final picked = await _pickDateTime(
                      context,
                      initial: _dueAt,
                    );
                    if (picked != null) setState(() => _dueAt = picked);
                  },
                  icon: const Icon(Icons.alarm_outlined, size: 18),
                  label: Text(
                    _dueAt == null
                        ? 'Set Due Date / Time (Optional)'
                        : 'Due: ${ScheduleConstants.formatLocalDateTime(_dueAt!)}',
                  ),
                ),
              ],
            ),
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

Future<bool> showCreateReminderDialog(
  BuildContext context, {
  String? caseId,
  String? hearingId,
  String? taskId,
  String? defaultTitle,
}) async {
  final result = await showDialog<bool>(
    context: context,
    builder: (_) => _ReminderFormDialog(
      caseId: caseId,
      hearingId: hearingId,
      taskId: taskId,
      defaultTitle: defaultTitle,
    ),
  );
  return result == true;
}

class _ReminderFormDialog extends ConsumerStatefulWidget {
  const _ReminderFormDialog({
    this.caseId,
    this.hearingId,
    this.taskId,
    this.defaultTitle,
  });

  final String? caseId;
  final String? hearingId;
  final String? taskId;
  final String? defaultTitle;

  @override
  ConsumerState<_ReminderFormDialog> createState() =>
      _ReminderFormDialogState();
}

class _ReminderFormDialogState extends ConsumerState<_ReminderFormDialog> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _titleCtrl;
  DateTime _remindAt = DateTime.now().add(const Duration(hours: 6));
  bool _saving = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _titleCtrl = TextEditingController(text: widget.defaultTitle ?? '');
  }

  @override
  void dispose() {
    _titleCtrl.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await ref.read(scheduleRepositoryProvider).createReminder({
        if (widget.caseId != null) 'case_id': widget.caseId,
        if (widget.hearingId != null) 'hearing_id': widget.hearingId,
        if (widget.taskId != null) 'task_id': widget.taskId,
        'title': _titleCtrl.text.trim(),
        'remind_at': _remindAt.toUtc().toIso8601String(),
        'channel': 'in_app',
      });
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (err) {
      if (mounted) setState(() => _error = err.message);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Add In-App Reminder'),
      content: Form(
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
              controller: _titleCtrl,
              decoration: const InputDecoration(
                labelText: 'Reminder Note *',
                border: OutlineInputBorder(),
              ),
              validator: (v) =>
                  (v == null || v.trim().isEmpty) ? 'Required.' : null,
            ),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: () async {
                final picked = await _pickDateTime(
                  context,
                  initial: _remindAt,
                );
                if (picked != null) setState(() => _remindAt = picked);
              },
              icon: const Icon(Icons.notifications_outlined, size: 18),
              label: Text(
                'Remind at: ${ScheduleConstants.formatLocalDateTime(_remindAt)}',
              ),
            ),
            const SizedBox(height: 8),
            Text(
              'Stored as an in-app reminder only. Push notifications and email delivery are not enabled currently.',
              style: Theme.of(context).textTheme.bodySmall,
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.pop(context, false),
          child: const Text('Cancel'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Saving...' : 'Save Reminder'),
        ),
      ],
    );
  }
}
