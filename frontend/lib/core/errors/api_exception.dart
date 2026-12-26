import 'package:dio/dio.dart';

/// Typed application exception for HTTP and network failures.
class ApiException implements Exception {
  const ApiException({
    required this.message,
    required this.code,
    this.statusCode,
    this.requestId,
  });

  factory ApiException.fromDioException(DioException error) {
    final response = error.response;
    final statusCode = response?.statusCode;
    final requestId = response?.headers.value('x-request-id');

    final data = response?.data;
    if (data is Map<String, dynamic>) {
      final nested = data['error'];
      if (nested is Map<String, dynamic>) {
        return ApiException(
          message: nested['message'] as String? ?? 'Request failed.',
          code: nested['code'] as String? ?? 'api_error',
          statusCode: statusCode,
          requestId: nested['request_id'] as String? ?? requestId,
        );
      }
      if (data['message'] is String) {
        return ApiException(
          message: data['message'] as String,
          code: 'http_${statusCode ?? 'error'}',
          statusCode: statusCode,
          requestId: requestId,
        );
      }
    }

    switch (error.type) {
      case DioExceptionType.connectionTimeout:
        return const ApiException(
          message: 'Connection timed out. Please check your internet connection and try again.',
          code: 'connection_timeout',
        );
      case DioExceptionType.sendTimeout:
        return const ApiException(
          message: 'Request timed out while sending data to the server.',
          code: 'send_timeout',
        );
      case DioExceptionType.receiveTimeout:
        return const ApiException(
          message: 'The server took too long to respond. Please try again.',
          code: 'receive_timeout',
        );
      case DioExceptionType.transformTimeout:
        return const ApiException(
          message: 'Timed out while processing the server response.',
          code: 'transform_timeout',
        );
      case DioExceptionType.connectionError:
        return const ApiException(
          message:
              'Unable to connect to the server. Please check your internet connection and try again.',
          code: 'connection_error',
        );
      case DioExceptionType.badCertificate:
        return const ApiException(
          message: 'SSL/TLS certificate verification failed.',
          code: 'bad_certificate',
        );
      case DioExceptionType.cancel:
        return const ApiException(
          message: 'Request was cancelled.',
          code: 'request_cancelled',
        );
      case DioExceptionType.badResponse:
        return ApiException(
          message: statusCode != null
              ? 'Server responded with HTTP $statusCode.'
              : 'Server returned an unexpected error response.',
          code: 'http_${statusCode ?? 'error'}',
          statusCode: statusCode,
          requestId: requestId,
        );
      case DioExceptionType.unknown:
        return const ApiException(
          message: 'An unexpected network error occurred.',
          code: 'unknown_network_error',
        );
    }
  }

  final String message;
  final String code;
  final int? statusCode;
  final String? requestId;

  @override
  String toString() => 'ApiException($code, status: $statusCode): $message';
}
