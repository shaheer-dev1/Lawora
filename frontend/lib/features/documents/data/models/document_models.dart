import 'package:flutter/foundation.dart';

/// Shared constants for Phase 4 document categories and display formatting.
abstract final class DocumentConstants {
  static const List<String> categories = [
    'pleading',
    'evidence',
    'order',
    'judgment',
    'contract',
    'affidavit',
    'correspondence',
    'other',
  ];

  static const List<String> visibilities = ['firm', 'private'];

  static String formatLabel(String raw) {
    if (raw.isEmpty) return raw;
    return raw
        .split('_')
        .where((p) => p.isNotEmpty)
        .map((p) => '${p[0].toUpperCase()}${p.substring(1)}')
        .join(' ');
  }

  static String formatFileSize(int bytes) {
    if (bytes < 1024) return '$bytes B';
    if (bytes < 1024 * 1024) return '${(bytes / 1024).toStringAsFixed(1)} KB';
    return '${(bytes / (1024 * 1024)).toStringAsFixed(2)} MB';
  }
}

@immutable
class DocumentSummary {
  const DocumentSummary({
    required this.id,
    required this.firmId,
    required this.caseId,
    required this.uploadedBy,
    required this.originalFilename,
    required this.mimeType,
    required this.fileSizeBytes,
    required this.documentCategory,
    required this.processingStatus,
    required this.ocrUsed,
    required this.visibility,
    required this.createdAt,
    required this.updatedAt,
    this.pageCount,
    this.processingError,
    this.extractedTextPreview,
    this.latestAnalysisStatus,
  });

  final String id;
  final String firmId;
  final String caseId;
  final String uploadedBy;
  final String originalFilename;
  final String mimeType;
  final int fileSizeBytes;
  final int? pageCount;
  final String documentCategory;
  final String processingStatus;
  final String? processingError;
  final bool ocrUsed;
  final String? extractedTextPreview;
  final String visibility;
  final String? latestAnalysisStatus;
  final DateTime createdAt;
  final DateTime updatedAt;

  factory DocumentSummary.fromJson(Map<String, dynamic> json) {
    return DocumentSummary(
      id: json['id'] as String,
      firmId: json['firm_id'] as String,
      caseId: json['case_id'] as String,
      uploadedBy: json['uploaded_by'] as String,
      originalFilename: json['original_filename'] as String,
      mimeType: json['mime_type'] as String? ?? 'application/pdf',
      fileSizeBytes: (json['file_size_bytes'] as num).toInt(),
      pageCount: (json['page_count'] as num?)?.toInt(),
      documentCategory: json['document_category'] as String? ?? 'other',
      processingStatus: json['processing_status'] as String? ?? 'pending',
      processingError: json['processing_error'] as String?,
      ocrUsed: json['ocr_used'] as bool? ?? false,
      extractedTextPreview: json['extracted_text_preview'] as String?,
      visibility: json['visibility'] as String? ?? 'firm',
      latestAnalysisStatus: json['latest_analysis_status'] as String?,
      createdAt: DateTime.parse(json['created_at'] as String),
      updatedAt: DateTime.parse(json['updated_at'] as String),
    );
  }
}

@immutable
class DocumentObligation {
  const DocumentObligation({
    required this.obligation,
    this.party,
    this.dueOrDate,
    this.sourceExcerpt,
  });

  final String obligation;
  final String? party;
  final String? dueOrDate;
  final String? sourceExcerpt;

  factory DocumentObligation.fromJson(Map<String, dynamic> json) {
    return DocumentObligation(
      obligation: json['obligation']?.toString() ?? '',
      party: json['party']?.toString(),
      dueOrDate: json['due_or_date']?.toString(),
      sourceExcerpt: json['source_excerpt']?.toString(),
    );
  }
}

@immutable
class DocumentAiInterpretation {
  const DocumentAiInterpretation({
    required this.overview,
    required this.keyIssues,
    required this.risksOrGaps,
    required this.disclaimer,
  });

  final String overview;
  final List<String> keyIssues;
  final List<String> risksOrGaps;
  final String disclaimer;

  factory DocumentAiInterpretation.fromJson(Map<String, dynamic> json) {
    return DocumentAiInterpretation(
      overview: json['overview']?.toString() ?? '',
      keyIssues: (json['key_issues'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .where((e) => e.trim().isNotEmpty)
          .toList(growable: false),
      risksOrGaps: (json['risks_or_gaps'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .where((e) => e.trim().isNotEmpty)
          .toList(growable: false),
      disclaimer:
          json['disclaimer']?.toString() ??
          'AI-generated interpretation; verify against the original document.',
    );
  }
}

@immutable
class DocumentAnalysisRecord {
  const DocumentAnalysisRecord({
    required this.id,
    required this.analysisType,
    required this.provider,
    required this.modelName,
    required this.status,
    required this.extractedFacts,
    required this.obligations,
    required this.cached,
    required this.createdAt,
    this.summary,
    this.interpretation,
    this.errorMessage,
    this.textTruncated = false,
    this.truncatedNote,
    this.inputTokens,
    this.outputTokens,
  });

  final String id;
  final String analysisType;
  final String provider;
  final String modelName;
  final String status;
  final String? summary;
  final List<String> extractedFacts;
  final List<DocumentObligation> obligations;
  final DocumentAiInterpretation? interpretation;
  final String? errorMessage;
  final bool cached;
  final bool textTruncated;
  final String? truncatedNote;
  final int? inputTokens;
  final int? outputTokens;
  final DateTime createdAt;

  factory DocumentAnalysisRecord.fromJson(Map<String, dynamic> json) {
    final structured =
        (json['structured_output'] as Map<String, dynamic>?) ??
        const <String, dynamic>{};
    final rawInterp = structured['ai_interpretation'];
    return DocumentAnalysisRecord(
      id: json['id'] as String,
      analysisType: json['analysis_type'] as String? ?? 'summary',
      provider: json['provider'] as String? ?? 'gemini',
      modelName: json['model_name'] as String? ?? '',
      status: json['status'] as String? ?? 'pending',
      summary: json['summary'] as String?,
      extractedFacts:
          (structured['extracted_facts'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .where((e) => e.trim().isNotEmpty)
              .toList(growable: false),
      obligations: (structured['obligations'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(DocumentObligation.fromJson)
          .where((o) => o.obligation.trim().isNotEmpty)
          .toList(growable: false),
      interpretation: rawInterp is Map<String, dynamic>
          ? DocumentAiInterpretation.fromJson(rawInterp)
          : null,
      errorMessage: json['error_message'] as String?,
      cached: json['cached'] as bool? ?? false,
      textTruncated: structured['text_truncated'] as bool? ?? false,
      truncatedNote: structured['truncated_note'] as String?,
      inputTokens: (json['input_tokens'] as num?)?.toInt(),
      outputTokens: (json['output_tokens'] as num?)?.toInt(),
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}

@immutable
class ExtractedEntityRecord {
  const ExtractedEntityRecord({
    required this.id,
    required this.entityType,
    required this.entityValue,
    this.normalizedValue,
    this.contextSnippet,
  });

  final String id;
  final String entityType;
  final String entityValue;
  final String? normalizedValue;
  final String? contextSnippet;

  factory ExtractedEntityRecord.fromJson(Map<String, dynamic> json) {
    return ExtractedEntityRecord(
      id: json['id'] as String,
      entityType: json['entity_type'] as String? ?? 'other',
      entityValue: json['entity_value'] as String? ?? '',
      normalizedValue: json['normalized_value'] as String?,
      contextSnippet: json['context_snippet'] as String?,
    );
  }
}

@immutable
class DocumentDetail {
  const DocumentDetail({
    required this.summary,
    required this.chunkCount,
    required this.entities,
    this.latestAnalysis,
  });

  final DocumentSummary summary;
  final int chunkCount;
  final DocumentAnalysisRecord? latestAnalysis;
  final List<ExtractedEntityRecord> entities;

  factory DocumentDetail.fromJson(Map<String, dynamic> json) {
    final rawLatest = json['latest_analysis'];
    return DocumentDetail(
      summary: DocumentSummary.fromJson(json),
      chunkCount: (json['chunk_count'] as num?)?.toInt() ?? 0,
      latestAnalysis: rawLatest is Map<String, dynamic>
          ? DocumentAnalysisRecord.fromJson(rawLatest)
          : null,
      entities: (json['entities'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(ExtractedEntityRecord.fromJson)
          .toList(growable: false),
    );
  }
}

@immutable
class DocumentDownloadInfo {
  const DocumentDownloadInfo({
    required this.signedUrl,
    required this.expiresInSeconds,
    required this.filename,
  });

  final String signedUrl;
  final int expiresInSeconds;
  final String filename;

  factory DocumentDownloadInfo.fromJson(Map<String, dynamic> json) {
    return DocumentDownloadInfo(
      signedUrl: json['signed_url'] as String,
      expiresInSeconds: (json['expires_in_seconds'] as num).toInt(),
      filename: json['filename'] as String? ?? 'document.pdf',
    );
  }
}
