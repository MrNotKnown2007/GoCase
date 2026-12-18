import 'package:flutter/material.dart';

import '../services/document_api.dart';
import '../widgets/editor_dialogs.dart';

/// One membership editor for workspace invitations and page-specific grants.
class AccessPage extends StatefulWidget {
  const AccessPage({
    super.key,
    required this.id,
    required this.owner,
    this.page = false,
  });
  final String id;
  final bool owner, page;
  @override
  State<AccessPage> createState() => _AccessPageState();
}

class _AccessPageState extends State<AccessPage> {
  List<dynamic> _members = [];
  bool _busy = true, _private = false;
  String? _error;
  final _email = TextEditingController();
  String _role = 'reader';
  String get base =>
      widget.page ? '/pages/${widget.id}' : '/workspaces/${widget.id}';
  String get listPath => '$base/${widget.page ? 'shares' : 'members'}';
  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final members = await DocumentApi.request(listPath);
      final page = widget.page ? await DocumentApi.request(base) : null;
      if (mounted) {
        setState(() {
          _members = members;
          _private = page?['is_private'] == true;
          _busy = false;
          _error = null;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = errorText(e);
        });
      }
    }
  }

  Future<void> _run(Future<void> Function() work) async {
    setState(() => _busy = true);
    try {
      await work();
      await _load();
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = errorText(e);
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.page ? 'Доступ к странице' : 'Участники пространства'),
    ),
    body: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 760),
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            if (_busy) const LinearProgressIndicator(),
            if (_error != null)
              Text(_error!, style: const TextStyle(color: Colors.red)),
            if (widget.page)
              SwitchListTile(
                title: const Text('Приватная страница'),
                subtitle: const Text(
                  'Ограничивает общий доступ участников пространства. Индивидуальный доступ задаётся ниже.',
                ),
                value: _private,
                onChanged: !widget.owner || _busy
                    ? null
                    : (v) => _run(() async {
                        await DocumentApi.request(
                          '$base/privacy',
                          method: 'PATCH',
                          data: {'is_private': v},
                        );
                      }),
              ),
            if (widget.owner) ...[
              TextField(
                controller: _email,
                decoration: const InputDecoration(
                  labelText: 'Email зарегистрированного пользователя',
                ),
              ),
              const SizedBox(height: 16),
              DropdownButtonFormField<String>(
                decoration: const InputDecoration(labelText: 'Роль'),
                value: _role,
                items: const [
                  DropdownMenuItem(value: 'reader', child: Text('Читатель')),
                  DropdownMenuItem(value: 'editor', child: Text('Редактор')),
                ],
                onChanged: (v) => setState(() => _role = v!),
              ),
              const SizedBox(height: 16),
              FilledButton(
                onPressed: _busy
                    ? null
                    : () => _run(() async {
                        await DocumentApi.request(
                          '$base/${widget.page ? 'shares' : 'invitations'}',
                          method: widget.page ? 'PUT' : 'POST',
                          data: {'email': _email.text.trim(), 'role': _role},
                        );
                        _email.clear();
                      }),
                child: Text(widget.page ? 'Предоставить доступ' : 'Пригласить'),
              ),
            ],
            const SizedBox(height: 24),
            for (final m in _members)
              ListTile(
                title: Text(m['email'] ?? m['user_id']),
                subtitle: Text(
                  '${const {'owner': 'Владелец', 'editor': 'Редактор', 'reader': 'Читатель'}[m['role']] ?? m['role']}${m['accepted'] == false ? ' • приглашение ожидает ответа' : ''}',
                ),
                trailing: !widget.owner || m['role'] == 'owner'
                    ? null
                    : PopupMenuButton<String>(
                        enabled: !_busy,
                        itemBuilder: (_) => const [
                          PopupMenuItem(
                            value: 'reader',
                            child: Text('Читатель'),
                          ),
                          PopupMenuItem(
                            value: 'editor',
                            child: Text('Редактор'),
                          ),
                          PopupMenuItem(
                            value: 'delete',
                            child: Text('Отозвать доступ'),
                          ),
                        ],
                        onSelected: (role) async {
                          if (role == 'delete' &&
                              !await confirm(
                                context,
                                'Отозвать доступ?',
                                m['email'] ?? 'Участник',
                              )) {
                            return;
                          }
                          if (!mounted) return;
                          _run(() async {
                            if (role == 'delete') {
                              await DocumentApi.request(
                                '$listPath/${m['user_id']}',
                                method: 'DELETE',
                              );
                            } else {
                              await DocumentApi.request(
                                widget.page
                                    ? listPath
                                    : '$listPath/${m['user_id']}',
                                method: widget.page ? 'PUT' : 'PATCH',
                                data: {
                                  if (widget.page) 'email': m['email'],
                                  'role': role,
                                },
                              );
                            }
                          });
                        },
                      ),
              ),
          ],
        ),
      ),
    ),
  );
}
