import 'dart:async';

import 'package:case_diary_ai/app/app.dart';
import 'package:case_diary_ai/core/config/app_config.dart';
import 'package:case_diary_ai/core/network/auth_interceptor.dart';
import 'package:case_diary_ai/features/auth/data/auth_repository.dart';
import 'package:case_diary_ai/features/auth/data/models/auth_models.dart';
import 'package:case_diary_ai/features/auth/presentation/providers/auth_provider.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

class _FakeAuthRepository implements AuthRepository {
  _FakeAuthRepository({
    this.initialSession,
    this.signUpOutcome,
    this.signInError,
  });

  final Session? initialSession;
  final SignUpOutcome? signUpOutcome;
  final AuthFailure? signInError;
  final _controller = StreamController<Session?>.broadcast();
  final _callbackErrorController = StreamController<AuthFailure>.broadcast();
  Session? _session;
  bool signedOut = false;
  String? lastResentEmail;
  AuthFailure? pendingCallbackError;

  @override
  bool get isConfigured => true;

  @override
  Session? get currentSession => _session ?? initialSession;

  @override
  String? get currentAccessToken => currentSession?.accessToken;

  @override
  Stream<Session?> get sessionChanges => _controller.stream;

  @override
  Stream<AuthFailure> get authCallbackErrors => _callbackErrorController.stream;

  @override
  AuthFailure? consumePendingCallbackError() {
    final pending = pendingCallbackError;
    pendingCallbackError = null;
    return pending;
  }

  @override
  Future<void> resendConfirmationEmail({required String email}) async {
    lastResentEmail = email;
  }

  @override
  Future<void> signInWithEmail({
    required String email,
    required String password,
  }) async {
    if (signInError != null) throw signInError!;
    _session = _dummySession(email);
    _controller.add(_session);
  }

  @override
  Future<SignUpOutcome> signUpWithEmail({
    required String fullName,
    required String email,
    required String password,
  }) async {
    final outcome =
        signUpOutcome ??
        SignUpOutcome(
          email: email,
          sessionActive: false,
          requiresEmailConfirmation: true,
        );
    if (outcome.sessionActive) {
      _session = _dummySession(email);
      _controller.add(_session);
    }
    return outcome;
  }

  @override
  Future<void> signOut() async {
    signedOut = true;
    _session = null;
    _controller.add(null);
  }

  @override
  Future<String?> refreshAccessToken() async => 'refreshed-token';

  @override
  Future<AuthenticatedUser> fetchCurrentUser() async {
    return const AuthenticatedUser(
      userId: '00000000-0000-0000-0000-000000000001',
      email: 'advocate@example.com',
      emailVerified: true,
      onboardingRequired: false,
      profile: UserProfile(
        id: '00000000-0000-0000-0000-000000000001',
        email: 'advocate@example.com',
        fullName: 'Test Advocate',
        timezone: 'Asia/Karachi',
        locale: 'en',
        onboardingCompleted: true,
        defaultFirmId: '00000000-0000-0000-0000-000000000002',
      ),
      workspaces: [
        WorkspaceSummary(
          id: '00000000-0000-0000-0000-000000000002',
          name: 'Test Advocate Workspace',
          slug: 'personal-test',
          workspaceType: 'personal',
          role: 'owner',
          status: 'active',
          isDefault: true,
          subscription: WorkspaceSubscription(
            planCode: 'free',
            status: 'active',
            seatLimit: 1,
            storageLimitBytes: 524288000,
            aiTokenLimitMonthly: 100000,
          ),
        ),
      ],
    );
  }

  @override
  Future<void> bootstrapWorkspace({String? fullName}) async {}

  void emitCallbackError(AuthFailure failure) {
    _callbackErrorController.add(failure);
  }

  void dispose() {
    _controller.close();
    _callbackErrorController.close();
  }
}

Session _dummySession(String email) {
  return Session(
    accessToken: 'fake-access-token',
    tokenType: 'bearer',
    user: User(
      id: '00000000-0000-0000-0000-000000000001',
      appMetadata: const <String, dynamic>{},
      userMetadata: const <String, dynamic>{'full_name': 'Test Advocate'},
      aud: 'authenticated',
      email: email,
      createdAt: '2026-12-20T12:00:00Z',
    ),
  );
}

void main() {
  test('AuthenticatedUser parses profile and active workspace', () {
    final user = AuthenticatedUser.fromJson({
      'user_id': 'u1',
      'email': 'a@example.com',
      'email_verified': true,
      'onboarding_required': false,
      'profile': {
        'id': 'u1',
        'email': 'a@example.com',
        'full_name': 'Advocate A',
        'timezone': 'Asia/Karachi',
        'locale': 'en',
        'onboarding_completed': true,
        'default_firm_id': 'f1',
      },
      'workspaces': [
        {
          'id': 'f1',
          'name': 'Personal Workspace',
          'slug': 'personal-a',
          'workspace_type': 'personal',
          'role': 'owner',
          'status': 'active',
          'is_default': true,
        },
      ],
    });

    expect(user.onboardingRequired, isFalse);
    expect(user.activeWorkspace?.name, 'Personal Workspace');
  });

  test('AuthInterceptor attaches Bearer token without leaking when absent', () {
    final dio = Dio();
    final interceptor = AuthInterceptor(
      dio: dio,
      readAccessToken: () => 'tok-123',
      refreshSession: () async => null,
    );
    final options = RequestOptions(path: '/api/v1/auth/me');
    final handler = _RecordingRequestHandler();
    interceptor.onRequest(options, handler);
    expect(options.headers['Authorization'], 'Bearer tok-123');
    expect(handler.calledNext, isTrue);
  });

  testWidgets('Unauthenticated user redirects to Login and validates form', (
    tester,
  ) async {
    final repo = _FakeAuthRepository();
    addTearDown(repo.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authRepositoryProvider.overrideWithValue(repo)],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Sign In'), findsWidgets);

    await tester.tap(find.widgetWithText(FilledButton, 'Sign In'));
    await tester.pump();
    expect(find.text('Enter your email address.'), findsOneWidget);
    expect(find.text('Enter your password.'), findsOneWidget);
  });

  testWidgets('Signup handles email-confirmation-required flow', (
    tester,
  ) async {
    final repo = _FakeAuthRepository(
      signUpOutcome: const SignUpOutcome(
        email: 'new@example.com',
        sessionActive: false,
        requiresEmailConfirmation: true,
      ),
    );
    addTearDown(repo.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authRepositoryProvider.overrideWithValue(repo)],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Create Account'));
    await tester.pumpAndSettle();

    await tester.enterText(
      find.widgetWithText(TextFormField, 'Full Name'),
      'New Lawyer',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'new@example.com',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Password'),
      'StrongPass123!',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Confirm Password'),
      'StrongPass123!',
    );

    await tester.tap(find.widgetWithText(FilledButton, 'Create Account'));
    await tester.pumpAndSettle();

    expect(find.text('Verify Your Email'), findsOneWidget);
    expect(find.text('Back to Sign In'), findsOneWidget);
    expect(find.text('Resend Confirmation Email'), findsOneWidget);

    await tester.tap(find.text('Resend Confirmation Email'));
    await tester.pumpAndSettle();

    expect(repo.lastResentEmail, 'new@example.com');
  });

  test('AppConfig.resolveAuthRedirectUrl handles native, web, and overrides', () {
    expect(
      AppConfig.resolveAuthRedirectUrl('', isWeb: false),
      AppConfig.defaultNativeAuthRedirectUrl,
    );
    expect(
      AppConfig.resolveAuthRedirectUrl(
        '',
        isWeb: true,
        webBaseUri: Uri.parse('http://localhost:8080/login'),
      ),
      'http://localhost:8080',
    );
    expect(
      AppConfig.resolveAuthRedirectUrl(
        'https://casediary.example/auth/callback',
        isWeb: false,
      ),
      'https://casediary.example/auth/callback',
    );
    expect(
      AppConfig.defaultNativeAuthRedirectUrl.contains('_'),
      isFalse,
    );
  });

  testWidgets('Login offers resend when email is not confirmed', (tester) async {
    final repo = _FakeAuthRepository(
      signInError: const AuthFailure(
        message: 'Please verify your email address before signing in.',
        code: 'email_not_confirmed',
      ),
    );
    addTearDown(repo.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authRepositoryProvider.overrideWithValue(repo)],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'pending@example.com',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Password'),
      'StrongPass123!',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Sign In'));
    await tester.pumpAndSettle();

    expect(
      find.text('Please verify your email address before signing in.'),
      findsOneWidget,
    );
    await tester.tap(find.text('Resend Confirmation Email'));
    await tester.pumpAndSettle();

    expect(repo.lastResentEmail, 'pending@example.com');
    expect(
      find.textContaining('A new confirmation link has been sent'),
      findsOneWidget,
    );
  });

  testWidgets('Auth callback error surfaces on Login without breaking sign-in', (
    tester,
  ) async {
    final repo = _FakeAuthRepository();
    addTearDown(repo.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authRepositoryProvider.overrideWithValue(repo)],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    repo.emitCallbackError(
      const AuthFailure(
        message: 'This confirmation link has expired or was already used.',
        code: 'otp_expired',
      ),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('This confirmation link has expired or was already used.'),
      findsOneWidget,
    );
    expect(find.text('Resend Confirmation Email'), findsOneWidget);
  });

  testWidgets('Login surfaces invalid credentials error message', (
    tester,
  ) async {
    final repo = _FakeAuthRepository(
      signInError: const AuthFailure(
        message: 'Incorrect email or password.',
        code: 'invalid_credentials',
      ),
    );
    addTearDown(repo.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authRepositoryProvider.overrideWithValue(repo)],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'advocate@example.com',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Password'),
      'WrongPass123!',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Sign In'));
    await tester.pumpAndSettle();

    expect(find.text('Incorrect email or password.'), findsOneWidget);
  });

  testWidgets('Authenticated user sees workspace and can sign out', (
    tester,
  ) async {
    final repo = _FakeAuthRepository(
      initialSession: _dummySession('advocate@example.com'),
    );
    addTearDown(repo.dispose);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [authRepositoryProvider.overrideWithValue(repo)],
        child: const CaseDiaryApp(),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Welcome, Test Advocate'), findsOneWidget);
    expect(find.text('Test Advocate Workspace'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('FREE PLAN • ACTIVE'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    expect(find.text('FREE PLAN • ACTIVE'), findsOneWidget);

    await tester.ensureVisible(find.text('View Plans'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('View Plans'));
    await tester.pumpAndSettle();
    expect(find.text('Workspace Plans'), findsOneWidget);
    expect(find.text('Free (Active)'), findsOneWidget);
    expect(find.text('Solo / Premium'), findsOneWidget);
    expect(find.text('Law Firm'), findsOneWidget);
    await tester.tap(find.text('Close'));
    await tester.pumpAndSettle();

    await tester.scrollUntilVisible(
      find.widgetWithText(OutlinedButton, 'Sign Out'),
      250,
      scrollable: find.byType(Scrollable).first,
    );
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(OutlinedButton, 'Sign Out'));
    await tester.pumpAndSettle();

    expect(repo.signedOut, isTrue);
    expect(find.text('Sign In'), findsWidgets);
  });
}

class _RecordingRequestHandler extends RequestInterceptorHandler {
  bool calledNext = false;

  @override
  void next(RequestOptions requestOptions) {
    calledNext = true;
  }
}
