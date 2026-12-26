import '../../../core/constants/api_endpoints.dart';
import '../../../core/network/api_client.dart';
import 'models/case_models.dart';

/// Repository talking to FastAPI Phase 3 endpoints (cases, clients, parties, events).
class CaseRepository {
  const CaseRepository({required this._apiClient});

  final ApiClient _apiClient;

  // ---------------------------------------------------------------------------
  // Clients
  // ---------------------------------------------------------------------------

  Future<List<ClientRecord>> listClients({
    String? search,
    bool includeArchived = false,
  }) async {
    final query = <String, dynamic>{
      'include_archived': includeArchived,
      'limit': 100,
    };
    if (search != null && search.trim().isNotEmpty) {
      query['search'] = search.trim();
    }
    final res = await _apiClient.getJson(
      ApiEndpoints.clients(_apiClient.config.apiV1Prefix),
      queryParameters: query,
    );
    final rawItems = res.data['items'];
    if (rawItems is! List<dynamic>) return const <ClientRecord>[];
    return rawItems
        .whereType<Map<String, dynamic>>()
        .map(ClientRecord.fromJson)
        .toList(growable: false);
  }

  Future<ClientRecord> createClient(Map<String, dynamic> payload) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.clients(_apiClient.config.apiV1Prefix),
      data: payload,
    );
    return ClientRecord.fromJson(res.data);
  }

  Future<ClientRecord> updateClient(
    String clientId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.patchJson(
      ApiEndpoints.clientDetail(_apiClient.config.apiV1Prefix, clientId),
      data: payload,
    );
    return ClientRecord.fromJson(res.data);
  }

  Future<void> deleteClient(String clientId) async {
    await _apiClient.delete(
      ApiEndpoints.clientDetail(_apiClient.config.apiV1Prefix, clientId),
    );
  }

  // ---------------------------------------------------------------------------
  // Cases
  // ---------------------------------------------------------------------------

  Future<List<CaseSummary>> listCases({CaseListFilter? filter}) async {
    final query = <String, dynamic>{'limit': 100};
    if (filter != null) {
      if (filter.search.trim().isNotEmpty) {
        query['search'] = filter.search.trim();
      }
      if (filter.status != null && filter.status!.isNotEmpty) {
        query['status'] = filter.status;
      }
      if (filter.priority != null && filter.priority!.isNotEmpty) {
        query['priority'] = filter.priority;
      }
    }
    final res = await _apiClient.getJson(
      ApiEndpoints.cases(_apiClient.config.apiV1Prefix),
      queryParameters: query,
    );
    final rawItems = res.data['items'];
    if (rawItems is! List<dynamic>) return const <CaseSummary>[];
    return rawItems
        .whereType<Map<String, dynamic>>()
        .map(CaseSummary.fromJson)
        .toList(growable: false);
  }

  Future<CaseDetail> getCaseDetail(String caseId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.caseDetail(_apiClient.config.apiV1Prefix, caseId),
    );
    return CaseDetail.fromJson(res.data);
  }

  Future<CaseDetail> createCase(Map<String, dynamic> payload) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.cases(_apiClient.config.apiV1Prefix),
      data: payload,
    );
    return CaseDetail.fromJson(res.data);
  }

  Future<CaseSummary> updateCase(
    String caseId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.patchJson(
      ApiEndpoints.caseDetail(_apiClient.config.apiV1Prefix, caseId),
      data: payload,
    );
    return CaseSummary.fromJson(res.data);
  }

  Future<void> deleteCase(String caseId) async {
    await _apiClient.delete(
      ApiEndpoints.caseDetail(_apiClient.config.apiV1Prefix, caseId),
    );
  }

  // ---------------------------------------------------------------------------
  // Parties & Timeline Events
  // ---------------------------------------------------------------------------

  Future<CasePartyRecord> addCaseParty(
    String caseId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.caseParties(_apiClient.config.apiV1Prefix, caseId),
      data: payload,
    );
    return CasePartyRecord.fromJson(res.data);
  }

  Future<void> deleteCaseParty(String caseId, String partyId) async {
    await _apiClient.delete(
      ApiEndpoints.casePartyDetail(
        _apiClient.config.apiV1Prefix,
        caseId,
        partyId,
      ),
    );
  }

  Future<CaseEventRecord> addCaseEvent(
    String caseId,
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.caseEvents(_apiClient.config.apiV1Prefix, caseId),
      data: payload,
    );
    return CaseEventRecord.fromJson(res.data);
  }
}
