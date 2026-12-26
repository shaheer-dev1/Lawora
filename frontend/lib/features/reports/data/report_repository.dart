import '../../../core/constants/api_endpoints.dart';
import '../../../core/network/api_client.dart';
import 'models/report_models.dart';

class ReportRepository {
  const ReportRepository({required this._apiClient});

  final ApiClient _apiClient;

  String get _v1 => _apiClient.config.apiV1Prefix;

  Future<ReportPreviewResult> previewReport(Map<String, dynamic> payload) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.reportPreview(_v1),
      data: payload,
      receiveTimeout: const Duration(seconds: 60),
    );
    return ReportPreviewResult.fromJson(res.data);
  }

  Future<GeneratedReportItem> generateReport(
    Map<String, dynamic> payload,
  ) async {
    final res = await _apiClient.postJson(
      ApiEndpoints.reports(_v1),
      data: payload,
      receiveTimeout: const Duration(seconds: 60),
    );
    return GeneratedReportItem.fromJson(res.data);
  }

  Future<List<GeneratedReportItem>> listReports({String? caseId}) async {
    final path = caseId != null && caseId.isNotEmpty
        ? ApiEndpoints.caseReports(_v1, caseId)
        : ApiEndpoints.reports(_v1);
    final res = await _apiClient.getJson(path);
    final raw = res.data['items'] as List<dynamic>? ?? const [];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(GeneratedReportItem.fromJson)
        .toList(growable: false);
  }

  Future<ReportPreviewResult> previewSavedReport(String reportId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.reportSavedPreview(_v1, reportId),
    );
    return ReportPreviewResult.fromJson(res.data);
  }

  Future<ReportDownloadInfo> getDownloadUrl(String reportId) async {
    final res = await _apiClient.getJson(
      ApiEndpoints.reportDownload(_v1, reportId),
    );
    return ReportDownloadInfo.fromJson(res.data);
  }

  Future<void> deleteReport(String reportId) async {
    await _apiClient.delete(ApiEndpoints.reportDetail(_v1, reportId));
  }
}
