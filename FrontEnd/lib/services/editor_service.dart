import '../models/editor_models.dart';
import 'api_service.dart';

class EditorService {
  EditorService._();
  static final EditorService instance = EditorService._();

  ApiService get _auth => ApiService.instance;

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
    final response = await _auth.authorizedRequest<List<dynamic>>(
      '/workspaces/$workspaceId/pages',
      method: 'GET',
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
    final response = await _auth.authorizedRequest<Map<String, dynamic>>(
      '/workspaces/$workspaceId/pages',
      method: 'POST',
      data: {'title': title, 'parent_id': parentId},
    );
    return PageRecord.fromJson(response.data!);
  }

  Future<PageRecord> updatePage(String pageId, {String? title}) async {
    final response = await _auth.authorizedRequest<Map<String, dynamic>>(
      '/pages/$pageId',
      method: 'PATCH',
      data: {'title': title},
    );
    return PageRecord.fromJson(response.data!);
  }

  Future<void> deletePage(String pageId) async {
    await _auth.authorizedRequest<void>('/pages/$pageId', method: 'DELETE');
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
    final response = await _auth.authorizedRequest<List<dynamic>>(
      '/pages/$pageId/blocks',
      method: 'GET',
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
    final response = await _auth.authorizedRequest<Map<String, dynamic>>(
      '/pages/$pageId/blocks',
      method: 'POST',
      data: {'type': type, 'content': content},
    );
    return BlockRecord.fromJson(response.data!);
  }

  Future<void> updateBlock(String blockId, Map<String, dynamic> content) async {
    await _auth.authorizedRequest<void>(
      '/blocks/$blockId',
      method: 'PATCH',
      data: {'content': content},
    );
  }

  Future<void> deleteBlock(String blockId) async {
    await _auth.authorizedRequest<void>('/blocks/$blockId', method: 'DELETE');
  }

  Future<void> reorderBlocks(String pageId, List<String> blockIds) async {
    await _auth.authorizedRequest<void>(
      '/pages/$pageId/blocks/order',
      method: 'PUT',
      data: {'block_ids': blockIds},
    );
  }

  Future<Map<String, dynamic>> createTable(String pageId, String name) async {
    final response = await _auth.authorizedRequest<Map<String, dynamic>>(
      '/pages/$pageId/tables',
      method: 'POST',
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
    );
    return response.data!;
  }

  Future<Map<String, dynamic>> table(String tableId) async {
    final response = await _auth.authorizedRequest<Map<String, dynamic>>(
      '/tables/$tableId',
      method: 'GET',
    );
    return response.data!;
  }

  Future<void> updateCell(
    String tableId,
    String rowId,
    String columnId,
    dynamic value,
  ) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId/rows/$rowId/cells/$columnId',
      method: 'PUT',
      data: {'value': value},
    );
  }

  Future<void> addTableRow(String tableId) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId/rows',
      method: 'POST',
    );
  }

  Future<void> addTableColumn(String tableId, String name) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId/columns',
      method: 'POST',
      data: {'name': name, 'type': 'text'},
    );
  }

  Future<void> renameTable(String tableId, String name) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId',
      method: 'PATCH',
      data: {'name': name},
    );
  }

  Future<void> deleteTable(String tableId) async {
    await _auth.authorizedRequest<void>('/tables/$tableId', method: 'DELETE');
  }

  Future<void> renameColumn(
    String tableId,
    String columnId,
    String name,
  ) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId/columns/$columnId',
      method: 'PATCH',
      data: {'name': name},
    );
  }

  Future<void> deleteColumn(String tableId, String columnId) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId/columns/$columnId',
      method: 'DELETE',
    );
  }

  Future<void> deleteTableRow(String tableId, String rowId) async {
    await _auth.authorizedRequest<void>(
      '/tables/$tableId/rows/$rowId',
      method: 'DELETE',
    );
  }
}
