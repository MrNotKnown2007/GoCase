import 'package:dio/dio.dart';

import 'api_service.dart';
import 'browser_files.dart' as browser;

class DocumentApi {
  static Future<dynamic> request(
    String path, {
    String method = 'GET',
    Object? data,
    Map<String, dynamic>? query,
  }) async {
    final result = await ApiService.instance.authorizedRequest<dynamic>(
      path,
      method: method,
      data: data,
      queryParameters: query,
    );
    return result.data;
  }

  static Future<bool> upload(String pageId, {bool csv = false}) async {
    final picked = await browser.pickFile(
      accept: csv ? '.csv' : '.jpg,.jpeg,.png,.webp,.gif,.txt,.md,.csv,.pdf,.mp3,.wav,.ogg,.mp4,.webm,.docx,.xlsx,.pptx',
    );
    if (picked == null) return false;
    await request(
      '/pages/$pageId/${csv ? 'tables/import' : 'files'}',
      method: 'POST',
      data: FormData.fromMap({
        'file': MultipartFile.fromBytes(picked.bytes, filename: picked.name),
      }),
    );
    return true;
  }

  static Future<({List<int> bytes, String mime})> binary(String path) async {
    final response = await ApiService.instance.authorizedRequest<List<int>>(
      path,
      method: 'GET',
      responseType: ResponseType.bytes,
    );
    return (
      bytes: response.data!,
      mime:
          response.headers.value('content-type') ?? 'application/octet-stream',
    );
  }

  static Future<void> download(String path, String name) async {
    final file = await binary(path);
    browser.downloadBytes(file.bytes, name, file.mime);
  }
}
