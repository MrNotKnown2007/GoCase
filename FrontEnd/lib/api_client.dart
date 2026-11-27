import 'package:dio/dio.dart';

class UserProfile {
  const UserProfile({required this.id, required this.email, this.fullName});

  final String id;
  final String email;
  final String? fullName;

  factory UserProfile.fromJson(Map<String, dynamic> json) => UserProfile(
    id: json['id']?.toString() ?? '',
    email: json['email']?.toString() ?? '',
    fullName: json['full_name']?.toString(),
  );
}

class ApiClient {
  ApiClient({String? baseUrl})
    : _dio = Dio(
        BaseOptions(
          baseUrl:
              baseUrl ??
              const String.fromEnvironment(
                'GOCASE_API_URL',
                defaultValue: 'http://127.0.0.1:8000',
              ),
          connectTimeout: const Duration(seconds: 10),
          receiveTimeout: const Duration(seconds: 10),
          headers: const {'Accept': 'application/json'},
        ),
      );

  final Dio _dio;
  String? _accessToken;

  Future<void> register({
    required String email,
    required String password,
    String? fullName,
  }) async {
    await _dio.post<Map<String, dynamic>>(
      '/auth/register',
      data: {
        'email': email,
        'password': password,
        if (fullName != null && fullName.trim().isNotEmpty)
          'full_name': fullName.trim(),
      },
      options: Options(contentType: Headers.jsonContentType),
    );
  }

  Future<UserProfile> login({
    required String email,
    required String password,
  }) async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/auth/jwt/login',
      data: {'username': email, 'password': password},
      options: Options(contentType: Headers.formUrlEncodedContentType),
    );
    _accessToken = response.data?['access_token'] as String?;
    if (_accessToken == null) {
      throw const FormatException('Сервер не вернул токен входа.');
    }
    final profile = await _dio.get<Map<String, dynamic>>(
      '/users/me',
      options: Options(headers: {'Authorization': 'Bearer $_accessToken'}),
    );
    final data = profile.data;
    if (data == null) throw const FormatException('Сервер не вернул профиль.');
    return UserProfile.fromJson(data);
  }

  Future<void> logout() async {
    final token = _accessToken;
    try {
      if (token != null) {
        await _dio.post<void>(
          '/auth/jwt/logout',
          options: Options(headers: {'Authorization': 'Bearer $token'}),
        );
      }
    } finally {
      _accessToken = null;
    }
  }
}

String apiErrorMessage(Object error) {
  if (error is DioException) {
    final status = error.response?.statusCode;
    final detail = error.response?.data;
    if (detail is Map && detail['detail'] != null) {
      final message = detail['detail'];
      if (message is String) return message;
      if (message is List) {
        return message
            .map((item) => item is Map ? item['msg'] : item)
            .whereType<String>()
            .join('\n');
      }
    }
    if (status == 400 || status == 401 || status == 409) {
      return 'Проверьте почту и пароль.';
    }
    if (error.type == DioExceptionType.connectionTimeout ||
        error.type == DioExceptionType.connectionError) {
      return 'Не удалось связаться с сервером. Проверьте, запущен ли API.';
    }
    return 'Ошибка сервера${status == null ? '' : ' ($status)'}. Попробуйте ещё раз.';
  }
  if (error is FormatException) return error.message;
  return 'Не удалось выполнить запрос. Попробуйте ещё раз.';
}
