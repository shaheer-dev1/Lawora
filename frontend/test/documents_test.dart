import 'package:case_diary_ai/features/agents/data/models/agent_models.dart';
import 'package:case_diary_ai/features/agents/presentation/providers/agents_provider.dart';
import 'package:case_diary_ai/features/documents/data/models/document_models.dart';
import 'package:case_diary_ai/features/documents/presentation/document_detail_screen.dart';
import 'package:case_diary_ai/features/documents/presentation/providers/documents_provider.dart';
import 'package:case_diary_ai/features/documents/presentation/widgets/case_documents_section.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final sampleSummaryJson = <String, dynamic>{
    'id': 'doc-1',
    'firm_id': 'firm-1',
    'case_id': 'case-1',
    'uploaded_by': 'user-1',
    'storage_bucket': 'case-documents',
    'original_filename': 'high_court_order.pdf',
    'mime_type': 'application/pdf',
    'file_size_bytes': 20480,
    'page_count': 2,
    'document_category': 'order',
    'processing_status': 'ready',
    'processing_error': null,
    'ocr_used': false,
    'extracted_text_preview': 'Respondent shall submit written reply.',
    'visibility': 'firm',
    'latest_analysis_status': 'completed',
    'created_at': '2026-12-20T10:00:00Z',
    'updated_at': '2026-12-20T10:00:00Z',
  };

  final sampleDetailJson = <String, dynamic>{
    ...sampleSummaryJson,
    'chunk_count': 2,
    'latest_analysis': <String, dynamic>{
      'id': 'an-1',
      'firm_id': 'firm-1',
      'case_id': 'case-1',
      'document_id': 'doc-1',
      'analysis_type': 'summary',
      'provider': 'gemini',
      'model_name': 'gemini-2.5-flash',
      'prompt_version': 'doc_summary_v1',
      'status': 'completed',
      'summary': 'Court order directing respondent to file a reply.',
      'structured_output': <String, dynamic>{
        'extracted_facts': ['Hearing held in Islamabad High Court.'],
        'obligations': [
          {
            'party': 'Respondent',
            'obligation': 'File written reply within 14 days',
            'due_or_date': '2027-01-30',
          },
        ],
        'ai_interpretation': {
          'overview': 'Missing the 14-day filing deadline creates default risk.',
          'key_issues': ['Timely reply filing'],
          'risks_or_gaps': ['No annexure index listed'],
          'disclaimer':
              'AI-generated interpretation; verify against the original document.',
        },
        'text_truncated': false,
      },
      'cached': true,
      'created_at': '2026-12-20T10:05:00Z',
      'updated_at': '2026-12-20T10:05:00Z',
    },
    'entities': [
      {
        'id': 'ent-1',
        'firm_id': 'firm-1',
        'case_id': 'case-1',
        'document_id': 'doc-1',
        'analysis_id': 'an-1',
        'entity_type': 'court',
        'entity_value': 'Islamabad High Court',
      },
    ],
  };

  test('formatFileSize formats bytes, KB, and MB accurately', () {
    expect(DocumentConstants.formatFileSize(500), '500 B');
    expect(DocumentConstants.formatFileSize(2048), '2.0 KB');
    expect(DocumentConstants.formatFileSize(2 * 1024 * 1024), '2.00 MB');
  });

  test('DocumentDetail.fromJson parses facts, obligations, entities, and interpretation', () {
    final detail = DocumentDetail.fromJson(sampleDetailJson);
    expect(detail.summary.originalFilename, 'high_court_order.pdf');
    expect(detail.chunkCount, 2);
    expect(detail.latestAnalysis?.cached, isTrue);
    expect(detail.latestAnalysis?.extractedFacts, [
      'Hearing held in Islamabad High Court.',
    ]);
    expect(detail.latestAnalysis?.obligations.single.dueOrDate, '2027-01-30');
    expect(detail.entities.single.entityValue, 'Islamabad High Court');
    expect(detail.latestAnalysis?.interpretation?.disclaimer, contains('verify'));
  });

  testWidgets('CaseDocumentsSection renders document metadata and status badges', (tester) async {
    final summary = DocumentSummary.fromJson(sampleSummaryJson);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          caseDocumentsProvider('case-1').overrideWith((ref) async => [summary]),
        ],
        child: const MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: CaseDocumentsSection(
                caseId: 'case-1',
                defaultVisibility: 'firm',
              ),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Documents (1)'), findsOneWidget);
    expect(find.text('high_court_order.pdf'), findsOneWidget);
    expect(find.text('Ready'), findsOneWidget);
    expect(find.text('Analyzed'), findsOneWidget);
    expect(find.text('Upload PDF'), findsOneWidget);
  });

  testWidgets('DocumentDetailScreen separates extracted facts from AI interpretation', (tester) async {
    final detail = DocumentDetail.fromJson(sampleDetailJson);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          documentDetailProvider('doc-1').overrideWith((ref) async => detail),
          documentAgentRunsProvider('doc-1').overrideWith(
            (ref) async => const <AgentRunRecord>[],
          ),
        ],
        child: const MaterialApp(
          home: DocumentDetailScreen(documentId: 'doc-1'),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('high_court_order.pdf'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Ask Document Intelligence Agent'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Ask Document Intelligence Agent'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('Extracted Facts (From Document Text)'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Extracted Facts (From Document Text)'), findsOneWidget);
    expect(find.text('Hearing held in Islamabad High Court.'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('Obligations & Deadlines (1)'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Obligations & Deadlines (1)'), findsOneWidget);
    expect(find.text('File written reply within 14 days'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('Court: Islamabad High Court'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Court: Islamabad High Court'), findsOneWidget);

    await tester.scrollUntilVisible(
      find.text('AI-Generated Interpretation'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('AI-Generated Interpretation'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text(
        'AI-generated interpretation; verify against the original document.',
      ),
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(
      find.text('AI-generated interpretation; verify against the original document.'),
      findsOneWidget,
    );
  });
}
