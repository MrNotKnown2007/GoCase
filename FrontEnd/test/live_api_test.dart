import 'dart:convert';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gocase/services/api_service.dart';
import 'package:gocase/services/document_api.dart';
import 'package:gocase/services/editor_service.dart';

// Run only against an explicitly started, disposable local API and database.
void main() {
  const enabled = bool.fromEnvironment('RUN_LIVE_API');
  test(
    'real API: documents, tables, files, sharing, trash and profile',
    () async {
      final auth = ApiService.instance;
      final editor = EditorService.instance;
      final unique = DateTime.now().microsecondsSinceEpoch;
      final email = 'frontend-$unique@example.com';
      const password = 'GoCase-test-Password-12345!';
      await auth.register(
        email: email,
        password: password,
        fullName: 'Frontend verification',
      );
      await auth.login(email, password);
      final workspace = await editor.createWorkspace('Integration $unique');
      try {
        final page = await editor.createPage(
          workspace.id,
          'Проверка фронтенда',
        );
        final parent = await editor.createPage(workspace.id, 'Родитель');
        await editor.movePage(page.id, parentId: parent.id);
        expect(
          (await editor.pages(workspace.id))
              .firstWhere((p) => p.id == page.id)
              .parentId,
          parent.id,
        );
        await editor.movePage(page.id);
        final b1 = await editor.createBlock(page.id, 'text', {
          'text': 'Уникальный текст интеграции',
        });
        final b2 = await editor.createBlock(page.id, 'heading', {
          'text': 'Заголовок',
        });
        await editor.updateBlock(b1.id, {
          'text': 'Уникальный текст интеграции',
          'column': 1,
          'style': {'text_color': '#6B4EFF'},
        });
        await editor.reorderBlocks(page.id, [b2.id, b1.id]);
        expect((await editor.blocks(page.id)).first.id, b2.id);
        expect(
          (await editor.blocks(page.id)).last.content['style']['text_color'],
          '#6B4EFF',
        );
        final table = await editor.createTable(page.id, 'Задачи');
        await editor.updateCell(
          table['id'],
          table['rows'][0]['id'],
          table['columns'][1]['id'],
          'Готово',
        );
        await editor.updateCell(
          table['id'],
          table['rows'][0]['id'],
          table['columns'][2]['id'],
          '2026-12-18',
        );
        await DocumentApi.request(
          '/tables/${table['id']}',
          method: 'PATCH',
          data: {
            'appearance': {'striped': true, 'density': 'compact'},
          },
        );
        expect(
          (await editor.table(table['id']))['appearance']['striped'],
          true,
        );
        final uploaded = await DocumentApi.request(
          '/pages/${page.id}/files',
          method: 'POST',
          data: FormData.fromMap({
            'file': MultipartFile.fromBytes(
              utf8.encode('File check'),
              filename: 'check.txt',
            ),
          }),
        );
        expect(
          utf8.decode((await DocumentApi.binary(uploaded['url'])).bytes),
          'File check',
        );
        await DocumentApi.request(
          '/files/${uploaded['id']}/favorite',
          method: 'PUT',
        );
        await editor.addFavorite(page.id);
        final favorites = await DocumentApi.request(
          '/documents',
          query: {'category': 'favorites'},
        );
        expect(
          (favorites['items'] as List).map((v) => v['kind']),
          containsAll(['page', 'file']),
        );
        final search = await DocumentApi.request(
          '/search',
          query: {'q': 'интеграции'},
        );
        expect((search['items'] as List).any((v) => v['id'] == page.id), true);
        await DocumentApi.request('/pages/${page.id}');
        final recent = await DocumentApi.request(
          '/documents',
          query: {'category': 'recent'},
        );
        expect((recent['items'] as List).any((v) => v['id'] == page.id), true);
        await DocumentApi.request(
          '/pages/${page.id}/tables/import',
          method: 'POST',
          data: FormData.fromMap({
            'file': MultipartFile.fromBytes(
              utf8.encode('Название,Значение\nИмпорт,42\n'),
              filename: 'import.csv',
            ),
          }),
        );
        expect(
          utf8.decode(
            (await DocumentApi.binary('/pages/${page.id}/export')).bytes,
          ),
          contains('Импорт'),
        );
        expect(
          utf8.decode(
            (await DocumentApi.binary('/tables/${table['id']}/export')).bytes,
          ),
          contains('Готово'),
        );
        final copy = await editor.duplicatePage(page);
        final copiedBlocks = await editor.blocks(copy.id);
        expect(copiedBlocks.length, (await editor.blocks(page.id)).length);
        expect(
          copiedBlocks.any(
            (b) =>
                b.content['file_id'] != null &&
                b.content['file_id'] != uploaded['id'],
          ),
          true,
        );
        await editor.deletePage(copy.id);
        final trash = await DocumentApi.request(
          '/documents',
          query: {'category': 'deleted'},
        );
        expect((trash['items'] as List).any((v) => v['id'] == copy.id), true);
        await DocumentApi.request('/pages/${copy.id}/restore', method: 'POST');
        expect((await editor.blocks(copy.id)).length, copiedBlocks.length);
        await DocumentApi.request(
          '/pages/${page.id}/privacy',
          method: 'PATCH',
          data: {'is_private': true},
        );
        expect(
          (await DocumentApi.request('/pages/${page.id}'))['is_private'],
          true,
        );
        final invitee = 'reader-$unique@example.com';
        await auth.register(email: invitee, password: password);
        await editor.invite(workspace.id, invitee, 'reader');
        final member = (await editor.members(workspace.id))
            .firstWhere((m) => m['email'] == invitee);
        await DocumentApi.request(
          '/workspaces/${workspace.id}/members/${member['user_id']}',
          method: 'PATCH',
          data: {'role': 'editor'},
        );
        await DocumentApi.request(
          '/pages/${page.id}/shares',
          method: 'PUT',
          data: {'email': invitee, 'role': 'reader'},
        );
        expect(
          (await DocumentApi.request(
            '/pages/${page.id}/shares',
          ) as List).length,
          1,
        );
        await DocumentApi.request(
          '/pages/${page.id}/shares/${member['user_id']}',
          method: 'DELETE',
        );
        await DocumentApi.request(
          '/users/me',
          method: 'PATCH',
          data: {'full_name': 'Updated profile'},
        );
        expect((await auth.getMe()).fullName, 'Updated profile');
        await DocumentApi.request('/files/${uploaded['id']}', method: 'DELETE');
      } finally {
        await editor.deleteWorkspace(workspace.id);
        await auth.logout();
      }
    },
    skip: !enabled,
    timeout: const Timeout(Duration(minutes: 2)),
  );
}
