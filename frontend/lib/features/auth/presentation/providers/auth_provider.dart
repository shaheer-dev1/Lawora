import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import '../../../../core/errors/api_exception.dart';
import '../../../../shared/providers/core_providers.dart';
import '../../data/auth_repository.dart';
import '../../data/models/auth_models.dart';

final authRepositoryProvider = Provider<AuthRepository>((ref) {
  final config = ref.watch(appConfigProvider);
  final supabaseClient = ref.watch(supabaseClientProvider);
  final apiClient = ref.watch(apiClientProvider);
  final repo = SupabaseAuthRepository(
    supabaseClient: supabaseClient,
    apiClient: apiClient,
    emailRedirectTo: config.authRedirectUrl,
  );
  ref.onDispose(repo.dispose);
  return repo;
});

/// Streams Supabase Auth session changes (restored session, login, refresh, logout).
final authSessionProvider = StreamProvider<Session?>((ref) async* {
  final repo = ref.watch(authRepositoryProvider);
  yield repo.currentSession;
  yield* repo.sessionChanges;
});

/// Convenience boolean used by GoRouter redirects.
final isAuthenticatedProvider = Provider<bool>((ref) {
  final sessionAsync = ref.watch(authSessionProvider);
  if (sessionAsync.hasValue) {
    return sessionAsync.value != null;
  }
  return ref.watch(authRepositoryProvider).currentSession != null;
});

/// Notifier adapter allowing GoRouter to refresh redirects when auth changes.
final authRouterListenableProvider = Provider<ChangeNotifier>((ref) {
  final notifier = _AuthRouterNotifier();
  ref.listen<bool>(isAuthenticatedProvider, (previous, next) {
    if (previous != next) {
      notifier.notify();
    }
  });
  ref.onDispose(notifier.dispose);
  return notifier;
});

class _AuthRouterNotifier extends ChangeNotifier {
  void notify() => notifyListeners();
}

/// Fetches the authenticated user's profile & workspaces from FastAPI
/// (auto-invoking idempotent bootstrap if `onboarding_required` is true).
class CurrentUserProfileNotifier extends AsyncNotifier<AuthenticatedUser?> {
  @override
  Future<AuthenticatedUser?> build() async {
    final isAuthenticated = ref.watch(isAuthenticatedProvider);
    if (!isAuthenticated) {
      return null;
    }
    final repo = ref.watch(authRepositoryProvider);
    final user = await repo.fetchCurrentUser();
    if (user.onboardingRequired) {
      await repo.bootstrapWorkspace();
      return repo.fetchCurrentUser();
    }
    return user;
  }

  Future<void> reload() async {
    state = const AsyncLoading();
    state = await AsyncValue.guard(() async {
      final isAuthenticated = ref.read(isAuthenticatedProvider);
      if (!isAuthenticated) return null;
      final repo = ref.read(authRepositoryProvider);
      final user = await repo.fetchCurrentUser();
      if (user.onboardingRequired) {
        await repo.bootstrapWorkspace();
        return repo.fetchCurrentUser();
      }
      return user;
    });
  }
}

final currentUserProfileProvider =
    AsyncNotifierProvider<CurrentUserProfileNotifier, AuthenticatedUser?>(
      CurrentUserProfileNotifier.new,
    );

@immutable
class AuthActionState {
  const AuthActionState({
    this.isLoading = false,
    this.errorMessage,
    this.errorCode,
    this.infoMessage,
  });

  final bool isLoading;
  final String? errorMessage;
  final String? errorCode;
  final String? infoMessage;

  bool get canResendConfirmation =>
      errorCode == 'email_not_confirmed' ||
      errorCode == 'otp_expired' ||
      errorCode == 'callback_verifier_missing';
}

class AuthActionNotifier extends Notifier<AuthActionState> {
  @override
  AuthActionState build() {
    final repo = ref.watch(authRepositoryProvider);
    final sub = repo.authCallbackErrors.listen((failure) {
      state = AuthActionState(
        errorMessage: failure.message,
        errorCode: failure.code,
      );
    });
    ref.onDispose(sub.cancel);
    final pending = repo.consumePendingCallbackError();
    if (pending != null) {
      return AuthActionState(
        errorMessage: pending.message,
        errorCode: pending.code,
      );
    }
    return const AuthActionState();
  }

  void clearMessages() {
    state = const AuthActionState();
  }

  Future<bool> signIn({
    required String email,
    required String password,
  }) async {
    state = const AuthActionState(isLoading: true);
    final repo = ref.read(authRepositoryProvider);
    try {
      await repo.signInWithEmail(email: email, password: password);
      ref.invalidate(currentUserProfileProvider);
      state = const AuthActionState();
      return true;
    } on AuthFailure catch (error) {
      state = AuthActionState(
        errorMessage: error.message,
        errorCode: error.code,
      );
      return false;
    } on ApiException catch (error) {
      state = AuthActionState(
        errorMessage: error.message,
        errorCode: error.code,
      );
      return false;
    }
  }

  Future<SignUpOutcome?> signUp({
    required String fullName,
    required String email,
    required String password,
  }) async {
    state = const AuthActionState(isLoading: true);
    final repo = ref.read(authRepositoryProvider);
    try {
      final outcome = await repo.signUpWithEmail(
        fullName: fullName,
        email: email,
        password: password,
      );
      if (outcome.sessionActive) {
        try {
          await repo.bootstrapWorkspace(fullName: fullName);
        } catch (_) {
          // Profile loader will retry idempotent bootstrap automatically on Home.
        }
        ref.invalidate(currentUserProfileProvider);
        state = const AuthActionState();
      } else {
        state = AuthActionState(
          infoMessage:
              'Account created for ${outcome.email}. Please check your inbox and verify your email before signing in.',
        );
      }
      return outcome;
    } on AuthFailure catch (error) {
      state = AuthActionState(
        errorMessage: error.message,
        errorCode: error.code,
      );
      return null;
    }
  }

  Future<bool> resendConfirmationEmail({required String email}) async {
    final normalized = email.trim().toLowerCase();
    state = const AuthActionState(isLoading: true);
    final repo = ref.read(authRepositoryProvider);
    try {
      await repo.resendConfirmationEmail(email: normalized);
      state = AuthActionState(
        infoMessage:
            'A new confirmation link has been sent to $normalized. Check your inbox (and spam folder).',
      );
      return true;
    } on AuthFailure catch (error) {
      state = AuthActionState(
        errorMessage: error.message,
        errorCode: error.code,
      );
      return false;
    }
  }

  Future<bool> signOut() async {
    state = const AuthActionState(isLoading: true);
    final repo = ref.read(authRepositoryProvider);
    try {
      await repo.signOut();
      ref.invalidate(currentUserProfileProvider);
      state = const AuthActionState();
      return true;
    } on AuthFailure catch (error) {
      state = AuthActionState(
        errorMessage: error.message,
        errorCode: error.code,
      );
      return false;
    }
  }
}

final authActionProvider =
    NotifierProvider<AuthActionNotifier, AuthActionState>(
      AuthActionNotifier.new,
    );
