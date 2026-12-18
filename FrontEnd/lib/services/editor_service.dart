import 'package:dio/dio.dart';

import '../models/editor_models.dart';
import 'api_service.dart';

class EditorService {
  EditorService._();
  static final EditorService instance = EditorService._();

  ApiService get _auth => ApiService.instance;
  Dio get _dio => _auth.editorClient;

  Options get _authorized =>
      Options(headers: {'Authorization': 'Bearer ${_auth.accessToken ?? ''}'});

  Future<List<WorkspaceRecord>> workspaces() async {
    return _auth.getWorkspaces();
  }

  Future<WorkspaceRecord> createWorkspace(String name) async {
    return _auth.createWorkspace(name);
  }

  Future<WorkspaceRecord> updateWorkspace(String id, String name) =>
      _auth.updateWorkspace(id, name: name);

  Future<void> deleteWorkspace(String id) => _auth.deleteWorkspace(id);

  Future<void> invite(String workspaceId, String email, String role) =>
      _auth.inviteToWorkspace(workspaceId, email: email, role: role);

  Future<List<Map<String, dynamic>>> members(String workspaceId) =>
      _auth.getWorkspaceMembers(workspaceId);

  Future<List<PageRecord>> pages(String workspaceId) async {
    final response = await _dio.get<List<dynamic>>(
      '/workspaces/$workspaceId/pages',
      options: _authorized,
    );
    return (response.data ?? const [])
        .map(
          (item) => PageRecord.fromJson(Map<String, dynamic>.from(item as Map)),
        )
        .toList();
  }

  Future<PageRecord> createPage(
    String workspaceId,
    String title, {
    String? parentId,
  }) async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/workspaces/$workspaceId/pages',
      data: {'title': title, 'parent_id': parentId},
      options: _authorized,
    );
    return PageRecord.fromJson(response.data!);
  }

  Future<PageRecord> updatePage(String pageId, {String? title}) async {
    final response = await _dio.patch<Map<String, dynamic>>(
      '/pages/$pageId',
      data: {'title': title},
      options: _authorized,
    );
    return PageRecord.fromJson(response.data!);
  }

  Future<void> deletePage(String pageId) async {
    await _dio.delete<void>('/pages/$pageId', options: _authorized);
  }

  Future<void> movePage(String pageId, {String? parentId}) async {
    await _dio.patch<void>(
      '/pages/$pageId/move',
      data: {'parent_id': parentId},
      options: _authorized,
    );
  }

  Future<void> addFavorite(String pageId) async {
    await _dio.put<void>('/pages/$pageId/favorite', options: _authorized);
  }

  Future<void> removeFavorite(String pageId) async {
    await _dio.delete<void>('/pages/$pageId/favorite', options: _authorized);
  }

  Future<List<PageRecord>> favorites() async {
    final response = await _dio.get<List<dynamic>>('/favorites', options: _authorized);
    return (response.data ?? const [])
        .map((item) => PageRecord.fromJson(Map<String, dynamic>.from(item as Map)))
        .toList();
  }

  Future<PageRecord> duplicatePage(PageRecord source) async {
    final copy = await createPage(source.workspaceId, '${source.title} (копия)', parentId: source.parentId);
    final sourceBlocks = await blocks(source.id);
    for (final block in sourceBlocks) {
      if (block.type == 'table' && block.tableId != null) {
        final original = await table(block.tableId!);
        final columns = List<Map<String, dynamic>>.from(original['columns'] as List);
        final rows = List<Map<String, dynamic>>.from(original['rows'] as List);
        final response = await _dio.post<Map<String, dynamic>>(
          '/pages/${copy.id}/tables',
          data: {
            'name': original['name'],
            'columns': columns.map((c) => {'name': c['name'], 'type': c['type'], 'options': c['options']}).toList(),
            'row_count': rows.length,
          },
          options: _authorized,
        );
        final target = response.data!;
        for (var r = 0; r < rows.length; r++) {
          for (var c = 0; c < columns.length; c++) {
            final value = (rows[r]['cells'] as Map)[columns[c]['id']];
            if (value != null) {
              await updateCell(target['id'] as String, target['rows'][r]['id'] as String, target['columns'][c]['id'] as String, value);
            }
          }
        }
        await updateBlock(target['block_id'] as String, Map<String, dynamic>.from(block.content));
      } else {
        await createBlock(copy.id, block.type, Map<String, dynamic>.from(block.content));
      }
    }
    return copy;
  }

  Future<List<Map<String, dynamic>>> invitations() async {
    final response = await _dio.get<List<dynamic>>('/invitations', options: _authorized);
    return (response.data ?? const []).map((item) => Map<String, dynamic>.from(item as Map)).toList();
  }

  Future<void> acceptInvitation(String workspaceId) async {
    await _dio.post<void>('/invitations/$workspaceId/accept', options: _authorized);
  }

  Future<void> declineInvitation(String workspaceId) async {
    await _dio.delete<void>('/invitations/$workspaceId', options: _authorized);
  }

  Future<List<BlockRecord>> blocks(String pageId) async {
    final response = await _dio.get<List<dynamic>>(
      '/pages/$pageId/blocks',
      options: _authorized,
    );
    return (response.data ?? const [])
        .map(
          (item) =>
              BlockRecord.fromJson(Map<String, dynamic>.from(item as Map)),
        )
        .toList();
  }

  Future<BlockRecord> createBlock(
    String pageId,
    String type,
    Map<String, dynamic> content,
  ) async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/pages/$pageId/blocks',
      data: {'type': type, 'content': content},
      options: _authorized,
    );
    return BlockRecord.fromJson(response.data!);
  }

  Future<void> updateBlock(String blockId, Map<String, dynamic> content) async {
    await _dio.patch<void>(
      '/blocks/$blockId',
      data: {'content': content},
      options: _authorized,
    );
  }

  Future<void> deleteBlock(String blockId) async {
    await _dio.delete<void>('/blocks/$blockId', options: _authorized);
  }

  Future<void> reorderBlocks(String pageId, List<String> blockIds) async {
    await _dio.put<void>(
      '/pages/$pageId/blocks/order',
      data: {'block_ids': blockIds},
      options: _authorized,
    );
  }

  Future<Map<String, dynamic>> createTable(String pageId, String name) async {
    final response = await _dio.post<Map<String, dynamic>>(
      '/pages/$pageId/tables',
      data: {
        'name': name,
        'columns': [
          {'name': 'Название', 'type': 'text'},
          {
            'name': 'Статус',
            'type': 'select',
            'options': ['В работе', 'Готово'],
          },
          {'name': 'Дата', 'type': 'date'},
        ],
        'row_count': 3,
      },
      options: _authorized,
    );
    return response.data!;
  }

  Future<Map<String, dynamic>> table(String tableId) async {
    final response = await _dio.get<Map<String, dynamic>>(
      '/tables/$tableId',
      options: _authorized,
    );
    return response.data!;
  }

  Future<void> updateCell(
    String tableId,
    String rowId,
    String columnId,
    dynamic value,
  ) async {
    await _dio.put<void>(
      '/tables/$tableId/rows/$rowId/cells/$columnId',
      data: {'value': value},
      options: _authorized,
    );
  }

  Future<void> addTableRow(String tableId) async {
    await _dio.post<void>('/tables/$tableId/rows', options: _authorized);
  }

  Future<void> addTableColumn(String tableId, String name) async {
    await _dio.post<void>(
      '/tables/$tableId/columns',
      data: {'name': name, 'type': 'text'},
      options: _authorized,
    );
  }

  Future<void> renameTable(String tableId, String name) async {
    await _dio.patch<void>('/tables/$tableId', data: {'name': name}, options: _authorized);
  }

  Future<void> deleteTable(String tableId) async {
    await _dio.delete<void>('/tables/$tableId', options: _authorized);
  }

  Future<void> renameColumn(String tableId, String columnId, String name) async {
    await _dio.patch<void>('/tables/$tableId/columns/$columnId', data: {'name': name}, options: _authorized);
  }

  Future<void> deleteColumn(String tableId, String columnId) async {
    await _dio.delete<void>('/tables/$tableId/columns/$columnId', options: _authorized);
  }

  Future<void> deleteTableRow(String tableId, String rowId) async {
    await _dio.delete<void>('/tables/$tableId/rows/$rowId', options: _authorized);
  }
}
