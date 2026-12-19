Future<({String name, List<int> bytes})?> pickFile({
  String accept = '',
}) async => null;
void downloadBytes(List<int> bytes, String name, String mime) {}
String objectUrl(List<int> bytes, String mime) => '';
void revokeUrl(String url) {}
void openUrl(String url) {}
