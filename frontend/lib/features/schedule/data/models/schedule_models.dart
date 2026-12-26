import 'package:flutter/foundation.dart';

/// Shared constants and formatting helpers for Phase 5 schedule modules.
abstract final class ScheduleConstants {
  static const List<String> hearingStatuses = [
    'scheduled',
    'adjourned',
    'completed',
    'cancelled',
  ];

  static const List<String> hearingTypes = [
    'general',
    'first_hearing',
    'arguments',
    'evidence',
    'cross_examination',
    'bail',
    'motion',
    'judgment',
    'settlement',
  ];

  static const List<String> taskStatuses = [
    'todo',
    'in_progress',
    'blocked',
    'done',
    'cancelled',
  ];

  static const List<String> taskPriorities = [
    'low',
    'medium',
    'high',
    'urgent',
  ];

  static String formatLabel(String raw) {
    if (raw.isEmpty) return raw;
    return raw
        .split('_')
        .where((p) => p.isNotEmpty)
        .map((p) => '${p[0].toUpperCase()}${p.substring(1)}')
        .join(' ');
  }

  static String formatLocalDateTime(DateTime dt) {
    final l = dt.toLocal();
    final d =
        '${l.year}-${l.month.toString().padLeft(2, '0')}-${l.day.toString().padLeft(2, '0')}';
    final h = l.hour % 12 == 0 ? 12 : l.hour % 12;
    final m = l.minute.toString().padLeft(2, '0');
    final ap = l.hour >= 12 ? 'PM' : 'AM';
    return '$d • $h:$m $ap';
  }
}

@immutable
class WorkspaceMember {
  const WorkspaceMember({
    required this.userId,
    required this.fullName,
    required this.role,
    this.email,
  });

  final String userId;
  final String fullName;
  final String? email;
  final String role;

  factory WorkspaceMember.fromJson(Map<String, dynamic> json) {
    return WorkspaceMember(
      userId: json['user_id'] as String,
      fullName: json['full_name'] as String? ?? 'Member',
      email: json['email'] as String?,
      role: json['role'] as String? ?? 'member',
    );
  }
}

@immutable
class HearingRecord {
  const HearingRecord({
    required this.id,
    required this.firmId,
    required this.caseId,
    required this.title,
    required this.hearingType,
    required this.scheduledAt,
    required this.status,
    required this.createdAt,
    required this.updatedAt,
    this.caseTitle,
    this.caseNumber,
    this.assignedLawyerId,
    this.assignedLawyerName,
    this.courtName,
    this.courtroom,
    this.judgeName,
    this.endAt,
    this.outcomeSummary,
    this.nextHearingAt,
  });

  final String id;
  final String firmId;
  final String caseId;
  final String? caseTitle;
  final String? caseNumber;
  final String? assignedLawyerId;
  final String? assignedLawyerName;
  final String title;
  final String hearingType;
  final String? courtName;
  final String? courtroom;
  final String? judgeName;
  final DateTime scheduledAt;
  final DateTime? endAt;
  final String status;
  final String? outcomeSummary;
  final DateTime? nextHearingAt;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory HearingRecord.fromJson(Map<String, dynamic> json) {
    return HearingRecord(
      id: json['id'] as String,
      firmId: json['firm_id'] as String,
      caseId: json['case_id'] as String,
      caseTitle: json['case_title'] as String?,
      caseNumber: json['case_number'] as String?,
      assignedLawyerId: json['assigned_lawyer_id'] as String?,
      assignedLawyerName: json['assigned_lawyer_name'] as String?,
      title: json['title'] as String,
      hearingType: json['hearing_type'] as String? ?? 'general',
      courtName: json['court_name'] as String?,
      courtroom: json['courtroom'] as String?,
      judgeName: json['judge_name'] as String?,
      scheduledAt: DateTime.parse(json['scheduled_at'] as String),
      endAt: json['end_at'] != null
          ? DateTime.parse(json['end_at'] as String)
          : null,
      status: json['status'] as String? ?? 'scheduled',
      outcomeSummary: json['outcome_summary'] as String?,
      nextHearingAt: json['next_hearing_at'] != null
          ? DateTime.parse(json['next_hearing_at'] as String)
          : null,
      createdAt: DateTime.parse(json['created_at'] as String),
      updatedAt: DateTime.parse(json['updated_at'] as String),
    );
  }
}

@immutable
class TaskRecord {
  const TaskRecord({
    required this.id,
    required this.firmId,
    required this.createdBy,
    required this.title,
    required this.status,
    required this.priority,
    required this.visibility,
    required this.isOverdue,
    required this.createdAt,
    required this.updatedAt,
    this.caseId,
    this.caseTitle,
    this.caseNumber,
    this.hearingId,
    this.hearingTitle,
    this.assignedTo,
    this.assignedToName,
    this.description,
    this.dueAt,
    this.completedAt,
  });

  final String id;
  final String firmId;
  final String? caseId;
  final String? caseTitle;
  final String? caseNumber;
  final String? hearingId;
  final String? hearingTitle;
  final String createdBy;
  final String? assignedTo;
  final String? assignedToName;
  final String title;
  final String? description;
  final String status;
  final String priority;
  final DateTime? dueAt;
  final DateTime? completedAt;
  final String visibility;
  final bool isOverdue;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory TaskRecord.fromJson(Map<String, dynamic> json) {
    return TaskRecord(
      id: json['id'] as String,
      firmId: json['firm_id'] as String,
      caseId: json['case_id'] as String?,
      caseTitle: json['case_title'] as String?,
      caseNumber: json['case_number'] as String?,
      hearingId: json['hearing_id'] as String?,
      hearingTitle: json['hearing_title'] as String?,
      createdBy: json['created_by'] as String,
      assignedTo: json['assigned_to'] as String?,
      assignedToName: json['assigned_to_name'] as String?,
      title: json['title'] as String,
      description: json['description'] as String?,
      status: json['status'] as String? ?? 'todo',
      priority: json['priority'] as String? ?? 'medium',
      dueAt: json['due_at'] != null
          ? DateTime.parse(json['due_at'] as String)
          : null,
      completedAt: json['completed_at'] != null
          ? DateTime.parse(json['completed_at'] as String)
          : null,
      visibility: json['visibility'] as String? ?? 'firm',
      isOverdue: json['is_overdue'] as bool? ?? false,
      createdAt: DateTime.parse(json['created_at'] as String),
      updatedAt: DateTime.parse(json['updated_at'] as String),
    );
  }
}

@immutable
class ReminderRecord {
  const ReminderRecord({
    required this.id,
    required this.firmId,
    required this.userId,
    required this.title,
    required this.remindAt,
    required this.channel,
    required this.status,
    required this.createdAt,
    this.caseId,
    this.caseTitle,
    this.hearingId,
    this.hearingTitle,
    this.taskId,
    this.taskTitle,
    this.acknowledgedAt,
  });

  final String id;
  final String firmId;
  final String userId;
  final String? caseId;
  final String? caseTitle;
  final String? hearingId;
  final String? hearingTitle;
  final String? taskId;
  final String? taskTitle;
  final String title;
  final DateTime remindAt;
  final String channel;
  final String status;
  final DateTime? acknowledgedAt;
  final DateTime createdAt;

  factory ReminderRecord.fromJson(Map<String, dynamic> json) {
    return ReminderRecord(
      id: json['id'] as String,
      firmId: json['firm_id'] as String,
      userId: json['user_id'] as String,
      caseId: json['case_id'] as String?,
      caseTitle: json['case_title'] as String?,
      hearingId: json['hearing_id'] as String?,
      hearingTitle: json['hearing_title'] as String?,
      taskId: json['task_id'] as String?,
      taskTitle: json['task_title'] as String?,
      title: json['title'] as String,
      remindAt: DateTime.parse(json['remind_at'] as String),
      channel: json['channel'] as String? ?? 'in_app',
      status: json['status'] as String? ?? 'pending',
      acknowledgedAt: json['acknowledged_at'] != null
          ? DateTime.parse(json['acknowledged_at'] as String)
          : null,
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}

@immutable
class CalendarAgenda {
  const CalendarAgenda({
    required this.dateFrom,
    required this.dateTo,
    required this.hearings,
    required this.tasks,
    required this.pendingReminders,
  });

  final DateTime dateFrom;
  final DateTime dateTo;
  final List<HearingRecord> hearings;
  final List<TaskRecord> tasks;
  final List<ReminderRecord> pendingReminders;

  factory CalendarAgenda.fromJson(Map<String, dynamic> json) {
    return CalendarAgenda(
      dateFrom: DateTime.parse(json['date_from'] as String),
      dateTo: DateTime.parse(json['date_to'] as String),
      hearings: (json['hearings'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(HearingRecord.fromJson)
          .toList(growable: false),
      tasks: (json['tasks'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(TaskRecord.fromJson)
          .toList(growable: false),
      pendingReminders:
          (json['pending_reminders'] as List<dynamic>? ?? const [])
              .whereType<Map<String, dynamic>>()
              .map(ReminderRecord.fromJson)
              .toList(growable: false),
    );
  }
}
