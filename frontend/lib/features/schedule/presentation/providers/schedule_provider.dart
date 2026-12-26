import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../../shared/providers/core_providers.dart';
import '../../../auth/presentation/providers/auth_provider.dart';
import '../../data/models/schedule_models.dart';
import '../../data/schedule_repository.dart';

final scheduleRepositoryProvider = Provider<ScheduleRepository>((ref) {
  final apiClient = ref.watch(apiClientProvider);
  return ScheduleRepository(apiClient: apiClient);
});

final workspaceMembersProvider =
    FutureProvider.autoDispose<List<WorkspaceMember>>((ref) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <WorkspaceMember>[];
      return ref.watch(scheduleRepositoryProvider).listMembers();
    });

final hearingsProvider = FutureProvider.autoDispose
    .family<List<HearingRecord>, String>((ref, scope) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <HearingRecord>[];
      return ref.watch(scheduleRepositoryProvider).listHearings(scope: scope);
    });

final caseHearingsProvider = FutureProvider.autoDispose
    .family<List<HearingRecord>, String>((ref, caseId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <HearingRecord>[];
      return ref.watch(scheduleRepositoryProvider).listHearings(caseId: caseId);
    });

final hearingDetailProvider = FutureProvider.autoDispose
    .family<HearingRecord, String>((ref, hearingId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) {
        throw StateError('Authentication required.');
      }
      return ref.watch(scheduleRepositoryProvider).getHearing(hearingId);
    });

final hearingTasksProvider = FutureProvider.autoDispose
    .family<List<TaskRecord>, String>((ref, hearingId) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <TaskRecord>[];
      return ref
          .watch(scheduleRepositoryProvider)
          .listTasks(hearingId: hearingId);
    });

class TaskFilterNotifier extends Notifier<String> {
  @override
  String build() => 'all';

  void setFilter(String value) => state = value;
}

final taskDueFilterProvider =
    NotifierProvider<TaskFilterNotifier, String>(TaskFilterNotifier.new);

class TaskSearchNotifier extends Notifier<String> {
  @override
  String build() => '';

  void setSearch(String value) => state = value;
}

final taskSearchProvider =
    NotifierProvider<TaskSearchNotifier, String>(TaskSearchNotifier.new);

final tasksListProvider = FutureProvider.autoDispose<List<TaskRecord>>((
  ref,
) async {
  final isAuthenticated = ref.watch(isAuthenticatedProvider);
  if (!isAuthenticated) return const <TaskRecord>[];
  final bucket = ref.watch(taskDueFilterProvider);
  final search = ref.watch(taskSearchProvider);
  final repo = ref.watch(scheduleRepositoryProvider);
  if (bucket == 'done') {
    return repo.listTasks(status: 'done', search: search);
  }
  return repo.listTasks(dueBucket: bucket, search: search);
});

final remindersProvider = FutureProvider.autoDispose
    .family<List<ReminderRecord>, String>((ref, statusFilter) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) return const <ReminderRecord>[];
      return ref
          .watch(scheduleRepositoryProvider)
          .listReminders(status: statusFilter == 'all' ? null : statusFilter);
    });

final calendarMonthAgendaProvider = FutureProvider.autoDispose
    .family<CalendarAgenda, DateTime>((ref, monthStart) async {
      final isAuthenticated = ref.watch(isAuthenticatedProvider);
      if (!isAuthenticated) {
        return CalendarAgenda(
          dateFrom: monthStart,
          dateTo: monthStart,
          hearings: const [],
          tasks: const [],
          pendingReminders: const [],
        );
      }
      final start = DateTime(monthStart.year, monthStart.month, 1);
      final end = DateTime(monthStart.year, monthStart.month + 1, 0, 23, 59, 59);
      return ref
          .watch(scheduleRepositoryProvider)
          .getCalendarAgenda(dateFrom: start, dateTo: end);
    });
