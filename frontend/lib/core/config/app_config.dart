import 'package:flutter/foundation.dart';

import 'env_config.dart';

/// Centralized, immutable runtime configuration for the Flutter app.
@immutable
class AppConfig {
  static const String defaultNativeAuthRedirectUrl =
      'com.casediaryai.app://login-callback';

  const AppConfig({
    required this.appName,
    required this.environment,
    required this.apiBaseUrl,
    required this.apiV1Prefix,
    required this.connectTimeout,
    required this.receiveTimeout,
    required this.sendTimeout,
    required this.enableNetworkLogs,
    required this.supabaseUrl,
    required this.supabaseAnonKey,
    this.authRedirectUrl,
  });

  factory AppConfig.fromEnvironment() {
    return AppConfig(
      appName: EnvConfig.appName.trim().isEmpty
          ? 'Lawora'
          : EnvConfig.appName.trim(),
      environment: EnvConfig.appEnv.trim().isEmpty
          ? 'development'
          : EnvConfig.appEnv.trim().toLowerCase(),
      apiBaseUrl: _resolveBaseUrl(EnvConfig.apiBaseUrl),
      apiV1Prefix: _normalizePrefix(EnvConfig.apiV1Prefix),
      // Accommodates cloud cold starts (e.g., Render free tier wake-up ~30-50s).
      connectTimeout: const Duration(seconds: 20),
      receiveTimeout: const Duration(seconds: 60),
      sendTimeout: const Duration(seconds: 30),
      enableNetworkLogs: EnvConfig.enableNetworkLogs,
      supabaseUrl: EnvConfig.supabaseUrl.trim(),
      supabaseAnonKey: EnvConfig.supabaseAnonKey.trim(),
      authRedirectUrl: resolveAuthRedirectUrl(
        EnvConfig.authRedirectUrl,
        isWeb: kIsWeb,
        webBaseUri: Uri.base,
      ),
    );
  }

  final String appName;
  final String environment;
  final String apiBaseUrl;
  final String apiV1Prefix;
  final Duration connectTimeout;
  final Duration receiveTimeout;
  final Duration sendTimeout;
  final bool enableNetworkLogs;
  final String supabaseUrl;
  final String supabaseAnonKey;
  final String? authRedirectUrl;

  bool get isDevelopment => environment == 'development';

  bool get isSupabaseConfigured =>
      supabaseUrl.isNotEmpty && supabaseAnonKey.isNotEmpty;

  String get apiV1BaseUrl => '$apiBaseUrl$apiV1Prefix';

  static String? resolveAuthRedirectUrl(
    String rawRedirectUrl, {
    required bool isWeb,
    Uri? webBaseUri,
  }) {
    final trimmed = rawRedirectUrl.trim();
    if (trimmed.isNotEmpty) {
      return trimmed;
    }
    if (!isWeb) {
      return defaultNativeAuthRedirectUrl;
    }
    if (webBaseUri != null &&
        (webBaseUri.scheme == 'http' || webBaseUri.scheme == 'https')) {
      return webBaseUri.origin;
    }
    return null;
  }

  static String _resolveBaseUrl(String rawUrl) {
    final trimmed = rawUrl.trim();
    if (trimmed.isNotEmpty) {
      return trimmed.endsWith('/')
          ? trimmed.substring(0, trimmed.length - 1)
          : trimmed;
    }
    // Android emulator reaches host machine localhost via 10.0.2.2.
    // Web, iOS simulator, and desktop targets can reach localhost directly.
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://127.0.0.1:8000';
  }

  static String _normalizePrefix(String rawPrefix) {
    var cleaned = rawPrefix.trim();
    if (cleaned.isEmpty) {
      return '/api/v1';
    }
    if (!cleaned.startsWith('/')) {
      cleaned = '/$cleaned';
    }
    if (cleaned.length > 1 && cleaned.endsWith('/')) {
      cleaned = cleaned.substring(0, cleaned.length - 1);
    }
    return cleaned;
  }
}
