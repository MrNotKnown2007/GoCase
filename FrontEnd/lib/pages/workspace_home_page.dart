import 'package:flutter/material.dart';

import '../models/editor_models.dart';
import '../services/api_service.dart';
import '../services/editor_service.dart';
import '../services/document_api.dart';
import '../widgets/editor_dialogs.dart';
import 'page_editor_page.dart';
import 'library_page.dart';
import 'access_page.dart';
import 'profile_page.dart';

typedef WorkspaceLogout = Future<void> Function(BuildContext context);

class WorkspaceHomePage extends StatefulWidget {
  const WorkspaceHomePage({
    super.key,
    required this.profile,
    required this.onLogout,
  });
  final UserProfile profile;
  final WorkspaceLogout onLogout;
  @override
  State<WorkspaceHomePage> createState() => _WorkspaceHomePageState();
}

class _WorkspaceHomePageState extends State<WorkspaceHomePage> {
  final _api = EditorService.instance;
  final _scaffold = GlobalKey<ScaffoldState>();
  final _editorKeys = <String, GlobalKey<PageEditorState>>{};
  List<WorkspaceRecord> _workspaces = [];
  List<PageRecord> _pages = [], _opened = [];
  WorkspaceRecord? _workspace;
  String? _active;
  bool _deleting = false;
  bool _library = false, _split = false, _busy = false;
  int _loadVersion = 0;
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _run(Future<void> Function() work) async {
    try {
      await work();
    } catch (e) {
      if (mounted) notice(context, errorText(e));
    }
  }

  Future<void> _load({String? workspaceId}) async {
    final version = ++_loadVersion;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final workspaces = await _api.workspaces();
      final matches = workspaces.where(
        (w) => w.id == (workspaceId ?? _workspace?.id),
      );
      final selected = matches.isNotEmpty
          ? matches.first
          : workspaces.firstOrNull;
      final pages = selected == null
          ? <PageRecord>[]
          : await _api.pages(selected.id);
      if (!mounted || version != _loadVersion) return;
      setState(() {
        _workspaces = workspaces;
        _workspace = selected;
        _pages = pages;
        if (selected != null) {
          final visible = {for (final p in pages) p.id: p};
          _opened = _opened
              .where(
                (p) =>
                    p.workspaceId != selected.id || visible.containsKey(p.id),
              )
              .map((p) => visible[p.id] ?? p)
              .toList();
          if (!_opened.any((p) => p.id == _active)) _active = null;
        }
        _busy = false;
      });
    } catch (e) {
      if (mounted && version == _loadVersion) {
        setState(() {
          _busy = false;
          _error = errorText(e);
        });
      }
    }
  }

  Future<void> _open(String id) async {
    _scaffold.currentState?.closeDrawer();
    await _run(() async {
      final page = PageRecord.fromJson(
        Map<String, dynamic>.from(await DocumentApi.request('/pages/$id')),
      );
      if (!mounted) return;
      setState(() {
        if (!_opened.any((p) => p.id == id)) {
          _opened = [..._opened, page];
        } else {
          _opened = _opened.map((p) => p.id == id ? page : p).toList();
        }
        _active = id;
        _library = false;
      });
    });
  }

  Future<bool> _saveEditors() async {
    for (final key in _editorKeys.values) {
      if (await key.currentState?.saveBeforeClose() == false) {
        if (mounted) {
          notice(
            context,
            'Есть несохранённые изменения. Повторите сохранение в редакторе.',
          );
        }
        return false;
      }
    }
    return true;
  }

  Future<void> _close(PageRecord p) async {
    if (await _editorKeys[p.id]?.currentState?.saveBeforeClose() == false) {
      if (mounted) {
        notice(
          context,
          'Документ не сохранён. Нажмите «Повторить» в редакторе.',
        );
      }
      return;
    }
    if (!mounted) return;
    setState(() {
      _opened.removeWhere((v) => v.id == p.id);
      _editorKeys.remove(p.id);
      if (_active == p.id) _active = _opened.firstOrNull?.id;
    });
  }

  Future<void> _createWorkspace() async {
    final name = await askText(context, 'Название пространства');
    if (name == null) return;
    await _run(() async {
      final w = await _api.createWorkspace(name);
      await _load(workspaceId: w.id);
    });
  }

  Future<void> _createPage({PageRecord? parent}) async {
    if (_workspace == null) return;
    final title = await askText(
      context,
      'Название страницы',
      initial: 'Новая страница',
    );
    if (title == null) return;
    await _run(() async {
      final p = await _api.createPage(
        _workspace!.id,
        title,
        parentId: parent?.id,
      );
      await _load();
      await _open(p.id);
    });
  }

  Future<void> _workspaceAction(WorkspaceRecord w, String action) async {
    if (!await _saveEditors() || !mounted) return;
    if (action == 'members') {
      await Navigator.push(
        context,
        MaterialPageRoute(
          builder: (_) => AccessPage(id: w.id, owner: w.role == 'owner'),
        ),
      );
    } else if (action == 'rename') {
      final name = await askText(
        context,
        'Название пространства',
        initial: w.name,
      );
      if (name != null) {
        await _run(() async {
          await _api.updateWorkspace(w.id, name);
          await _load();
        });
      }
    } else if (await confirm(
      context,
      'Удалить пространство?',
      '«${w.name}» и его содержимое будут удалены без восстановления.',
    )) {
      await _run(() async {
        await _api.deleteWorkspace(w.id);
        if (!mounted) return;
        setState(() {
          _opened.removeWhere((p) => p.workspaceId == w.id);
          _active = null;
        });
        await _load();
      });
    }
  }

  Future<void> _pageAction(PageRecord p, String action) async {
    if (_deleting ||
        (action != 'delete' && !await _saveEditors()) ||
        !mounted) {
      return;
    }
    await _run(() async {
      if (action == 'child') {
        await _createPage(parent: p);
        return;
      }
      if (action == 'rename') {
        final title = await askText(
          context,
          'Название страницы',
          initial: p.title,
        );
        if (title == null) return;
        _renamed(await _api.updatePage(p.id, title: title));
      } else if (action == 'favorite') {
        final favorites = await _api.favorites();
        if (favorites.any((f) => f.id == p.id)) {
          await _api.removeFavorite(p.id);
        } else {
          await _api.addFavorite(p.id);
        }
        if (mounted) notice(context, 'Избранное обновлено');
      } else if (action == 'duplicate') {
        final copy = await _api.duplicatePage(p);
        await _open(copy.id);
      } else if (action == 'move') {
        final excluded = <String>{p.id};
        bool changed;
        do {
          final before = excluded.length;
          excluded.addAll(
            _pages.where((v) => excluded.contains(v.parentId)).map((v) => v.id),
          );
          changed = before != excluded.length;
        } while (changed);
        if (!mounted) return;
        final target = await showDialog<String>(
          context: context,
          builder: (context) => SimpleDialog(
            title: const Text('Переместить страницу'),
            children: [
              SimpleDialogOption(
                onPressed: () => Navigator.pop(context, ''),
                child: const Text('В корень пространства'),
              ),
              for (final candidate in _pages.where(
                (v) => !excluded.contains(v.id) && v.canEdit,
              ))
                SimpleDialogOption(
                  onPressed: () => Navigator.pop(context, candidate.id),
                  child: Text(candidate.title),
                ),
            ],
          ),
        );
        if (target == null) return;
        await _api.movePage(p.id, parentId: target.isEmpty ? null : target);
      } else if (action == 'access') {
        await Navigator.push(
          context,
          MaterialPageRoute(
            builder: (_) =>
                AccessPage(id: p.id, owner: p.role == 'owner', page: true),
          ),
        );
      } else if (action == 'delete') {
        if (!await confirm(
          context,
          'В корзину?',
          'Страница «${p.title}» и вложенные страницы будут перемещены в корзину.',
        )) {
          return;
        }
        if (!mounted || _deleting) return;
        FocusScope.of(context).unfocus();
        setState(() => _deleting = true);
        try {
          // The server deletes the entire subtree, including open child tabs.
          if (!await _saveEditors() || !mounted) return;
          await _api.deletePage(p.id);
          if (!mounted) return;
          setState(() {
            _opened.removeWhere((v) => v.id == p.id);
            if (_active == p.id) _active = null;
          });
          await _load(workspaceId: p.workspaceId);
        } finally {
          if (mounted) setState(() => _deleting = false);
        }
        return;
      }
      await _load();
    });
  }

  void _renamed(PageRecord p) {
    if (!mounted) return;
    setState(() {
      _pages = _pages.map((v) => v.id == p.id ? p : v).toList();
      _opened = _opened.map((v) => v.id == p.id ? p : v).toList();
    });
  }

  Future<void> _invitations() async {
    await _run(() async {
      final items = await _api.invitations();
      if (!mounted) return;
      final selected = await showDialog<({String id, bool accept})>(
        context: context,
        builder: (context) => SimpleDialog(
          title: const Text('Приглашения'),
          children: [
            if (items.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Text('Новых приглашений нет'),
              ),
            for (final i in items)
              ListTile(
                title: Text(i['workspace_name']),
                subtitle: Text(
                  {
                        'owner': 'Владелец',
                        'editor': 'Редактор',
                        'reader': 'Читатель',
                      }[i['role']] ??
                      'Участник',
                ),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      tooltip: 'Принять',
                      icon: const Icon(Icons.check),
                      onPressed: () => Navigator.pop(context, (
                        id: i['workspace_id'] as String,
                        accept: true,
                      )),
                    ),
                    IconButton(
                      tooltip: 'Отклонить',
                      icon: const Icon(Icons.close),
                      onPressed: () => Navigator.pop(context, (
                        id: i['workspace_id'] as String,
                        accept: false,
                      )),
                    ),
                  ],
                ),
              ),
          ],
        ),
      );
      if (selected == null) return;
      if (selected.accept) {
        await _api.acceptInvitation(selected.id);
      } else {
        await _api.declineInvitation(selected.id);
      }
      await _load();
    });
  }

  List<Widget> _tree(String? parent, [int depth = 0]) => [
    for (final p in _pages.where((p) => p.parentId == parent)) ...[
      Padding(
        padding: EdgeInsets.only(left: (depth * 12).clamp(0, 100).toDouble()),
        child: ListTile(
          dense: true,
          selected: _active == p.id,
          title: Text(p.title, maxLines: 1, overflow: TextOverflow.ellipsis),
          leading: Icon(
            p.isPrivate ? Icons.lock_outline : Icons.description_outlined,
            size: 18,
          ),
          onTap: () => _open(p.id),
          trailing: SizedBox(
            width: 32,
            child: PopupMenuButton<String>(
              tooltip: 'Действия страницы',
              padding: EdgeInsets.zero,
              onSelected: (a) => _pageAction(p, a),
              itemBuilder: (_) => [
                const PopupMenuItem(
                  value: 'favorite',
                  child: Text('Добавить / убрать из избранного'),
                ),
                if (p.role == 'owner')
                  const PopupMenuItem(
                    value: 'access',
                    child: Text('Доступ и приватность'),
                  ),
                if (p.canEdit) ...[
                  const PopupMenuItem(
                    value: 'child',
                    child: Text('Создать подстраницу'),
                  ),
                  const PopupMenuItem(
                    value: 'rename',
                    child: Text('Переименовать'),
                  ),
                  const PopupMenuItem(
                    value: 'move',
                    child: Text('Переместить'),
                  ),
                  const PopupMenuItem(
                    value: 'duplicate',
                    child: Text('Дублировать с содержимым'),
                  ),
                  const PopupMenuItem(
                    value: 'delete',
                    child: Text('В корзину'),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
      ..._tree(p.id, depth + 1),
    ],
  ];
  Widget _sidebar() => Material(
    color: Colors.white,
    child: Column(
      children: [
        const ListTile(
          leading: Icon(Icons.grid_view_rounded),
          title: Text(
            'gocase',
            style: TextStyle(fontWeight: FontWeight.bold, fontSize: 24),
          ),
        ),
        ListTile(
          leading: const Icon(Icons.search),
          title: const Text('Документы и поиск'),
          selected: _library,
          onTap: () {
            _scaffold.currentState?.closeDrawer();
            setState(() => _library = true);
          },
        ),
        ListTile(
          leading: const Icon(Icons.mail_outline),
          title: const Text('Приглашения'),
          onTap: _invitations,
        ),
        Expanded(
          child: ListView(
            children: [
              ListTile(
                title: const Text('Пространства'),
                trailing: IconButton(
                  tooltip: 'Создать пространство',
                  onPressed: _createWorkspace,
                  icon: const Icon(Icons.add),
                ),
              ),
              for (final w in _workspaces)
                ListTile(
                  dense: true,
                  selected: w.id == _workspace?.id,
                  title: Text(w.name, overflow: TextOverflow.ellipsis),
                  leading: const Icon(Icons.work_outline, size: 18),
                  onTap: () {
                    _scaffold.currentState?.closeDrawer();
                    setState(() {
                      _library = false;
                      _active = null;
                    });
                    _load(workspaceId: w.id);
                  },
                  trailing: SizedBox(
                    width: 32,
                    child: PopupMenuButton<String>(
                      padding: EdgeInsets.zero,
                      onSelected: (a) => _workspaceAction(w, a),
                      itemBuilder: (_) => [
                        const PopupMenuItem(
                          value: 'members',
                          child: Text('Участники'),
                        ),
                        if (w.role == 'owner') ...[
                          const PopupMenuItem(
                            value: 'rename',
                            child: Text('Переименовать'),
                          ),
                          const PopupMenuItem(
                            value: 'delete',
                            child: Text('Удалить пространство'),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              if (_workspace != null)
                ListTile(
                  title: const Text('Страницы'),
                  trailing: _workspace!.role == 'reader'
                      ? null
                      : IconButton(
                          tooltip: 'Создать страницу',
                          onPressed: () => _createPage(),
                          icon: const Icon(Icons.add),
                        ),
                ),
              ..._tree(null),
            ],
          ),
        ),
        const Divider(height: 1),
        ListTile(
          title: Text(
            ApiService.instance.currentUser?.displayName ??
                widget.profile.displayName,
            overflow: TextOverflow.ellipsis,
          ),
          leading: const Icon(Icons.account_circle_outlined),
          subtitle: const Text('Профиль'),
          onTap: () async {
            if (!await _saveEditors() || !mounted) return;
            await Navigator.push(
              context,
              MaterialPageRoute(
                builder: (_) => ProfilePage(
                  onSessionEnded: () {
                    Navigator.pop(context);
                    widget.onLogout(context);
                  },
                ),
              ),
            );
            if (mounted) setState(() {});
          },
          trailing: IconButton(
            tooltip: 'Выйти',
            icon: const Icon(Icons.logout),
            onPressed: () async {
              if (await _saveEditors() && mounted) {
                await widget.onLogout(context);
              }
            },
          ),
        ),
      ],
    ),
  );
  Widget _content() => Column(
    children: [
      if (_busy) const LinearProgressIndicator(),
      if (_error != null)
        ListTile(
          title: Text(_error!),
          trailing: IconButton(
            onPressed: _load,
            icon: const Icon(Icons.refresh),
          ),
        ),
      if (_opened.isNotEmpty)
        SizedBox(
          height: 48,
          child: Row(
            children: [
              Expanded(
                child: ListView(
                  scrollDirection: Axis.horizontal,
                  children: [
                    for (final p in _opened)
                      Padding(
                        padding: const EdgeInsets.all(4),
                        child: InputChip(
                          label: Text(
                            p.title.length > 24
                                ? '${p.title.substring(0, 24)}…'
                                : p.title,
                          ),
                          selected: !_library && _active == p.id,
                          onPressed: () => setState(() {
                            _active = p.id;
                            _library = false;
                          }),
                          onDeleted: () => _close(p),
                        ),
                      ),
                  ],
                ),
              ),
              IconButton(
                tooltip: _split ? 'Один документ' : 'Документы рядом',
                onPressed: () => setState(() => _split = !_split),
                icon: Icon(
                  _split ? Icons.fullscreen : Icons.view_column_outlined,
                ),
              ),
            ],
          ),
        ),
      Expanded(
        child: Stack(
          children: [
            if (_library)
              Positioned.fill(
                child: LibraryPage(
                  onRestored: () => _load(),
                  onOpen: (item) async {
                    if (item['kind'] == 'workspace') {
                      await _load(workspaceId: item['id']);
                      if (mounted) {
                        setState(() {
                          _library = false;
                          _active = null;
                        });
                      }
                    } else {
                      await _open(item['page_id']);
                    }
                  },
                ),
              ),
            if (!_library && _active == null)
              Center(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      _workspace?.name ?? 'Создайте рабочее пространство',
                      style: const TextStyle(fontSize: 28),
                    ),
                    const SizedBox(height: 20),
                    if (_workspace != null && _workspace!.role != 'reader')
                      FilledButton.icon(
                        onPressed: () => _createPage(),
                        icon: const Icon(Icons.add),
                        label: const Text('Новая страница'),
                      ),
                  ],
                ),
              ),
            // Keep editors alive while navigating so pending saves are not lost.
            Positioned.fill(
              child: LayoutBuilder(
                builder: (_, bounds) {
                  final showSplit =
                      _split &&
                      bounds.maxWidth >= 700 &&
                      _opened.length > 1 &&
                      _active != null;
                  final secondary = _opened
                      .where((p) => p.id != _active)
                      .firstOrNull
                      ?.id;
                  return Stack(
                    children: [
                      for (final p in _opened)
                        Positioned(
                          key: ValueKey(p.id),
                          left: showSplit && p.id == secondary
                              ? bounds.maxWidth / 2
                              : 0,
                          width: showSplit
                              ? bounds.maxWidth / 2
                              : bounds.maxWidth,
                          top: 0,
                          bottom: 0,
                          child: Offstage(
                            offstage:
                                _library ||
                                (_active != p.id &&
                                    !(showSplit && p.id == secondary)),
                            child: PageEditorPage(
                              key: _editorKeys.putIfAbsent(
                                p.id,
                                () => GlobalKey<PageEditorState>(),
                              ),
                              page: p,
                              children: _pages
                                  .where((v) => v.parentId == p.id)
                                  .toList(),
                              onOpenPage: _open,
                              onChanged: _renamed,
                              onBack: () => setState(() => _active = null),
                              onDeleteRequested: () => _pageAction(p, 'delete'),
                            ),
                          ),
                        ),
                    ],
                  );
                },
              ),
            ),
          ],
        ),
      ),
    ],
  );
  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (_, bounds) {
      final compact = bounds.maxWidth < 850;
      return AbsorbPointer(
        absorbing: _deleting,
        child: Scaffold(
          key: _scaffold,
          appBar: compact ? AppBar(title: const Text('GoCase')) : null,
          drawer: compact ? Drawer(child: SafeArea(child: _sidebar())) : null,
          body: Row(
            children: [
              if (!compact) SizedBox(width: 270, child: _sidebar()),
              Expanded(child: _content()),
            ],
          ),
        ),
      );
    },
  );
}
