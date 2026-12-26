import 'dart:typed_data';

import '../../../core/constants/api_endpoints.dart';
import '../../../core/network/api_client.dart';
import 'models/document_models.dart';

/// Repository talking to the authenticated FastAPI Phase 4 document endpoints.
class DocumentRepository {
  const DocumentRepository({required this._apiClient});

  final ApiClient _apiClient;

  String get _v1 => _apiClient.config.apiV1Prefix;

  Future<List<DocumentSummary>> listCaseDocuments(String caseId) async {
    final response = await _apiClient.getJson(
      ApiEndpoints.caseDocuments(_v1, caseId),
    );
    final rawItems = response.data['items'] as List<dynamic>? ?? const [];
    return rawItems
        .whereType<Map<String, dynamic>>()
        .map(DocumentSummary.fromJson)
        .toList(growable: false);
  }

  Future<DocumentSummary> uploadDocument({
    required String caseId,
    required Uint8List bytes,
    required String filename,
    String category = 'other',
    String visibility = 'firm',
  }) async {
    final response = await _apiClient.postMultipart(
      ApiEndpoints.caseDocuments(_v1, caseId),
      fileField: 'file',
      bytes: bytes,
      filename: filename,
      mimeType: 'application/pdf',
      fields: <String, String>{
        'document_category': category,
        'visibility': visibility,
      },
    );
    return DocumentSummary.fromJson(response.data);
  }

  Future<DocumentDetail> getDocumentDetail(String documentId) async {
    final response = await _apiClient.getJson(
      ApiEndpoints.documentDetail(_v1, documentId),
    );
    return DocumentDetail.fromJson(response.data);
  }

  Future<DocumentDownloadInfo> getDownloadUrl(String documentId) async {
    final response = await _apiClient.getJson(
      ApiEndpoints.documentDownload(_v1, documentId),
    );
    return DocumentDownloadInfo.fromJson(response.data);
  }

  Future<DocumentAnalysisRecord> analyzeDocument(
    String documentId, {
    bool force = false,
    String analysisType = 'summary',
  }) async {
    final response = await _apiClient.postJson(
      ApiEndpoints.documentAnalyze(_v1, documentId),
      data: <String, dynamic>{
        'analysis_type': analysisType,
        'force': force,
      },
      receiveTimeout: const Duration(seconds: 90),
    );
    return DocumentAnalysisRecord.fromJson(response.data);
  }

  Future<void> deleteDocument(String documentId) async {
    await _apiClient.delete(ApiEndpoints.documentDetail(_v1, documentId));
  }
}
