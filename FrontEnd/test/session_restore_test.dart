import 'dart:convert';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gocase/services/api_service.dart';

class SessionAdapter implements HttpClientAdapter {
  bool expired = false, revoked = false, offline = false;
  @override
  Future<ResponseBody> fetch(
    RequestOptions o,
    Stream<Uint8List>? stream,
    Future<void>? cancelFuture,
  ) async {
    if (offline)
      throw DioException(
        requestOptions: o,
        type: DioExceptionType.connectionError,
      );
    dynamic data = {'access_token': 'access', 'refresh_token': 'refresh'};
    var status = 200;
    if (o.path == '/auth/jwt/refresh') {
      if (revoked) {
        status = 401;
      } else {
        expired = false;
        data = {'access_token': 'rotated', 'refresh_token': 'rotated-refresh'};
      }
    } else if (o.path == '/users/me') {
      if (expired || revoked) {
        status = 401;
      }
      data = {'id': 'u', 'email': 'session@example.com'};
    }
    return ResponseBody.fromString(
      jsonEncode(data),
      status,
      headers: {
        Headers.contentTypeHeader: ['application/json'],
      },
    );
  }

  @override
  void close({bool force = false}) {}
}

void main() {
  test('reload restores session, rotates expired access, logout clears persisted tokens', () async {
    String? saved;
    final transport = SessionAdapter();
    ApiService create() => ApiService.forTesting(
      transport,
      readSession: () => saved,
      writeSession: (v) => saved = v,
    );
    await create().login('session@example.com', 'password');
    expect(saved, isNotNull);
    expect(saved, isNot(contains('password')));
    transport.expired = true;
    final restored = create();
    expect((await restored.restoreSession())?.id, 'u');
    expect(saved, contains('rotated-refresh'));
    await restored.logout();
    expect(saved, isNull);
    expect(await create().restoreSession(), isNull);
  });
  test(
    'network outage preserves saved session; revocation clears it',
    () async {
      String? saved;
      final transport = SessionAdapter();
      ApiService create() => ApiService.forTesting(
        transport,
        readSession: () => saved,
        writeSession: (v) => saved = v,
      );
      await create().login('session@example.com', 'password');
      transport.offline = true;
      final reloaded = create();
      await expectLater(
        reloaded.restoreSession(),
        throwsA(isA<DioException>()),
      );
      expect(saved, isNotNull);
      transport.offline = false;
      transport.revoked = true;
      expect(await reloaded.restoreSession(), isNull);
      expect(saved, isNull);
    },
  );
}
