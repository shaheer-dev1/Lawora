import 'dart:typed_data';

import '../../../core/constants/api_endpoints.dart';
import '../../../core/network/api_client.dart';
import 'models/legal_research_models.dart';

class LegalResearchRepository {
  const LegalResearchRepository({required this._apiClient});

  final ApiClient _apiClient;

  String get _v1 => _apiClient.config.apiV1Prefix;

  Future<List<LegalDocumentSummary>> listDocuments({
    String? query,
    String? sourceType,
  }) async {
    final params = <String, dynamic>{'limit': 50};
    if (query != null && query.trim().isNotEmpty) params['q'] = query.trim();
    if (sourceType != null && sourceType.isNotEmpty) {
      params['source_type'] = sourceType;
    }
    final res = await _apiClient.getJson(
      ApiEndpoints.legalDocuments(_v1),
      queryParameters: params,
    );
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(LegalDocumentSummary.fromJson)
        .toList(growable: false);
  }

  Future<LegalDocumentDetail> getDocumentDetail(String documentId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.legalDocumentDetail(_v1, documentId),
    );
    return LegalDocumentDetail.fromJson(res.data);
  }

  Future<LegalDocumentDownloadInfo> getDownloadUrl(String documentId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.legalDocumentDownload(_v1, documentId),
    );
    return LegalDocumentDownloadInfo.fromJson(res.data);
  }

  Future<LegalDocumentDetail> addFirmReference(
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.legalDocuments(_v1),
      data: payload,
      receiveTimeout: const Duration(seconds: 90),
    );
    return LegalDocumentDetail.fromJson(res.data);
  }

  Future<LegalDocumentDetail> importFirmPdf({
    required Uint8List bytes,
    required String filename,
    required String sourceTitle,
    required String title,
    String sourceType = 'case_law',
    String authorityLevel = 'internal',
    String jurisdiction = 'Pakistan',
    String? citationString,
    String? courtName,
  }) async {
    final fields = <String, String>{
      'source_title': sourceTitle,
      'title': title,
      'source_type': sourceType,
      'authority_level': authorityLevel,
      'jurisdiction': jurisdiction,
    };
    if (citationString != null && citationString.trim().isNotEmpty) {
      fields['citation_string'] = citationString.trim();
    }
    if (courtName != null && courtName.trim().isNotEmpty) {
      fields['court_name'] = courtName.trim();
    }

    final res = await _apiClient.postMultipart(
      ApiEndpoints.legalDocumentImport(_v1),
      fileField: 'file',
      bytes: bytes,
      filename: filename,
      mimeType: 'application/pdf',
      fields: fields,
    );
    return LegalDocumentDetail.fromJson(res.data);
  }

  Future<void> deleteFirmDocument(String documentId) async {
    await _apiClient.delete(ApiEndpoints.legalDocumentDetail(_v1, documentId));
  }

  Future<LegalRagResult> ragQuery({
    required String query,
    String? sourceType,
    String? caseId,
    int limit = 6,
  }) async {
    final payload = <String, dynamic>{
      'query': query.trim(),
      'limit': limit,
      'save_session': true,
    };
    if (sourceType != null && sourceType.isNotEmpty) {
      payload['source_type'] = sourceType;
    }
    if (caseId != null && caseId.isNotEmpty) {
      payload['case_id'] = caseId;
    }
    final res = await _apiClient.postJson(
      ApiEndpoints.legalRagQuery(_v1),
      data: payload,
      receiveTimeout: const Duration(seconds: 90),
    );
    return LegalRagResult.fromJson(res.data);
  }

  Future<List<LegalResearchSessionSummary>> listSessions() async {
    final res = await _apiClient.getJson(
      ApiEndpoints.legalResearchSessions(_v1),
    );
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(LegalResearchSessionSummary.fromJson)
        .toList(growable: false);
  }

  Future<LegalResearchSessionDetail> getSessionDetail(String sessionId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.legalResearchSessionDetail(_v1, sessionId),
    );
    return LegalResearchSessionDetail.fromJson(res.data);
  }
}
