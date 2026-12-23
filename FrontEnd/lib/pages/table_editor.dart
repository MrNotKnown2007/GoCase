import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../services/editor_service.dart';
import '../services/document_api.dart';
import '../widgets/editor_dialogs.dart';

class TableEditor extends StatefulWidget {
  const TableEditor({
    super.key,
    required this.tableId,
    required this.writable,
    required this.onChanged,
  });
  final String tableId;
  final bool writable;
  final VoidCallback onChanged;
  @override
  State<TableEditor> createState() => TableEditorState();
}

class TableEditorState extends State<TableEditor> {
  final _cellKeys = <String, GlobalKey<_InlineCellState>>{};
  final _horizontal = ScrollController();
  Future<bool> savePending() async {
    for (final key in _cellKeys.values.toList()) {
      if (key.currentState != null && !await key.currentState!.save())
        return false;
    }
    return true;
  }

  @override
  void dispose() {
    _horizontal.dispose();
    super.dispose();
  }

  Map<String, dynamic>? _table;
  bool _busy = false;
  String? _error;
  final _api = EditorService.instance;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final table = await _api.table(widget.tableId);
      if (mounted) {
        setState(() {
          _table = table;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _error = errorText(e));
    }
  }

  Future<void> _run(Future<void> Function() work) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      if (!await savePending()) return;
      await work();
      await _load();
      widget.onChanged();
    } catch (e) {
      if (mounted) {
        notice(context, errorText(e));
        setState(() => _error = errorText(e));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _column() async {
    final definition = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => const _ColumnDialog(),
    );
    if (definition != null) {
      await _run(() async {
        await DocumentApi.request(
          '/tables/${widget.tableId}/columns',
          method: 'POST',
          data: definition,
        );
      });
    }
  }

  Future<void> _appearance() async {
    final result = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _AppearanceDialog(
        initial: Map<String, dynamic>.from(_table!['appearance'] as Map? ?? {}),
      ),
    );
    if (result != null) {
      await _run(() async {
        await DocumentApi.request(
          '/tables/${widget.tableId}',
          method: 'PATCH',
          data: {'appearance': result},
        );
      });
    }
  }

  Color? _color(dynamic value) =>
      value is String && RegExp(r'^#[a-fA-F0-9]{6}$').hasMatch(value)
      ? Color(int.parse('FF${value.substring(1)}', radix: 16))
      : null;
  Future<void> _columnAction(Map column, String action) async {
    if (action == 'type') {
      final definition = await showDialog<Map<String, dynamic>>(
        context: context,
        builder: (_) => _ColumnDialog(initial: column),
      );
      if (definition != null) {
        await _run(() async {
          await DocumentApi.request(
            '/tables/${widget.tableId}/columns/${column['id']}',
            method: 'PATCH',
            data: definition,
          );
        });
      }
    } else if (action == 'rename') {
      final name = await askText(
        context,
        'Название столбца',
        initial: column['name'],
      );
      if (name != null) {
        await _run(() => _api.renameColumn(widget.tableId, column['id'], name));
      }
    } else if (await confirm(
      context,
      'Удалить столбец?',
      'Значения столбца будут удалены.',
    )) {
      await _run(() => _api.deleteColumn(widget.tableId, column['id']));
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_table == null) {
      return _error == null
          ? const LinearProgressIndicator()
          : TextButton(onPressed: _load, child: Text('$_error Повторить'));
    }
    final columns = _table!['columns'] as List, rows = _table!['rows'] as List;
    final appearance = _table!['appearance'] as Map? ?? {};
    final height = switch (appearance['density']) {
      'compact' => 36.0,
      'comfortable' => 64.0,
      _ => 48.0,
    };
    final textStyle = TextStyle(color: _color(appearance['text_color']));
    return Container(
      decoration: BoxDecoration(
        color: _color(appearance['background_color']),
        border: Border.all(
          color: _color(appearance['border_color']) ?? const Color(0xFFE0E0E0),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_busy) const LinearProgressIndicator(),
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(8),
              child: Text(_error!, style: const TextStyle(color: Colors.red)),
            ),
          Padding(
            padding: const EdgeInsets.all(8),
            child: Text(
              _table!['name'],
              style: textStyle.copyWith(fontWeight: FontWeight.bold),
            ),
          ),
          Wrap(
            spacing: 4,
            children: [
              IconButton(
                tooltip: 'Экспорт CSV',
                onPressed: () => _run(
                  () => DocumentApi.download(
                    '/tables/${widget.tableId}/export',
                    '${_table!['name']}.csv',
                  ),
                ),
                icon: const Icon(Icons.download, size: 18),
              ),
              if (widget.writable) ...[
                IconButton(
                  tooltip: 'Название таблицы',
                  icon: const Icon(Icons.edit, size: 18),
                  onPressed: () async {
                    final name = await askText(
                      context,
                      'Название таблицы',
                      initial: _table!['name'],
                    );
                    if (name != null) {
                      await _run(() => _api.renameTable(widget.tableId, name));
                    }
                  },
                ),
                IconButton(
                  tooltip: 'Внешний вид таблицы',
                  icon: const Icon(Icons.palette_outlined, size: 18),
                  onPressed: _appearance,
                ),
                TextButton(
                  onPressed: _busy ? null : _column,
                  child: const Text('+ Столбец'),
                ),
                TextButton(
                  onPressed: _busy
                      ? null
                      : () => _run(() => _api.addTableRow(widget.tableId)),
                  child: const Text('+ Строка'),
                ),
              ],
            ],
          ),
          LayoutBuilder(
            builder: (context, bounds) {
              final width = math.max(
                bounds.maxWidth,
                columns.length * 170.0 + 80,
              );
              final cellWidth = (width - 80) / math.max(1, columns.length) - 24;
              return Scrollbar(
                controller: _horizontal,
                thumbVisibility: true,
                scrollbarOrientation: ScrollbarOrientation.bottom,
                child: SingleChildScrollView(
                  controller: _horizontal,
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.only(bottom: 16),
                  child: SizedBox(
                    width: width,
                    child: DataTable(
                      columnSpacing: 12,
                      horizontalMargin: 12,
                      dataTextStyle: textStyle,
                      headingTextStyle: textStyle.copyWith(
                        fontWeight: FontWeight.bold,
                      ),
                      dataRowMinHeight: height,
                      dataRowMaxHeight: math.max(height, 100),
                      headingRowColor: WidgetStatePropertyAll(
                        _color(appearance['header_background_color']),
                      ),
                      border: appearance['show_borders'] == false
                          ? null
                          : TableBorder.all(
                              color:
                                  _color(appearance['border_color']) ??
                                  const Color(0xFFE0E0E0),
                            ),
                      columns: [
                        for (final c in columns)
                          DataColumn(
                            label: SizedBox(
                              width: cellWidth,
                              child: Row(
                                mainAxisSize: MainAxisSize.min,
                                children: [
                                  Flexible(
                                    child: Text(
                                      c['name'],
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                  if (widget.writable)
                                    PopupMenuButton<String>(
                                      tooltip: 'Столбец',
                                      padding: EdgeInsets.zero,
                                      onSelected: (a) => _columnAction(c, a),
                                      itemBuilder: (_) => const [
                                        PopupMenuItem(
                                          value: 'type',
                                          child: Text('Тип и параметры'),
                                        ),
                                        PopupMenuItem(
                                          value: 'rename',
                                          child: Text('Переименовать'),
                                        ),
                                        PopupMenuItem(
                                          value: 'delete',
                                          child: Text('Удалить'),
                                        ),
                                      ],
                                    ),
                                ],
                              ),
                            ),
                          ),
                        const DataColumn(label: Text('№')),
                      ],
                      rows: [
                        for (var index = 0; index < rows.length; index++)
                          DataRow(
                            color: appearance['striped'] == true && index.isOdd
                                ? WidgetStatePropertyAll(
                                    Colors.grey.withValues(alpha: .1),
                                  )
                                : null,
                            cells: [
                              for (final c in columns)
                                DataCell(
                                  SizedBox(
                                    width: cellWidth,
                                    child: _InlineCell(
                                      key: _cellKeys.putIfAbsent(
                                        '${rows[index]['id']}/${c['id']}',
                                        () => GlobalKey<_InlineCellState>(),
                                      ),
                                      column: c,
                                      value: rows[index]['cells'][c['id']],
                                      writable: widget.writable && !_busy,
                                      style: textStyle,
                                      onSave: (value) async {
                                        await _api.updateCell(
                                          widget.tableId,
                                          rows[index]['id'],
                                          c['id'],
                                          value,
                                        );
                                        rows[index]['cells'][c['id']] = value;
                                        widget.onChanged();
                                      },
                                    ),
                                  ),
                                ),
                              DataCell(
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Text('${index + 1}'),
                                    if (widget.writable)
                                      IconButton(
                                        tooltip: 'Удалить строку',
                                        icon: const Icon(Icons.close, size: 16),
                                        onPressed: _busy
                                            ? null
                                            : () async {
                                                if (await confirm(
                                                  context,
                                                  'Удалить строку?',
                                                  'Все ячейки этой строки будут удалены.',
                                                )) {
                                                  await _run(
                                                    () => _api.deleteTableRow(
                                                      widget.tableId,
                                                      rows[index]['id'],
                                                    ),
                                                  );
                                                }
                                              },
                                      ),
                                  ],
                                ),
                              ),
                            ],
                          ),
                      ],
                    ),
                  ),
                ),
              );
            },
          ),
        ],
      ),
    );
  }
}

class _ColumnDialog extends StatefulWidget {
  const _ColumnDialog({this.initial});
  final Map? initial;
  @override
  State<_ColumnDialog> createState() => _ColumnDialogState();
}

class _ColumnDialogState extends State<_ColumnDialog> {
  final _name = TextEditingController(), _options = TextEditingController();
  late String _type = widget.initial?['type'] ?? 'text';
  @override
  void initState() {
    super.initState();
    _name.text = widget.initial?['name'] ?? '';
    _options.text = (widget.initial?['options'] as List? ?? []).join('\n');
  }

  String? _error;
  @override
  void dispose() {
    _name.dispose();
    _options.dispose();
    super.dispose();
  }

  void _save() {
    final options = _options.text
        .split('\n')
        .map((v) => v.trim())
        .where((v) => v.isNotEmpty)
        .toSet()
        .toList();
    if (_name.text.trim().isEmpty || (_type == 'select' && options.isEmpty)) {
      setState(() => _error = 'Введите название и варианты для списка');
      return;
    }
    Navigator.pop(context, <String, dynamic>{
      'name': _name.text.trim(),
      'type': _type,
      'options': _type == 'select' ? options : <String>[],
    });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.initial == null ? 'Новый столбец' : 'Параметры столбца'),
    content: SizedBox(
      width: 400,
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: _name,
              maxLength: 200,
              decoration: const InputDecoration(labelText: 'Название'),
            ),
            DropdownButton<String>(
              value: _type,
              isExpanded: true,
              items: const [
                DropdownMenuItem(value: 'text', child: Text('Текст')),
                DropdownMenuItem(value: 'number', child: Text('Число')),
                DropdownMenuItem(value: 'date', child: Text('Дата')),
                DropdownMenuItem(value: 'select', child: Text('Список выбора')),
              ],
              onChanged: (v) => setState(() => _type = v!),
            ),
            if (_type == 'select')
              TextField(
                controller: _options,
                minLines: 3,
                maxLines: 6,
                decoration: const InputDecoration(
                  labelText: 'Каждый вариант с новой строки',
                ),
              ),
            if (_error != null) Text(_error!),
          ],
        ),
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Отмена'),
      ),
      FilledButton(
        onPressed: _save,
        child: Text(widget.initial == null ? 'Добавить' : 'Сохранить'),
      ),
    ],
  );
}

class _InlineCell extends StatefulWidget {
  const _InlineCell({
    super.key,
    required this.column,
    required this.value,
    required this.writable,
    required this.onSave,
    required this.style,
  });
  final Map column;
  final dynamic value;
  final bool writable;
  final TextStyle style;
  final Future<void> Function(dynamic) onSave;
  @override
  State<_InlineCell> createState() => _InlineCellState();
}

class _InlineCellState extends State<_InlineCell> {
  late final _text = TextEditingController(
    text: widget.value?.toString() ?? '',
  );
  final _focus = FocusNode();
  late String _saved = _text.text;
  String? _error;
  Timer? _timer;
  Future<bool>? _saving;
  @override
  void initState() {
    super.initState();
    _saved = _text.text;
    _focus.addListener(() {
      if (!_focus.hasFocus) save();
    });
  }

  @override
  void didUpdateWidget(covariant _InlineCell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_text.text == _saved && !_focus.hasFocus) {
      _saved = widget.value?.toString() ?? '';
      _text.text = _saved;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    _focus.dispose();
    _text.dispose();
    super.dispose();
  }

  Future<bool> save() async {
    _timer?.cancel();
    if (_saving != null) {
      await _saving;
    }
    if (!mounted || _text.text == _saved) return true;
    final future = _send();
    _saving = future;
    final ok = await future;
    if (identical(_saving, future)) _saving = null;
    return ok;
  }

  Future<bool> _send() async {
    final text = _text.text;
    dynamic value = text.isEmpty ? null : text;
    if (value != null && widget.column['type'] == 'number') {
      value = num.tryParse(text.replaceAll(',', '.'));
      if (value == null || !(value as num).isFinite) {
        setState(() => _error = 'Введите конечное число');
        return false;
      }
    }
    try {
      await widget.onSave(value);
      if (mounted)
        setState(() {
          _saved = text;
          _error = null;
        });
      return true;
    } catch (e) {
      if (mounted) setState(() => _error = errorText(e));
      return false;
    }
  }

  void changed(String value) {
    _timer?.cancel();
    _timer = Timer(const Duration(milliseconds: 600), save);
  }

  @override
  Widget build(BuildContext context) {
    final type = widget.column['type'];
    if (!widget.writable)
      return Text(widget.value?.toString() ?? '—', style: widget.style);
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (type == 'select')
          DropdownButton<String>(
            isExpanded: true,
            value: (widget.column['options'] as List).contains(_text.text)
                ? _text.text
                : '',
            items: [
              const DropdownMenuItem(value: '', child: Text('—')),
              for (final option in widget.column['options'])
                DropdownMenuItem(
                  value: option as String,
                  child: Text(
                    option,
                    overflow: TextOverflow.ellipsis,
                    style: widget.style,
                  ),
                ),
            ],
            onChanged: (v) {
              setState(() => _text.text = v ?? '');
              save();
            },
          )
        else
          TextField(
            key: ValueKey('cell-${widget.column['id']}'),
            controller: _text,
            focusNode: _focus,
            style: widget.style,
            readOnly: type == 'date',
            decoration: InputDecoration(
              filled: false,
              border: InputBorder.none,
              enabledBorder: InputBorder.none,
              contentPadding: const EdgeInsets.symmetric(
                vertical: 8,
                horizontal: 4,
              ),
              hintText: type == 'date' ? 'Выбрать дату' : '—',
              suffixIcon: type == 'date' && _text.text.isNotEmpty
                  ? IconButton(
                      tooltip: 'Очистить дату',
                      icon: const Icon(Icons.close, size: 16),
                      onPressed: () {
                        setState(() => _text.clear());
                        save();
                      },
                    )
                  : null,
            ),
            keyboardType: type == 'number'
                ? const TextInputType.numberWithOptions(
                    decimal: true,
                    signed: true,
                  )
                : TextInputType.text,
            onChanged: changed,
            onSubmitted: (_) => save(),
            onTap: type != 'date'
                ? null
                : () async {
                    final date = await showDatePicker(
                      context: context,
                      initialDate:
                          DateTime.tryParse(_text.text) ?? DateTime.now(),
                      firstDate: DateTime(1),
                      lastDate: DateTime(9999, 12, 31),
                    );
                    if (date != null && mounted) {
                      setState(
                        () => _text.text =
                            '${date.year.toString().padLeft(4, '0')}-${date.month.toString().padLeft(2, '0')}-${date.day.toString().padLeft(2, '0')}',
                      );
                      await save();
                    }
                  },
          ),
        if (_error != null)
          InkWell(
            onTap: save,
            child: Text(
              '$_error Нажмите для повтора.',
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(color: Colors.red, fontSize: 11),
            ),
          ),
      ],
    );
  }
}

class _AppearanceDialog extends StatefulWidget {
  const _AppearanceDialog({required this.initial});
  final Map<String, dynamic> initial;
  @override
  State<_AppearanceDialog> createState() => _AppearanceDialogState();
}

class _AppearanceDialogState extends State<_AppearanceDialog> {
  late final Map<String, dynamic> _value = {...widget.initial};
  static const palette = {
    '#202124': 'Тёмный',
    '#FFFFFF': 'Белый',
    '#6B4EFF': 'Фиолетовый',
    '#FFF3CD': 'Жёлтый',
    '#E8DEF8': 'Сиреневый',
    '#E0E0E0': 'Серый',
  };
  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Внешний вид таблицы'),
    content: SizedBox(
      width: 400,
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            DropdownButtonFormField<String>(
              initialValue: _value['density'] ?? 'normal',
              decoration: const InputDecoration(labelText: 'Плотность'),
              items: const [
                DropdownMenuItem(value: 'compact', child: Text('Компактная')),
                DropdownMenuItem(value: 'normal', child: Text('Обычная')),
                DropdownMenuItem(
                  value: 'comfortable',
                  child: Text('Свободная'),
                ),
              ],
              onChanged: (v) => _value['density'] = v,
            ),
            const SizedBox(height: 16),
            SwitchListTile(
              title: const Text('Чередование строк'),
              value: _value['striped'] == true,
              onChanged: (v) => setState(() => _value['striped'] = v),
            ),
            SwitchListTile(
              title: const Text('Границы ячеек'),
              value: _value['show_borders'] != false,
              onChanged: (v) => setState(() => _value['show_borders'] = v),
            ),
            for (final e in {
              'text_color': 'Текст',
              'background_color': 'Фон',
              'header_background_color': 'Фон заголовков',
              'border_color': 'Границы',
            }.entries)
              Padding(
                padding: const EdgeInsets.only(top: 20),
                child: DropdownButtonFormField<String>(
                  initialValue: palette.containsKey(_value[e.key])
                      ? _value[e.key]
                      : '',
                  decoration: InputDecoration(labelText: e.value),
                  items: [
                    const DropdownMenuItem(
                      value: '',
                      child: Text('По умолчанию'),
                    ),
                    for (final color in palette.entries)
                      DropdownMenuItem(
                        value: color.key,
                        child: Text(color.value),
                      ),
                  ],
                  onChanged: (v) {
                    _value[e.key] = v == '' ? null : v;
                  },
                ),
              ),
          ],
        ),
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Отмена'),
      ),
      FilledButton(
        onPressed: () => Navigator.pop(context, _value),
        child: const Text('Сохранить'),
      ),
    ],
  );
}
