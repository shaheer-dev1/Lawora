import 'package:flutter/foundation.dart';

/// Compile-time environment variables supplied via `--dart-define` or
/// `--dart-define-from-file=config/dev.env`.
///
/// Only public client configuration belongs here. Never pass backend secrets
/// (such as `SUPABASE_SERVICE_ROLE_KEY`, `DATABASE_URL`, or `GEMINI_API_KEY`)
/// into Flutter builds.
abstract final class EnvConfig {
  static const String appName = String.fromEnvironment(
    'APP_NAME',
    defaultValue: 'Lawora',
  );

  static const String appEnv = String.fromEnvironment(
    'APP_ENV',
    defaultValue: 'development',
  );

  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: '',
  );

  static const String apiV1Prefix = String.fromEnvironment(
    'API_V1_PREFIX',
    defaultValue: '/api/v1',
  );

  static const bool enableNetworkLogs = bool.fromEnvironment(
    'ENABLE_NETWORK_LOGS',
    defaultValue: kDebugMode,
  );

  // Reserved for Phase 2 Supabase client integration (publishable/anon key only).
  static const String supabaseUrl = String.fromEnvironment(
    'SUPABASE_URL',
    defaultValue: '',
  );

  static const String supabaseAnonKey = String.fromEnvironment(
    'SUPABASE_ANON_KEY',
    defaultValue: '',
  );

  // Optional override for Supabase email confirmation / auth redirect URL.
  // When empty, AppConfig uses `com.casediaryai.app://login-callback` on native
  // platforms and the current HTTP(S) origin on Web.
  static const String authRedirectUrl = String.fromEnvironment(
    'AUTH_REDIRECT_URL',
    defaultValue: '',
  );
}
