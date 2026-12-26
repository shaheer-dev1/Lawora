import 'package:case_diary_ai/features/agents/data/models/agent_models.dart';
import 'package:case_diary_ai/features/agents/presentation/ai_assistant_screen.dart';
import 'package:case_diary_ai/features/agents/presentation/providers/agents_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final sampleRun = AgentRunRecord.fromJson({
    'id': 'run-1',
    'case_id': 'case-1',
    'agent_name': 'case_planning_drafting',
    'status': 'awaiting_approval',
    'user_message': 'Draft a case plan for my writ',
    'structured_output': {
      'answer': 'Draft case plan prepared from authorized records.',
      'key_points': ['Confirm filing date.'],
      'missing_info_or_warnings': ['Respondent reply not uploaded.'],
      'draft_title': 'Initial Writ Plan',
      'draft_content': 'Step 1: Verify annexures.',
      'is_ai_draft': true,
      'disclaimer': 'AI-generated draft requiring professional review.',
      'references': [
        {
          'kind': 'case',
          'id': 'case-1',
          'title': 'Khan v. State',
          'subtitle': 'WP-1',
        },
      ],
    },
    'tool_calls': [
      {'tool_name': 'get_case_details', 'status': 'succeeded', 'duration_ms': 12},
    ],
    'approvals': [
      {
        'id': 'ap-1',
        'run_id': 'run-1',
        'action_type': 'create_task',
        'action_summary': 'Create task to verify annexures',
        'proposed_payload': {'title': 'Verify annexures'},
        'status': 'pending',
        'created_at': '2026-12-20T12:00:00Z',
      },
    ],
    'created_at': '2026-12-20T12:00:00Z',
  });

  test('AgentRunRecord parses agent name, draft, references, and approvals', () {
    expect(sampleRun.agentName, 'case_planning_drafting');
    expect(sampleRun.structuredOutput.isAiDraft, isTrue);
    expect(sampleRun.structuredOutput.references.single.title, 'Khan v. State');
    expect(sampleRun.approvals.single.status, 'pending');
  });

  testWidgets('AiAssistantScreen renders multi-agent breakdown badges', (
    tester,
  ) async {
    final multiRun = AgentRunRecord.fromJson({
      'id': 'run-multi-1',
      'agent_name': 'orchestrator',
      'status': 'completed',
      'user_message':
          'Mere case ki details check karo, uploaded documents analyze karo aur next hearing se pehle mujhe kya prepare karna chahiye batao.',
      'structured_output': {
        'answer': 'Combined preparation summary across 3 agents.',
        'key_points': ['Prepare reply before hearing.'],
        'delegated_agents': [
          'document_intelligence',
          'deadline_monitoring',
          'case_planning_drafting',
        ],
        'agent_contributions': [
          {
            'agent_name': 'document_intelligence',
            'display_name': 'Document Intelligence Agent',
            'summary': 'Extracted key obligations from order PDF.',
            'findings': ['Reply due within 14 days.'],
          },
          {
            'agent_name': 'deadline_monitoring',
            'display_name': 'Deadline & Monitoring Agent',
            'summary': 'Found 1 upcoming hearing.',
            'findings': ['Hearing scheduled on 2026-12-24.'],
          },
        ],
        'missing_info_or_warnings': [],
        'is_ai_draft': false,
        'references': [],
      },
      'tool_calls': [],
      'approvals': [],
      'created_at': '2026-12-20T12:00:00Z',
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          agentRunsProvider.overrideWith((ref) async => [multiRun]),
        ],
        child: const MaterialApp(home: AiAssistantScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Central Orchestrator'), findsOneWidget);
    expect(find.text('Agent Breakdown'), findsOneWidget);
    expect(find.text('Extracted key obligations from order PDF.'), findsOneWidget);
    expect(find.text('Found 1 upcoming hearing.'), findsOneWidget);
  });

  testWidgets('AiAssistantScreen renders agent badge, AI draft label, and approval buttons', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          agentRunsProvider.overrideWith((ref) async => [sampleRun]),
        ],
        child: const MaterialApp(home: AiAssistantScreen()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Case Planning & Drafting Agent'), findsOneWidget);
    expect(find.text('AI-Generated Draft • Review Required'), findsOneWidget);
    expect(find.text('Initial Writ Plan'), findsOneWidget);
    expect(find.text('Approve & Execute'), findsOneWidget);
    expect(find.text('Reject'), findsOneWidget);
  });
}
