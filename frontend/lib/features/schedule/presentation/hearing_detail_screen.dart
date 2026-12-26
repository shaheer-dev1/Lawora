import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/status_badge.dart';
import '../../cases/presentation/providers/cases_provider.dart';
import '../data/models/schedule_models.dart';
import 'providers/schedule_provider.dart';
import 'widgets/schedule_dialogs.dart';

/// Hearing detail screen with status transitions, rescheduling, linked tasks, and reminders.
class HearingDetailScreen extends ConsumerWidget {
  const HearingDetailScreen({required this.hearingId, super.key});

  final String hearingId;

  Future<void> _updateStatus(
    BuildContext context,
    WidgetRef ref,
    String status,
  ) async {
    try {
      final updated = await ref
          .read(scheduleRepositoryProvider)
          .updateHearing(hearingId, {'status': status});
      ref.invalidate(hearingDetailProvider(hearingId));
      ref.invalidate(hearingsProvider);
      ref.invalidate(caseHearingsProvider(updated.caseId));
      ref.invalidate(caseDetailProvider(updated.caseId));
    } on ApiException catch (error) {
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.message)));
      }
    }
  }

  Future<void> _deleteHearing(
    BuildContext context,
    WidgetRef ref,
    HearingRecord h,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Hearing?'),
        content: Text('Permanently delete "${h.title}"?'),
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
      await ref.read(scheduleRepositoryProvider).deleteHearing(h.id);
      ref.invalidate(hearingsProvider);
      ref.invalidate(caseHearingsProvider(h.caseId));
      if (context.mounted) context.pop();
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
    final hearingAsync = ref.watch(hearingDetailProvider(hearingId));
    final tasksAsync = ref.watch(hearingTasksProvider(hearingId));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Hearing Details'),
        actions: [
          hearingAsync.maybeWhen(
            data: (h) => Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                IconButton(
                  tooltip: 'Edit / Reschedule',
                  onPressed: () async {
                    final ok = await showCreateOrEditHearingDialog(
                      context,
                      existing: h,
                    );
                    if (ok) {
                      ref.invalidate(hearingDetailProvider(hearingId));
                      ref.invalidate(hearingsProvider);
                      ref.invalidate(caseHearingsProvider(h.caseId));
                      ref.invalidate(caseDetailProvider(h.caseId));
                    }
                  },
                  icon: const Icon(Icons.edit_outlined),
                ),
                IconButton(
                  tooltip: 'Delete hearing',
                  onPressed: () => _deleteHearing(context, ref, h),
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
            child: hearingAsync.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => Center(
                child: Text(
                  error is ApiException ? error.message : error.toString(),
                ),
              ),
              data: (h) => ListView(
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
                                label: ScheduleConstants.formatLabel(h.status),
                                tone: switch (h.status) {
                                  'completed' => StatusTone.success,
                                  'adjourned' => StatusTone.warning,
                                  'cancelled' => StatusTone.error,
                                  _ => StatusTone.info,
                                },
                              ),
                              StatusBadge(
                                label: ScheduleConstants.formatLabel(
                                  h.hearingType,
                                ),
                                tone: StatusTone.info,
                              ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          Text(
                            h.title,
                            style: theme.textTheme.headlineSmall?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          if (h.caseTitle != null) ...[
                            const SizedBox(height: 6),
                            TextButton.icon(
                              style: TextButton.styleFrom(
                                padding: EdgeInsets.zero,
                              ),
                              onPressed: () => context.push(
                                AppRoutes.caseDetailPath(h.caseId),
                              ),
                              icon: const Icon(Icons.folder_outlined, size: 18),
                              label: Text(h.caseTitle!),
                            ),
                          ],
                          const Divider(height: 22),
                          _Row(
                            'Scheduled',
                            ScheduleConstants.formatLocalDateTime(
                              h.scheduledAt,
                            ),
                          ),
                          if (h.endAt != null)
                            _Row(
                              'End Time',
                              ScheduleConstants.formatLocalDateTime(h.endAt!),
                            ),
                          if (h.courtName != null) _Row('Court', h.courtName!),
                          if (h.courtroom != null)
                            _Row('Courtroom', h.courtroom!),
                          if (h.judgeName != null) _Row('Judge', h.judgeName!),
                          if (h.assignedLawyerName != null)
                            _Row('Assigned', h.assignedLawyerName!),
                          if (h.nextHearingAt != null)
                            _Row(
                              'Next Date',
                              ScheduleConstants.formatLocalDateTime(
                                h.nextHearingAt!,
                              ),
                            ),
                          if (h.outcomeSummary != null &&
                              h.outcomeSummary!.isNotEmpty) ...[
                            const SizedBox(height: 12),
                            Text(
                              'Outcome Summary',
                              style: theme.textTheme.titleSmall?.copyWith(
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            const SizedBox(height: 4),
                            SelectableText(h.outcomeSummary!),
                          ],
                          const SizedBox(height: 16),
                          Wrap(
                            spacing: 8,
                            runSpacing: 8,
                            children: [
                              for (final s in ScheduleConstants.hearingStatuses)
                                ChoiceChip(
                                  label: Text(ScheduleConstants.formatLabel(s)),
                                  selected: h.status == s,
                                  onSelected: (_) =>
                                      _updateStatus(context, ref, s),
                                ),
                            ],
                          ),
                          const SizedBox(height: 12),
                          OutlinedButton.icon(
                            onPressed: () async {
                              final ok = await showCreateReminderDialog(
                                context,
                                caseId: h.caseId,
                                hearingId: h.id,
                                defaultTitle: 'Prepare for ${h.title}',
                              );
                              if (ok && context.mounted) {
                                ref.invalidate(remindersProvider);
                                ScaffoldMessenger.of(context).showSnackBar(
                                  const SnackBar(
                                    content: Text('In-app reminder saved.'),
                                  ),
                                );
                              }
                            },
                            icon: const Icon(
                              Icons.notifications_outlined,
                              size: 18,
                            ),
                            label: const Text('Add In-App Reminder'),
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
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Wrap(
                            spacing: 8,
                            alignment: WrapAlignment.spaceBetween,
                            crossAxisAlignment: WrapCrossAlignment.center,
                            children: [
                              Text(
                                'Linked Tasks',
                                style: theme.textTheme.titleMedium?.copyWith(
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                              TextButton.icon(
                                onPressed: () async {
                                  final ok = await showCreateOrEditTaskDialog(
                                    context,
                                    fixedCaseId: h.caseId,
                                    fixedHearingId: h.id,
                                  );
                                  if (ok) {
                                    ref.invalidate(
                                      hearingTasksProvider(hearingId),
                                    );
                                    ref.invalidate(tasksListProvider);
                                  }
                                },
                                icon: const Icon(Icons.add_task, size: 18),
                                label: const Text('Add Task'),
                              ),
                            ],
                          ),
                          const Divider(height: 18),
                          tasksAsync.when(
                            loading: () => const Center(
                              child: CircularProgressIndicator(),
                            ),
                            error: (e, _) => Text(e.toString()),
                            data: (tasks) {
                              if (tasks.isEmpty) {
                                return Text(
                                  'No tasks linked to this hearing yet.',
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                );
                              }
                              return Column(
                                children: tasks
                                    .map(
                                      (t) => ListTile(
                                        contentPadding: EdgeInsets.zero,
                                        title: Text(t.title),
                                        subtitle: Text(
                                          ScheduleConstants.formatLabel(
                                            t.priority,
                                          ),
                                        ),
                                        trailing: StatusBadge(
                                          label: ScheduleConstants.formatLabel(
                                            t.status,
                                          ),
                                          tone: t.status == 'done'
                                              ? StatusTone.success
                                              : t.isOverdue
                                              ? StatusTone.error
                                              : StatusTone.info,
                                        ),
                                      ),
                                    )
                                    .toList(growable: false),
                              );
                            },
                          ),
                        ],
                      ),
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

class _Row extends StatelessWidget {
  const _Row(this.label, this.value);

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
            width: 100,
            child: Text(
              label,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurfaceVariant,
              ),
            ),
          ),
          Expanded(child: SelectableText(value)),
        ],
      ),
    );
  }
}
