import 'dart:async';

import 'package:dio/dio.dart';

typedef AccessTokenReader = String? Function();
typedef SessionRefresher = Future<String?> Function();

/// Injects the Supabase Bearer access token and performs a single-flight
/// refresh + retry on `401 Unauthorized` responses. Never logs token values.
class AuthInterceptor extends Interceptor {
  AuthInterceptor({
    required this._dio,
    required this._readAccessToken,
    required this._refreshSession,
  });

  static const String _retriedFlag = '_auth_refresh_retried';

  final Dio _dio;
  final AccessTokenReader _readAccessToken;
  final SessionRefresher _refreshSession;
  Future<String?>? _ongoingRefresh;

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    final token = _readAccessToken();
    if (token != null &&
        token.isNotEmpty &&
        !options.headers.containsKey('Authorization')) {
      options.headers['Authorization'] = 'Bearer $token';
    }
    handler.next(options);
  }

  @override
  Future<void> onError(
    DioException err,
    ErrorInterceptorHandler handler,
  ) async {
    final statusCode = err.response?.statusCode;
    final options = err.requestOptions;
    final alreadyRetried = options.extra[_retriedFlag] == true;
    final hadAuthHeader = options.headers.containsKey('Authorization');

    if (statusCode != 401 || alreadyRetried || !hadAuthHeader) {
      handler.next(err);
      return;
    }

    try {
      final refreshedToken = await _singleFlightRefresh();
      if (refreshedToken == null || refreshedToken.isEmpty) {
        handler.next(err);
        return;
      }

      options.extra[_retriedFlag] = true;
      options.headers['Authorization'] = 'Bearer $refreshedToken';
      final retryResponse = await _dio.fetch<dynamic>(options);
      handler.resolve(retryResponse);
    } on DioException catch (retryError) {
      handler.next(retryError);
    } catch (_) {
      handler.next(err);
    }
  }

  Future<String?> _singleFlightRefresh() {
    final active = _ongoingRefresh;
    if (active != null) {
      return active;
    }
    final future = _refreshSession().whenComplete(() {
      _ongoingRefresh = null;
    });
    _ongoingRefresh = future;
    return future;
  }
}
