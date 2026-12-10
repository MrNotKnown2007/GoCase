import 'package:dio/dio.dart';

import '../models/editor_models.dart';

class UserProfile {
  const UserProfile({required this.id, required this.email, this.fullName});

  final String id;
  final String email;
  final String? fullName;

  factory UserProfile.fromJson(Map<String, dynamic> json) => UserProfile(
    id: json['id'] as String,
    email: json['email'] as String,
    fullName: json['full_name'] as String?,
  );

  String get displayName {
    final name = fullName?.trim() ?? '';
    return name.isEmpty ? email : name;
  }

  String get initials {
    final words = displayName.split(RegExp(r'\s+'));
    return words
        .take(2)
        .map((word) => word.substring(0, 1).toUpperCase())
        .join();
  }
}

class ApiService {
  ApiService._();
  static final ApiService instance = ApiService._();

  final Dio _dio = Dio(
    BaseOptions(
      baseUrl: const String.fromEnvironment(
        'API_BASE_URL',
        defaultValue: 'http://127.0.0.1:8000',
      ),
      connectTimeout: const Duration(seconds: 10),
      receiveTimeout: const Duration(seconds: 10),
    ),
  );

  Dio get editorClient => _dio;
  String? get accessToken => _accessToken;

  Options get _authorized => Options(
    headers: {'Authorization': 'Bearer ${_accessToken ?? ''}'},
  );

  Future<List<WorkspaceRecord>> getWorkspaces() async {
    final response = await _dio.get<List<dynamic>>('/workspaces', options: _authorized);
    return (response.data ?? const [])
        .map((item) => WorkspaceRecord.fromJson(Map<String, dynamic>.from(item as Map)))
        .toList();
  }

  Future<WorkspaceRecord> createWorkspace(String name, {String description = ''}) async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/workspaces', data: {'name': name, 'description': description}, options: _authorized,
    );
    return WorkspaceRecord.fromJson(response.data!);
  }

  Future<WorkspaceRecord> updateWorkspace(String id, {String? name, String? description}) async {
    final response = await _dio.patch<Map<String, dynamic>>(
      '/workspaces/$id',
      data: {'name': name, 'description': description},
      options: _authorized,
    );
    return WorkspaceRecord.fromJson(response.data!);
  }

  Future<void> deleteWorkspace(String id) async {
    await _dio.delete<void>('/workspaces/$id', options: _authorized);
  }

  Future<void> inviteToWorkspace(String id, {required String email, required String role}) async {
    await _dio.post<void>('/workspaces/$id/invitations', data: {'email': email, 'role': role}, options: _authorized);
  }

  Future<List<Map<String, dynamic>>> getWorkspaceMembers(String id) async {
    final response = await _dio.get<List<dynamic>>('/workspaces/$id/members', options: _authorized);
    return (response.data ?? const []).map((item) => Map<String, dynamic>.from(item as Map)).toList();
  }

  // MVP: access-токен и профиль живут только в памяти приложения.
  String? _accessToken;
  UserProfile? currentUser;

  Future<void> healthCheck() async {
    await _dio.get('/health');
  }

  Future<void> register({
    required String email,
    required String password,
    String? fullName,
  }) async {
    await _dio.post(
      '/auth/register',
      data: {'email': email, 'password': password, 'full_name': fullName},
    );
  }

  Future<UserProfile> login(String email, String password) async {
    clearSession();
    final response = await _dio.post<Map<String, dynamic>>(
      '/auth/jwt/login',
      data: {'username': email, 'password': password},
      options: Options(contentType: Headers.formUrlEncodedContentType),
    );
    final token = response.data!['access_token'] as String;
    final profile = await _fetchProfile(token);
    _accessToken = token;
    currentUser = profile;
    return profile;
  }

  Future<UserProfile> _fetchProfile(String token) async {
    final response = await _dio.get<Map<String, dynamic>>(
      '/users/me',
      options: Options(headers: {'Authorization': 'Bearer $token'}),
    );
    return UserProfile.fromJson(response.data!);
  }

  Future<UserProfile> getMe() async {
    final token = _accessToken;
    if (token == null) throw StateError('No active session');
    final profile = await _fetchProfile(token);
    currentUser = profile;
    return profile;
  }

  // false означает, что серверный отзыв не подтверждён.
  // Локально пользователь выходит в любом случае.
  Future<bool> logout() async {
    final token = _accessToken;
    clearSession();
    if (token == null) return true;
    try {
      await _dio.post(
        '/auth/jwt/logout',
        options: Options(headers: {'Authorization': 'Bearer $token'}),
      );
      return true;
    } on DioException catch (e) {
      return e.response?.statusCode == 401;
    }
  }

  void clearSession() {
    _accessToken = null;
    currentUser = null;
  }
}
