// ignore_for_file: deprecated_member_use, avoid_web_libraries_in_flutter
import 'dart:async';
import 'dart:html' as html;
import 'dart:typed_data';

Future<({String name, List<int> bytes})?> pickFile({String accept = ''}) async {
  final input = html.FileUploadInputElement()..accept = accept;
  final result = Completer<({String name, List<int> bytes})?>();
  input.onChange.first.then((_) async {
    final files = input.files;
    if (files == null || files.isEmpty) {
      if (!result.isCompleted) result.complete(null);
      return;
    }
    final file = files.first;
    final reader = html.FileReader()..readAsArrayBuffer(file);
    await reader.onLoadEnd.first;
    if (reader.error != null) {
      result.completeError(StateError('Не удалось прочитать файл'));
    } else {
      result.complete((name: file.name, bytes: reader.result as List<int>));
    }
  });
  input.addEventListener('cancel', (_) {
    if (!result.isCompleted) result.complete(null);
  });
  input.click();
  return result.future;
}

String objectUrl(List<int> bytes, String mime) =>
    html.Url.createObjectUrlFromBlob(
      html.Blob([Uint8List.fromList(bytes)], mime),
    );
void revokeUrl(String url) => html.Url.revokeObjectUrl(url);
void downloadBytes(List<int> bytes, String name, String mime) {
  final url = objectUrl(bytes, mime);
  final link = html.AnchorElement(href: url)..download = name;
  link.click();
  Timer(const Duration(seconds: 30), () => revokeUrl(url));
}

void openUrl(String url) {
  final uri = Uri.tryParse(url);
  if (uri == null || !['https', 'http', 'blob'].contains(uri.scheme)) return;
  html.window.open(url, '_blank', 'noopener,noreferrer');
}
