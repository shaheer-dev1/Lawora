import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import '../../core/config/app_config.dart';
import '../../core/network/api_client.dart';

final appConfigProvider = Provider<AppConfig>((ref) {
  return AppConfig.fromEnvironment();
});

/// Overridden in `main.dart` when `SUPABASE_URL` and `SUPABASE_ANON_KEY` are
/// supplied via `--dart-define` / `--dart-define-from-file`.
final supabaseClientProvider = Provider<SupabaseClient?>((ref) {
  return null;
});

final apiClientProvider = Provider<ApiClient>((ref) {
  final config = ref.watch(appConfigProvider);
  final supabaseClient = ref.watch(supabaseClientProvider);
  final client = ApiClient(
    config: config,
    readAccessToken: supabaseClient == null
        ? null
        : () => supabaseClient.auth.currentSession?.accessToken,
    refreshSession: supabaseClient == null
        ? null
        : () async {
            final current = supabaseClient.auth.currentSession;
            if (current == null) return null;
            try {
              final refreshed = await supabaseClient.auth.refreshSession();
              return refreshed.session?.accessToken;
            } catch (_) {
              return null;
            }
          },
  );
  ref.onDispose(client.close);
  return client;
});
