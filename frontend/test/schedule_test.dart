import 'package:case_diary_ai/features/agents/data/models/agent_models.dart';
import 'package:case_diary_ai/features/schedule/data/models/schedule_models.dart';
import 'package:case_diary_ai/features/schedule/presentation/calendar_screen.dart';
import 'package:case_diary_ai/features/schedule/presentation/providers/schedule_provider.dart';
import 'package:case_diary_ai/features/schedule/presentation/reminders_screen.dart';
import 'package:case_diary_ai/features/schedule/presentation/tasks_screen.dart';
import 'package:case_diary_ai/features/schedule/presentation/widgets/deadline_monitor_panel.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final now = DateTime.now();
  final monthStart = DateTime(now.year, now.month, 1);

  final sampleHearing = HearingRecord.fromJson({
    'id': 'h-1',
    'firm_id': 'f-1',
    'case_id': 'c-1',
    'case_title': 'Khan v. Capital Authority',
    'title': 'Bail Arguments',
    'hearing_type': 'bail',
    'court_name': 'Islamabad High Court',
    'scheduled_at': DateTime(now.year, now.month, now.day, 10, 0)
        .toUtc()
        .toIso8601String(),
    'status': 'scheduled',
    'created_at': now.toUtc().toIso8601String(),
    'updated_at': now.toUtc().toIso8601String(),
  });

  final sampleTask = TaskRecord.fromJson({
    'id': 't-1',
    'firm_id': 'f-1',
    'case_id': 'c-1',
    'case_title': 'Khan v. Capital Authority',
    'created_by': 'u-1',
    'title': 'Prepare written reply',
    'status': 'todo',
    'priority': 'urgent',
    'due_at': DateTime(now.year, now.month, now.day, 16, 0)
        .toUtc()
        .toIso8601String(),
    'visibility': 'firm',
    'is_overdue': true,
    'created_at': now.toUtc().toIso8601String(),
    'updated_at': now.toUtc().toIso8601String(),
  });

  final sampleReminder = ReminderRecord.fromJson({
    'id': 'r-1',
    'firm_id': 'f-1',
    'user_id': 'u-1',
    'hearing_id': 'h-1',
    'hearing_title': 'Bail Arguments',
    'title': 'Review bail application',
    'remind_at': now.add(const Duration(hours: 2)).toUtc().toIso8601String(),
    'channel': 'in_app',
    'status': 'pending',
    'created_at': now.toUtc().toIso8601String(),
  });

  test('Schedule models parse hearing, task, reminder, and agenda JSON', () {
    final agenda = CalendarAgenda(
      dateFrom: monthStart,
      dateTo: monthStart.add(const Duration(days: 28)),
      hearings: [sampleHearing],
      tasks: [sampleTask],
      pendingReminders: [sampleReminder],
    );
    expect(agenda.hearings.single.courtName, 'Islamabad High Court');
    expect(agenda.tasks.single.isOverdue, isTrue);
    expect(agenda.pendingReminders.single.channel, 'in_app');
  });

  testWidgets('CalendarScreen shows hearings, due tasks, and pending reminders', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          calendarMonthAgendaProvider(monthStart).overrideWith(
            (ref) async => CalendarAgenda(
              dateFrom: monthStart,
              dateTo: monthStart.add(const Duration(days: 28)),
              hearings: [sampleHearing],
              tasks: [sampleTask],
              pendingReminders: [sampleReminder],
            ),
          ),
          deadlineAgentRunsProvider.overrideWith(
            (ref) async => const <AgentRunRecord>[],
          ),
        ],
        child: const MaterialApp(home: CalendarScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Hearing Calendar'), findsOneWidget);
    expect(find.text('Hearings (1)'), findsOneWidget);
    expect(find.text('Due Tasks (1)'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Bail Arguments'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Bail Arguments'), findsOneWidget);
    expect(find.text('Prepare written reply'), findsOneWidget);
  });

  testWidgets('TasksScreen highlights overdue tasks clearly', (tester) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          tasksListProvider.overrideWith((ref) async => [sampleTask]),
        ],
        child: const MaterialApp(home: TasksScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Prepare written reply'), findsOneWidget);
    // Both FilterChip "Overdue" and StatusBadge "Overdue" appear
    expect(find.text('Overdue'), findsNWidgets(2));
    expect(find.text('Urgent'), findsOneWidget);
  });

  testWidgets('RemindersScreen discloses in-app only behavior and renders items', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          remindersProvider('pending').overrideWith(
            (ref) async => [sampleReminder],
          ),
        ],
        child: const MaterialApp(home: RemindersScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Review bail application'), findsOneWidget);
    expect(find.text('Dismiss'), findsOneWidget);
    expect(find.textContaining('Automated push notifications'), findsOneWidget);
  });
}
