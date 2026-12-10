import 'package:flutter/material.dart';

class EmbeddedAudioPlayer extends StatelessWidget {
  const EmbeddedAudioPlayer({super.key, required this.url, required this.id});

  final String url;
  final String id;

  @override
  Widget build(BuildContext context) => ListTile(
    leading: const Icon(Icons.music_note_rounded),
    title: const Text('Аудио доступно в веб-версии'),
    subtitle: Text(url, maxLines: 1, overflow: TextOverflow.ellipsis),
  );
}
