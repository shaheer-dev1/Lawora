import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/status_badge.dart';
import '../data/models/schedule_models.dart';
import 'providers/schedule_provider.dart';

/// Basic in-app reminder list allowing acknowledgement/dismissal and deletion.
/// Note: push notifications, email delivery, and background schedulers are not implemented.
class RemindersScreen extends ConsumerStatefulWidget {
  const RemindersScreen({super.key});

  @override
  ConsumerState<RemindersScreen> createState() => _RemindersScreenState();
}

class _RemindersScreenState extends ConsumerState<RemindersScreen> {
  String _statusFilter = 'pending';

  Future<void> _dismiss(ReminderRecord r) async {
    try {
      await ref
          .read(scheduleRepositoryProvider)
          .updateReminder(r.id, {'status': 'dismissed'});
      ref.invalidate(remindersProvider);
      ref.invalidate(calendarMonthAgendaProvider);
    } on ApiException catch (err) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(err.message)));
      }
    }
  }

  Future<void> _delete(ReminderRecord r) async {
    try {
      await ref.read(scheduleRepositoryProvider).deleteReminder(r.id);
      ref.invalidate(remindersProvider);
      ref.invalidate(calendarMonthAgendaProvider);
    } on ApiException catch (err) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(err.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final remindersAsync = ref.watch(remindersProvider(_statusFilter));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('In-App Reminders')),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 800),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
                  child: Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: scheme.surfaceContainerHighest,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Text(
                      'These are personal in-app reminder records linked to your hearings, tasks, or cases. Automated push notifications and email delivery are not enabled currently.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: scheme.onSurfaceVariant,
                      ),
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
                  child: Wrap(
                    spacing: 8,
                    children: [
                      for (final opt in const [
                        ('pending', 'Pending'),
                        ('dismissed', 'Dismissed'),
                        ('all', 'All'),
                      ])
                        ChoiceChip(
                          label: Text(opt.$2),
                          selected: _statusFilter == opt.$1,
                          onSelected: (_) =>
                              setState(() => _statusFilter = opt.$1),
                        ),
                    ],
                  ),
                ),
                Expanded(
                  child: remindersAsync.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (err, _) => Center(
                      child: Text(
                        err is ApiException ? err.message : err.toString(),
                      ),
                    ),
                    data: (items) {
                      if (items.isEmpty) {
                        return Center(
                          child: Text(
                            'No $_statusFilter reminders.',
                            style: theme.textTheme.bodyLarge?.copyWith(
                              color: scheme.onSurfaceVariant,
                            ),
                          ),
                        );
                      }
                      return ListView.builder(
                        padding: const EdgeInsets.all(16),
                        itemCount: items.length,
                        itemBuilder: (context, idx) {
                          final r = items[idx];
                          return Card(
                            margin: const EdgeInsets.only(bottom: 10),
                            child: ListTile(
                              leading: Icon(
                                r.status == 'pending'
                                    ? Icons.notifications_active_outlined
                                    : Icons.notifications_off_outlined,
                                color: r.status == 'pending'
                                    ? scheme.primary
                                    : scheme.outline,
                              ),
                              title: Text(
                                r.title,
                                style: const TextStyle(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              subtitle: Text(
                                [
                                  ScheduleConstants.formatLocalDateTime(
                                    r.remindAt,
                                  ),
                                  if (r.hearingTitle != null)
                                    'Hearing: ${r.hearingTitle}',
                                  if (r.taskTitle != null)
                                    'Task: ${r.taskTitle}',
                                  if (r.caseTitle != null &&
                                      r.hearingTitle == null &&
                                      r.taskTitle == null)
                                    r.caseTitle!,
                                ].join(' • '),
                              ),
                              trailing: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  if (r.status == 'pending')
                                    TextButton(
                                      onPressed: () => _dismiss(r),
                                      child: const Text('Dismiss'),
                                    )
                                  else
                                    StatusBadge(
                                      label: ScheduleConstants.formatLabel(
                                        r.status,
                                      ),
                                      tone: StatusTone.info,
                                    ),
                                  IconButton(
                                    tooltip: 'Delete reminder',
                                    onPressed: () => _delete(r),
                                    icon: const Icon(
                                      Icons.delete_outline,
                                      size: 20,
                                    ),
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
    );
  }
}
