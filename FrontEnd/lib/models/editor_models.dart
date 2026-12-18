class WorkspaceRecord {
  const WorkspaceRecord({
    required this.id,
    required this.name,
    this.description = '',
    this.role = 'reader',
  });

  final String id;
  final String name;
  final String description;
  final String role;

  factory WorkspaceRecord.fromJson(Map<String, dynamic> json) =>
      WorkspaceRecord(
        id: json['id'] as String,
        name: json['name'] as String,
        description: json['description'] as String? ?? '',
        role: json['role'] as String? ?? 'reader',
      );
}

class PageRecord {
  const PageRecord({
    required this.id,
    required this.workspaceId,
    required this.title,
    this.parentId,
    this.updatedAt,
    this.role = 'reader',
    this.isPrivate = false,
  });

  final String id;
  final String workspaceId;
  final String title;
  final String? parentId;
  final String? updatedAt;
  final String role;
  final bool isPrivate;
  bool get canEdit => role == 'owner' || role == 'editor';

  factory PageRecord.fromJson(Map<String, dynamic> json) => PageRecord(
    id: json['id'] as String,
    workspaceId: json['workspace_id'] as String,
    title: json['title'] as String? ?? 'Без названия',
    parentId: json['parent_id'] as String?,
    updatedAt: json['updated_at'] as String?,
    role: json['role'] as String? ?? 'reader',
    isPrivate: json['is_private'] == true,
  );
}

class BlockRecord {
  const BlockRecord({
    required this.id,
    required this.pageId,
    required this.type,
    required this.content,
    required this.position,
    this.tableId,
  });

  final String id;
  final String pageId;
  final String type;
  final Map<String, dynamic> content;
  final int position;
  final String? tableId;

  factory BlockRecord.fromJson(Map<String, dynamic> json) => BlockRecord(
    id: json['id'] as String,
    pageId: json['page_id'] as String,
    type: json['type'] as String,
    content: Map<String, dynamic>.from(json['content'] as Map? ?? const {}),
    position: json['position'] as int? ?? 0,
    tableId: json['table_id'] as String?,
  );

  BlockRecord copyWith({
    Map<String, dynamic>? content,
    int? position,
    String? tableId,
  }) => BlockRecord(
    id: id,
    pageId: pageId,
    type: type,
    content: content ?? this.content,
    position: position ?? this.position,
    tableId: tableId ?? this.tableId,
  );
}
