// ignore: deprecated_member_use
import 'dart:html' as html;
import 'dart:ui_web' as ui;

import 'package:flutter/widgets.dart';

class EmbeddedAudioPlayer extends StatelessWidget {
  const EmbeddedAudioPlayer({super.key, required this.url, required this.id});

  final String url;
  final String id;

  static final Set<String> _registered = <String>{};

  String get _viewType => 'gocase-audio-${id.hashCode}-${url.hashCode}';

  @override
  Widget build(BuildContext context) {
    final viewType = _viewType;
    if (_registered.add(viewType)) {
      // ignore: undefined_prefixed_name
      ui.platformViewRegistry.registerViewFactory(viewType, (int viewId) {
        final player = html.AudioElement()
          ..src = url
          ..controls = true
          ..preload = 'none';
        player.style.width = '100%';
        player.style.height = '42px';
        return player;
      });
    }
    return SizedBox(height: 46, child: HtmlElementView(viewType: viewType));
  }
}
