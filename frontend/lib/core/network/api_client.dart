import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

import '../config/app_config.dart';
import '../errors/api_exception.dart';
import 'auth_interceptor.dart';
import 'logging_interceptor.dart';

/// Parsed JSON HTTP response wrapper preserving status code and request ID.
@immutable
class ApiJsonResponse {
  const ApiJsonResponse({
    required this.statusCode,
    required this.data,
    this.requestId,
  });

  final int statusCode;
  final Map<String, dynamic> data;
  final String? requestId;
}

/// Centralized Dio HTTP client configured from [AppConfig].
class ApiClient {
  ApiClient({
    required AppConfig config,
    Dio? dio,
    AccessTokenReader? readAccessToken,
    SessionRefresher? refreshSession,
  }) : _config = config,
       _dio = dio ??
           _buildDio(
             config,
             readAccessToken: readAccessToken,
             refreshSession: refreshSession,
           );

  final AppConfig _config;
  final Dio _dio;

  AppConfig get config => _config;

  static Dio _buildDio(
    AppConfig config, {
    AccessTokenReader? readAccessToken,
    SessionRefresher? refreshSession,
  }) {
    final dio = Dio(
      BaseOptions(
        baseUrl: config.apiBaseUrl,
        connectTimeout: config.connectTimeout,
        receiveTimeout: config.receiveTimeout,
        // Avoid browser console warning on GET requests without body in Web builds.
        sendTimeout: kIsWeb ? null : config.sendTimeout,
        headers: const <String, String>{
          'Accept': 'application/json',
          'Content-Type': 'application/json',
        },
        responseType: ResponseType.json,
      ),
    );

    if (readAccessToken != null && refreshSession != null) {
      dio.interceptors.add(
        AuthInterceptor(
          dio: dio,
          readAccessToken: readAccessToken,
          refreshSession: refreshSession,
        ),
      );
    }

    if (config.enableNetworkLogs) {
      dio.interceptors.add(RedactingLoggingInterceptor());
    }
    return dio;
  }

  /// Performs a GET request and parses a JSON object response.
  ///
  /// Use [acceptedStatusCodes] for endpoints (like `/health/database`) that
  /// intentionally return non-2xx JSON payloads such as `503 Service Unavailable`.
  Future<ApiJsonResponse> getJson(
    String path, {
    Map<String, dynamic>? queryParameters,
    Set<int> acceptedStatusCodes = const <int>{},
  }) async {
    try {
      final response = await _dio.get<dynamic>(
        path,
        queryParameters: queryParameters,
        options: Options(
          validateStatus: (status) {
            if (status == null) return false;
            return (status >= 200 && status < 300) ||
                acceptedStatusCodes.contains(status);
          },
        ),
      );
      return _parseObjectResponse(path, response);
    } on DioException catch (error) {
      throw ApiException.fromDioException(error);
    }
  }

  /// Performs a POST request with an optional JSON object body.
  Future<ApiJsonResponse> postJson(
    String path, {
    Map<String, dynamic>? data,
    Set<int> acceptedStatusCodes = const <int>{},
    Duration? receiveTimeout,
  }) async {
    try {
      final response = await _dio.post<dynamic>(
        path,
        data: data,
        options: Options(
          receiveTimeout: receiveTimeout,
          validateStatus: (status) {
            if (status == null) return false;
            return (status >= 200 && status < 300) ||
                acceptedStatusCodes.contains(status);
          },
        ),
      );
      return _parseObjectResponse(path, response);
    } on DioException catch (error) {
      throw ApiException.fromDioException(error);
    }
  }

  /// Performs a multipart/form-data file upload POST using raw bytes (Web + Android safe).
  Future<ApiJsonResponse> postMultipart(
    String path, {
    required String fileField,
    required Uint8List bytes,
    required String filename,
    String mimeType = 'application/pdf',
    Map<String, String> fields = const <String, String>{},
  }) async {
    try {
      final formData = FormData.fromMap(<String, dynamic>{
        ...fields,
        fileField: MultipartFile.fromBytes(
          bytes,
          filename: filename,
          contentType: DioMediaType.parse(mimeType),
        ),
      });
      final response = await _dio.post<dynamic>(
        path,
        data: formData,
        options: Options(
          contentType: Headers.multipartFormDataContentType,
          receiveTimeout: const Duration(seconds: 90),
          validateStatus: (status) =>
              status != null && status >= 200 && status < 300,
        ),
      );
      return _parseObjectResponse(path, response);
    } on DioException catch (error) {
      throw ApiException.fromDioException(error);
    }
  }

  /// Performs a PATCH request with a JSON object body.
  Future<ApiJsonResponse> patchJson(
    String path, {
    required Map<String, dynamic> data,
    Set<int> acceptedStatusCodes = const <int>{},
  }) async {
    try {
      final response = await _dio.patch<dynamic>(
        path,
        data: data,
        options: Options(
          validateStatus: (status) {
            if (status == null) return false;
            return (status >= 200 && status < 300) ||
                acceptedStatusCodes.contains(status);
          },
        ),
      );
      return _parseObjectResponse(path, response);
    } on DioException catch (error) {
      throw ApiException.fromDioException(error);
    }
  }

  /// Performs a DELETE request (accepts `200`/`204` or other 2xx responses).
  Future<void> delete(String path) async {
    try {
      await _dio.delete<dynamic>(
        path,
        options: Options(
          validateStatus: (status) =>
              status != null && status >= 200 && status < 300,
        ),
      );
    } on DioException catch (error) {
      throw ApiException.fromDioException(error);
    }
  }

  ApiJsonResponse _parseObjectResponse(String path, Response<dynamic> response) {
    final body = response.data;
    if (body is! Map<String, dynamic>) {
      throw ApiException(
        message: 'Expected a JSON object response from $path.',
        code: 'invalid_response_format',
        statusCode: response.statusCode,
        requestId: response.headers.value('x-request-id'),
      );
    }
    return ApiJsonResponse(
      statusCode: response.statusCode ?? 0,
      data: body,
      requestId: response.headers.value('x-request-id'),
    );
  }

  void close({bool force = false}) {
    _dio.close(force: force);
  }
}
