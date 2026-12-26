import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../../app/router/app_routes.dart';
import '../../../core/errors/api_exception.dart';
import '../../../shared/widgets/lawora_widgets.dart';
import '../../../shared/widgets/status_badge.dart';
import '../data/models/schedule_models.dart';
import 'providers/schedule_provider.dart';
import 'widgets/deadline_monitor_panel.dart';
import 'widgets/schedule_dialogs.dart';

/// Monthly hearing calendar with selected-date agenda for hearings, tasks, and pending reminders.
class CalendarScreen extends ConsumerStatefulWidget {
  const CalendarScreen({super.key});

  @override
  ConsumerState<CalendarScreen> createState() => _CalendarScreenState();
}

class _CalendarScreenState extends ConsumerState<CalendarScreen> {
  static const List<String> _months = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
  ];
  static const List<String> _weekdays = [
    'Mon',
    'Tue',
    'Wed',
    'Thu',
    'Fri',
    'Sat',
    'Sun',
  ];

  late DateTime _displayedMonth;
  late DateTime _selectedDate;

  @override
  void initState() {
    super.initState();
    final now = DateTime.now();
    _displayedMonth = DateTime(now.year, now.month, 1);
    _selectedDate = DateTime(now.year, now.month, now.day);
  }

  void _shiftMonth(int delta) {
    setState(() {
      _displayedMonth = DateTime(
        _displayedMonth.year,
        _displayedMonth.month + delta,
        1,
      );
      _selectedDate = _displayedMonth;
    });
  }

  bool _sameDay(DateTime a, DateTime b) =>
      a.year == b.year && a.month == b.month && a.day == b.day;

  @override
  Widget build(BuildContext context) {
    final agendaAsync = ref.watch(calendarMonthAgendaProvider(_displayedMonth));
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const LaworaAppBarTitle(title: 'Hearing Calendar'),
        actions: [
          IconButton(
            tooltip: 'All Hearings',
            onPressed: () => context.push(AppRoutes.hearings),
            icon: const Icon(Icons.gavel_outlined),
          ),
          IconButton(
            tooltip: 'Tasks',
            onPressed: () => context.push(AppRoutes.tasks),
            icon: const Icon(Icons.checklist_outlined),
          ),
          IconButton(
            tooltip: 'Reminders',
            onPressed: () => context.push(AppRoutes.reminders),
            icon: const Icon(Icons.notifications_outlined),
          ),
        ],
      ),
      bottomNavigationBar: const LaworaBottomNav(currentIndex: 2),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 820),
            child: agendaAsync.when(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, _) => Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const StatusBadge(
                        label: 'Unable to load calendar',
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
                        onPressed: () => ref.invalidate(
                          calendarMonthAgendaProvider(_displayedMonth),
                        ),
                        icon: const Icon(Icons.refresh),
                        label: const Text('Retry'),
                      ),
                    ],
                  ),
                ),
              ),
              data: (agenda) {
                final daysInMonth = DateTime(
                  _displayedMonth.year,
                  _displayedMonth.month + 1,
                  0,
                ).day;
                final leadingEmpty = _displayedMonth.weekday - 1;
                final totalCells = leadingEmpty + daysInMonth;

                final selectedHearings = agenda.hearings
                    .where(
                      (h) => _sameDay(h.scheduledAt.toLocal(), _selectedDate),
                    )
                    .toList(growable: false);
                final selectedTasks = agenda.tasks
                    .where(
                      (t) =>
                          t.dueAt != null &&
                          _sameDay(t.dueAt!.toLocal(), _selectedDate),
                    )
                    .toList(growable: false);

                return RefreshIndicator(
                  onRefresh: () async {
                    ref.invalidate(
                      calendarMonthAgendaProvider(_displayedMonth),
                    );
                    await ref.read(
                      calendarMonthAgendaProvider(_displayedMonth).future,
                    );
                  },
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      // Month header & grid
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            children: [
                              Row(
                                mainAxisAlignment:
                                    MainAxisAlignment.spaceBetween,
                                children: [
                                  IconButton(
                                    onPressed: () => _shiftMonth(-1),
                                    icon: const Icon(Icons.chevron_left),
                                  ),
                                  Text(
                                    '${_months[_displayedMonth.month - 1]} ${_displayedMonth.year}',
                                    style: theme.textTheme.titleMedium
                                        ?.copyWith(fontWeight: FontWeight.w600),
                                  ),
                                  IconButton(
                                    onPressed: () => _shiftMonth(1),
                                    icon: const Icon(Icons.chevron_right),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 8),
                              Row(
                                children: _weekdays
                                    .map(
                                      (d) => Expanded(
                                        child: Center(
                                          child: Text(
                                            d,
                                            style: theme.textTheme.labelSmall
                                                ?.copyWith(
                                                  color:
                                                      scheme.onSurfaceVariant,
                                                ),
                                          ),
                                        ),
                                      ),
                                    )
                                    .toList(growable: false),
                              ),
                              const SizedBox(height: 6),
                              GridView.builder(
                                shrinkWrap: true,
                                physics: const NeverScrollableScrollPhysics(),
                                gridDelegate:
                                    const SliverGridDelegateWithFixedCrossAxisCount(
                                      crossAxisCount: 7,
                                      mainAxisSpacing: 4,
                                      crossAxisSpacing: 4,
                                    ),
                                itemCount: totalCells,
                                itemBuilder: (context, idx) {
                                  if (idx < leadingEmpty) {
                                    return const SizedBox.shrink();
                                  }
                                  final day = idx - leadingEmpty + 1;
                                  final date = DateTime(
                                    _displayedMonth.year,
                                    _displayedMonth.month,
                                    day,
                                  );
                                  final isSelected = _sameDay(
                                    date,
                                    _selectedDate,
                                  );
                                  final hasHearing = agenda.hearings.any(
                                    (h) => _sameDay(
                                      h.scheduledAt.toLocal(),
                                      date,
                                    ),
                                  );
                                  final hasTask = agenda.tasks.any(
                                    (t) =>
                                        t.dueAt != null &&
                                        _sameDay(t.dueAt!.toLocal(), date),
                                  );

                                  return InkWell(
                                    borderRadius: BorderRadius.circular(10),
                                    onTap: () =>
                                        setState(() => _selectedDate = date),
                                    child: Container(
                                      padding: const EdgeInsets.all(2),
                                      decoration: BoxDecoration(
                                        color: isSelected
                                            ? scheme.primaryContainer
                                            : null,
                                        borderRadius: BorderRadius.circular(10),
                                      ),
                                      child: FittedBox(
                                        fit: BoxFit.scaleDown,
                                        child: Column(
                                          mainAxisSize: MainAxisSize.min,
                                          mainAxisAlignment:
                                              MainAxisAlignment.center,
                                          children: [
                                            Text(
                                              '$day',
                                              style: TextStyle(
                                                fontWeight: isSelected
                                                    ? FontWeight.w700
                                                    : FontWeight.w500,
                                                color: isSelected
                                                    ? scheme.onPrimaryContainer
                                                    : scheme.onSurface,
                                              ),
                                            ),
                                            if (hasHearing || hasTask)
                                              const SizedBox(height: 2),
                                            if (hasHearing || hasTask)
                                              Row(
                                                mainAxisSize: MainAxisSize.min,
                                                mainAxisAlignment:
                                                    MainAxisAlignment.center,
                                                children: [
                                                  if (hasHearing)
                                                    Container(
                                                      width: 6,
                                                      height: 6,
                                                      margin:
                                                          const EdgeInsets.symmetric(
                                                            horizontal: 1,
                                                          ),
                                                      decoration: BoxDecoration(
                                                        color: scheme.primary,
                                                        shape: BoxShape.circle,
                                                      ),
                                                  ),
                                                    if (hasTask)
                                                      Container(
                                                        width: 6,
                                                        height: 6,
                                                        margin:
                                                            const EdgeInsets.symmetric(
                                                              horizontal: 1,
                                                            ),
                                                        decoration:
                                                            BoxDecoration(
                                                              color: scheme
                                                                  .tertiary,
                                                              shape: BoxShape
                                                                  .circle,
                                                            ),
                                                      ),
                                                  ],
                                                ),
                                            ],
                                          ),
                                        ),
                                      ),
                                    );
                                },
                              ),
                              const SizedBox(height: 10),
                              Wrap(
                                spacing: 14,
                                runSpacing: 6,
                                children: [
                                  _LegendDot(
                                    color: scheme.primary,
                                    label: 'Hearings (${agenda.hearings.length})',
                                  ),
                                  _LegendDot(
                                    color: scheme.tertiary,
                                    label: 'Due Tasks (${agenda.tasks.length})',
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),
                      const DeadlineMonitorPanel(),
                      const SizedBox(height: 14),
                      if (agenda.pendingReminders.isNotEmpty) ...[
                        Card(
                          color: scheme.secondaryContainer,
                          child: ListTile(
                            leading: Icon(
                              Icons.notifications_active_outlined,
                              color: scheme.onSecondaryContainer,
                            ),
                            title: Text(
                              '${agenda.pendingReminders.length} pending in-app reminder(s) this month',
                              style: TextStyle(
                                color: scheme.onSecondaryContainer,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            subtitle: const Text(
                              'Tap to view and dismiss (no push/email delivery).',
                            ),
                            trailing: const Icon(Icons.chevron_right),
                            onTap: () => context.push(AppRoutes.reminders),
                          ),
                        ),
                        const SizedBox(height: 14),
                      ],
                      // Selected-date Agenda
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
                                    'Agenda • ${_selectedDate.year}-${_selectedDate.month.toString().padLeft(2, '0')}-${_selectedDate.day.toString().padLeft(2, '0')}',
                                    style: theme.textTheme.titleMedium
                                        ?.copyWith(fontWeight: FontWeight.w600),
                                  ),
                                  Wrap(
                                    spacing: 8,
                                    children: [
                                      TextButton.icon(
                                        onPressed: () async {
                                          final ok =
                                              await showCreateOrEditHearingDialog(
                                                context,
                                              );
                                          if (ok) {
                                            ref.invalidate(
                                              calendarMonthAgendaProvider(
                                                _displayedMonth,
                                              ),
                                            );
                                            ref.invalidate(hearingsProvider);
                                          }
                                        },
                                        icon: const Icon(
                                          Icons.gavel_outlined,
                                          size: 16,
                                        ),
                                        label: const Text('+ Hearing'),
                                      ),
                                      TextButton.icon(
                                        onPressed: () async {
                                          final ok =
                                              await showCreateOrEditTaskDialog(
                                                context,
                                              );
                                          if (ok) {
                                            ref.invalidate(
                                              calendarMonthAgendaProvider(
                                                _displayedMonth,
                                              ),
                                            );
                                            ref.invalidate(tasksListProvider);
                                          }
                                        },
                                        icon: const Icon(
                                          Icons.add_task_outlined,
                                          size: 16,
                                        ),
                                        label: const Text('+ Task'),
                                      ),
                                    ],
                                  ),
                                ],
                              ),
                              const Divider(height: 20),
                              if (selectedHearings.isEmpty &&
                                  selectedTasks.isEmpty)
                                Text(
                                  'No hearings or task deadlines scheduled on this date.',
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: scheme.onSurfaceVariant,
                                  ),
                                )
                              else ...[
                                ...selectedHearings.map(
                                  (h) => ListTile(
                                    contentPadding: EdgeInsets.zero,
                                    leading: Icon(
                                      Icons.gavel_outlined,
                                      color: scheme.primary,
                                    ),
                                    title: Text(h.title),
                                    subtitle: Text(
                                      [
                                        if (h.caseTitle != null) h.caseTitle!,
                                        ScheduleConstants.formatLocalDateTime(
                                          h.scheduledAt,
                                        ),
                                      ].join(' • '),
                                    ),
                                    trailing: StatusBadge(
                                      label: ScheduleConstants.formatLabel(
                                        h.status,
                                      ),
                                      tone: h.status == 'completed'
                                          ? StatusTone.success
                                          : h.status == 'adjourned'
                                          ? StatusTone.warning
                                          : StatusTone.info,
                                    ),
                                    onTap: () => context.push(
                                      AppRoutes.hearingDetailPath(h.id),
                                    ),
                                  ),
                                ),
                                ...selectedTasks.map(
                                  (t) => ListTile(
                                    contentPadding: EdgeInsets.zero,
                                    leading: Icon(
                                      t.status == 'done'
                                          ? Icons.check_circle_outline
                                          : Icons.checklist_outlined,
                                      color: t.isOverdue
                                          ? scheme.error
                                          : scheme.tertiary,
                                    ),
                                    title: Text(t.title),
                                    subtitle: Text(
                                      [
                                        t.caseTitle ?? 'General firm task',
                                        ScheduleConstants.formatLabel(
                                          t.priority,
                                        ),
                                      ].join(' • '),
                                    ),
                                    trailing: StatusBadge(
                                      label: t.isOverdue
                                          ? 'Overdue'
                                          : ScheduleConstants.formatLabel(
                                              t.status,
                                            ),
                                      tone: t.isOverdue
                                          ? StatusTone.error
                                          : t.status == 'done'
                                          ? StatusTone.success
                                          : StatusTone.info,
                                    ),
                                    onTap: () => context.push(AppRoutes.tasks),
                                  ),
                                ),
                              ],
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

class _LegendDot extends StatelessWidget {
  const _LegendDot({required this.color, required this.label});

  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 6),
        Text(label, style: Theme.of(context).textTheme.bodySmall),
      ],
    );
  }
}
