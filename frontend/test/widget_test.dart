import 'package:case_diary_ai/app/app.dart';
import 'package:case_diary_ai/features/auth/data/auth_repository.dart';
import 'package:case_diary_ai/features/auth/data/models/auth_models.dart';
import 'package:case_diary_ai/features/auth/presentation/providers/auth_provider.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

class _UnauthenticatedAuthRepository implements AuthRepository {
  @override
  bool get isConfigured => false;

  @override
  Session? get currentSession => null;

  @override
  String? get currentAccessToken => null;

  @override
  Stream<Session?> get sessionChanges => const Stream<Session?>.empty();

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
  Future<AuthenticatedUser> fetchCurrentUser() =>
      throw UnimplementedError('Not authenticated');

  @override
  Future<String?> refreshAccessToken() async => null;

  @override
  Future<void> signInWithEmail({
    required String email,
    required String password,
  }) => throw UnimplementedError();

  @override
  Future<void> signOut() async {}

  @override
  Future<SignUpOutcome> signUpWithEmail({
    required String fullName,
    required String email,
    required String password,
  }) => throw UnimplementedError();
}

void main() {
  testWidgets(
    'Unauthenticated launch shows clean Lawora login without dev diagnostics',
    (tester) async {
      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authRepositoryProvider.overrideWithValue(
              _UnauthenticatedAuthRepository(),
            ),
          ],
          child: const CaseDiaryApp(),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Lawora'), findsOneWidget);
      expect(find.text('Check System Status'), findsNothing);
      expect(find.text('DEVELOPMENT'), findsNothing);
    },
  );
}
