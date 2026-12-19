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
    await _auth.authorizedRequest<void>(
      '/pages/$pageId/move',
      method: 'PATCH',
      data: {'parent_id': parentId},
    );
  }

  Future<void> addFavorite(String pageId) async {
    await _auth.authorizedRequest<void>(
      '/pages/$pageId/favorite',
      method: 'PUT',
    );
  }

  Future<void> removeFavorite(String pageId) async {
    await _auth.authorizedRequest<void>(
      '/pages/$pageId/favorite',
      method: 'DELETE',
    );
  }

  Future<List<PageRecord>> favorites() async {
    final response = await _auth.authorizedRequest<List<dynamic>>(
      '/favorites',
      method: 'GET',
    );
    return (response.data ?? const [])
        .map(
          (item) => PageRecord.fromJson(Map<String, dynamic>.from(item as Map)),
        )
        .toList();
  }

  Future<PageRecord> duplicatePage(PageRecord source) async {
    final response = await _auth.authorizedRequest<Map<String, dynamic>>(
      '/pages/${source.id}/duplicate',
      method: 'POST',
    );
    return PageRecord.fromJson(response.data!);
  }

  Future<List<Map<String, dynamic>>> invitations() async {
    final response = await _auth.authorizedRequest<List<dynamic>>(
      '/invitations',
      method: 'GET',
    );
    return (response.data ?? const [])
        .map((item) => Map<String, dynamic>.from(item as Map))
        .toList();
  }

  Future<void> acceptInvitation(String workspaceId) async {
    await _auth.authorizedRequest<void>(
      '/invitations/$workspaceId/accept',
      method: 'POST',
    );
  }

  Future<void> declineInvitation(String workspaceId) async {
    await _auth.authorizedRequest<void>(
      '/invitations/$workspaceId',
      method: 'DELETE',
    );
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
