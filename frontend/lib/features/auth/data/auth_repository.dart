import 'dart:async';

import 'package:supabase_flutter/supabase_flutter.dart';

import '../../../core/constants/api_endpoints.dart';
import '../../../core/errors/api_exception.dart';
import '../../../core/network/api_client.dart';
import 'models/auth_models.dart';

/// Contract wrapping Supabase Auth and authenticated FastAPI bootstrap/profile calls.
abstract class AuthRepository {
  bool get isConfigured;

  Stream<Session?> get sessionChanges;

  Stream<AuthFailure> get authCallbackErrors;

  AuthFailure? consumePendingCallbackError();

  Session? get currentSession;

  String? get currentAccessToken;

  Future<void> signInWithEmail({
    required String email,
    required String password,
  });

  Future<SignUpOutcome> signUpWithEmail({
    required String fullName,
    required String email,
    required String password,
  });

  Future<void> resendConfirmationEmail({required String email});

  Future<void> signOut();

  Future<String?> refreshAccessToken();

  Future<AuthenticatedUser> fetchCurrentUser();

  Future<void> bootstrapWorkspace({String? fullName});
}

class SupabaseAuthRepository implements AuthRepository {
  SupabaseAuthRepository({
    required SupabaseClient? supabaseClient,
    required this._apiClient,
    String? emailRedirectTo,
  }) : _client = supabaseClient,
       _emailRedirectTo =
           (emailRedirectTo != null && emailRedirectTo.trim().isNotEmpty)
           ? emailRedirectTo.trim()
           : null;

  final SupabaseClient? _client;
  final ApiClient _apiClient;
  final String? _emailRedirectTo;
  final StreamController<AuthFailure> _callbackErrorController =
      StreamController<AuthFailure>.broadcast();
  AuthFailure? _pendingCallbackError;

  @override
  bool get isConfigured => _client != null;

  @override
  Stream<Session?> get sessionChanges {
    final client = _client;
    if (client == null) {
      return Stream<Session?>.value(null);
    }
    return client.auth.onAuthStateChange
        .map((event) => event.session)
        .transform(
          StreamTransformer<Session?, Session?>.fromHandlers(
            handleData: (session, sink) => sink.add(session),
            handleError: (error, stackTrace, sink) {
              // Deep-link / token refresh errors arrive on onAuthStateChange
              // via notifyException(). Swallow them from the session stream so
              // authSessionProvider never enters a terminal error state, and
              // forward a friendly message to the auth UI instead.
              final failure = _mapCallbackError(error);
              if (_callbackErrorController.hasListener) {
                _callbackErrorController.add(failure);
              } else {
                _pendingCallbackError = failure;
              }
            },
          ),
        );
  }

  @override
  Stream<AuthFailure> get authCallbackErrors => _callbackErrorController.stream;

  @override
  AuthFailure? consumePendingCallbackError() {
    final pending = _pendingCallbackError;
    _pendingCallbackError = null;
    return pending;
  }

  void dispose() {
    if (!_callbackErrorController.isClosed) {
      unawaited(_callbackErrorController.close());
    }
  }

  @override
  Session? get currentSession => _client?.auth.currentSession;

  @override
  String? get currentAccessToken => _client?.auth.currentSession?.accessToken;

  @override
  Future<void> signInWithEmail({
    required String email,
    required String password,
  }) async {
    final client = _requireClient();
    try {
      final response = await client.auth.signInWithPassword(
        email: email.trim().toLowerCase(),
        password: password,
      );
      if (response.session == null) {
        throw const AuthFailure(
          message: 'Sign-in did not return an active session.',
          code: 'missing_session',
        );
      }
    } on AuthException catch (error) {
      throw _mapAuthException(error);
    } on AuthFailure {
      rethrow;
    } catch (_) {
      throw const AuthFailure(
        message: 'Unable to reach the authentication service. Check your connection and try again.',
        code: 'network_error',
      );
    }
  }

  @override
  Future<SignUpOutcome> signUpWithEmail({
    required String fullName,
    required String email,
    required String password,
  }) async {
    final client = _requireClient();
    final normalizedEmail = email.trim().toLowerCase();
    final trimmedName = fullName.trim();
    try {
      final response = await client.auth.signUp(
        email: normalizedEmail,
        password: password,
        emailRedirectTo: _emailRedirectTo,
        data: <String, dynamic>{'full_name': trimmedName},
      );
      final user = response.user;
      if (user == null) {
        throw const AuthFailure(
          message: 'Account creation could not be completed. Please try again.',
          code: 'signup_failed',
        );
      }

      // Supabase returns empty identities for obfuscated duplicate-email signups
      // when email confirmations are enabled.
      final identities = user.identities;
      if (response.session == null && identities != null && identities.isEmpty) {
        throw const AuthFailure(
          message: 'An account with this email already exists. Please sign in instead.',
          code: 'email_already_registered',
        );
      }

      final hasSession = response.session != null;
      return SignUpOutcome(
        email: normalizedEmail,
        sessionActive: hasSession,
        requiresEmailConfirmation: !hasSession,
      );
    } on AuthException catch (error) {
      throw _mapAuthException(error);
    } on AuthFailure {
      rethrow;
    } catch (_) {
      throw const AuthFailure(
        message: 'Unable to reach the authentication service. Check your connection and try again.',
        code: 'network_error',
      );
    }
  }

  @override
  Future<void> resendConfirmationEmail({required String email}) async {
    final client = _requireClient();
    final normalizedEmail = email.trim().toLowerCase();
    try {
      await client.auth.resend(
        type: OtpType.signup,
        email: normalizedEmail,
        emailRedirectTo: _emailRedirectTo,
      );
    } on AuthException catch (error) {
      throw _mapAuthException(error);
    } on AuthFailure {
      rethrow;
    } catch (_) {
      throw const AuthFailure(
        message:
            'Unable to reach the authentication service. Check your connection and try again.',
        code: 'network_error',
      );
    }
  }

  @override
  Future<void> signOut() async {
    final client = _client;
    if (client == null) return;
    try {
      await client.auth.signOut();
    } on AuthException catch (error) {
      throw _mapAuthException(error);
    } catch (_) {
      throw const AuthFailure(
        message: 'Failed to sign out cleanly. Check your connection and try again.',
        code: 'signout_failed',
      );
    }
  }

  @override
  Future<String?> refreshAccessToken() async {
    final client = _client;
    if (client == null || client.auth.currentSession == null) {
      return null;
    }
    try {
      final response = await client.auth.refreshSession();
      return response.session?.accessToken;
    } catch (_) {
      return null;
    }
  }

  @override
  Future<AuthenticatedUser> fetchCurrentUser() async {
    final prefix = _apiClient.config.apiV1Prefix;
    final response = await _apiClient.getJson(ApiEndpoints.authMe(prefix));
    return AuthenticatedUser.fromJson(response.data);
  }

  @override
  Future<void> bootstrapWorkspace({String? fullName}) async {
    final prefix = _apiClient.config.apiV1Prefix;
    final payload = <String, dynamic>{};
    if (fullName != null && fullName.trim().isNotEmpty) {
      payload['full_name'] = fullName.trim();
    }
    try {
      await _apiClient.postJson(
        ApiEndpoints.workspacesBootstrap(prefix),
        data: payload.isEmpty ? null : payload,
      );
    } on ApiException {
      rethrow;
    }
  }

  SupabaseClient _requireClient() {
    final client = _client;
    if (client == null) {
      throw const AuthFailure(
        message:
            'Authentication service is temporarily unavailable. Please try again later.',
        code: 'supabase_not_configured',
      );
    }
    return client;
  }

  static AuthFailure _mapCallbackError(Object error) {
    if (error is AuthException) {
      final msg = error.message.toLowerCase();
      if (msg.contains('code verifier')) {
        return const AuthFailure(
          message:
              'Email link opened without a matching sign-up session (for example, after reinstalling or on another device). If your email is verified, sign in below; otherwise resend the confirmation email.',
          code: 'callback_verifier_missing',
        );
      }
      if (msg.contains('expired') ||
          msg.contains('invalid') && msg.contains('link') ||
          error.statusCode == 'otp_expired' ||
          error.code == 'otp_expired') {
        return const AuthFailure(
          message:
              'This confirmation link has expired or was already used. Try signing in, or tap Resend Confirmation Email below.',
          code: 'otp_expired',
        );
      }
      return _mapAuthException(error);
    }
    return const AuthFailure(
      message:
          'Unable to complete sign-in from the email link. Please try signing in with your email and password.',
      code: 'callback_error',
    );
  }

  static AuthFailure _mapAuthException(AuthException error) {
    final msg = error.message.toLowerCase();
    if (msg.contains('invalid login credentials') ||
        msg.contains('invalid credentials')) {
      return const AuthFailure(
        message: 'Incorrect email or password.',
        code: 'invalid_credentials',
      );
    }
    if (msg.contains('email not confirmed')) {
      return const AuthFailure(
        message: 'Please verify your email address before signing in.',
        code: 'email_not_confirmed',
      );
    }
    if (msg.contains('already registered') ||
        msg.contains('already exists') ||
        msg.contains('user already')) {
      return const AuthFailure(
        message: 'An account with this email already exists. Please sign in instead.',
        code: 'email_already_registered',
      );
    }
    if (msg.contains('password')) {
      return AuthFailure(
        message: error.message,
        code: 'weak_password',
      );
    }
    if (msg.contains('rate limit') || error.statusCode == '429') {
      return const AuthFailure(
        message: 'Too many attempts. Please wait a moment and try again.',
        code: 'rate_limited',
      );
    }
    if (msg.contains('expired') || msg.contains('refresh token')) {
      return const AuthFailure(
        message: 'Your session has expired. Please sign in again.',
        code: 'session_expired',
      );
    }
    return AuthFailure(
      message: error.message.isNotEmpty
          ? error.message
          : 'Authentication request failed.',
      code: error.code ?? 'auth_error',
    );
  }
}
