import 'package:flutter/material.dart';

import '../services/api_service.dart';
import '../services/document_api.dart';
import '../widgets/editor_dialogs.dart';

class ProfilePage extends StatefulWidget {
  const ProfilePage({super.key, required this.onSessionEnded});
  final VoidCallback onSessionEnded;
  @override
  State<ProfilePage> createState() => _ProfilePageState();
}

class _ProfilePageState extends State<ProfilePage> {
  final _name = TextEditingController(),
      _email = TextEditingController(),
      _old = TextEditingController(),
      _password = TextEditingController(),
      _repeat = TextEditingController();
  bool _busy = true;
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    for (final c in [_name, _email, _old, _password, _repeat]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final user = await ApiService.instance.getMe();
      if (mounted) {
        setState(() {
          _name.text = user.fullName ?? '';
          _email.text = user.email;
          _busy = false;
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

  Future<void> _save(bool password) async {
    if (password &&
        (_password.text.isEmpty || _password.text != _repeat.text)) {
      notice(context, 'Новый пароль и подтверждение должны совпадать.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await DocumentApi.request(
        password ? '/users/change-password' : '/users/me',
        method: password ? 'POST' : 'PATCH',
        data: password
            ? {'current_password': _old.text, 'new_password': _password.text}
            : {'full_name': _name.text.trim(), 'email': _email.text.trim()},
      );
      if (!mounted) return;
      if (password) {
        ApiService.instance.clearSession();
        widget.onSessionEnded();
      } else {
        await _load();
        if (mounted) notice(context, 'Профиль сохранён');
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

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Профиль')),
    body: Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 600),
        child: ListView(
          padding: const EdgeInsets.all(24),
          children: [
            if (_busy) const LinearProgressIndicator(),
            if (_error != null)
              Text(_error!, style: const TextStyle(color: Colors.red)),
            const SizedBox(height: 16),
            TextField(
              controller: _name,
              decoration: const InputDecoration(labelText: 'Имя'),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _email,
              decoration: const InputDecoration(labelText: 'Email'),
            ),
            const SizedBox(height: 16),
            FilledButton(
              onPressed: _busy ? null : () => _save(false),
              child: const Text('Сохранить профиль'),
            ),
            const SizedBox(height: 32),
            const Text('Смена пароля завершит текущие сессии.'),
            const SizedBox(height: 16),
            TextField(
              controller: _old,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Текущий пароль'),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _password,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Новый пароль'),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _repeat,
              obscureText: true,
              decoration: const InputDecoration(labelText: 'Повторите пароль'),
            ),
            const SizedBox(height: 16),
            FilledButton(
              onPressed: _busy ? null : () => _save(true),
              child: const Text('Изменить пароль'),
            ),
          ],
        ),
      ),
    ),
  );
}
