import 'package:case_diary_ai/features/agents/data/models/agent_models.dart';
import 'package:case_diary_ai/features/legal_research/data/models/legal_research_models.dart';
import 'package:case_diary_ai/features/legal_research/presentation/legal_research_screen.dart';
import 'package:case_diary_ai/features/legal_research/presentation/providers/legal_research_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('LegalRagResult parses verified citations and hybrid matches', () {
    final parsed = LegalRagResult.fromJson({
      'session_id': 'sess-1',
      'query': 'Can police register a second FIR?',
      'grounded': true,
      'retrieval_mode': 'hybrid',
      'answer': 'Under PLD 2018 SC 595 (Sughra Bibi), no second FIR can be registered.',
      'key_points': ['Record alternative versions under Section 161 CrPC.'],
      'relevant_sections': ['PLD 2018 SC 595', 'Section 154 CrPC'],
      'citations': [
        {
          'legal_document_id': 'doc-1',
          'legal_chunk_id': 'chk-1',
          'title': 'Mst. Sughra Bibi v. The State',
          'citation_text': 'PLD 2018 SC 595',
          'section_ref': 'Single FIR Rule',
          'quoted_excerpt': 'No second FIR can be registered in respect of the same occurrence.',
          'relevance_reason': 'Binding 7-member Supreme Court precedent.',
          'verification_status': 'verified',
          'retrieval_method': 'hybrid',
          'relevance_score': 0.84,
        },
      ],
      'matches': const [],
      'warnings': const [],
      'model_name': 'gemini-3.5-flash-lite',
    });

    expect(parsed.grounded, isTrue);
    expect(parsed.citations, hasLength(1));
    expect(parsed.citations.first.citationText, 'PLD 2018 SC 595');
    expect(parsed.citations.first.retrievalMethod, 'hybrid');
  });

  final sampleDoc = LegalDocumentSummary.fromJson({
    'id': 'ld-1',
    'source_id': 'ls-1',
    'source_title': 'The Contract Act, 1872 (Pakistan)',
    'source_type': 'statute',
    'is_global': true,
    'citation_string': 'Contract Act, 1872 (Sections 39, 55, 73, 74)',
    'title': 'Breach of Contract, Performance & Compensation Provisions',
    'jurisdiction': 'Pakistan',
    'status': 'in_force',
    'chunk_count': 4,
    'embedded_chunk_count': 4,
    'metadata': {'note': 'Curated statutory summary.'},
  });

  final sampleSession = LegalResearchSessionSummary.fromJson({
    'id': 'sess-1',
    'title': 'Cheque dishonour under Pakistan law',
    'query_text': 'Agar kisi ka cheque bounce ho jaye to kya saza hai?',
    'jurisdiction': 'Pakistan',
    'status': 'completed',
    'synthesized_answer': 'Section 489-F PPC applies.',
    'result_count': 2,
    'citation_count': 1,
    'created_at': '2026-12-20T12:00:00Z',
  });

  final sampleRun = AgentRunRecord.fromJson({
    'id': 'run-lr-1',
    'agent_name': 'legal_research',
    'status': 'completed',
    'user_message':
        'Pakistan mein contract breach ke related relevant legal provisions kya hain?',
    'structured_output': {
      'answer': 'Contract Act, 1872 ki Sections 73 aur 74 relevant hain.',
      'key_points': ['Section 73 covers loss/damage compensation.'],
      'missing_info_or_warnings': ['Verify exact wording against Pakistan Code.'],
      'is_ai_draft': false,
      'references': [
        {
          'kind': 'legal_source',
          'id': 'ld-1',
          'title': 'Breach of Contract, Performance & Compensation Provisions',
          'subtitle': 'Contract Act, 1872 (Sections 39, 55, 73, 74)',
        },
      ],
    },
    'tool_calls': [
      {'tool_name': 'search_legal_references', 'status': 'succeeded'},
    ],
    'approvals': [],
    'created_at': '2026-12-20T12:00:00Z',
  });

  testWidgets('LegalResearchScreen renders RAG sessions, agent runs, and library tools', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          legalRagSessionsProvider.overrideWith((ref) async => [sampleSession]),
          legalResearchRunsProvider.overrideWith((ref) async => [sampleRun]),
          legalDocumentsProvider.overrideWith((ref) async => [sampleDoc]),
        ],
        child: const MaterialApp(home: LegalResearchScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Legal Research'), findsOneWidget);
    expect(find.text('Recent Research Sessions'), findsOneWidget);
    expect(find.text('1 citations'), findsOneWidget);
    await tester.drag(find.byType(ListView).first, const Offset(0, -300));
    await tester.pumpAndSettle();
    expect(find.textContaining('Sections 73 aur 74'), findsOneWidget);
    expect(find.text('Verified Source References'), findsOneWidget);

    await tester.tap(find.text('Legal Library'));
    await tester.pumpAndSettle();
    expect(
      find.text('Breach of Contract, Performance & Compensation Provisions'),
      findsOneWidget,
    );
    expect(find.text('Global Corpus'), findsOneWidget);
    expect(find.text('Vector Indexed'), findsOneWidget);
    expect(find.text('Import PDF'), findsOneWidget);
    expect(find.text('Add Note'), findsOneWidget);
  });
}
