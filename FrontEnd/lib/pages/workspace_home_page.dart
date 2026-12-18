import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import '../models/editor_models.dart';
import '../services/api_service.dart';
import '../services/editor_service.dart';
import 'page_editor_page.dart';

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
  List<WorkspaceRecord> _workspaces = [];
  List<PageRecord> _pages = [];
  WorkspaceRecord? _selectedWorkspace;
  PageRecord? _openPage;
  final Set<String> _favoriteIds = <String>{};
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadWorkspaces();
  }

  Future<void> _loadWorkspaces({String? preferredId}) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final workspaces = await _api.workspaces();
      final preferred = workspaces.where((w) => w.id == preferredId);
      final current = _selectedWorkspace == null
          ? const <WorkspaceRecord>[]
          : workspaces.where((w) => w.id == _selectedWorkspace!.id);
      final selected = preferred.isNotEmpty
          ? preferred.first
          : current.isNotEmpty
          ? current.first
          : workspaces.isEmpty
          ? null
          : workspaces.first;
      final pages = selected == null
          ? <PageRecord>[]
          : await _api.pages(selected.id);
      final favoritePages = await _api.favorites();
      if (!mounted) return;
      setState(() {
        _workspaces = workspaces;
        _selectedWorkspace = selected;
        _pages = pages;
        _favoriteIds
          ..clear()
          ..addAll(favoritePages.map((page) => page.id));
        _loading = false;
      });
    } on DioException catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = _messageFor(error);
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = 'Не удалось загрузить рабочие пространства';
      });
    }
  }

  Future<void> _selectWorkspace(WorkspaceRecord workspace) async {
    setState(() {
      _selectedWorkspace = workspace;
      _openPage = null;
      _loading = true;
      _error = null;
    });
    try {
      final pages = await _api.pages(workspace.id);
      if (!mounted) return;
      setState(() {
        _pages = pages;
        _loading = false;
      });
    } on DioException catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = _messageFor(error);
      });
    }
  }

  Future<void> _createWorkspace() async {
    // Создание не зависит от модального TextField: это исключает падение
    // Flutter Web до отправки запроса. После создания пространство можно
    // переименовать через меню рядом с его названием.
    final name = 'Новое пространство ${_workspaces.length + 1}';
    try {
      final workspace = await _api.createWorkspace(name);
      await _loadWorkspaces(preferredId: workspace.id);
    } on DioException catch (error) {
      _showError(_messageFor(error));
    } catch (error) {
      _showError('Ошибка создания пространства: $error');
    }
  }

  Future<void> _renameWorkspace(WorkspaceRecord workspace) async {
    final name = await _askName(title: 'Переименовать пространство', hint: workspace.name, action: 'Сохранить');
    if (name == null) return;
    try {
      await _api.updateWorkspace(workspace.id, name);
      await _loadWorkspaces(preferredId: workspace.id);
    } on DioException catch (error) { _showError(_messageFor(error)); }
  }

  Future<void> _deleteWorkspace(WorkspaceRecord workspace) async {
    if (workspace.role != 'owner') { _showError('Только владелец может удалить пространство.'); return; }
    final ok = await showDialog<bool>(context: context, builder: (context) => AlertDialog(
      title: const Text('Удалить пространство?'),
      content: Text('«${workspace.name}» и все его страницы будут удалены.'),
      actions: [TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Отмена')), FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Удалить'))],
    ));
    if (ok != true) return;
    try { await _api.deleteWorkspace(workspace.id); await _loadWorkspaces(); }
    on DioException catch (error) { _showError(_messageFor(error)); }
  }

  Future<void> _inviteMember() async {
    final workspace = _selectedWorkspace;
    if (workspace == null || workspace.role != 'owner') return;
    final email = await _askName(title: 'Пригласить пользователя', hint: 'Email пользователя', action: 'Пригласить');
    if (email == null) return;
    try { await _api.invite(workspace.id, email, 'editor'); _showError('Приглашение отправлено.'); }
    on DioException catch (error) { _showError(_messageFor(error)); }
  }

  Future<void> _createPage({String? parentId}) async {
    final workspace = _selectedWorkspace;
    if (workspace == null) return;
    final title = parentId == null
        ? 'Новая страница ${_pages.length + 1}'
        : 'Новая подстраница';
    try {
      final page = await _api.createPage(
        workspace.id,
        title,
        parentId: parentId,
      );
      await _refreshPages(open: page);
    } on DioException catch (error) {
      _showError(_messageFor(error));
    }
  }

  Future<String?> _askName({
    required String title,
    required String hint,
    required String action,
  }) async {
    var input = '';
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: TextField(
          autofocus: true,
          maxLength: 200,
          decoration: InputDecoration(hintText: hint),
          onChanged: (value) => input = value,
          onSubmitted: (_) => Navigator.pop(context, input.trim()),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
          FilledButton(
          onPressed: () {
            final result = input.trim();
            if (result.isEmpty) return;
            Navigator.pop(context, result);
          },
            child: Text(action),
          ),
        ],
      ),
    );
    if (value == null || value.trim().isEmpty) return null;
    return value.trim();
  }

  Future<void> _refreshPages({PageRecord? open}) async {
    final workspace = _selectedWorkspace;
    if (workspace == null) return;
    final pages = await _api.pages(workspace.id);
    if (!mounted) return;
    setState(() {
      _pages = pages;
      _openPage = open;
    });
  }

  Future<void> _deletePage(PageRecord page) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Удалить страницу?'),
        content: Text('«${page.title}» будет удалена вместе с её блоками.'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Отмена'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Удалить'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      await _api.deletePage(page.id);
      await _refreshPages();
    } on DioException catch (error) {
      _showError(_messageFor(error));
    }
  }

  Future<void> _renamePage(PageRecord page) async {
    final title = await _askName(title: 'Переименовать страницу', hint: page.title, action: 'Сохранить');
    if (title == null) return;
    try {
      await _api.updatePage(page.id, title: title);
      await _refreshPages(open: page);
    } on DioException catch (error) { _showError(_messageFor(error)); }
  }

  Future<void> _toggleFavorite(PageRecord page) async {
    try {
      if (_favoriteIds.contains(page.id)) {
        await _api.removeFavorite(page.id);
        setState(() => _favoriteIds.remove(page.id));
      } else {
        await _api.addFavorite(page.id);
        setState(() => _favoriteIds.add(page.id));
      }
    } on DioException catch (error) {
      _showError(_messageFor(error));
    }
  }

  Future<void> _duplicatePage(PageRecord page) async {
    try {
      final copy = await _api.duplicatePage(page);
      await _refreshPages(open: copy);
    } on DioException catch (error) {
      _showError(_messageFor(error));
    }
  }

  Future<void> _movePageToRoot(PageRecord page) async {
    if (page.parentId == null) return;
    try {
      await _api.movePage(page.id);
      await _refreshPages();
    } on DioException catch (error) {
      _showError(_messageFor(error));
    }
  }

  void _showError(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  String _messageFor(DioException error) {
    final status = error.response?.statusCode;
    if (status == 401) return 'Сессия истекла. Войдите в аккаунт снова.';
    if (status == 403) return 'У вас недостаточно прав для этого действия.';
    if (status == 404) return 'Рабочее пространство или страница не найдены.';
    if (error.response == null)
      return 'Сервер недоступен. Проверьте подключение.';
    return 'Ошибка сервера ($status)';
  }

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final compact = constraints.maxWidth < 880;
      return Scaffold(
        backgroundColor: const Color(0xFFF7F7F7),
        appBar: compact
            ? AppBar(
                title: Text(
                  _openPage?.title ?? _selectedWorkspace?.name ?? 'Gocase',
                ),
                backgroundColor: Colors.white,
                surfaceTintColor: Colors.white,
                actions: [
                  if (_selectedWorkspace != null && _openPage == null)
                    IconButton(
                      tooltip: 'Новая страница',
                      onPressed: () => _createPage(),
                      icon: const Icon(Icons.add_rounded),
                    ),
                ],
              )
            : null,
        drawer: compact
            ? Drawer(child: SafeArea(child: _sidebar(closeAfterTap: true)))
            : null,
        body: Row(
          children: [
            if (!compact) SizedBox(width: 270, child: _sidebar()),
            Expanded(child: _buildMain()),
          ],
        ),
      );
    },
  );

  Widget _sidebar({bool closeAfterTap = false}) {
    void chooseWorkspace(WorkspaceRecord workspace) {
      if (closeAfterTap) Navigator.of(context).pop();
      _selectWorkspace(workspace);
    }

    void openPage(PageRecord page) {
      if (closeAfterTap) Navigator.of(context).pop();
      setState(() => _openPage = page);
    }

    return Container(
      color: Colors.white,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(22, 23, 18, 19),
            child: Row(
              children: [
                Icon(Icons.grid_view_rounded, size: 25),
                SizedBox(width: 10),
                Text(
                  'gocase',
                  style: TextStyle(fontWeight: FontWeight.w700, fontSize: 19),
                ),
              ],
            ),
          ),
          const Divider(height: 1),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 12, 8),
            child: Row(
              children: [
                const Expanded(
                  child: Text(
                    'РАБОЧИЕ ПРОСТРАНСТВА',
                    style: TextStyle(
                      fontSize: 10,
                      color: Color(0xFF77777C),
                      fontWeight: FontWeight.w700,
                      letterSpacing: .5,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Создать пространство',
                  onPressed: _createWorkspace,
                  icon: const Icon(Icons.add_rounded, size: 20),
                ),
              ],
            ),
          ),
          if (_loading && _workspaces.isEmpty)
            const Padding(
              padding: EdgeInsets.all(20),
              child: Center(child: CircularProgressIndicator()),
            )
          else
            for (final workspace in _workspaces)
              ListTile(
                dense: true,
                selected: _selectedWorkspace?.id == workspace.id,
                leading: const Icon(Icons.work_outline_rounded, size: 19),
                title: Text(
                  workspace.name,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                ),
                trailing: SizedBox(
                  width: 44,
                  child: PopupMenuButton<String>(
                    onSelected: (action) {
                      if (action == 'rename') _renameWorkspace(workspace);
                      if (action == 'invite') _inviteMember();
                      if (action == 'delete') _deleteWorkspace(workspace);
                    },
                    itemBuilder: (_) => [
                      const PopupMenuItem(value: 'rename', child: Text('Переименовать')),
                      if (workspace.role == 'owner') const PopupMenuItem(value: 'invite', child: Text('Пригласить пользователя')),
                      if (workspace.role == 'owner') const PopupMenuItem(value: 'delete', child: Text('Удалить')),
                    ],
                  ),
                ),
                onTap: () => chooseWorkspace(workspace),
              ),
          if (_selectedWorkspace != null) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(19, 12, 10, 4),
              child: Row(
                children: [
                  const Expanded(
                    child: Text(
                      'СТРАНИЦЫ',
                      style: TextStyle(
                        fontSize: 10,
                        color: Color(0xFF77777C),
                        fontWeight: FontWeight.w700,
                        letterSpacing: .6,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: 'Добавить страницу',
                    onPressed: () => _createPage(),
                    icon: const Icon(Icons.add_rounded, size: 19),
                  ),
                ],
              ),
            ),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.symmetric(horizontal: 8),
                children: _pageTree(null, 0, openPage),
              ),
            ),
          ] else
            const Spacer(),
          const Divider(height: 1),
          ListTile(
            leading: CircleAvatar(
              radius: 17,
              child: Text(
                widget.profile.initials,
                style: const TextStyle(fontSize: 11),
              ),
            ),
            title: Text(
              widget.profile.displayName,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
            subtitle: const Text('Выйти из аккаунта'),
            onTap: () => widget.onLogout(context),
          ),
        ],
      ),
    );
  }

  List<Widget> _pageTree(
    String? parentId,
    int depth,
    ValueChanged<PageRecord> onOpen,
  ) {
    final children = _pages.where((page) => page.parentId == parentId).toList()
      ..sort((a, b) => a.title.toLowerCase().compareTo(b.title.toLowerCase()));
    return [
      for (final page in children) ...[
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.only(left: 14 + depth * 14, right: 6),
          selected: _openPage?.id == page.id,
          leading: const Icon(Icons.description_outlined, size: 17),
          title: Text(page.title, maxLines: 1, overflow: TextOverflow.ellipsis),
          onTap: () => onOpen(page),
          trailing: SizedBox(
            width: 40,
            child: PopupMenuButton<String>(
              tooltip: 'Действия страницы',
              padding: EdgeInsets.zero,
              onSelected: (action) {
                if (action == 'child') _createPage(parentId: page.id);
                if (action == 'delete') _deletePage(page);
                if (action == 'rename') _renamePage(page);
                if (action == 'favorite') _toggleFavorite(page);
                if (action == 'duplicate') _duplicatePage(page);
                if (action == 'root') _movePageToRoot(page);
              },
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'child', child: Text('Добавить подстраницу')),
                PopupMenuItem(value: 'rename', child: Text('Переименовать')),
                PopupMenuItem(value: 'favorite', child: Text('Добавить в избранное')),
                PopupMenuItem(value: 'duplicate', child: Text('Дублировать')),
                PopupMenuItem(value: 'root', child: Text('Переместить в корень')),
                PopupMenuItem(value: 'delete', child: Text('Удалить')),
              ],
              child: const Icon(Icons.more_horiz_rounded, size: 18),
            ),
          ),
        ),
        ..._pageTree(page.id, depth + 1, onOpen),
      ],
    ];
  }

  Widget _buildMain() {
    if (_error != null) {
      return Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.cloud_off_outlined,
                size: 42,
                color: Color(0xFF77777C),
              ),
              const SizedBox(height: 14),
              Text(_error!, textAlign: TextAlign.center),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: _loadWorkspaces,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Повторить'),
              ),
            ],
          ),
        ),
      );
    }
    if (_loading) return const Center(child: CircularProgressIndicator());
    final page = _openPage;
    if (page != null) {
      return PageEditorPage(
        key: ValueKey(page.id),
        page: page,
        onBack: () => setState(() => _openPage = null),
        onDeleted: () async {
          setState(() => _openPage = null);
          await _refreshPages();
        },
      );
    }
    final workspace = _selectedWorkspace;
    if (workspace == null) {
      return _EmptyWorkspaces(onCreate: _createWorkspace);
    }
    return _WorkspaceOverview(
      workspace: workspace,
      pages: _pages.where((page) => page.parentId == null).toList(),
      onCreatePage: () => _createPage(),
      onOpenPage: (page) => setState(() => _openPage = page),
    );
  }
}

class _WorkspaceOverview extends StatelessWidget {
  const _WorkspaceOverview({
    required this.workspace,
    required this.pages,
    required this.onCreatePage,
    required this.onOpenPage,
  });

  final WorkspaceRecord workspace;
  final List<PageRecord> pages;
  final VoidCallback onCreatePage;
  final ValueChanged<PageRecord> onOpenPage;

  @override
  Widget build(BuildContext context) => Center(
    child: SizedBox(
      height: MediaQuery.sizeOf(context).height,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 920),
        child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              workspace.name,
              style: Theme.of(context).textTheme.headlineMedium
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            if (workspace.description.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text(
                workspace.description,
                style: const TextStyle(color: Color(0xFF77777C)),
              ),
            ],
            const SizedBox(height: 28),
            Row(
              children: [
                const Expanded(
                  child: Text(
                    'Страницы',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
                  ),
                ),
                FilledButton.icon(
                  onPressed: onCreatePage,
                  icon: const Icon(Icons.add_rounded),
                  label: const Text('Новая страница'),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Expanded(
              child: pages.isEmpty
                  ? Center(
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(
                            Icons.article_outlined,
                            size: 45,
                            color: Color(0xFF9A9A9E),
                          ),
                          const SizedBox(height: 12),
                          const Text(
                            'Здесь пока пусто. Создайте страницу и добавьте блоки.',
                          ),
                          const SizedBox(height: 12),
                          OutlinedButton.icon(
                            onPressed: onCreatePage,
                            icon: const Icon(Icons.add_rounded),
                            label: const Text('Создать страницу'),
                          ),
                        ],
                      ),
                    )
                  : ListView.separated(
                      itemCount: pages.length,
                      separatorBuilder: (_, __) => const SizedBox(height: 8),
                      itemBuilder: (context, index) {
                        final page = pages[index];
                        return Card(
                          elevation: 0,
                          color: Colors.white,
                          child: ListTile(
                            leading: const Icon(Icons.description_outlined),
                            title: Text(page.title),
                            subtitle: const Text(
                              'Открыть страницу и редактировать блоки',
                            ),
                            trailing: const Icon(Icons.chevron_right_rounded),
                            onTap: () => onOpenPage(page),
                          ),
                        );
                      },
                    ),
            ),
          ],
        ),
        ),
      ),
    ),
  );
}

class _EmptyWorkspaces extends StatelessWidget {
  const _EmptyWorkspaces({required this.onCreate});
  final VoidCallback onCreate;

  @override
  Widget build(BuildContext context) => Center(
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(
          Icons.work_outline_rounded,
          size: 50,
          color: Color(0xFF77777C),
        ),
        const SizedBox(height: 15),
        const Text(
          'Создайте рабочее пространство',
          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 8),
        const Text('В нём будут храниться страницы и блоки.'),
        const SizedBox(height: 16),
        FilledButton.icon(
          onPressed: onCreate,
          icon: const Icon(Icons.add_rounded),
          label: const Text('Создать пространство'),
        ),
      ],
    ),
  );
}
