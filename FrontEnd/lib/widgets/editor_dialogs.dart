import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

String errorText(Object error) {
  if (error is DioException) {
    final status = error.response?.statusCode;
    if (status == 401) return 'Сессия истекла. Войдите снова.';
    if (status == 403) return 'Недостаточно прав для этого действия.';
    if (status == 404) return 'Объект не найден или доступ отозван.';
    if (status == 413) return 'Размер файла превышает допустимый.';
    if (status == 415) return 'Этот формат файла не поддерживается.';
    if (status == 422 || status == 400 || status == 409) {
      final data = error.response?.data;
      return 'Проверьте данные: ${data is Map ? data['detail'] : data}';
    }
    if (error.response == null) {
      return 'Не удалось связаться с сервером. Изменения не сохранены.';
    }
  }
  return 'Не удалось выполнить действие. $error';
}

void notice(BuildContext context, Object message) =>
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message.toString())));

Future<bool> confirm(
  BuildContext context,
  String title,
  String message,
) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Отмена'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Подтвердить'),
          ),
        ],
      ),
    ) ??
    false;

Future<String?> askText(
  BuildContext context,
  String title, {
  String initial = '',
  bool secret = false,
}) => showDialog<String>(
  context: context,
  builder: (_) => _TextDialog(title: title, initial: initial, secret: secret),
);

class _TextDialog extends StatefulWidget {
  const _TextDialog({
    required this.title,
    required this.initial,
    required this.secret,
  });
  final String title, initial;
  final bool secret;
  @override
  State<_TextDialog> createState() => _TextDialogState();
}

class _TextDialogState extends State<_TextDialog> {
  late final controller = TextEditingController(text: widget.initial);
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void submit() {
    final value = widget.secret ? controller.text : controller.text.trim();
    if (value.isNotEmpty) Navigator.pop(context, value);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.title),
    content: TextField(
      controller: controller,
      autofocus: true,
      obscureText: widget.secret,
      maxLength: 200,
      onSubmitted: (_) => submit(),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Отмена'),
      ),
      FilledButton(onPressed: submit, child: const Text('Сохранить')),
    ],
  );
}
