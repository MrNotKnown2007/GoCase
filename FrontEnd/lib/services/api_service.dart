import 'dart:convert';

import 'session_store.dart' as storage;

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';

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
  ApiService._()
    : _readSession = storage.readSession,
      _writeSession = storage.writeSession;
  @visibleForTesting
  ApiService.forTesting(
    HttpClientAdapter adapter, {
    required String? Function() readSession,
    required void Function(String?) writeSession,
  }) : _readSession = readSession,
       _writeSession = writeSession {
    _dio.httpClientAdapter = adapter;
  }
  final String? Function() _readSession;
  final void Function(String?) _writeSession;
  static final ApiService instance = ApiService._();

  @visibleForTesting
  void useTestTransport(HttpClientAdapter adapter) {
    clearSession();
    _dio.httpClientAdapter = adapter;
  }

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

  // sessionStorage survives reload in this tab; logout clears it. One refresh at a time.
  String? _accessToken;
  String? _refreshToken;
  Future<void>? _refreshInFlight;
  int _sessionVersion = 0;
  bool _loggingOut = false;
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
    if (_loggingOut) throw StateError('Logout in progress');
    if (_accessToken != null || _refreshToken != null) await logout();
    clearSession();
    final version = _sessionVersion;
    final response = await _dio.post<Map<String, dynamic>>(
      '/auth/jwt/login',
      data: {'username': email, 'password': password},
      options: Options(contentType: Headers.formUrlEncodedContentType),
    );
    final token = response.data!['access_token'] as String;
    final refresh = response.data!['refresh_token'] as String;
    try {
      final profileResponse = await _dio.get<Map<String, dynamic>>(
        '/users/me',
        options: Options(headers: {'Authorization': 'Bearer $token'}),
      );
      final profile = UserProfile.fromJson(profileResponse.data!);
      if (version != _sessionVersion || _loggingOut) {
        throw StateError('Session changed');
      }
      _accessToken = token;
      _refreshToken = refresh;
      currentUser = profile;
      _persistSession();
      return profile;
    } catch (_) {
      // A login that could not fetch the profile must not leave a usable session.
      try {
        await _dio.post('/auth/jwt/revoke', data: {'refresh_token': refresh});
      } catch (_) {
        // Network errors cannot confirm server-side revocation.
      }
      rethrow;
    }
  }

  Future<void> _rotateRefresh(int version) async {
    final running = _refreshInFlight;
    if (running != null) return running;
    final token = _refreshToken;
    if (token == null || version != _sessionVersion) {
      throw StateError('No active session');
    }
    final future = _performRefresh(token, version);
    _refreshInFlight = future;
    try {
      await future;
    } finally {
      if (identical(_refreshInFlight, future)) _refreshInFlight = null;
    }
  }

  Future<void> _performRefresh(String token, int version) async {
    try {
      final response = await _dio.post<Map<String, dynamic>>(
        '/auth/jwt/refresh',
        data: {'refresh_token': token},
      );
      if (version != _sessionVersion) throw StateError('Session changed');
      _accessToken = response.data!['access_token'] as String;
      _refreshToken = response.data!['refresh_token'] as String;
      _persistSession();
    } on DioException catch (e) {
      if (e.response?.statusCode == 401 && version == _sessionVersion) {
        clearSession();
      }
      rethrow;
    }
  }

  // Use for protected API routes. A 401 triggers at most one retry.
  // 403/404/422 and network errors are returned without retry.
  Future<Response<T>> authorizedRequest<T>(
    String path, {
    required String method,
    Object? data,
    Map<String, dynamic>? queryParameters,
    ResponseType? responseType,
  }) async {
    final version = _sessionVersion;
    final token = _accessToken;
    if (token == null || _loggingOut) throw StateError('No active session');
    Future<Response<T>> send(String access) => _dio.request<T>(
      path,
      data: data is FormData ? data.clone() : data,
      queryParameters: queryParameters,
      options: Options(
        method: method,
        responseType: responseType,
        headers: {'Authorization': 'Bearer $access'},
      ),
    );
    try {
      final result = await send(token);
      if (version != _sessionVersion || _loggingOut) {
        throw StateError('Session changed');
      }
      return result;
    } on DioException catch (e) {
      if (e.response?.statusCode != 401 ||
          version != _sessionVersion ||
          _loggingOut) {
        rethrow;
      }
      if (_accessToken == token) await _rotateRefresh(version);
      final newToken = _accessToken;
      if (version != _sessionVersion || newToken == null || _loggingOut) {
        throw StateError('No active session');
      }
      try {
        final result = await send(newToken);
        if (version != _sessionVersion || _loggingOut) {
          throw StateError('Session changed');
        }
        return result;
      } on DioException catch (retryError) {
        if (retryError.response?.statusCode == 401 &&
            version == _sessionVersion) {
          clearSession();
        }
        rethrow;
      }
    }
  }

  Future<UserProfile> getMe() async {
    final version = _sessionVersion;
    final response = await authorizedRequest<Map<String, dynamic>>(
      '/users/me',
      method: 'GET',
    );
    if (version != _sessionVersion || _loggingOut) {
      throw StateError('Session changed');
    }
    final profile = UserProfile.fromJson(response.data!);
    currentUser = profile;
    return profile;
  }

  // false: local logout succeeded, server revocation could not be confirmed.
  Future<bool> logout() async {
    if (_loggingOut) return false;
    _loggingOut = true;
    try {
      // Let an existing rotation finish so we revoke the newest refresh token.
      final pending = _refreshInFlight;
      if (pending != null) {
        try {
          await pending;
        } catch (_) {
          /* Continue with local logout. */
        }
      }
      final token = _accessToken;
      final refresh = _refreshToken;
      clearSession();
      if (token == null && refresh == null) return true;
      if (token != null) {
        try {
          await _dio.post(
            '/auth/jwt/logout',
            options: Options(headers: {'Authorization': 'Bearer $token'}),
          );
          return true;
        } on DioException catch (e) {
          if (e.response?.statusCode != 401) return false;
        }
      }
      // Expired access token: revoke the session by its current refresh token.
      if (refresh == null) return false;
      try {
        await _dio.post('/auth/jwt/revoke', data: {'refresh_token': refresh});
        return true;
      } on DioException {
        return false;
      }
    } finally {
      _loggingOut = false;
    }
  }

  void _persistSession() => _writeSession(
    jsonEncode({'access': _accessToken, 'refresh': _refreshToken}),
  );

  Future<UserProfile?> restoreSession() async {
    if (_accessToken == null) {
      final saved = _readSession();
      if (saved == null) return null;
      try {
        final value = jsonDecode(saved) as Map;
        _accessToken = value['access'] as String;
        _refreshToken = value['refresh'] as String;
      } catch (_) {
        clearSession();
        return null;
      }
    }
    try {
      return await getMe();
    } on DioException catch (e) {
      if (e.response?.statusCode == 401) {
        clearSession();
        return null;
      }
      rethrow;
    }
  }

  void clearSession() {
    _writeSession(null);
    _sessionVersion++;
    _accessToken = null;
    _refreshToken = null;
    _refreshInFlight = null;
    currentUser = null;
  }

  Future<List<WorkspaceRecord>> getWorkspaces() async {
    final response = await authorizedRequest<List<dynamic>>(
      '/workspaces',
      method: 'GET',
    );
    return (response.data ?? const [])
        .map(
          (item) =>
              WorkspaceRecord.fromJson(Map<String, dynamic>.from(item as Map)),
        )
        .toList();
  }

  Future<WorkspaceRecord> createWorkspace(
    String name, {
    String description = '',
  }) async {
    final response = await authorizedRequest<Map<String, dynamic>>(
      '/workspaces',
      method: 'POST',
      data: {'name': name, 'description': description},
    );
    return WorkspaceRecord.fromJson(response.data!);
  }

  Future<WorkspaceRecord> updateWorkspace(
    String id, {
    String? name,
    String? description,
  }) async {
    final response = await authorizedRequest<Map<String, dynamic>>(
      '/workspaces/$id',
      method: 'PATCH',
      data: {'name': ?name, 'description': ?description},
    );
    return WorkspaceRecord.fromJson(response.data!);
  }

  Future<void> deleteWorkspace(String id) async {
    await authorizedRequest<void>('/workspaces/$id', method: 'DELETE');
  }

  Future<void> inviteToWorkspace(
    String id, {
    required String email,
    required String role,
  }) async {
    await authorizedRequest<void>(
      '/workspaces/$id/invitations',
      method: 'POST',
      data: {'email': email, 'role': role},
    );
  }

  Future<List<Map<String, dynamic>>> getWorkspaceMembers(String id) async {
    final response = await authorizedRequest<List<dynamic>>(
      '/workspaces/$id/members',
      method: 'GET',
    );
    return (response.data ?? const [])
        .map((item) => Map<String, dynamic>.from(item as Map))
        .toList();
  }
}
