import 'package:flutter/material.dart';

import '../services/document_api.dart';
import '../widgets/editor_dialogs.dart';
import 'file_preview.dart';

/// Server-backed, paginated collections. Search never filters a partial local list.
class LibraryPage extends StatefulWidget {
  const LibraryPage({super.key, required this.onOpen, this.onRestored});
  final Future<void> Function(Map<String, dynamic>) onOpen;
  final Future<void> Function()? onRestored;
  @override
  State<LibraryPage> createState() => _LibraryPageState();
}

class _LibraryPageState extends State<LibraryPage> {
  final _query = TextEditingController();
  String _category = 'recent';
  List<dynamic> _items = [];
  int _total = 0, _offset = 0, _generation = 0;
  bool _busy = false;
  String? _error;
  static const categories = {
    'recent': 'Недавние',
    'private': 'Личные',
    'shared': 'Общие',
    'favorites': 'Избранное',
    'deleted': 'Корзина',
    'search': 'Поиск',
  };
  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  void _search() {
    setState(() => _category = 'search');
    _load();
  }

  Future<void> _load({int offset = 0}) async {
    final generation = ++_generation;
    if (_category == 'search' && _query.text.trim().isEmpty) {
      setState(() {
        _items = [];
        _total = 0;
        _error = null;
        _busy = false;
      });
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await DocumentApi.request(
        _category == 'search' ? '/search' : '/documents',
        query: {
          if (_category != 'search') 'category': _category,
          'q': _query.text.trim(),
          'limit': 30,
          'offset': offset,
        },
      );
      if (!mounted || generation != _generation) return;
      setState(() {
        _items = result['items'];
        _total = result['total'];
        _offset = offset;
        _busy = false;
      });
    } catch (e) {
      if (mounted && generation == _generation) {
        setState(() {
          _error = errorText(e);
          _busy = false;
        });
      }
    }
  }

  Future<void> _action(Map<String, dynamic> item, String action) async {
    try {
      final file = item['kind'] == 'file';
      final id = item['id'];
      if (action == 'restore') {
        await DocumentApi.request(
          '/pages/${item['page_id']}/restore',
          method: 'POST',
        );
        await widget.onRestored?.call();
      } else if (action == 'favorite') {
        await DocumentApi.request(
          '/${file ? 'files' : 'pages'}/$id/favorite',
          method: _category == 'favorites' ? 'DELETE' : 'PUT',
        );
      } else if (action == 'download') {
        await DocumentApi.download('/files/$id/content', item['title']);
      } else if (action == 'preview') {
        if (!mounted) return;
        await showDialog(
          context: context,
          builder: (_) => FilePreview(fileId: id, name: item['title']),
        );
      } else {
        await widget.onOpen(item);
      }
      if (mounted) await _load(offset: _offset);
    } catch (e) {
      if (mounted) notice(context, errorText(e));
    }
  }

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.all(16),
        child: Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final entry in categories.entries)
              ChoiceChip(
                label: Text(entry.value),
                selected: entry.key == _category,
                onSelected: (_) {
                  setState(() => _category = entry.key);
                  _load();
                },
              ),
          ],
        ),
      ),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: TextField(
          controller: _query,
          decoration: InputDecoration(
            labelText: 'Поиск по названию и содержимому',
            suffixIcon: IconButton(
              tooltip: 'Найти',
              icon: const Icon(Icons.search),
              onPressed: _search,
            ),
          ),
          onSubmitted: (_) => _search(),
        ),
      ),
      if (_busy) const LinearProgressIndicator(),
      if (_error != null)
        Padding(padding: const EdgeInsets.all(16), child: Text(_error!)),
      Expanded(
        child: !_busy && _items.isEmpty
            ? const Center(child: Text('Документы не найдены'))
            : ListView.builder(
                itemCount: _items.length,
                itemBuilder: (_, index) {
                  final item = Map<String, dynamic>.from(_items[index]);
                  final isFile = item['kind'] == 'file';
                  return ListTile(
                    leading: Icon(
                      isFile
                          ? Icons.attach_file
                          : item['kind'] == 'workspace'
                          ? Icons.work_outline
                          : Icons.description_outlined,
                    ),
                    title: Text(
                      item['title'] ?? '',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: Text(
                      '${item['workspace_name'] ?? ''}${item['matches'] == null ? '' : '\n${(item['matches'] as List).map((m) => m['text'] ?? '').join(' … ')}'}',
                      maxLines: 3,
                    ),
                    onTap: _category == 'deleted'
                        ? null
                        : () => _action(item, isFile ? 'preview' : 'open'),
                    trailing: PopupMenuButton<String>(
                      onSelected: (a) => _action(item, a),
                      itemBuilder: (_) => [
                        if (_category == 'deleted')
                          const PopupMenuItem(
                            value: 'restore',
                            child: Text('Восстановить страницу'),
                          )
                        else ...[
                          const PopupMenuItem(
                            value: 'open',
                            child: Text('Открыть документ'),
                          ),
                          if (item['kind'] != 'workspace')
                            PopupMenuItem(
                              value: 'favorite',
                              child: Text(
                                _category == 'favorites'
                                    ? 'Убрать из избранного'
                                    : 'В избранное',
                              ),
                            ),
                          if (isFile)
                            const PopupMenuItem(
                              value: 'download',
                              child: Text('Скачать файл'),
                            ),
                        ],
                      ],
                    ),
                  );
                },
              ),
      ),
      Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          IconButton(
            tooltip: 'Предыдущие',
            onPressed: !_busy && _offset > 0
                ? () => _load(offset: _offset - 30)
                : null,
            icon: const Icon(Icons.chevron_left),
          ),
          Text('Всего: $_total'),
          IconButton(
            tooltip: 'Следующие',
            onPressed: !_busy && _offset + 30 < _total
                ? () => _load(offset: _offset + 30)
                : null,
            icon: const Icon(Icons.chevron_right),
          ),
        ],
      ),
    ],
  );
}
