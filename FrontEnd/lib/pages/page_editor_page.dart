import 'dart:async';

import 'package:flutter/material.dart';

import '../models/editor_models.dart';
import '../services/editor_service.dart';
import '../services/document_api.dart';
import '../services/browser_files.dart' as browser;
import '../widgets/editor_dialogs.dart';
import '../widgets/audio_player.dart';
import 'table_editor.dart';
import 'file_preview.dart';

class PageEditorPage extends StatefulWidget {
  const PageEditorPage({
    super.key,
    required this.page,
    required this.onBack,
    required this.onDeleted,
    this.onChanged,
  });
  final PageRecord page;
  final VoidCallback onBack, onDeleted;
  final ValueChanged<PageRecord>? onChanged;
  @override
  State<PageEditorPage> createState() => PageEditorState();
}

class PageEditorState extends State<PageEditorPage> {
  final _api = EditorService.instance;
  final _title = TextEditingController();
  List<BlockRecord> _blocks = [];
  final Map<String, Map<String, dynamic>> _pending = {};
  String? _pendingTitle;
  Timer? _timer;
  Future<void>? _saving;
  bool _loading = true, _working = false;
  String _status = 'Загрузка…';
  String? _error;
  bool get writable => widget.page.canEdit;
  Future<bool> saveBeforeClose() async {
    await _flush();
    return _pending.isEmpty && _pendingTitle == null && !_working;
  }

  @override
  void initState() {
    super.initState();
    _title.text = widget.page.title;
    _load();
  }

  @override
  void didUpdateWidget(covariant PageEditorPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.page.title != widget.page.title && _pendingTitle == null) {
      _title.text = widget.page.title;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    // The queued request owns copied data; it can finish after this editor closes.
    _flush();
    _title.dispose();
    super.dispose();
  }

  void _update(VoidCallback fn) {
    if (mounted) setState(fn);
  }

  Future<void> _load() async {
    try {
      final blocks = await _api.blocks(widget.page.id);
      _update(() {
        _blocks = blocks;
        _loading = false;
        _error = null;
        _status = 'Сохранено';
      });
    } catch (e) {
      _update(() {
        _loading = false;
        _error = errorText(e);
      });
    }
  }

  void _schedule() {
    _timer?.cancel();
    _update(() => _status = 'Есть изменения…');
    _timer = Timer(const Duration(milliseconds: 450), _flush);
  }

  void _edit(BlockRecord b, Map<String, dynamic> delta) {
    if (!writable) return;
    final current = _blocks.firstWhere((v) => v.id == b.id);
    final content = {...current.content, ...delta};
    _pending[b.id] = content;
    _update(
      () => _blocks = _blocks
          .map((v) => v.id == b.id ? v.copyWith(content: content) : v)
          .toList(),
    );
    _schedule();
  }

  Future<void> _flush() async {
    _timer?.cancel();
    if (_saving != null) {
      await _saving;
      if (_error != null) return;
    }
    if (_pending.isEmpty && _pendingTitle == null) return;
    final future = _drain();
    _saving = future;
    await future;
    if (identical(_saving, future)) _saving = null;
  }

  Future<void> _drain() async {
    _update(() {
      _status = 'Сохранение…';
      _error = null;
    });
    try {
      while (_pending.isNotEmpty || _pendingTitle != null) {
        final title = _pendingTitle;
        if (title != null) {
          if (title.trim().isEmpty) {
            throw StateError('Название страницы не может быть пустым');
          }
          final p = await _api.updatePage(widget.page.id, title: title.trim());
          if (_pendingTitle == title) _pendingTitle = null;
          if (mounted) widget.onChanged?.call(p);
        }
        if (_pending.isNotEmpty) {
          final id = _pending.keys.first, content = _pending.values.first;
          await _api.updateBlock(id, content);
          if (identical(_pending[id], content)) _pending.remove(id);
        }
      }
      _update(() => _status = 'Сохранено');
    } catch (e) {
      _update(() {
        _error = errorText(e);
        _status = 'Не сохранено';
      });
    }
  }

  Future<void> _run(Future<void> Function() work) async {
    if (_working) return;
    _update(() => _working = true);
    try {
      await _flush();
      if (_pending.isNotEmpty || _pendingTitle != null) {
        throw StateError('Сначала сохраните изменения: нажмите «Повторить».');
      }
      await work();
    } catch (e) {
      if (mounted) notice(context, errorText(e));
    } finally {
      _update(() => _working = false);
    }
  }

  Future<void> _add(String type) => _run(() async {
    if (type == 'upload' || type == 'csv') {
      if (await DocumentApi.upload(widget.page.id, csv: type == 'csv')) {
        await _load();
      }
    } else if (type == 'table') {
      await _api.createTable(widget.page.id, 'Новая таблица');
      await _load();
    } else {
      final b = await _api.createBlock(widget.page.id, type, {
        if (['text', 'heading', 'list', 'quote'].contains(type)) 'text': '',
        if (type == 'code') 'code': '',
        if ([
          'image',
          'audio',
          'video',
          'file',
          'link',
          'bookmark',
        ].contains(type))
          'url': '',
      });
      _update(() => _blocks = [..._blocks, b]);
    }
  });
  Future<void> _move(String id, int column, String? before) => _run(() async {
    final old = _blocks.toList();
    final b = _blocks.firstWhere((v) => v.id == id);
    if (before == id) return;
    final content = {...b.content, 'column': column};
    final next = _blocks.where((v) => v.id != id).toList();
    final at = before == null
        ? next.length
        : next.indexWhere((v) => v.id == before);
    next.insert(at < 0 ? next.length : at, b.copyWith(content: content));
    _update(() => _blocks = next);
    try {
      await _api.updateBlock(id, content);
      await _api.reorderBlocks(widget.page.id, next.map((v) => v.id).toList());
    } catch (_) {
      _update(() => _blocks = old);
      await _load();
      rethrow;
    }
  });
  Future<void> _blockAction(BlockRecord b, String action) async {
    if (action == 'color' || action == 'background') {
      final color = await showDialog<String>(
        context: context,
        builder: (context) => SimpleDialog(
          title: const Text('Цвет блока'),
          children: [
            for (final entry in colors.entries)
              SimpleDialogOption(
                onPressed: () => Navigator.pop(context, entry.key),
                child: Row(
                  children: [
                    Container(
                      width: 20,
                      height: 20,
                      color: colorValue(entry.key),
                    ),
                    const SizedBox(width: 12),
                    Text(entry.value),
                  ],
                ),
              ),
            SimpleDialogOption(
              onPressed: () => Navigator.pop(context, 'reset'),
              child: const Text('По умолчанию'),
            ),
          ],
        ),
      );
      if (color == null) return;
      final style = Map<String, dynamic>.from(b.content['style'] as Map? ?? {});
      final key = action == 'color' ? 'text_color' : 'background_color';
      if (color == 'reset') {
        style.remove(key);
      } else {
        style[key] = color;
      }
      _edit(b, {'style': style});
      return;
    }
    if (action == 'left' || action == 'right') {
      await _move(b.id, action == 'left' ? 0 : 1, null);
      return;
    }
    if (action == 'up' || action == 'down') {
      final peers = _blocks.where((v) => columnOf(v) == columnOf(b)).toList();
      final i = peers.indexWhere((v) => v.id == b.id);
      if (action == 'up' && i > 0) {
        await _move(b.id, columnOf(b), peers[i - 1].id);
      }
      if (action == 'down' && i + 1 < peers.length) {
        await _move(
          b.id,
          columnOf(b),
          i + 2 < peers.length ? peers[i + 2].id : null,
        );
      }
      return;
    }
    if (action == 'delete' &&
        !await confirm(
          context,
          'Удалить блок?',
          'Блок будет удалён из документа.',
        )) {
      return;
    }
    await _run(() async {
      if (action == 'delete') {
        await _api.deleteBlock(b.id);
      }
      if (action == 'duplicate') {
        final current = _blocks.firstWhere((v) => v.id == b.id);
        await _api.createBlock(
          widget.page.id,
          b.type,
          Map<String, dynamic>.from(current.content),
        );
      }
      if (action == 'favorite') {
        await DocumentApi.request(
          '/files/${b.content['file_id']}/favorite',
          method: 'PUT',
        );
      }
      if (action == 'unfavorite') {
        await DocumentApi.request(
          '/files/${b.content['file_id']}/favorite',
          method: 'DELETE',
        );
      }
      await _load();
    });
  }

  static const colors = {
    '#202124': 'Тёмный',
    '#FFFFFF': 'Белый',
    '#6B4EFF': 'Фиолетовый',
    '#C62828': 'Красный',
    '#2E7D32': 'Зелёный',
    '#FFF3CD': 'Светло-жёлтый',
    '#E8DEF8': 'Светло-фиолетовый',
  };
  static Color? colorValue(dynamic hex) {
    if (hex is! String || !RegExp(r'^#[a-fA-F0-9]{6}$').hasMatch(hex)) {
      return null;
    }
    return Color(int.parse('FF${hex.substring(1)}', radix: 16));
  }

  int columnOf(BlockRecord b) =>
      (b.content['column'] as num?)?.toInt() == 1 ? 1 : 0;
  Widget _drop(int column, String? before) => DragTarget<String>(
    onWillAcceptWithDetails: (d) =>
        writable &&
        !_working &&
        _blocks.any((b) => b.id == d.data) &&
        d.data != before,
    onAcceptWithDetails: (d) => _move(d.data, column, before),
    builder: (_, candidates, _) => Container(
      height: before == null ? 48 : 16,
      decoration: BoxDecoration(
        color: candidates.isEmpty
            ? Colors.transparent
            : Colors.deepPurple.withValues(alpha: .18),
        border: candidates.isEmpty
            ? null
            : Border.all(color: Colors.deepPurple),
      ),
      child: candidates.isEmpty
          ? null
          : const Center(child: Text('Переместить сюда')),
    ),
  );
  Widget _block(BlockRecord b) {
    final style = b.content['style'] as Map? ?? {};
    return Container(
      key: ValueKey(b.id),
      padding: const EdgeInsets.all(6),
      decoration: BoxDecoration(
        color: colorValue(style['background_color']),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (writable)
            Draggable<String>(
              data: b.id,
              maxSimultaneousDrags: _working ? 0 : 1,
              feedback: Material(
                elevation: 8,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text('${b.type} • перемещение'),
                ),
              ),
              child: const MouseRegion(
                cursor: SystemMouseCursors.grab,
                child: Padding(
                  padding: EdgeInsets.symmetric(vertical: 14),
                  child: Icon(Icons.drag_indicator, size: 20),
                ),
              ),
            ),
          Expanded(
            child: b.tableId != null
                ? TableEditor(
                    key: ValueKey(b.tableId),
                    tableId: b.tableId!,
                    writable: writable && !_working,
                    onChanged: () {},
                  )
                : b.content['file_id'] != null
                ? _file(b)
                : _BlockInput(
                    key: ValueKey('input-${b.id}'),
                    block: b,
                    writable: writable && !_working,
                    color: colorValue(style['text_color']),
                    onChanged: (delta) => _edit(b, delta),
                  ),
          ),
          if (writable || b.content['file_id'] != null)
            SizedBox(
              width: 32,
              child: PopupMenuButton<String>(
                padding: EdgeInsets.zero,
                tooltip: 'Действия блока',
                onSelected: (a) => _blockAction(b, a),
                itemBuilder: (_) => [
                  if (b.content['file_id'] != null) ...[
                    const PopupMenuItem(
                      value: 'favorite',
                      child: Text('Файл в избранное'),
                    ),
                    const PopupMenuItem(
                      value: 'unfavorite',
                      child: Text('Убрать файл из избранного'),
                    ),
                  ],
                  if (writable) ...[
                    const PopupMenuItem(value: 'up', child: Text('Выше')),
                    const PopupMenuItem(value: 'down', child: Text('Ниже')),
                    const PopupMenuItem(
                      value: 'left',
                      child: Text('В левую колонку'),
                    ),
                    const PopupMenuItem(
                      value: 'right',
                      child: Text('В правую колонку'),
                    ),
                    const PopupMenuItem(
                      value: 'color',
                      child: Text('Цвет текста'),
                    ),
                    const PopupMenuItem(
                      value: 'background',
                      child: Text('Цвет фона'),
                    ),
                    if (b.tableId == null && b.content['file_id'] == null)
                      const PopupMenuItem(
                        value: 'duplicate',
                        child: Text('Дублировать блок'),
                      ),
                    const PopupMenuItem(
                      value: 'delete',
                      child: Text('Удалить блок'),
                    ),
                  ],
                ],
              ),
            ),
        ],
      ),
    );
  }

  Widget _file(BlockRecord b) => Wrap(
    crossAxisAlignment: WrapCrossAlignment.center,
    children: [
      Text(b.content['name']?.toString() ?? 'Файл'),
      IconButton(
        tooltip: 'Просмотреть',
        icon: const Icon(Icons.visibility_outlined),
        onPressed: () => showDialog(
          context: context,
          builder: (_) => FilePreview(
            fileId: b.content['file_id'],
            name: b.content['name'] ?? 'Файл',
          ),
        ),
      ),
      IconButton(
        tooltip: 'Скачать',
        icon: const Icon(Icons.download),
        onPressed: () => _run(
          () => DocumentApi.download(
            '/files/${b.content['file_id']}/content',
            b.content['name'] ?? 'file',
          ),
        ),
      ),
    ],
  );
  @override
  Widget build(BuildContext context) => Material(
    color: const Color(0xFFFAFAFA),
    child: Column(
      children: [
        Padding(
          padding: const EdgeInsets.all(8),
          child: Row(
            children: [
              IconButton(
                tooltip: 'Назад',
                onPressed: () => _run(() async {
                  widget.onBack();
                }),
                icon: const Icon(Icons.arrow_back),
              ),
              Expanded(
                child: Text(
                  writable ? _status : 'Только просмотр',
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              IconButton(
                tooltip: 'Экспорт Markdown',
                onPressed: () => _run(
                  () => DocumentApi.download(
                    '/pages/${widget.page.id}/export',
                    '${widget.page.title}.md',
                  ),
                ),
                icon: const Icon(Icons.download),
              ),
              if (writable)
                PopupMenuButton<String>(
                  tooltip: 'Страница',
                  onSelected: (a) async {
                    if (a == 'delete' &&
                        await confirm(
                          context,
                          'В корзину?',
                          'Страница будет доступна для восстановления в корзине.',
                        )) {
                      await _run(() async {
                        await _api.deletePage(widget.page.id);
                        widget.onDeleted();
                      });
                    }
                  },
                  itemBuilder: (_) => const [
                    PopupMenuItem(
                      value: 'delete',
                      child: Text('Переместить в корзину'),
                    ),
                  ],
                ),
            ],
          ),
        ),
        if (_error != null)
          ListTile(
            title: Text(_error!, style: const TextStyle(color: Colors.red)),
            trailing: TextButton(
              onPressed: _loading
                  ? null
                  : () {
                      if (_pending.isEmpty && _pendingTitle == null) {
                        _load();
                      } else {
                        _flush();
                      }
                    },
              child: const Text('Повторить'),
            ),
          ),
        if (_working || _loading) const LinearProgressIndicator(),
        Expanded(
          child: LayoutBuilder(
            builder: (_, bounds) => SingleChildScrollView(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextField(
                    controller: _title,
                    readOnly: !writable || _working,
                    maxLength: 200,
                    style: const TextStyle(
                      fontSize: 30,
                      fontWeight: FontWeight.bold,
                    ),
                    decoration: const InputDecoration(
                      hintText: 'Название страницы',
                      border: InputBorder.none,
                      counterText: '',
                    ),
                    onChanged: (v) {
                      _pendingTitle = v;
                      _schedule();
                    },
                  ),
                  if (writable)
                    Wrap(
                      spacing: 8,
                      children: [
                        PopupMenuButton<String>(
                          enabled: !_working,
                          onSelected: _add,
                          tooltip: 'Добавить блок',
                          itemBuilder: (_) => const [
                            PopupMenuItem(value: 'text', child: Text('Текст')),
                            PopupMenuItem(
                              value: 'heading',
                              child: Text('Заголовок'),
                            ),
                            PopupMenuItem(value: 'list', child: Text('Список')),
                            PopupMenuItem(
                              value: 'quote',
                              child: Text('Цитата'),
                            ),
                            PopupMenuItem(
                              value: 'divider',
                              child: Text('Разделитель'),
                            ),
                            PopupMenuItem(value: 'code', child: Text('Код')),
                            PopupMenuItem(
                              value: 'table',
                              child: Text('Таблица'),
                            ),
                            PopupMenuItem(
                              value: 'image',
                              child: Text('Изображение по URL'),
                            ),
                            PopupMenuItem(
                              value: 'audio',
                              child: Text('Аудио по URL'),
                            ),
                            PopupMenuItem(
                              value: 'video',
                              child: Text('Видео по URL'),
                            ),
                            PopupMenuItem(value: 'link', child: Text('Ссылка')),
                            PopupMenuItem(
                              value: 'bookmark',
                              child: Text('Закладка'),
                            ),
                            PopupMenuItem(
                              value: 'file',
                              child: Text('Файл по URL'),
                            ),
                          ],
                          child: const Padding(
                            padding: EdgeInsets.all(12),
                            child: Text('+ Добавить блок'),
                          ),
                        ),
                        TextButton.icon(
                          onPressed: _working ? null : () => _add('upload'),
                          icon: const Icon(Icons.upload_file),
                          label: const Text('Загрузить файл'),
                        ),
                        TextButton(
                          onPressed: _working ? null : () => _add('csv'),
                          child: const Text('Импорт CSV'),
                        ),
                      ],
                    ),
                  if (_blocks.isEmpty && !_loading)
                    const Padding(
                      padding: EdgeInsets.all(30),
                      child: Text('Пока нет блоков'),
                    ),
                  if (bounds.maxWidth < 760) ...[
                    for (final b in _blocks) ...[
                      if (writable) _drop(columnOf(b), b.id),
                      _block(b),
                    ],
                    if (writable) _drop(0, null),
                  ] else
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        for (var col = 0; col < 2; col++)
                          Expanded(
                            child: Padding(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 6,
                              ),
                              child: Column(
                                children: [
                                  for (final b in _blocks.where(
                                    (b) => columnOf(b) == col,
                                  )) ...[
                                    if (writable) _drop(col, b.id),
                                    _block(b),
                                  ],
                                  if (writable) _drop(col, null),
                                ],
                              ),
                            ),
                          ),
                      ],
                    ),
                ],
              ),
            ),
          ),
        ),
      ],
    ),
  );
}

class _BlockInput extends StatefulWidget {
  const _BlockInput({
    super.key,
    required this.block,
    required this.writable,
    required this.onChanged,
    this.color,
  });
  final BlockRecord block;
  final bool writable;
  final Color? color;
  final ValueChanged<Map<String, dynamic>> onChanged;
  @override
  State<_BlockInput> createState() => _BlockInputState();
}

class _BlockInputState extends State<_BlockInput> {
  late final _controller = TextEditingController(
    text: widget.block.content[field]?.toString() ?? '',
  );
  @override
  void didUpdateWidget(covariant _BlockInput oldWidget) {
    super.didUpdateWidget(oldWidget);
    final value = widget.block.content[field]?.toString() ?? '';
    if (value != _controller.text) {
      _controller.value = TextEditingValue(
        text: value,
        selection: TextSelection.collapsed(offset: value.length),
      );
    }
  }

  String get field => widget.block.type == 'code'
      ? 'code'
      : [
          'image',
          'audio',
          'video',
          'link',
          'file',
          'bookmark',
        ].contains(widget.block.type)
      ? 'url'
      : 'text';
  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final b = widget.block;
    if (b.type == 'divider') return const Divider();
    final url = b.content['url']?.toString() ?? '';
    final validUrl = ['http', 'https'].contains(Uri.tryParse(url)?.scheme);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        TextField(
          controller: _controller,
          readOnly: !widget.writable,
          minLines: 1,
          maxLines: null,
          style: TextStyle(
            color: widget.color,
            fontSize: b.type == 'heading' ? 24 : 15,
            fontWeight: b.type == 'heading'
                ? FontWeight.bold
                : FontWeight.normal,
            fontStyle: b.type == 'quote' ? FontStyle.italic : FontStyle.normal,
            fontFamily: b.type == 'code' ? 'monospace' : null,
          ),
          decoration: InputDecoration(
            border: InputBorder.none,
            hintText: field == 'url' ? 'https://…' : 'Введите текст',
            prefixText: b.type == 'list'
                ? '• '
                : b.type == 'quote'
                ? '❝ '
                : null,
          ),
          onChanged: (v) => widget.onChanged({field: v}),
        ),
        if (validUrl && b.type == 'image')
          Image.network(
            url,
            height: 200,
            fit: BoxFit.contain,
            errorBuilder: (_, _, _) => const Text('Изображение недоступно'),
          ),
        if (validUrl && b.type == 'audio')
          EmbeddedAudioPlayer(id: b.id, url: url),
        if (validUrl)
          TextButton(
            onPressed: () => browser.openUrl(url),
            child: const Text('Открыть ссылку'),
          ),
      ],
    );
  }
}
