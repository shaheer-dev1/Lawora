import 'package:flutter/foundation.dart';

/// Allowed `public.cases.status` values matching `ck_cases_status`.
abstract final class CaseConstants {
  static const List<String> statuses = <String>[
    'open',
    'pending',
    'stayed',
    'closed',
    'archived',
  ];

  static const List<String> priorities = <String>[
    'low',
    'medium',
    'high',
    'urgent',
  ];

  static const List<String> visibilities = <String>['firm', 'private'];

  static const List<String> clientTypes = <String>[
    'individual',
    'organization',
  ];

  static const List<String> partyRoles = <String>[
    'client',
    'plaintiff',
    'defendant',
    'petitioner',
    'respondent',
    'witness',
    'opposing_counsel',
    'co_counsel',
    'expert',
    'other',
  ];

  static const List<String> eventTypes = <String>[
    'filing',
    'hearing',
    'order',
    'status_change',
    'note',
    'document',
    'client_communication',
    'deadline',
    'ai_summary',
    'other',
  ];

  static const List<String> suggestedCaseTypes = <String>[
    'general',
    'civil',
    'criminal',
    'family',
    'corporate',
    'constitutional',
    'property',
    'tax',
    'labor',
  ];

  static String formatLabel(String raw) {
    return raw
        .split('_')
        .where((p) => p.isNotEmpty)
        .map((p) => '${p[0].toUpperCase()}${p.substring(1)}')
        .join(' ');
  }
}

@immutable
class ClientRecord {
  const ClientRecord({
    required this.id,
    required this.firmId,
    required this.ownerUserId,
    required this.clientType,
    required this.fullName,
    required this.isArchived,
    this.email,
    this.phone,
    this.address,
    this.identificationRef,
    this.notes,
    this.createdAt,
    this.updatedAt,
  });

  factory ClientRecord.fromJson(Map<String, dynamic> json) {
    return ClientRecord(
      id: json['id'] as String? ?? '',
      firmId: json['firm_id'] as String? ?? '',
      ownerUserId: json['owner_user_id'] as String? ?? '',
      clientType: json['client_type'] as String? ?? 'individual',
      fullName: json['full_name'] as String? ?? '',
      email: json['email'] as String?,
      phone: json['phone'] as String?,
      address: json['address'] as String?,
      identificationRef: json['identification_ref'] as String?,
      notes: json['notes'] as String?,
      isArchived: json['is_archived'] as bool? ?? false,
      createdAt: _parseDateTime(json['created_at']),
      updatedAt: _parseDateTime(json['updated_at']),
    );
  }

  final String id;
  final String firmId;
  final String ownerUserId;
  final String clientType;
  final String fullName;
  final String? email;
  final String? phone;
  final String? address;
  final String? identificationRef;
  final String? notes;
  final bool isArchived;
  final DateTime? createdAt;
  final DateTime? updatedAt;
}

@immutable
class CasePartyRecord {
  const CasePartyRecord({
    required this.id,
    required this.firmId,
    required this.caseId,
    required this.partyRole,
    required this.fullName,
    this.clientId,
    this.organizationName,
    this.contactEmail,
    this.contactPhone,
    this.advocateName,
    this.notes,
    this.createdAt,
  });

  factory CasePartyRecord.fromJson(Map<String, dynamic> json) {
    return CasePartyRecord(
      id: json['id'] as String? ?? '',
      firmId: json['firm_id'] as String? ?? '',
      caseId: json['case_id'] as String? ?? '',
      clientId: json['client_id'] as String?,
      partyRole: json['party_role'] as String? ?? 'other',
      fullName: json['full_name'] as String? ?? '',
      organizationName: json['organization_name'] as String?,
      contactEmail: json['contact_email'] as String?,
      contactPhone: json['contact_phone'] as String?,
      advocateName: json['advocate_name'] as String?,
      notes: json['notes'] as String?,
      createdAt: _parseDateTime(json['created_at']),
    );
  }

  final String id;
  final String firmId;
  final String caseId;
  final String? clientId;
  final String partyRole;
  final String fullName;
  final String? organizationName;
  final String? contactEmail;
  final String? contactPhone;
  final String? advocateName;
  final String? notes;
  final DateTime? createdAt;
}

@immutable
class CaseEventRecord {
  const CaseEventRecord({
    required this.id,
    required this.firmId,
    required this.caseId,
    required this.eventType,
    required this.title,
    required this.visibility,
    required this.metadata,
    this.createdBy,
    this.description,
    this.eventAt,
    this.createdAt,
  });

  factory CaseEventRecord.fromJson(Map<String, dynamic> json) {
    final rawMeta = json['metadata'];
    return CaseEventRecord(
      id: json['id'] as String? ?? '',
      firmId: json['firm_id'] as String? ?? '',
      caseId: json['case_id'] as String? ?? '',
      createdBy: json['created_by'] as String?,
      eventType: json['event_type'] as String? ?? 'note',
      title: json['title'] as String? ?? '',
      description: json['description'] as String?,
      eventAt: _parseDateTime(json['event_at']),
      visibility: json['visibility'] as String? ?? 'firm',
      metadata: rawMeta is Map<String, dynamic>
          ? rawMeta
          : const <String, dynamic>{},
      createdAt: _parseDateTime(json['created_at']),
    );
  }

  final String id;
  final String firmId;
  final String caseId;
  final String? createdBy;
  final String eventType;
  final String title;
  final String? description;
  final DateTime? eventAt;
  final String visibility;
  final Map<String, dynamic> metadata;
  final DateTime? createdAt;
}

@immutable
class CaseSummary {
  const CaseSummary({
    required this.id,
    required this.firmId,
    required this.ownerUserId,
    required this.title,
    required this.caseType,
    required this.status,
    required this.priority,
    required this.visibility,
    this.assignedLawyerId,
    this.primaryClientId,
    this.primaryClientName,
    this.caseNumber,
    this.description,
    this.courtName,
    this.courtLocation,
    this.jurisdiction,
    this.judgeName,
    this.filingDate,
    this.nextHearingAt,
    this.closedAt,
    this.createdAt,
    this.updatedAt,
  });

  factory CaseSummary.fromJson(Map<String, dynamic> json) {
    return CaseSummary(
      id: json['id'] as String? ?? '',
      firmId: json['firm_id'] as String? ?? '',
      ownerUserId: json['owner_user_id'] as String? ?? '',
      assignedLawyerId: json['assigned_lawyer_id'] as String?,
      primaryClientId: json['primary_client_id'] as String?,
      primaryClientName: json['primary_client_name'] as String?,
      caseNumber: json['case_number'] as String?,
      title: json['title'] as String? ?? '',
      description: json['description'] as String?,
      caseType: json['case_type'] as String? ?? 'general',
      courtName: json['court_name'] as String?,
      courtLocation: json['court_location'] as String?,
      jurisdiction: json['jurisdiction'] as String?,
      judgeName: json['judge_name'] as String?,
      status: json['status'] as String? ?? 'open',
      priority: json['priority'] as String? ?? 'medium',
      visibility: json['visibility'] as String? ?? 'firm',
      filingDate: _parseDate(json['filing_date']),
      nextHearingAt: _parseDateTime(json['next_hearing_at']),
      closedAt: _parseDateTime(json['closed_at']),
      createdAt: _parseDateTime(json['created_at']),
      updatedAt: _parseDateTime(json['updated_at']),
    );
  }

  final String id;
  final String firmId;
  final String ownerUserId;
  final String? assignedLawyerId;
  final String? primaryClientId;
  final String? primaryClientName;
  final String? caseNumber;
  final String title;
  final String? description;
  final String caseType;
  final String? courtName;
  final String? courtLocation;
  final String? jurisdiction;
  final String? judgeName;
  final String status;
  final String priority;
  final String visibility;
  final DateTime? filingDate;
  final DateTime? nextHearingAt;
  final DateTime? closedAt;
  final DateTime? createdAt;
  final DateTime? updatedAt;
}

@immutable
class CaseDetail {
  const CaseDetail({
    required this.summary,
    required this.parties,
    required this.events,
    this.primaryClient,
  });

  factory CaseDetail.fromJson(Map<String, dynamic> json) {
    final rawClient = json['primary_client'];
    final rawParties = json['parties'];
    final rawEvents = json['events'];
    return CaseDetail(
      summary: CaseSummary.fromJson(json),
      primaryClient: rawClient is Map<String, dynamic>
          ? ClientRecord.fromJson(rawClient)
          : null,
      parties: rawParties is List<dynamic>
          ? rawParties
                .whereType<Map<String, dynamic>>()
                .map(CasePartyRecord.fromJson)
                .toList(growable: false)
          : const <CasePartyRecord>[],
      events: rawEvents is List<dynamic>
          ? rawEvents
                .whereType<Map<String, dynamic>>()
                .map(CaseEventRecord.fromJson)
                .toList(growable: false)
          : const <CaseEventRecord>[],
    );
  }

  final CaseSummary summary;
  final ClientRecord? primaryClient;
  final List<CasePartyRecord> parties;
  final List<CaseEventRecord> events;
}

@immutable
class CaseListFilter {
  const CaseListFilter({
    this.search = '',
    this.status,
    this.priority,
  });

  final String search;
  final String? status;
  final String? priority;

  CaseListFilter copyWith({
    String? search,
    String? status,
    bool clearStatus = false,
    String? priority,
    bool clearPriority = false,
  }) {
    return CaseListFilter(
      search: search ?? this.search,
      status: clearStatus ? null : (status ?? this.status),
      priority: clearPriority ? null : (priority ?? this.priority),
    );
  }

  @override
  bool operator ==(Object other) {
    return other is CaseListFilter &&
        other.search == search &&
        other.status == status &&
        other.priority == priority;
  }

  @override
  int get hashCode => Object.hash(search, status, priority);
}

DateTime? _parseDateTime(dynamic raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}

DateTime? _parseDate(dynamic raw) {
  if (raw is String && raw.isNotEmpty) {
    return DateTime.tryParse(raw);
  }
  return null;
}
