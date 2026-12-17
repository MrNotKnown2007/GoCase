import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import '../models/editor_models.dart';
import '../services/editor_service.dart';
import '../widgets/audio_player.dart';

class PageEditorPage extends StatefulWidget {
  const PageEditorPage({
    super.key,
    required this.page,
    required this.onBack,
    required this.onDeleted,
  });

  final PageRecord page;
  final VoidCallback onBack;
  final VoidCallback onDeleted;

  @override
  State<PageEditorPage> createState() => _PageEditorPageState();
}

class _PageEditorPageState extends State<PageEditorPage> {
  final _api = EditorService.instance;
  final _title = TextEditingController();
  Timer? _titleTimer;
  List<BlockRecord> _blocks = [];
  bool _loading = true;
  bool _savingTitle = false;
  String? _saveMessage;

  @override
  void initState() {
    super.initState();
    _title.text = widget.page.title;
    _loadBlocks();
  }

  @override
  void dispose() {
    _titleTimer?.cancel();
    _title.dispose();
    super.dispose();
  }

  Future<void> _loadBlocks() async {
    setState(() => _loading = true);
    try {
      final blocks = await _api.blocks(widget.page.id);
      if (!mounted) return;
      setState(() {
        _blocks = blocks;
        _loading = false;
        _saveMessage = 'Сохранено';
      });
    } on DioException catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _saveMessage = _errorMessage(error);
      });
    }
  }

  void _titleChanged(String value) {
    _titleTimer?.cancel();
    setState(() {
      _savingTitle = true;
      _saveMessage = 'Сохранение…';
    });
    _titleTimer = Timer(const Duration(milliseconds: 600), () async {
      final trimmed = value.trim();
      if (trimmed.isEmpty) {
        if (mounted) setState(() => _savingTitle = false);
        return;
      }
      try {
        await _api.updatePage(widget.page.id, title: trimmed);
        if (!mounted) return;
        setState(() {
          _savingTitle = false;
          _saveMessage = 'Сохранено';
        });
      } on DioException catch (error) {
        if (!mounted) return;
        setState(() {
          _savingTitle = false;
          _saveMessage = _errorMessage(error);
        });
      }
    });
  }

  Future<void> _addBlock(String type) async {
    if (type == 'table') {
      final name = await _askTableName();
      if (name == null) return;
      try {
        await _api.createTable(widget.page.id, name);
        await _loadBlocks();
      } on DioException catch (error) {
        _notice(_errorMessage(error));
      }
      return;
    }
    final initial = switch (type) {
      'text' => <String, dynamic>{'text': ''},
      'heading' => <String, dynamic>{'text': ''},
      'list' => <String, dynamic>{'text': ''},
      'quote' => <String, dynamic>{'text': ''},
      'code' => <String, dynamic>{'code': ''},
      'image' => <String, dynamic>{'url': ''},
      'audio' => <String, dynamic>{'url': ''},
      'video' => <String, dynamic>{'url': ''},
      'file' => <String, dynamic>{'url': '', 'name': ''},
      'link' => <String, dynamic>{'url': '', 'label': ''},
      'bookmark' => <String, dynamic>{'url': '', 'label': ''},
      'subpage' => <String, dynamic>{'title': 'Подстраница'},
      _ => <String, dynamic>{},
    };
    try {
      final block = await _api.createBlock(widget.page.id, type, initial);
      if (!mounted) return;
      setState(() {
        _blocks = [..._blocks, block];
        _saveMessage = 'Сохранено';
      });
    } on DioException catch (error) {
      _notice(_errorMessage(error));
    }
  }

  Future<String?> _askTableName() async {
    final controller = TextEditingController(text: 'Новая таблица');
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Добавить таблицу'),
        content: TextField(
          controller: controller,
          autofocus: true,
          maxLength: 200,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Создать'),
          ),
        ],
      ),
    );
    Future<void>.delayed(const Duration(milliseconds: 300), controller.dispose);
    if (name == null || name.trim().isEmpty) return null;
    return name.trim();
  }

  Future<void> _chooseBlock() async {
    final type = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: ListView(
          shrinkWrap: true,
          children: [
            const ListTile(
              title: Text(
                'Добавить блок',
                style: TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
            _blockChoice(context, 'text', 'Текст', Icons.notes_rounded),
            _blockChoice(context, 'heading', 'Заголовок', Icons.title_rounded),
            _blockChoice(
              context,
              'list',
              'Список',
              Icons.format_list_bulleted_rounded,
            ),
            _blockChoice(
              context,
              'quote',
              'Цитата',
              Icons.format_quote_rounded,
            ),
            _blockChoice(
              context,
              'table',
              'Таблица',
              Icons.table_chart_outlined,
            ),
            _blockChoice(
              context,
              'image',
              'Изображение по ссылке',
              Icons.image_outlined,
            ),
            _blockChoice(
              context,
              'audio',
              'Аудио по ссылке',
              Icons.music_note_rounded,
            ),
            _blockChoice(
              context,
              'video',
              'Видео по ссылке',
              Icons.videocam_outlined,
            ),
            _blockChoice(
              context,
              'file',
              'Файл или ссылка',
              Icons.attach_file_rounded,
            ),
            _blockChoice(context, 'code', 'Код', Icons.code_rounded),
            _blockChoice(
              context,
              'divider',
              'Разделитель',
              Icons.horizontal_rule_rounded,
            ),
            const SizedBox(height: 12),
          ],
        ),
      ),
    );
    if (type != null) await _addBlock(type);
  }

  Widget _blockChoice(
    BuildContext context,
    String type,
    String label,
    IconData icon,
  ) => ListTile(
    leading: Icon(icon),
    title: Text(label),
    onTap: () => Navigator.pop(context, type),
  );

  Future<void> _saveBlock(
    BlockRecord block,
    Map<String, dynamic> content,
  ) async {
    setState(() => _saveMessage = 'Сохранение…');
    try {
      await _api.updateBlock(block.id, content);
      if (!mounted) return;
      setState(() => _saveMessage = 'Сохранено');
    } on DioException catch (error) {
      if (mounted) {
        setState(() => _saveMessage = _errorMessage(error));
        _notice(_errorMessage(error));
      }
    }
  }

  Future<void> _deleteBlock(BlockRecord block) async {
    try {
      await _api.deleteBlock(block.id);
      if (!mounted) return;
      setState(() {
        _blocks.removeWhere((item) => item.id == block.id);
        _saveMessage = 'Сохранено';
      });
    } on DioException catch (error) {
      _notice(_errorMessage(error));
    }
  }

  Future<void> _duplicateBlock(BlockRecord block) async {
    try {
      final copy = await _api.createBlock(
        widget.page.id,
        block.type,
        Map<String, dynamic>.from(block.content),
      );
      if (!mounted) return;
      setState(() => _blocks = [..._blocks, copy]);
    } on DioException catch (error) {
      _notice(_errorMessage(error));
    }
  }

  Future<void> _reorder(int oldIndex, int newIndex) async {
    if (newIndex > oldIndex) newIndex--;
    final reordered = List<BlockRecord>.from(_blocks);
    final block = reordered.removeAt(oldIndex);
    reordered.insert(newIndex, block);
    setState(() {
      _blocks = reordered;
      _saveMessage = 'Сохранение порядка…';
    });
    try {
      await _api.reorderBlocks(
        widget.page.id,
        reordered.map((b) => b.id).toList(),
      );
      if (mounted) setState(() => _saveMessage = 'Сохранено');
    } on DioException catch (error) {
      if (!mounted) return;
      await _loadBlocks();
      _notice(_errorMessage(error));
    }
  }

  Future<void> _moveBlockToColumn(BlockRecord block, int column) async {
    final updated = {...block.content, 'column': column};
    setState(() {
      _blocks = _blocks
          .map((item) => item.id == block.id ? item.copyWith(content: updated) : item)
          .toList();
      _saveMessage = 'Сохранение расположения…';
    });
    try {
      await _api.updateBlock(block.id, updated);
      if (mounted) setState(() => _saveMessage = 'Сохранено');
    } on DioException catch (error) {
      if (mounted) {
        await _loadBlocks();
        _notice(_errorMessage(error));
      }
    }
  }

  Future<void> _deletePage() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Удалить страницу?'),
        content: Text('«${widget.page.title}» и её блоки будут удалены.'),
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
      await _api.deletePage(widget.page.id);
      widget.onDeleted();
    } on DioException catch (error) {
      _notice(_errorMessage(error));
    }
  }

  void _notice(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
  }

  String _errorMessage(DioException error) {
    final status = error.response?.statusCode;
    if (status == 401) return 'Сессия истекла. Войдите снова.';
    if (status == 403) return 'У вас нет права редактировать эту страницу.';
    if (error.response == null)
      return 'Сервер недоступен. Изменение не сохранено.';
    return 'Не удалось сохранить изменение ($status)';
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Container(
        height: 54,
        padding: const EdgeInsets.symmetric(horizontal: 20),
        decoration: const BoxDecoration(
          color: Colors.white,
          border: Border(bottom: BorderSide(color: Color(0xFFE9E9EB))),
        ),
        child: Row(
          children: [
            IconButton(
              tooltip: 'К страницам',
              onPressed: widget.onBack,
              icon: const Icon(Icons.arrow_back_rounded),
            ),
            const Text(
              'Страница',
              style: TextStyle(color: Color(0xFF77777C), fontSize: 13),
            ),
            const Spacer(),
            Text(
              _saveMessage ?? 'Сохранено',
              style: const TextStyle(fontSize: 12, color: Color(0xFF77777C)),
            ),
            const SizedBox(width: 8),
            IconButton(
              tooltip: 'Удалить страницу',
              onPressed: _deletePage,
              icon: const Icon(Icons.more_horiz_rounded),
            ),
          ],
        ),
      ),
      Expanded(
        child: _loading
            ? const Center(child: CircularProgressIndicator())
            : Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 850),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(32, 32, 32, 18),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        TextField(
                          controller: _title,
                          onChanged: _titleChanged,
                          style: const TextStyle(
                            fontSize: 34,
                            fontWeight: FontWeight.w700,
                            letterSpacing: -.8,
                          ),
                          decoration: const InputDecoration(
                            border: InputBorder.none,
                            hintText: 'Без названия',
                            contentPadding: EdgeInsets.zero,
                          ),
                        ),
                        const SizedBox(height: 12),
                        Row(
                          children: [
                            FilledButton.tonalIcon(
                              onPressed: _chooseBlock,
                              icon: const Icon(Icons.add_rounded, size: 18),
                              label: const Text('Добавить блок'),
                            ),
                            const SizedBox(width: 10),
                            const Text(
                              'Перетаскивайте блоки между колонками за ⋮⋮',
                              style: TextStyle(
                                fontSize: 12,
                                color: Color(0xFF88888C),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 18),
                        Expanded(
                          child: _blocks.isEmpty
                              ? _EmptyPage(onAdd: _chooseBlock)
                              : _NotionColumns(
                                  blocks: _blocks,
                                  onMove: _moveBlockToColumn,
                                  onSave: _saveBlock,
                                  onDelete: _deleteBlock,
                                  onDuplicate: _duplicateBlock,
                                  onTableChanged: _loadBlocks,
                                ),
                        ),
                        if (_savingTitle)
                          const LinearProgressIndicator(minHeight: 2),
                      ],
                    ),
                  ),
                ),
              ),
      ),
    ],
  );
}

class _NotionColumns extends StatelessWidget {
  const _NotionColumns({
    required this.blocks,
    required this.onMove,
    required this.onSave,
    required this.onDelete,
    required this.onDuplicate,
    required this.onTableChanged,
  });

  final List<BlockRecord> blocks;
  final Future<void> Function(BlockRecord, int) onMove;
  final Future<void> Function(BlockRecord, Map<String, dynamic>) onSave;
  final Future<void> Function(BlockRecord) onDelete;
  final Future<void> Function(BlockRecord) onDuplicate;
  final Future<void> Function() onTableChanged;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, constraints) {
      final count = constraints.maxWidth >= 760 ? 2 : 1;
      return Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (var column = 0; column < count; column++) ...[
            if (column > 0) const SizedBox(width: 14),
            Expanded(child: _column(context, column)),
          ],
        ],
      );
    },
  );

  Widget _column(BuildContext context, int column) {
    final columnBlocks = blocks
        .where(
          (block) =>
              ((block.content['column'] as num?)?.toInt() ?? 0) == column,
        )
        .toList();
    return DragTarget<BlockRecord>(
      onWillAcceptWithDetails: (_) => true,
      onAcceptWithDetails: (details) => onMove(details.data, column),
      builder: (context, candidates, _) => AnimatedContainer(
        duration: const Duration(milliseconds: 150),
        padding: const EdgeInsets.all(8),
        decoration: BoxDecoration(
          color: candidates.isNotEmpty
              ? const Color(0xFFEDE9FE)
              : const Color(0xFFF7F7F8),
          borderRadius: BorderRadius.circular(12),
          border: Border.all(
            color: candidates.isNotEmpty
                ? const Color(0xFF6950B5)
                : const Color(0xFFE5E5E7),
          ),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(5, 2, 5, 8),
              child: Text(
                column == 0 ? 'Основная колонка' : 'Колонка справа',
                style: const TextStyle(fontSize: 11, color: Color(0xFF88888C)),
              ),
            ),
            for (final block in columnBlocks)
              Draggable<BlockRecord>(
                data: block,
                maxSimultaneousDrags: 1,
                dragAnchorStrategy: pointerDragAnchorStrategy,
                feedback: Material(
                  color: Colors.transparent,
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 360),
                    child: Opacity(opacity: .85, child: _BlockPreview(block: block)),
                  ),
                ),
                childWhenDragging: Opacity(
                  opacity: .25,
                  child: _BlockRow(
                    block: block,
                    index: 0,
                    onSave: (content) => onSave(block, content),
                    onDelete: () => onDelete(block),
                    onDuplicate: block.type == 'table' ? null : () => onDuplicate(block),
                    onTableChanged: onTableChanged,
                  ),
                ),
                child: _BlockRow(
                  block: block,
                  index: 0,
                  onSave: (content) => onSave(block, content),
                  onDelete: () => onDelete(block),
                  onDuplicate: block.type == 'table' ? null : () => onDuplicate(block),
                  onTableChanged: onTableChanged,
                ),
              ),
            if (columnBlocks.isEmpty)
              const Padding(
                padding: EdgeInsets.symmetric(vertical: 22),
                child: Center(child: Text('Перетащите блок сюда', style: TextStyle(color: Color(0xFF99999D)))),
              ),
          ],
        ),
      ),
    );
  }
}

class _BlockPreview extends StatelessWidget {
  const _BlockPreview({required this.block});
  final BlockRecord block;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(color: Colors.white, borderRadius: BorderRadius.circular(10), boxShadow: const [BoxShadow(blurRadius: 12, color: Color(0x33000000))]),
    child: Text(
      block.content.isEmpty ? block.type : block.content.values.first.toString(),
      maxLines: 2,
      overflow: TextOverflow.ellipsis,
    ),
  );
}

class _EmptyPage extends StatelessWidget {
  const _EmptyPage({required this.onAdd});
  final VoidCallback onAdd;

  @override
  Widget build(BuildContext context) => Center(
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.note_add_outlined, size: 40, color: Color(0xFF99999D)),
        const SizedBox(height: 10),
        const Text(
          'Начните с первого блока',
          style: TextStyle(fontWeight: FontWeight.w600),
        ),
        const SizedBox(height: 8),
        const Text('Добавляйте текст, таблицы и медиа на это полотно.'),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          onPressed: onAdd,
          icon: const Icon(Icons.add_rounded),
          label: const Text('Выбрать блок'),
        ),
      ],
    ),
  );
}

class _BlockRow extends StatelessWidget {
  const _BlockRow({
    super.key,
    required this.block,
    required this.index,
    required this.onSave,
    required this.onDelete,
    required this.onDuplicate,
    required this.onTableChanged,
  });

  final BlockRecord block;
  final int index;
  final ValueChanged<Map<String, dynamic>> onSave;
  final VoidCallback onDelete;
  final VoidCallback? onDuplicate;
  final VoidCallback onTableChanged;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Tooltip(
          message: 'Перетащить блок',
          child: MouseRegion(
            cursor: SystemMouseCursors.grab,
            child: Container(
              width: 30,
              height: 42,
              alignment: Alignment.topCenter,
              padding: const EdgeInsets.only(top: 13, right: 5),
              child: const Icon(
                Icons.drag_indicator_rounded,
                color: Color(0xFFB2B2B5),
                size: 21,
              ),
            ),
          ),
        ),
        Expanded(child: _blockContent(context)),
        PopupMenuButton<String>(
          tooltip: 'Действия блока',
          onSelected: (value) {
            if (value == 'delete') onDelete();
            if (value == 'duplicate') onDuplicate?.call();
          },
          itemBuilder: (_) => [
            if (onDuplicate != null)
              const PopupMenuItem(
                value: 'duplicate',
                child: Text('Дублировать'),
              ),
            const PopupMenuItem(value: 'delete', child: Text('Удалить')),
          ],
          child: const Padding(
            padding: EdgeInsets.only(top: 13, left: 3),
            child: Icon(
              Icons.more_horiz_rounded,
              size: 19,
              color: Color(0xFF99999D),
            ),
          ),
        ),
      ],
    ),
  );

  Widget _blockContent(BuildContext context) {
    if (block.type == 'divider') {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 15),
        child: Divider(height: 1),
      );
    }
    if (block.type == 'table' && block.tableId != null) {
      return _TableBlock(tableId: block.tableId!, onChanged: onTableChanged);
    }
    return _EditableBlock(block: block, onSave: onSave);
  }
}

class _EditableBlock extends StatefulWidget {
  const _EditableBlock({required this.block, required this.onSave});
  final BlockRecord block;
  final ValueChanged<Map<String, dynamic>> onSave;

  @override
  State<_EditableBlock> createState() => _EditableBlockState();
}

class _EditableBlockState extends State<_EditableBlock> {
  late final TextEditingController _controller;
  Timer? _timer;

  String get _field => widget.block.type == 'code'
      ? 'code'
      : (widget.block.type == 'image' ||
            widget.block.type == 'audio' ||
            widget.block.type == 'video' ||
            widget.block.type == 'file' ||
            widget.block.type == 'link' ||
            widget.block.type == 'bookmark')
      ? 'url'
      : widget.block.type == 'subpage'
      ? 'title'
      : 'text';

  @override
  void initState() {
    super.initState();
    _controller = TextEditingController(
      text: widget.block.content[_field]?.toString() ?? '',
    );
  }

  @override
  void didUpdateWidget(covariant _EditableBlock oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.block.id != widget.block.id) {
      _controller.text = widget.block.content[_field]?.toString() ?? '';
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _controller.dispose();
    super.dispose();
  }

  void _changed(String value) {
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 650), () {
      if (!mounted) return;
      widget.onSave({...widget.block.content, _field: value});
    });
  }

  @override
  Widget build(BuildContext context) {
    final type = widget.block.type;
    final isHeading = type == 'heading';
    final isCode = type == 'code';
    final isQuote = type == 'quote';
    final isList = type == 'list';
    final url = _controller.text.trim();
    final parsed = Uri.tryParse(url);
    final hasUrl =
        parsed != null && (parsed.scheme == 'http' || parsed.scheme == 'https');

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (type == 'image' && hasUrl) ...[
          ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: Image.network(
              url,
              height: 260,
              fit: BoxFit.contain,
              alignment: Alignment.centerLeft,
              errorBuilder: (_, __, ___) => const _MediaHint(
                text: 'Изображение по этой ссылке недоступно',
              ),
            ),
          ),
          const SizedBox(height: 8),
        ],
        if (type == 'audio' && hasUrl)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: EmbeddedAudioPlayer(url: url, id: widget.block.id),
          )
        else if (type == 'audio' ||
            type == 'video' ||
            type == 'file' ||
            type == 'link' ||
            type == 'bookmark')
          _MediaHint(
            text: type == 'audio'
                ? 'Аудиофайл'
                : type == 'video'
                ? 'Видео'
                : type == 'image'
                ? 'Изображение'
                : 'Ссылка на материал',
            url: hasUrl ? url : null,
            icon: type == 'audio'
                ? Icons.music_note_rounded
                : type == 'video'
                ? Icons.play_circle_outline_rounded
                : Icons.open_in_new_rounded,
          ),
        TextField(
          controller: _controller,
          onChanged: _changed,
          minLines: isHeading
              ? 1
              : (type == 'image' ||
                    type == 'audio' ||
                    type == 'video' ||
                    type == 'file' ||
                    type == 'link' ||
                    type == 'bookmark')
              ? 1
              : 2,
          maxLines: isHeading
              ? 2
              : (type == 'image' ||
                    type == 'audio' ||
                    type == 'video' ||
                    type == 'file' ||
                    type == 'link' ||
                    type == 'bookmark')
              ? 1
              : 7,
          style: TextStyle(
            fontSize: isHeading
                ? 23
                : isCode
                ? 13
                : 15,
            fontWeight: isHeading ? FontWeight.w700 : FontWeight.normal,
            height: isCode ? 1.5 : 1.6,
            fontFamily: isCode ? 'monospace' : null,
            color: const Color(0xFF252527),
          ),
          decoration: InputDecoration(
            border: InputBorder.none,
            isDense: true,
            contentPadding: EdgeInsets.symmetric(
              vertical: isHeading ? 8 : 10,
              horizontal: isQuote ? 14 : 4,
            ),
            hintText: switch (type) {
              'heading' => 'Заголовок',
              'quote' => 'Цитата',
              'list' => 'Элемент списка',
              'code' => 'Вставьте код',
              'image' => 'Вставьте URL изображения',
              'audio' => 'Вставьте URL аудио',
              'video' => 'Вставьте URL видео',
              'file' => 'Вставьте ссылку на файл',
              'link' || 'bookmark' => 'Вставьте ссылку',
              _ => 'Напишите что-нибудь…',
            },
            filled: isCode || isQuote,
            fillColor: isCode
                ? const Color(0xFFF0F0F1)
                : const Color(0xFFF8F8F8),
          ),
        ),
        if (isList && _controller.text.isNotEmpty)
          const Align(
            alignment: Alignment.centerLeft,
            child: Padding(
              padding: EdgeInsets.only(left: 4, top: 2),
              child: Text(
                '•  Список',
                style: TextStyle(fontSize: 10, color: Color(0xFF99999D)),
              ),
            ),
          ),
      ],
    );
  }
}

class _MediaHint extends StatelessWidget {
  const _MediaHint({
    required this.text,
    this.url,
    this.icon = Icons.image_outlined,
  });
  final String text;
  final String? url;
  final IconData icon;

  @override
  Widget build(BuildContext context) => Container(
    margin: const EdgeInsets.only(bottom: 8),
    padding: const EdgeInsets.all(14),
    decoration: BoxDecoration(
      color: const Color(0xFFF1F1F2),
      borderRadius: BorderRadius.circular(10),
    ),
    child: Row(
      children: [
        Icon(icon, size: 19, color: const Color(0xFF66666B)),
        const SizedBox(width: 9),
        Expanded(
          child: Text(
            url ?? text,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontSize: 13),
          ),
        ),
        if (url != null)
          const Text(
            'URL',
            style: TextStyle(fontSize: 10, color: Color(0xFF88888C)),
          ),
      ],
    ),
  );
}

class _TableBlock extends StatefulWidget {
  const _TableBlock({required this.tableId, required this.onChanged});
  final String tableId;
  final VoidCallback onChanged;

  @override
  State<_TableBlock> createState() => _TableBlockState();
}

class _TableBlockState extends State<_TableBlock> {
  final _api = EditorService.instance;
  Map<String, dynamic>? _table;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final table = await _api.table(widget.tableId);
      if (!mounted) return;
      setState(() {
        _table = table;
        _loading = false;
        _error = null;
      });
    } on DioException catch (_) {
      if (mounted)
        setState(() {
          _loading = false;
          _error = 'Не удалось загрузить таблицу';
        });
    }
  }

  Future<void> _addRow() async {
    try {
      await _api.addTableRow(widget.tableId);
      await _load();
    } on DioException catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Не удалось добавить строку')),
        );
    }
  }

  Future<void> _addColumn() async {
    final controller = TextEditingController();
    final name = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Новый столбец'),
        content: TextField(
          controller: controller,
          autofocus: true,
          decoration: const InputDecoration(hintText: 'Название'),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Отмена'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Добавить'),
          ),
        ],
      ),
    );
    Future<void>.delayed(const Duration(milliseconds: 300), controller.dispose);
    if (name == null || name.isEmpty) return;
    try {
      await _api.addTableColumn(widget.tableId, name);
      await _load();
      widget.onChanged();
    } on DioException catch (_) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Не удалось добавить столбец')),
        );
    }
  }

  Future<String?> _askName(String title, String initial) async {
    final controller = TextEditingController(text: initial);
    final value = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: TextField(controller: controller, autofocus: true),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Отмена')),
          FilledButton(onPressed: () => Navigator.pop(context, controller.text.trim()), child: const Text('Сохранить')),
        ],
      ),
    );
    Future<void>.delayed(const Duration(milliseconds: 300), controller.dispose);
    return value == null || value.trim().isEmpty ? null : value.trim();
  }

  Future<void> _renameTable() async {
    final name = await _askName('Переименовать таблицу', _table!['name']?.toString() ?? 'Таблица');
    if (name == null) return;
    await _api.renameTable(widget.tableId, name);
    await _load();
    widget.onChanged();
  }

  Future<void> _deleteTable() async {
    await _api.deleteTable(widget.tableId);
    widget.onChanged();
  }

  Future<void> _renameColumn(Map<String, dynamic> column) async {
    final name = await _askName('Переименовать столбец', column['name'].toString());
    if (name == null) return;
    await _api.renameColumn(widget.tableId, column['id'].toString(), name);
    await _load();
  }

  Future<void> _deleteColumn(Map<String, dynamic> column) async {
    await _api.deleteColumn(widget.tableId, column['id'].toString());
    await _load();
  }

  Future<void> _deleteRow(Map<String, dynamic> row) async {
    await _api.deleteTableRow(widget.tableId, row['id'].toString());
    await _load();
  }

  dynamic _parse(String type, String value) {
    if (type == 'number') return num.tryParse(value);
    return value;
  }

  @override
  Widget build(BuildContext context) {
    if (_loading)
      return const Padding(
        padding: EdgeInsets.all(20),
        child: LinearProgressIndicator(),
      );
    if (_table == null) return Text(_error ?? 'Таблица недоступна');
    final columns = List<Map<String, dynamic>>.from(
      _table!['columns'] as List? ?? const [],
    );
    final rows = List<Map<String, dynamic>>.from(
      _table!['rows'] as List? ?? const [],
    );
    return Container(
      padding: const EdgeInsets.all(13),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xFFE5E5E7)),
        borderRadius: BorderRadius.circular(11),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(_table!['name']?.toString() ?? 'Таблица', style: const TextStyle(fontWeight: FontWeight.w600)),
              ),
              IconButton(tooltip: 'Переименовать', onPressed: _renameTable, icon: const Icon(Icons.edit_outlined, size: 18)),
              IconButton(tooltip: 'Удалить таблицу', onPressed: _deleteTable, icon: const Icon(Icons.delete_outline, size: 18)),
              TextButton.icon(
                onPressed: _addColumn,
                icon: const Icon(Icons.view_column_outlined, size: 17),
                label: const Text('Столбец'),
              ),
              TextButton.icon(
                onPressed: _addRow,
                icon: const Icon(Icons.add_rounded, size: 17),
                label: const Text('Строка'),
              ),
            ],
          ),
          const Divider(height: 1),
          if (columns.isEmpty)
            Padding(
              padding: const EdgeInsets.all(16),
              child: TextButton.icon(
                onPressed: _addColumn,
                icon: const Icon(Icons.add_rounded),
                label: const Text('Добавить первый столбец'),
              ),
            )
          else
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: DataTable(
                columns: [
                  for (final column in columns)
                    DataColumn(label: Row(mainAxisSize: MainAxisSize.min, children: [Text(column['name'].toString()), PopupMenuButton<String>(padding: EdgeInsets.zero, onSelected: (a) { if (a == 'rename') _renameColumn(column); if (a == 'delete') _deleteColumn(column); }, itemBuilder: (_) => const [PopupMenuItem(value: 'rename', child: Text('Переименовать')), PopupMenuItem(value: 'delete', child: Text('Удалить'))],)])),
                ],
                rows: [
                  for (final row in rows)
                    DataRow(
                      onLongPress: () => _deleteRow(row),
                      cells: [
                        for (final column in columns)
                          DataCell(
                            SizedBox(
                              width: 145,
                              child: TextFormField(
                                key: ValueKey(
                                  '${row['id']}-${column['id']}-${row['cells'][column['id']]}',
                                ),
                                initialValue:
                                    row['cells'][column['id']]?.toString() ??
                                    '',
                                decoration: const InputDecoration(
                                  border: InputBorder.none,
                                  hintText: 'Пусто',
                                ),
                                onFieldSubmitted: (value) async {
                                  final parsed = _parse(
                                    column['type'].toString(),
                                    value,
                                  );
                                  if (column['type'] == 'number' &&
                                      parsed == null &&
                                      value.isNotEmpty) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      const SnackBar(
                                        content: Text('Введите число'),
                                      ),
                                    );
                                    return;
                                  }
                                  try {
                                    await _api.updateCell(
                                      widget.tableId,
                                      row['id'].toString(),
                                      column['id'].toString(),
                                      parsed,
                                    );
                                    await _load();
                                    widget.onChanged();
                                  } on DioException catch (_) {
                                    if (mounted)
                                      ScaffoldMessenger.of(context)
                                          .showSnackBar(
                                            const SnackBar(
                                              content: Text(
                                                'Не удалось сохранить ячейку',
                                              ),
                                            ),
                                          );
                                  }
                                },
                              ),
                            ),
                          ),
                      ],
                    ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
