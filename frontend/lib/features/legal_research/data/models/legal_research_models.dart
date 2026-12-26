import 'package:flutter/foundation.dart';

@immutable
class LegalChunkItem {
  const LegalChunkItem({
    required this.id,
    required this.chunkIndex,
    required this.content,
    this.sectionRef,
    this.heading,
    this.hasEmbedding = false,
  });

  final String id;
  final int chunkIndex;
  final String? sectionRef;
  final String? heading;
  final String content;
  final bool hasEmbedding;

  factory LegalChunkItem.fromJson(Map<String, dynamic> json) {
    return LegalChunkItem(
      id: json['id'] as String,
      chunkIndex: (json['chunk_index'] as num?)?.toInt() ?? 0,
      sectionRef: json['section_ref'] as String?,
      heading: json['heading'] as String?,
      content: json['content'] as String? ?? '',
      hasEmbedding: json['has_embedding'] as bool? ?? false,
    );
  }
}

@immutable
class LegalDocumentSummary {
  const LegalDocumentSummary({
    required this.id,
    required this.sourceId,
    required this.title,
    required this.jurisdiction,
    required this.isGlobal,
    required this.status,
    required this.chunkCount,
    this.embeddedChunkCount = 0,
    this.hasFile = false,
    this.sourceTitle,
    this.sourceType,
    this.authorityLevel,
    this.citationString,
    this.courtName,
    this.sourceUrl,
    this.matchedSection,
    this.matchedSnippet,
    this.note,
  });

  final String id;
  final String sourceId;
  final String? sourceTitle;
  final String? sourceType;
  final String? authorityLevel;
  final bool isGlobal;
  final String? citationString;
  final String? courtName;
  final String? sourceUrl;
  final bool hasFile;
  final String title;
  final String jurisdiction;
  final String status;
  final int chunkCount;
  final int embeddedChunkCount;
  final String? matchedSection;
  final String? matchedSnippet;
  final String? note;

  factory LegalDocumentSummary.fromJson(Map<String, dynamic> json) {
    final meta =
        (json['metadata'] as Map<String, dynamic>?) ??
        const <String, dynamic>{};
    return LegalDocumentSummary(
      id: json['id'] as String,
      sourceId: json['source_id'] as String? ?? '',
      sourceTitle: json['source_title'] as String?,
      sourceType: json['source_type'] as String?,
      authorityLevel: json['authority_level'] as String?,
      isGlobal: json['is_global'] as bool? ?? false,
      citationString: json['citation_string'] as String?,
      courtName: json['court_name'] as String?,
      sourceUrl: json['source_url'] as String?,
      hasFile: json['has_file'] as bool? ?? false,
      title: json['title'] as String? ?? '',
      jurisdiction: json['jurisdiction'] as String? ?? 'Pakistan',
      status: json['status'] as String? ?? 'in_force',
      chunkCount: (json['chunk_count'] as num?)?.toInt() ?? 0,
      embeddedChunkCount: (json['embedded_chunk_count'] as num?)?.toInt() ?? 0,
      matchedSection: json['matched_section'] as String?,
      matchedSnippet: json['matched_snippet'] as String?,
      note: meta['note'] as String?,
    );
  }
}

@immutable
class LegalDocumentDetail {
  const LegalDocumentDetail({
    required this.summary,
    required this.chunks,
  });

  final LegalDocumentSummary summary;
  final List<LegalChunkItem> chunks;

  factory LegalDocumentDetail.fromJson(Map<String, dynamic> json) {
    return LegalDocumentDetail(
      summary: LegalDocumentSummary.fromJson(json),
      chunks: (json['chunks'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(LegalChunkItem.fromJson)
          .toList(growable: false),
    );
  }
}

@immutable
class LegalDocumentDownloadInfo {
  const LegalDocumentDownloadInfo({
    required this.signedUrl,
    required this.expiresInSeconds,
    required this.filename,
    required this.mimeType,
  });

  final String signedUrl;
  final int expiresInSeconds;
  final String filename;
  final String mimeType;

  factory LegalDocumentDownloadInfo.fromJson(Map<String, dynamic> json) {
    return LegalDocumentDownloadInfo(
      signedUrl: json['signed_url'] as String? ?? '',
      expiresInSeconds: (json['expires_in_seconds'] as num?)?.toInt() ?? 120,
      filename: json['filename'] as String? ?? 'legal-reference.pdf',
      mimeType: json['mime_type'] as String? ?? 'application/pdf',
    );
  }
}

@immutable
class HybridLegalMatch {
  const HybridLegalMatch({
    required this.legalDocumentId,
    required this.legalChunkId,
    required this.title,
    required this.sourceTitle,
    required this.sourceType,
    required this.authorityLevel,
    required this.jurisdiction,
    required this.isGlobal,
    required this.snippet,
    required this.retrievalMethod,
    required this.vectorScore,
    required this.ftsScore,
    required this.hybridScore,
    this.citationString,
    this.courtName,
    this.sectionRef,
    this.heading,
  });

  final String legalDocumentId;
  final String legalChunkId;
  final String title;
  final String? citationString;
  final String sourceTitle;
  final String sourceType;
  final String authorityLevel;
  final String jurisdiction;
  final String? courtName;
  final bool isGlobal;
  final String? sectionRef;
  final String? heading;
  final String snippet;
  final String retrievalMethod;
  final double vectorScore;
  final double ftsScore;
  final double hybridScore;

  factory HybridLegalMatch.fromJson(Map<String, dynamic> json) {
    return HybridLegalMatch(
      legalDocumentId: json['legal_document_id'] as String? ?? '',
      legalChunkId: json['legal_chunk_id'] as String? ?? '',
      title: json['title'] as String? ?? '',
      citationString: json['citation_string'] as String?,
      sourceTitle: json['source_title'] as String? ?? '',
      sourceType: json['source_type'] as String? ?? 'statute',
      authorityLevel: json['authority_level'] as String? ?? 'statutory',
      jurisdiction: json['jurisdiction'] as String? ?? 'Pakistan',
      courtName: json['court_name'] as String?,
      isGlobal: json['is_global'] as bool? ?? false,
      sectionRef: json['section_ref'] as String?,
      heading: json['heading'] as String?,
      snippet: json['snippet'] as String? ?? '',
      retrievalMethod: json['retrieval_method'] as String? ?? 'hybrid',
      vectorScore: (json['vector_score'] as num?)?.toDouble() ?? 0.0,
      ftsScore: (json['fts_score'] as num?)?.toDouble() ?? 0.0,
      hybridScore: (json['hybrid_score'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

@immutable
class LegalCitationItem {
  const LegalCitationItem({
    required this.legalDocumentId,
    required this.title,
    required this.citationText,
    required this.quotedExcerpt,
    required this.verificationStatus,
    required this.retrievalMethod,
    required this.relevanceScore,
    this.legalChunkId,
    this.sectionRef,
    this.relevanceReason,
  });

  final String legalDocumentId;
  final String? legalChunkId;
  final String title;
  final String citationText;
  final String? sectionRef;
  final String quotedExcerpt;
  final String? relevanceReason;
  final String verificationStatus;
  final String retrievalMethod;
  final double relevanceScore;

  factory LegalCitationItem.fromJson(Map<String, dynamic> json) {
    return LegalCitationItem(
      legalDocumentId: json['legal_document_id'] as String? ?? '',
      legalChunkId: json['legal_chunk_id'] as String?,
      title: json['title'] as String? ?? '',
      citationText: json['citation_text'] as String? ?? '',
      sectionRef: json['section_ref'] as String?,
      quotedExcerpt: json['quoted_excerpt'] as String? ?? '',
      relevanceReason: json['relevance_reason'] as String?,
      verificationStatus:
          json['verification_status'] as String? ?? 'verified',
      retrievalMethod: json['retrieval_method'] as String? ?? 'hybrid',
      relevanceScore: (json['relevance_score'] as num?)?.toDouble() ?? 0.0,
    );
  }
}

@immutable
class LegalRagResult {
  const LegalRagResult({
    required this.query,
    required this.grounded,
    required this.retrievalMode,
    required this.answer,
    required this.keyPoints,
    required this.relevantSections,
    required this.citations,
    required this.matches,
    required this.warnings,
    required this.disclaimer,
    this.sessionId,
    this.modelName,
  });

  final String? sessionId;
  final String query;
  final bool grounded;
  final String retrievalMode;
  final String answer;
  final List<String> keyPoints;
  final List<String> relevantSections;
  final List<LegalCitationItem> citations;
  final List<HybridLegalMatch> matches;
  final List<String> warnings;
  final String? modelName;
  final String disclaimer;

  factory LegalRagResult.fromJson(Map<String, dynamic> json) {
    return LegalRagResult(
      sessionId: json['session_id'] as String?,
      query: json['query'] as String? ?? '',
      grounded: json['grounded'] as bool? ?? false,
      retrievalMode: json['retrieval_mode'] as String? ?? 'hybrid',
      answer: json['answer'] as String? ?? '',
      keyPoints: (json['key_points'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
      relevantSections:
          (json['relevant_sections'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .toList(growable: false),
      citations: (json['citations'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(LegalCitationItem.fromJson)
          .toList(growable: false),
      matches: (json['matches'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(HybridLegalMatch.fromJson)
          .toList(growable: false),
      warnings: (json['warnings'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(growable: false),
      modelName: json['model_name'] as String?,
      disclaimer:
          json['disclaimer'] as String? ??
          'Verify statutory wording against the official Pakistan Code / Gazette.',
    );
  }
}

@immutable
class LegalResearchSessionSummary {
  const LegalResearchSessionSummary({
    required this.id,
    required this.title,
    required this.queryText,
    required this.status,
    required this.resultCount,
    required this.citationCount,
    required this.createdAt,
    this.jurisdiction,
    this.synthesizedAnswer,
  });

  final String id;
  final String title;
  final String queryText;
  final String? jurisdiction;
  final String status;
  final String? synthesizedAnswer;
  final int resultCount;
  final int citationCount;
  final DateTime createdAt;

  factory LegalResearchSessionSummary.fromJson(Map<String, dynamic> json) {
    return LegalResearchSessionSummary(
      id: json['id'] as String,
      title: json['title'] as String? ?? '',
      queryText: json['query_text'] as String? ?? '',
      jurisdiction: json['jurisdiction'] as String?,
      status: json['status'] as String? ?? 'completed',
      synthesizedAnswer: json['synthesized_answer'] as String?,
      resultCount: (json['result_count'] as num?)?.toInt() ?? 0,
      citationCount: (json['citation_count'] as num?)?.toInt() ?? 0,
      createdAt: DateTime.parse(json['created_at'] as String),
    );
  }
}

@immutable
class LegalResearchSessionDetail {
  const LegalResearchSessionDetail({
    required this.summary,
    required this.matches,
    required this.citations,
  });

  final LegalResearchSessionSummary summary;
  final List<HybridLegalMatch> matches;
  final List<LegalCitationItem> citations;

  factory LegalResearchSessionDetail.fromJson(Map<String, dynamic> json) {
    return LegalResearchSessionDetail(
      summary: LegalResearchSessionSummary.fromJson(json),
      matches: (json['matches'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(HybridLegalMatch.fromJson)
          .toList(growable: false),
      citations: (json['citations'] as List<dynamic>? ?? const [])
          .whereType<Map<String, dynamic>>()
          .map(LegalCitationItem.fromJson)
          .toList(growable: false),
    );
  }
}
