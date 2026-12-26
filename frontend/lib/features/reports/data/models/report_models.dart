import 'dart:convert';

import 'package:flutter/foundation.dart';

@immutable
class ReportPreviewPage {
  const ReportPreviewPage({
    required this.pageNumber,
    required this.width,
    required this.height,
    required this.imageBytes,
  });

  final int pageNumber;
  final int width;
  final int height;
  final Uint8List imageBytes;

  factory ReportPreviewPage.fromJson(Map<String, dynamic> json) {
    final b64 = json['image_base64'] as String? ?? '';
    return ReportPreviewPage(
      pageNumber: (json['page_number'] as num?)?.toInt() ?? 1,
      width: (json['width'] as num?)?.toInt() ?? 0,
      height: (json['height'] as num?)?.toInt() ?? 0,
      imageBytes: b64.isNotEmpty ? base64Decode(b64) : Uint8List(0),
    );
  }
}

@immutable
class ReportSummaryMetrics {
  const ReportSummaryMetrics({
    this.hearingsCount = 0,
    this.tasksTotal = 0,
    this.tasksDone = 0,
    this.tasksOverdue = 0,
    this.documentsCount = 0,
    this.analysesCount = 0,
    this.eventsCount = 0,
    this.researchSessionsCount = 0,
    this.citationsCount = 0,
  });

  final int hearingsCount;
  final int tasksTotal;
  final int tasksDone;
  final int tasksOverdue;
  final int documentsCount;
  final int analysesCount;
  final int eventsCount;
  final int researchSessionsCount;
  final int citationsCount;

  factory ReportSummaryMetrics.fromJson(Map<String, dynamic> json) {
    return ReportSummaryMetrics(
      hearingsCount: (json['hearings_count'] as num?)?.toInt() ?? 0,
      tasksTotal: (json['tasks_total'] as num?)?.toInt() ?? 0,
      tasksDone: (json['tasks_done'] as num?)?.toInt() ?? 0,
      tasksOverdue: (json['tasks_overdue'] as num?)?.toInt() ?? 0,
      documentsCount: (json['documents_count'] as num?)?.toInt() ?? 0,
      analysesCount: (json['analyses_count'] as num?)?.toInt() ?? 0,
      eventsCount: (json['events_count'] as num?)?.toInt() ?? 0,
      researchSessionsCount:
          (json['research_sessions_count'] as num?)?.toInt() ?? 0,
      citationsCount: (json['citations_count'] as num?)?.toInt() ?? 0,
    );
  }
}

@immutable
class ReportPreviewResult {
  const ReportPreviewResult({
    required this.title,
    required this.reportType,
    required this.filename,
    required this.pageCount,
    required this.fileSizeBytes,
    required this.metrics,
    required this.sectionsIncluded,
    required this.pages,
    this.caseId,
    this.caseTitle,
  });

  final String title;
  final String reportType;
  final String? caseId;
  final String? caseTitle;
  final String filename;
  final int pageCount;
  final int fileSizeBytes;
  final ReportSummaryMetrics metrics;
  final List<String> sectionsIncluded;
  final List<ReportPreviewPage> pages;

  factory ReportPreviewResult.fromJson(Map<String, dynamic> json) {
    return ReportPreviewResult(
      title: json['title'] as String? ?? 'Legal Case Report',
      reportType: json['report_type'] as String? ?? 'case_summary',
      caseId: json['case_id'] as String?,
      caseTitle: json['case_title'] as String?,
      filename: json['filename'] as String? ?? 'report.pdf',
      pageCount: (json['page_count'] as num?)?.toInt() ?? 0,
      fileSizeBytes: (json['file_size_bytes'] as num?)?.toInt() ?? 0,
      metrics: ReportSummaryMetrics.fromJson(
        (json['summary_metrics'] as Map<String, dynamic>?) ??
            const <String, dynamic>{},
      ),
      sectionsIncluded:
          (json['sections_included'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .toList(growable: false),
      pages: (json['preview_pages'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(ReportPreviewPage.fromJson)
          .toList(growable: false),
    );
  }
}

@immutable
class GeneratedReportItem {
  const GeneratedReportItem({
    required this.id,
    required this.firmId,
    required this.generatedBy,
    required this.reportType,
    required this.title,
    required this.fileSizeBytes,
    required this.visibility,
    required this.createdAt,
    this.caseId,
    this.caseTitle,
    this.caseNumber,
    this.generatedByName,
  });

  final String id;
  final String firmId;
  final String? caseId;
  final String? caseTitle;
  final String? caseNumber;
  final String generatedBy;
  final String? generatedByName;
  final String reportType;
  final String title;
  final int fileSizeBytes;
  final String visibility;
  final DateTime createdAt;

  String get reportTypeLabel => switch (reportType) {
    'case_summary' => 'Case Summary Dossier',
    'hearing_digest' => 'Hearing Digest',
    'client_update' => 'Client Update Brief',
    'research_brief' => 'Research & Citations Brief',
    'firm_activity' => 'Firm Activity Summary',
    'custom' => 'Custom Report',
    _ => reportType,
  };

  factory GeneratedReportItem.fromJson(Map<String, dynamic> json) {
    return GeneratedReportItem(
      id: json['id'] as String,
      firmId: json['firm_id'] as String? ?? '',
      caseId: json['case_id'] as String?,
      caseTitle: json['case_title'] as String?,
      caseNumber: json['case_number'] as String?,
      generatedBy: json['generated_by'] as String? ?? '',
      generatedByName: json['generated_by_name'] as String?,
      reportType: json['report_type'] as String? ?? 'case_summary',
      title: json['title'] as String? ?? '',
      fileSizeBytes: (json['file_size_bytes'] as num?)?.toInt() ?? 0,
      visibility: json['visibility'] as String? ?? 'firm',
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}

@immutable
class ReportDownloadInfo {
  const ReportDownloadInfo({
    required this.signedUrl,
    required this.expiresInSeconds,
    required this.filename,
  });

  final String signedUrl;
  final int expiresInSeconds;
  final String filename;

  factory ReportDownloadInfo.fromJson(Map<String, dynamic> json) {
    return ReportDownloadInfo(
      signedUrl: json['signed_url'] as String? ?? '',
      expiresInSeconds: (json['expires_in_seconds'] as num?)?.toInt() ?? 120,
      filename: json['filename'] as String? ?? 'report.pdf',
    );
  }
}
