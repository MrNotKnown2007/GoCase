import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../services/document_api.dart';
import '../services/browser_files.dart' as browser;
import '../widgets/editor_dialogs.dart';
import '../widgets/audio_player.dart';

class FilePreview extends StatefulWidget {
  const FilePreview({super.key, required this.fileId, required this.name});
  final String fileId, name;
  @override
  State<FilePreview> createState() => _FilePreviewState();
}

class _FilePreviewState extends State<FilePreview> {
  List<int>? _bytes;
  String _mime = '', _url = '';
  String? _error;
  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final file = await DocumentApi.binary('/files/${widget.fileId}/content');
      if (!mounted) return;
      setState(() {
        _bytes = file.bytes;
        _mime = file.mime;
        _url = browser.objectUrl(file.bytes, file.mime);
      });
    } catch (e) {
      if (mounted) setState(() => _error = errorText(e));
    }
  }

  @override
  void dispose() {
    if (_url.isNotEmpty) browser.revokeUrl(_url);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(widget.name),
    content: SizedBox(
      width: 720,
      height: 420,
      child: _error != null
          ? Center(child: Text(_error!))
          : _bytes == null
          ? const Center(child: CircularProgressIndicator())
          : _mime.startsWith('image/')
          ? Image.memory(Uint8List.fromList(_bytes!), fit: BoxFit.contain)
          : _mime.startsWith('audio/')
          ? EmbeddedAudioPlayer(id: widget.fileId, url: _url)
          : _mime.startsWith('text/')
          ? SingleChildScrollView(
              child: SelectableText(utf8.decode(_bytes!, allowMalformed: true)),
            )
          : Center(
              child: FilledButton.icon(
                onPressed: () => browser.openUrl(_url),
                icon: const Icon(Icons.open_in_new),
                label: const Text('Открыть в браузере / приложении'),
              ),
            ),
    ),
    actions: [
      TextButton(
        onPressed: _bytes == null
            ? null
            : () => browser.downloadBytes(_bytes!, widget.name, _mime),
        child: const Text('Скачать'),
      ),
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Закрыть'),
      ),
    ],
  );
}
