import '../../../core/constants/api_endpoints.dart';
import '../../../core/network/api_client.dart';
import 'models/schedule_models.dart';

/// Repository communicating with FastAPI Phase 5 endpoints.
class ScheduleRepository {
  const ScheduleRepository({required this._apiClient});

  final ApiClient _apiClient;

  String get _v1 => _apiClient.config.apiV1Prefix;

  Future<List<WorkspaceMember>> listMembers() async {
    final res = await _apiClient.getJson(ApiEndpoints.scheduleMembers(_v1));
    // Endpoint returns a JSON array; wait - let's handle via list or map if needed.
    final raw = res.data['items'];
    if (raw is List<dynamic>) {
      return raw
          .whereType<Map<String, dynamic>>()
          .map(WorkspaceMember.fromJson)
          .toList(growable: false);
    }
    return const <WorkspaceMember>[];
  }

  Future<CalendarAgenda> getCalendarAgenda({
    required DateTime dateFrom,
    required DateTime dateTo,
  }) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.scheduleCalendar(_v1),
      queryParameters: <String, dynamic>{
        'date_from': dateFrom.toUtc().toIso8601String(),
        'date_to': dateTo.toUtc().toIso8601String(),
      },
    );
    return CalendarAgenda.fromJson(res.data);
  }

  // Hearings
  Future<List<HearingRecord>> listHearings({
    String? caseId,
    String? status,
    String scope = 'all',
  }) async {
    final query = <String, dynamic>{'scope': scope, 'limit': 100};
    if (caseId != null && caseId.isNotEmpty) query['case_id'] = caseId;
    if (status != null && status.isNotEmpty) query['status'] = status;
    final res = await _apiClient.getJson(
      ApiEndpoints.hearings(_v1),
      queryParameters: query,
    );
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(HearingRecord.fromJson)
        .toList(growable: false);
  }

  Future<HearingRecord> getHearing(String hearingId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.hearingDetail(_v1, hearingId),
    );
    return HearingRecord.fromJson(res.data);
  }

  Future<HearingRecord> createHearing(Map<String, dynamic> payload) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.hearings(_v1),
      data: payload,
    );
    return HearingRecord.fromJson(res.data);
  }

  Future<HearingRecord> updateHearing(
    String hearingId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.patchJson(
      ApiEndpoints.hearingDetail(_v1, hearingId),
      data: payload,
    );
    return HearingRecord.fromJson(res.data);
  }

  Future<void> deleteHearing(String hearingId) async {
    await _apiClient.delete(ApiEndpoints.hearingDetail(_v1, hearingId));
  }

  // Tasks
  Future<List<TaskRecord>> listTasks({
    String? caseId,
    String? hearingId,
    String? status,
    String? priority,
    String dueBucket = 'all',
    String? search,
  }) async {
    final query = <String, dynamic>{'due_bucket': dueBucket, 'limit': 100};
    if (caseId != null && caseId.isNotEmpty) query['case_id'] = caseId;
    if (hearingId != null && hearingId.isNotEmpty) {
      query['hearing_id'] = hearingId;
    }
    if (status != null && status.isNotEmpty) query['status'] = status;
    if (priority != null && priority.isNotEmpty) query['priority'] = priority;
    if (search != null && search.trim().isNotEmpty) {
      query['search'] = search.trim();
    }
    final res = await _apiClient.getJson(
      ApiEndpoints.tasks(_v1),
      queryParameters: query,
    );
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(TaskRecord.fromJson)
        .toList(growable: false);
  }

  Future<TaskRecord> createTask(Map<String, dynamic> payload) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.tasks(_v1),
      data: payload,
    );
    return TaskRecord.fromJson(res.data);
  }

  Future<TaskRecord> updateTask(
    String taskId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.patchJson(
      ApiEndpoints.taskDetail(_v1, taskId),
      data: payload,
    );
    return TaskRecord.fromJson(res.data);
  }

  Future<void> deleteTask(String taskId) async {
    await _apiClient.delete(ApiEndpoints.taskDetail(_v1, taskId));
  }

  // Reminders (in-app only)
  Future<List<ReminderRecord>> listReminders({String? status}) async {
    final query = <String, dynamic>{};
    if (status != null && status.isNotEmpty) query['status'] = status;
    final res = await _apiClient.getJson(
      ApiEndpoints.reminders(_v1),
      queryParameters: query,
    );
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(ReminderRecord.fromJson)
        .toList(growable: false);
  }

  Future<ReminderRecord> createReminder(Map<String, dynamic> payload) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.reminders(_v1),
      data: payload,
    );
    return ReminderRecord.fromJson(res.data);
  }

  Future<ReminderRecord> updateReminder(
    String reminderId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.patchJson(
      ApiEndpoints.reminderDetail(_v1, reminderId),
      data: payload,
    );
    return ReminderRecord.fromJson(res.data);
  }

  Future<void> deleteReminder(String reminderId) async {
    await _apiClient.delete(ApiEndpoints.reminderDetail(_v1, reminderId));
  }
}
