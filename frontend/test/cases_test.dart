import 'dart:async';

import 'package:case_diary_ai/app/app.dart';
import 'package:case_diary_ai/core/config/app_config.dart';
import 'package:case_diary_ai/core/network/api_client.dart';
import 'package:case_diary_ai/features/auth/data/auth_repository.dart';
import 'package:case_diary_ai/features/auth/data/models/auth_models.dart';
import 'package:case_diary_ai/features/auth/presentation/providers/auth_provider.dart';
import 'package:case_diary_ai/features/cases/data/case_repository.dart';
import 'package:case_diary_ai/features/cases/data/models/case_models.dart';
import 'package:case_diary_ai/features/agents/data/models/agent_models.dart';
import 'package:case_diary_ai/features/cases/presentation/widgets/case_planning_panel.dart';
import 'package:case_diary_ai/features/cases/presentation/providers/cases_provider.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

class _TestAuthRepo implements AuthRepository {
  _TestAuthRepo() : _session = _makeSession();
  final Session _session;
  final _ctrl = StreamController<Session?>.broadcast();

  static Session _makeSession() => Session(
    accessToken: 'test-token',
    tokenType: 'bearer',
    user: User(
      id: '00000000-0000-0000-0000-000000000001',
      appMetadata: const <String, dynamic>{},
      userMetadata: const <String, dynamic>{'full_name': 'Advocate Test'},
      aud: 'authenticated',
      email: 'test@example.com',
      createdAt: '2026-12-20T12:00:00Z',
    ),
  );

  @override
  bool get isConfigured => true;
  @override
  Session? get currentSession => _session;
  @override
  String? get currentAccessToken => _session.accessToken;
  @override
  Stream<Session?> get sessionChanges => _ctrl.stream;
  @override
  Stream<AuthFailure> get authCallbackErrors =>
      const Stream<AuthFailure>.empty();
  @override
  AuthFailure? consumePendingCallbackError() => null;
  @override
  Future<void> resendConfirmationEmail({required String email}) async {}
  @override
  Future<void> bootstrapWorkspace({String? fullName}) async {}
  @override
  Future<AuthenticatedUser> fetchCurrentUser() async => const AuthenticatedUser(
    userId: '00000000-0000-0000-0000-000000000001',
    email: 'test@example.com',
    emailVerified: true,
    onboardingRequired: false,
    profile: UserProfile(
      id: '00000000-0000-0000-0000-000000000001',
      email: 'test@example.com',
      fullName: 'Advocate Test',
      timezone: 'Asia/Karachi',
      locale: 'en',
      onboardingCompleted: true,
      defaultFirmId: '00000000-0000-0000-0000-000000000002',
    ),
    workspaces: [
      WorkspaceSummary(
        id: '00000000-0000-0000-0000-000000000002',
        name: 'Test Workspace',
        slug: 'personal-test',
        workspaceType: 'personal',
        role: 'owner',
        status: 'active',
        isDefault: true,
      ),
    ],
  );
  @override
  Future<String?> refreshAccessToken() async => null;
  @override
  Future<void> signInWithEmail({
    required String email,
    required String password,
  }) async {}
  @override
  Future<void> signOut() async {}
  @override
  Future<SignUpOutcome> signUpWithEmail({
    required String fullName,
    required String email,
    required String password,
  }) => throw UnimplementedError();

  void dispose() => _ctrl.close();
}

class _StubCaseRepo extends CaseRepository {
  _StubCaseRepo() : super(apiClient: ApiClient(config: AppConfig.fromEnvironment()));

  final List<ClientRecord> clients = [
    const ClientRecord(
      id: 'c1',
      firmId: 'f1',
      ownerUserId: 'u1',
      clientType: 'individual',
      fullName: 'Tariq Khan',
      phone: '03001112233',
      isArchived: false,
    ),
  ];
  final List<CaseSummary> cases = [
    const CaseSummary(
      id: 'case-1',
      firmId: 'f1',
      ownerUserId: 'u1',
      primaryClientId: 'c1',
      primaryClientName: 'Tariq Khan',
      caseNumber: 'WP-101/2026',
      title: 'Khan v. Capital Authority',
      caseType: 'constitutional',
      courtName: 'Islamabad High Court',
      status: 'open',
      priority: 'high',
      visibility: 'firm',
    ),
  ];

  @override
  Future<List<ClientRecord>> listClients({
    String? search,
    bool includeArchived = false,
  }) async {
    return clients;
  }

  @override
  Future<List<CaseSummary>> listCases({CaseListFilter? filter}) async {
    if (filter?.status != null) {
      return cases.where((c) => c.status == filter!.status).toList();
    }
    return cases;
  }

  @override
  Future<CaseDetail> getCaseDetail(String caseId) async {
    return CaseDetail(
      summary: cases.first,
      primaryClient: clients.first,
      parties: const [
        CasePartyRecord(
          id: 'p1',
          firmId: 'f1',
          caseId: 'case-1',
          clientId: 'c1',
          partyRole: 'client',
          fullName: 'Tariq Khan',
        ),
      ],
      events: const [
        CaseEventRecord(
          id: 'e1',
          firmId: 'f1',
          caseId: 'case-1',
          eventType: 'filing',
          title: 'Case created',
          visibility: 'firm',
          metadata: <String, dynamic>{},
        ),
      ],
    );
  }
}

void main() {
  test('CaseDetail parses summary, client, parties, and timeline events', () {
    final detail = CaseDetail.fromJson({
      'id': 'case-1',
      'firm_id': 'f1',
      'owner_user_id': 'u1',
      'title': 'Test Matter',
      'case_type': 'civil',
      'status': 'open',
      'priority': 'medium',
      'visibility': 'firm',
      'primary_client': {
        'id': 'c1',
        'firm_id': 'f1',
        'owner_user_id': 'u1',
        'client_type': 'individual',
        'full_name': 'Ali',
        'is_archived': false,
      },
      'parties': [
        {
          'id': 'p1',
          'firm_id': 'f1',
          'case_id': 'case-1',
          'party_role': 'client',
          'full_name': 'Ali',
        },
      ],
      'events': [
        {
          'id': 'e1',
          'firm_id': 'f1',
          'case_id': 'case-1',
          'event_type': 'filing',
          'title': 'Case created',
          'visibility': 'firm',
          'metadata': {'status': 'open'},
        },
      ],
    });

    expect(detail.summary.title, 'Test Matter');
    expect(detail.primaryClient?.fullName, 'Ali');
    expect(detail.parties.length, 1);
    expect(detail.events.first.eventType, 'filing');
  });

  testWidgets('Home navigates to My Cases, Case Details, and Clients', (
    tester,
  ) async {
    final authRepo = _TestAuthRepo();
    addTearDown(authRepo.dispose);
    final caseRepo = _StubCaseRepo();

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(authRepo),
          caseRepositoryProvider.overrideWithValue(caseRepo),
          casePlanningRunsProvider('case-1').overrideWith(
            (ref) async => const <AgentRunRecord>[],
          ),
        ],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('My Cases'), findsOneWidget);
    await tester.ensureVisible(find.text('My Cases'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('My Cases'));
    await tester.pumpAndSettle();

    expect(find.text('Khan v. Capital Authority'), findsOneWidget);
    expect(find.text('WP-101/2026'), findsOneWidget);

    // Filter to Closed -> empty state
    await tester.tap(find.widgetWithText(FilterChip, 'Closed'));
    await tester.pumpAndSettle();
    expect(
      find.text('No cases match your current search or filter.'),
      findsOneWidget,
    );

    // Back to All -> open Case Details
    await tester.tap(find.widgetWithText(FilterChip, 'All'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Khan v. Capital Authority'));
    await tester.pumpAndSettle();

    expect(find.text('Case Details'), findsOneWidget);
    expect(find.text('Case Parties (1)'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Timeline (1)'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('Timeline (1)'), findsOneWidget);
    expect(find.text('Case created'), findsOneWidget);
  });
}
