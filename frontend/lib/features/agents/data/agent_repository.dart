import '../../../core/constants/api_endpoints.dart';
import '../../../core/network/api_client.dart';
import 'models/agent_models.dart';

class AgentRepository {
  const AgentRepository({required this._apiClient});

  final ApiClient _apiClient;

  String get _v1 => _apiClient.config.apiV1Prefix;

  Future<AgentRunRecord> sendMessage({
    required String message,
    String? caseId,
    String? documentId,
  }) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.agentChat(_v1),
      data: <String, dynamic>{
        'message': message,
        if (caseId != null && caseId.isNotEmpty) 'case_id': caseId,
        if (documentId != null && documentId.isNotEmpty)
          'document_id': documentId,
      },
      receiveTimeout: const Duration(seconds: 90),
    );
    return AgentRunRecord.fromJson(res.data);
  }

  Future<List<AgentRunRecord>> listRuns({
    String? caseId,
    String? documentId,
  }) async {
    final query = <String, dynamic>{'limit': 30};
    if (caseId != null && caseId.isNotEmpty) query['case_id'] = caseId;
    if (documentId != null && documentId.isNotEmpty) {
      query['document_id'] = documentId;
    }
    final res = await _apiClient.getJson(
      ApiEndpoints.agentRuns(_v1),
      queryParameters: query,
    );
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(AgentRunRecord.fromJson)
        .toList(growable: false);
  }

  Future<AgentApproval> decideApproval({
    required String approvalId,
    required String decision,
    String? note,
  }) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.agentApprovalDecide(_v1, approvalId),
      data: <String, dynamic>{
        'decision': decision,
        if (note != null && note.trim().isNotEmpty) 'note': note.trim(),
      },
    );
    return AgentApproval.fromJson(res.data);
  }
}
