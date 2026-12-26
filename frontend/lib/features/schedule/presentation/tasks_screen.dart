import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/status_badge.dart';
import '../data/models/schedule_models.dart';
import 'providers/schedule_provider.dart';
import 'widgets/schedule_dialogs.dart';

/// Task management screen supporting case-linked & firm-level tasks, overdue highlighting, and quick completion.
class TasksScreen extends ConsumerWidget {
  const TasksScreen({super.key});

  Future<void> _toggleDone(
    BuildContext context,
    WidgetRef ref,
    TaskRecord task,
  ) async {
    final nextStatus = task.status == 'done' ? 'todo' : 'done';
    try {
      await ref
          .read(scheduleRepositoryProvider)
          .updateTask(task.id, {'status': nextStatus});
      ref.invalidate(tasksListProvider);
    } on ApiException catch (err) {
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(err.message)));
      }
    }
  }

  Future<void> _deleteTask(
    BuildContext context,
    WidgetRef ref,
    TaskRecord task,
  ) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Delete Task?'),
        content: Text('Delete "${task.title}"?'),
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
      await ref.read(scheduleRepositoryProvider).deleteTask(task.id);
      ref.invalidate(tasksListProvider);
    } on ApiException catch (err) {
      if (context.mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(err.message)));
      }
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final filter = ref.watch(taskDueFilterProvider);
    final tasksAsync = ref.watch(tasksListProvider);
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Tasks & Deadlines')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () async {
          final ok = await showCreateOrEditTaskDialog(context);
          if (ok) {
            ref.invalidate(tasksListProvider);
            ref.invalidate(calendarMonthAgendaProvider);
          }
        },
        icon: const Icon(Icons.add_task),
        label: const Text('New Task'),
      ),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 12, 16, 6),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      TextField(
                        decoration: const InputDecoration(
                          prefixIcon: Icon(Icons.search),
                          hintText: 'Search tasks...',
                          border: OutlineInputBorder(),
                          isDense: true,
                        ),
                        onChanged: (v) =>
                            ref.read(taskSearchProvider.notifier).setSearch(v),
                      ),
                      const SizedBox(height: 10),
                      Wrap(
                        spacing: 8,
                        children: [
                          for (final opt in const [
                            ('all', 'All'),
                            ('overdue', 'Overdue'),
                            ('upcoming', 'Upcoming'),
                            ('done', 'Completed'),
                          ])
                            ChoiceChip(
                              label: Text(opt.$2),
                              selected: filter == opt.$1,
                              onSelected: (_) => ref
                                  .read(taskDueFilterProvider.notifier)
                                  .setFilter(opt.$1),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
                Expanded(
                  child: tasksAsync.when(
                    loading: () =>
                        const Center(child: CircularProgressIndicator()),
                    error: (error, _) => Center(
                      child: Text(
                        error is ApiException
                            ? error.message
                            : error.toString(),
                      ),
                    ),
                    data: (tasks) {
                      if (tasks.isEmpty) {
                        return Center(
                          child: Text(
                            'No tasks match this filter.',
                            style: theme.textTheme.bodyLarge?.copyWith(
                              color: scheme.onSurfaceVariant,
                            ),
                          ),
                        );
                      }
                      return RefreshIndicator(
                        onRefresh: () async {
                          ref.invalidate(tasksListProvider);
                          await ref.read(tasksListProvider.future);
                        },
                        child: ListView.builder(
                          padding: const EdgeInsets.fromLTRB(16, 6, 16, 88),
                          itemCount: tasks.length,
                          itemBuilder: (context, idx) {
                            final t = tasks[idx];
                            final isDone = t.status == 'done';
                            return Card(
                              margin: const EdgeInsets.only(bottom: 10),
                              child: ListTile(
                                leading: Checkbox(
                                  value: isDone,
                                  onChanged: (_) =>
                                      _toggleDone(context, ref, t),
                                ),
                                title: Text(
                                  t.title,
                                  style: TextStyle(
                                    fontWeight: FontWeight.w600,
                                    decoration: isDone
                                        ? TextDecoration.lineThrough
                                        : null,
                                  ),
                                ),
                                subtitle: Padding(
                                  padding: const EdgeInsets.only(top: 4),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      Text(
                                        [
                                          t.caseTitle ?? 'General firm task',
                                          if (t.hearingTitle != null)
                                            'Hearing: ${t.hearingTitle}',
                                          if (t.assignedToName != null)
                                            'Assigned: ${t.assignedToName}',
                                        ].join(' • '),
                                      ),
                                      if (t.dueAt != null)
                                        Text(
                                          'Due: ${ScheduleConstants.formatLocalDateTime(t.dueAt!)}',
                                          style: TextStyle(
                                            color: t.isOverdue
                                                ? scheme.error
                                                : scheme.onSurfaceVariant,
                                            fontWeight: t.isOverdue
                                                ? FontWeight.w600
                                                : FontWeight.normal,
                                          ),
                                        ),
                                      const SizedBox(height: 6),
                                      Wrap(
                                        spacing: 6,
                                        runSpacing: 4,
                                        children: [
                                          if (t.isOverdue)
                                            const StatusBadge(
                                              label: 'Overdue',
                                              tone: StatusTone.error,
                                            ),
                                          StatusBadge(
                                            label:
                                                ScheduleConstants.formatLabel(
                                                  t.priority,
                                                ),
                                            tone: t.priority == 'urgent'
                                                ? StatusTone.error
                                                : t.priority == 'high'
                                                ? StatusTone.warning
                                                : StatusTone.info,
                                          ),
                                          StatusBadge(
                                            label:
                                                ScheduleConstants.formatLabel(
                                                  t.status,
                                                ),
                                            tone: isDone
                                                ? StatusTone.success
                                                : StatusTone.info,
                                          ),
                                        ],
                                      ),
                                    ],
                                  ),
                                ),
                                trailing: PopupMenuButton<String>(
                                  onSelected: (value) async {
                                    if (value == 'edit') {
                                      final ok =
                                          await showCreateOrEditTaskDialog(
                                            context,
                                            existing: t,
                                          );
                                      if (ok) ref.invalidate(tasksListProvider);
                                    } else if (value == 'remind') {
                                      final ok = await showCreateReminderDialog(
                                        context,
                                        caseId: t.caseId,
                                        hearingId: t.hearingId,
                                        taskId: t.id,
                                        defaultTitle: 'Task due: ${t.title}',
                                      );
                                      if (ok && context.mounted) {
                                        ref.invalidate(remindersProvider);
                                        ScaffoldMessenger.of(
                                          context,
                                        ).showSnackBar(
                                          const SnackBar(
                                            content: Text(
                                              'In-app reminder saved.',
                                            ),
                                          ),
                                        );
                                      }
                                    } else if (value == 'delete') {
                                      await _deleteTask(context, ref, t);
                                    }
                                  },
                                  itemBuilder: (_) => const [
                                    PopupMenuItem(
                                      value: 'edit',
                                      child: Text('Edit'),
                                    ),
                                    PopupMenuItem(
                                      value: 'remind',
                                      child: Text('Add Reminder'),
                                    ),
                                    PopupMenuItem(
                                      value: 'delete',
                                      child: Text('Delete'),
                                    ),
                                  ],
                                ),
                              ),
                            );
                          },
                        ),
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
