// ignore_for_file: deprecated_member_use, avoid_web_libraries_in_flutter
import 'dart:html' as html;

const _key = 'gocase.session.v1';
String? readSession() {
  try {
    return html.window.sessionStorage[_key];
  } catch (_) {
    return null;
  }
}

void writeSession(String? value) {
  try {
    if (value == null) {
      html.window.sessionStorage.remove(_key);
    } else {
      html.window.sessionStorage[_key] = value;
    }
  } catch (_) {
    /* Browsers may disable storage; the in-memory session still works. */
  }
}
