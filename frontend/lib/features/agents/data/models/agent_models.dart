import 'package:flutter/foundation.dart';

abstract final class AgentLabels {
  static String displayName(String agentName) => switch (agentName) {
    'orchestrator' => 'Central Orchestrator',
    'document_intelligence' => 'Document Intelligence Agent',
    'legal_research' => 'Legal Research Agent',
    'deadline_monitoring' => 'Deadline & Monitoring Agent',
    'case_planning_drafting' => 'Case Planning & Drafting Agent',
    _ => agentName,
  };
}

@immutable
class AgentReference {
  const AgentReference({
    required this.kind,
    required this.id,
    required this.title,
    this.subtitle,
  });

  final String kind;
  final String id;
  final String title;
  final String? subtitle;

  factory AgentReference.fromJson(Map<String, dynamic> json) {
    return AgentReference(
      kind: json['kind'] as String? ?? 'case',
      id: json['id'] as String? ?? '',
      title: json['title'] as String? ?? '',
      subtitle: json['subtitle'] as String?,
    );
  }
}

@immutable
class AgentToolTrace {
  const AgentToolTrace({
    required this.toolName,
    required this.status,
    this.durationMs,
    this.summary,
  });

  final String toolName;
  final String status;
  final int? durationMs;
  final String? summary;

  factory AgentToolTrace.fromJson(Map<String, dynamic> json) {
    return AgentToolTrace(
      toolName: json['tool_name'] as String? ?? '',
      status: json['status'] as String? ?? 'succeeded',
      durationMs: (json['duration_ms'] as num?)?.toInt(),
      summary: json['summary'] as String?,
    );
  }
}

@immutable
class AgentApproval {
  const AgentApproval({
    required this.id,
    required this.runId,
    required this.actionType,
    required this.actionSummary,
    required this.proposedPayload,
    required this.status,
    required this.createdAt,
    this.decisionNote,
    this.decidedAt,
  });

  final String id;
  final String runId;
  final String actionType;
  final String actionSummary;
  final Map<String, dynamic> proposedPayload;
  final String status;
  final String? decisionNote;
  final DateTime? decidedAt;
  final DateTime createdAt;

  factory AgentApproval.fromJson(Map<String, dynamic> json) {
    return AgentApproval(
      id: json['id'] as String,
      runId: json['run_id'] as String? ?? '',
      actionType: json['action_type'] as String? ?? '',
      actionSummary: json['action_summary'] as String? ?? '',
      proposedPayload:
          (json['proposed_payload'] as Map<String, dynamic>?) ??
          const <String, dynamic>{},
      status: json['status'] as String? ?? 'pending',
      decisionNote: json['decision_note'] as String?,
      decidedAt: json['decided_at'] != null
          ? DateTime.parse(json['decided_at'] as String)
          : null,
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}

@immutable
class AgentEntityItem {
  const AgentEntityItem({required this.entityType, required this.entityValue});

  final String entityType;
  final String entityValue;

  factory AgentEntityItem.fromJson(Map<String, dynamic> json) {
    return AgentEntityItem(
      entityType: json['entity_type']?.toString() ?? 'other',
      entityValue: json['entity_value']?.toString() ?? '',
    );
  }
}

@immutable
class AgentContribution {
  const AgentContribution({
    required this.agentName,
    required this.displayName,
    required this.summary,
    required this.findings,
  });

  final String agentName;
  final String displayName;
  final String summary;
  final List<String> findings;

  factory AgentContribution.fromJson(Map<String, dynamic> json) {
    final name = json['agent_name']?.toString() ?? 'orchestrator';
    return AgentContribution(
      agentName: name,
      displayName:
          json['display_name']?.toString() ?? AgentLabels.displayName(name),
      summary: json['summary']?.toString() ?? '',
      findings: (json['findings'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
    );
  }
}

@immutable
class AgentStructuredOutput {
  const AgentStructuredOutput({
    required this.answer,
    required this.keyPoints,
    required this.missingInfoOrWarnings,
    required this.isAiDraft,
    required this.disclaimer,
    required this.references,
    this.importantDates = const [],
    this.obligations = const [],
    this.extractedEntities = const [],
    this.delegatedAgents = const [],
    this.agentContributions = const [],
    this.draftTitle,
    this.draftContent,
  });

  final String answer;
  final List<String> keyPoints;
  final List<String> importantDates;
  final List<String> obligations;
  final List<AgentEntityItem> extractedEntities;
  final List<String> missingInfoOrWarnings;
  final List<String> delegatedAgents;
  final List<AgentContribution> agentContributions;
  final String? draftTitle;
  final String? draftContent;
  final bool isAiDraft;
  final String disclaimer;
  final List<AgentReference> references;

  factory AgentStructuredOutput.fromJson(Map<String, dynamic> json) {
    return AgentStructuredOutput(
      answer: json['answer'] as String? ?? '',
      keyPoints: (json['key_points'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
      importantDates: (json['important_dates'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
      obligations: (json['obligations'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
      extractedEntities:
          (json['extracted_entities'] as List<dynamic>? ?? const [])
              .whereType<Map<String, dynamic>>()
              .map(AgentEntityItem.fromJson)
              .where((e) => e.entityValue.trim().isNotEmpty)
              .toList(growable: false),
      missingInfoOrWarnings:
          (json['missing_info_or_warnings'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .toList(growable: false),
      delegatedAgents: (json['delegated_agents'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
      agentContributions:
          (json['agent_contributions'] as List<dynamic>? ?? const [])
              .whereType<Map<String, dynamic>>()
              .map(AgentContribution.fromJson)
              .toList(growable: false),
      draftTitle: json['draft_title'] as String?,
      draftContent: json['draft_content'] as String?,
      isAiDraft: json['is_ai_draft'] as bool? ?? false,
      disclaimer:
          json['disclaimer'] as String? ??
          'AI-generated assistance for review only.',
      references: (json['references'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(AgentReference.fromJson)
          .toList(growable: false),
    );
  }
}

@immutable
class AgentRunRecord {
  const AgentRunRecord({
    required this.id,
    required this.agentName,
    required this.status,
    required this.userMessage,
    required this.structuredOutput,
    required this.toolCalls,
    required this.approvals,
    required this.createdAt,
    this.caseId,
    this.modelName,
    this.errorMessage,
  });

  final String id;
  final String? caseId;
  final String agentName;
  final String status;
  final String userMessage;
  final AgentStructuredOutput structuredOutput;
  final List<AgentToolTrace> toolCalls;
  final List<AgentApproval> approvals;
  final String? modelName;
  final String? errorMessage;
  final DateTime createdAt;

  factory AgentRunRecord.fromJson(Map<String, dynamic> json) {
    final rawOut =
        (json['structured_output'] as Map<String, dynamic>?) ??
        const <String, dynamic>{};
    return AgentRunRecord(
      id: json['id'] as String,
      caseId: json['case_id'] as String?,
      agentName: json['agent_name'] as String? ?? 'orchestrator',
      status: json['status'] as String? ?? 'completed',
      userMessage: json['user_message'] as String? ?? '',
      structuredOutput: AgentStructuredOutput.fromJson(rawOut),
      toolCalls: (json['tool_calls'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(AgentToolTrace.fromJson)
          .toList(growable: false),
      approvals: (json['approvals'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(AgentApproval.fromJson)
          .toList(growable: false),
      modelName: json['model_name'] as String?,
      errorMessage: json['error_message'] as String?,
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}
