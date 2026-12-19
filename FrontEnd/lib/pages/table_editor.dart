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
  State<TableEditor> createState() => _TableEditorState();
}

class _TableEditorState extends State<TableEditor> {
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
  Future<void> _editCell(Map row, Map column) async {
    if (!widget.writable || _busy) return;
    final saved = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => _CellDialog(
        column: column,
        value: (row['cells'] as Map)[column['id']],
        onSave: (value) =>
            _api.updateCell(widget.tableId, row['id'], column['id'], value),
      ),
    );
    if (saved == true && mounted) {
      await _load();
      if (mounted) widget.onChanged();
    }
  }

  Future<void> _columnAction(Map column, String action) async {
    if (action == 'rename') {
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
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: DataTable(
              dataTextStyle: textStyle,
              headingTextStyle: textStyle.copyWith(fontWeight: FontWeight.bold),
              dataRowMinHeight: height,
              dataRowMaxHeight: height,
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
                    label: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Text(c['name']),
                        if (widget.writable)
                          PopupMenuButton<String>(
                            tooltip: 'Столбец',
                            padding: EdgeInsets.zero,
                            onSelected: (a) => _columnAction(c, a),
                            itemBuilder: (_) => const [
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
                            width: 135,
                            child: Text(
                              (rows[index]['cells'][c['id']] ?? '—').toString(),
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          showEditIcon: widget.writable,
                          onTap: widget.writable
                              ? () => _editCell(rows[index], c)
                              : null,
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
        ],
      ),
    );
  }
}

class _ColumnDialog extends StatefulWidget {
  const _ColumnDialog();
  @override
  State<_ColumnDialog> createState() => _ColumnDialogState();
}

class _ColumnDialogState extends State<_ColumnDialog> {
  final _name = TextEditingController(), _options = TextEditingController();
  String _type = 'text';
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
      if (_type == 'select') 'options': options,
    });
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Новый столбец'),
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
      FilledButton(onPressed: _save, child: const Text('Добавить')),
    ],
  );
}

class _CellDialog extends StatefulWidget {
  const _CellDialog({
    required this.column,
    required this.value,
    required this.onSave,
  });
  final Future<void> Function(dynamic value) onSave;
  final Map column;
  final dynamic value;
  @override
  State<_CellDialog> createState() => _CellDialogState();
}

class _CellDialogState extends State<_CellDialog> {
  late final _text = TextEditingController(
    text: widget.value?.toString() ?? '',
  );
  String? _error;
  bool _saving = false;
  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  void _save() {
    dynamic value = _text.text;
    if (_text.text.isEmpty) {
      value = null;
    } else if (widget.column['type'] == 'number') {
      value = num.tryParse(_text.text.replaceAll(',', '.'));
      if (value == null || !(value as num).isFinite) {
        setState(() => _error = 'Введите конечное число');
        return;
      }
    }
    _submit(value);
  }

  Future<void> _submit(dynamic value) async {
    if (_saving) return;
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      await widget.onSave(value);
      if (mounted) Navigator.pop(context, true);
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = 'Не удалось сохранить ячейку. Повторите попытку.';
      });
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_saving,
    child: AlertDialog(
      scrollable: true,
      title: Text(widget.column['name']),
      content: AbsorbPointer(
        absorbing: _saving,
        child: SizedBox(
          width: 350,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (widget.column['type'] == 'select')
                DropdownButton<String>(
                  isExpanded: true,
                  value: (widget.column['options'] as List).contains(_text.text)
                      ? _text.text
                      : null,
                  hint: const Text('Выберите значение'),
                  items: [
                    for (final option in widget.column['options'])
                      DropdownMenuItem(
                        value: option as String,
                        child: Text(option),
                      ),
                  ],
                  onChanged: (v) => setState(() => _text.text = v!),
                )
              else if (widget.column['type'] == 'date')
                OutlinedButton.icon(
                  icon: const Icon(Icons.calendar_today),
                  label: Text(_text.text.isEmpty ? 'Выбрать дату' : _text.text),
                  onPressed: () async {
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
                    }
                  },
                )
              else
                TextField(
                  controller: _text,
                  autofocus: true,
                  readOnly: _saving,
                  keyboardType: widget.column['type'] == 'number'
                      ? const TextInputType.numberWithOptions(
                          decimal: true,
                          signed: true,
                        )
                      : TextInputType.text,
                  onSubmitted: (_) => _save(),
                ),
              if (_error != null)
                Text(_error!, style: const TextStyle(color: Colors.red)),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _saving ? null : () => Navigator.pop(context),
          child: const Text('Отмена'),
        ),
        TextButton(
          onPressed: _saving ? null : () => _submit(null),
          child: const Text('Очистить'),
        ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Сохранение…' : 'Сохранить'),
        ),
      ],
    ),
  );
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
              DropdownButtonFormField<String>(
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
