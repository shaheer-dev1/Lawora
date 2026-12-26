import 'dart:developer' as developer;

import 'package:dio/dio.dart';

/// Development-friendly HTTP logger that omits sensitive headers and payloads.
class RedactingLoggingInterceptor extends Interceptor {
  static const _startedAtKey = '_request_started_at_ms';
  static const _sensitiveHeaderParts = [
    'authorization',
    'cookie',
    'x-api-key',
    'apikey',
    'proxy-authorization',
  ];

  @override
  void onRequest(RequestOptions options, RequestInterceptorHandler handler) {
    options.extra[_startedAtKey] = DateTime.now().millisecondsSinceEpoch;
    final headerKeys = options.headers.keys
        .map((key) => _isSensitiveHeader(key) ? '$key=[REDACTED]' : key)
        .join(', ');
    developer.log(
      '--> ${options.method} ${options.uri.path}'
      '${headerKeys.isNotEmpty ? ' (headers: $headerKeys)' : ''}',
      name: 'CaseDiary.HTTP',
    );
    handler.next(options);
  }

  @override
  void onResponse(
    Response<dynamic> response,
    ResponseInterceptorHandler handler,
  ) {
    final elapsed = _elapsedMs(response.requestOptions);
    final requestId = response.headers.value('x-request-id');
    developer.log(
      '<-- ${response.statusCode} ${response.requestOptions.method} '
      '${response.requestOptions.uri.path} (${elapsed}ms)'
      '${requestId != null ? ' [req:$requestId]' : ''}',
      name: 'CaseDiary.HTTP',
    );
    handler.next(response);
  }

  @override
  void onError(DioException err, ErrorInterceptorHandler handler) {
    final elapsed = _elapsedMs(err.requestOptions);
    final status = err.response?.statusCode;
    developer.log(
      '<-- ERR ${status ?? err.type.name} ${err.requestOptions.method} '
      '${err.requestOptions.uri.path} (${elapsed}ms)',
      name: 'CaseDiary.HTTP',
    );
    handler.next(err);
  }

  bool _isSensitiveHeader(String key) {
    final lowered = key.toLowerCase();
    return _sensitiveHeaderParts.any(lowered.contains);
  }

  int _elapsedMs(RequestOptions options) {
    final startedAt = options.extra[_startedAtKey];
    if (startedAt is int) {
      return DateTime.now().millisecondsSinceEpoch - startedAt;
    }
    return 0;
  }
}
