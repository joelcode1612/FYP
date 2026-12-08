import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:supabase_flutter/supabase_flutter.dart';

import 'package:fyp/core/config/mobile_endpoints.dart';

/// Bearer-aware [ApiClient] for the Flutter app, implementing the shared
/// transport port with `dart:io` (which is why it lives HERE and not in
/// `shared_logic` — the shared package must stay browser-safe).
///
/// The Supabase access token is attached per request from the persisted
/// session; the adapter never stores, logs or refreshes credentials itself.
/// Authorization is decided by the FastAPI backend exactly as on web.
///
/// Used only when the composition root wires the live repositories (see
/// `application/providers.dart`); demo-data builds never construct it.
class MobileApiClient implements ApiClient {
  final String? Function()? _tokenOverride;
  final String? _baseUrlOverride;
  final Duration requestTimeout;

  /// [bearer] exists for tests; production reads the Supabase session.
  MobileApiClient({
    String? Function()? bearer,
    String? baseUrl,
    this.requestTimeout = const Duration(seconds: 15),
  }) : _tokenOverride = bearer,
       _baseUrlOverride = baseUrl;

  static final HttpClient _http = HttpClient();

  String? _bearer() {
    if (_tokenOverride != null) return _tokenOverride();
    try {
      return Supabase.instance.client.auth.currentSession?.accessToken;
    } on Object {
      // Supabase.initialize() never ran: fail closed downstream (no header).
      return null;
    }
  }

  Uri _uri(String path, [Map<String, String>? query]) {
    final base = _baseUrlOverride ?? MobileEndpoints.apiBaseUrl;
    return Uri.parse(
      '$base$path',
    ).replace(queryParameters: (query == null || query.isEmpty) ? null : query);
  }

  Future<Map<String, dynamic>> _send(
    String method,
    Uri uri, [
    Map<String, dynamic>? body,
  ]) async {
    final token = _bearer();
    if (token == null) {
      throw const UnauthorizedFailure('No authenticated session is available.');
    }
    late final String text;
    late final int status;
    HttpClientRequest? active;
    bool expired = false;
    try {
      await (() async {
        final request = await _http.openUrl(method, uri);
        if (expired) {
          request.abort();
          throw TimeoutException('Request budget expired.');
        }
        active = request;
        request
          ..headers.contentType = ContentType.json
          ..headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
        if (body != null) {
          request.write(jsonEncode(body));
        }
        final response = await request.close();
        status = response.statusCode;
        text = await response.transform(utf8.decoder).join();
      })().timeout(
        requestTimeout,
        onTimeout: () {
          expired = true;
          active?.abort();
          throw TimeoutException('Request budget expired.');
        },
      );
    } on SocketException {
      // Host not listening / no route — a "backend unavailable" state, not
      // a server-side error and not a client misconfiguration.
      throw NetworkFailure.transport(
        'Could not connect to the SiteWise service. '
        'Check that the API server is running.',
        outcomeUnknown: method != 'GET',
      );
    } on HttpException {
      // A pooled keep-alive connection dying mid-request (server restarted
      // between two calls) is the same transport-level state for the user.
      throw NetworkFailure.transport(
        'Could not connect to the SiteWise service. '
        'Check that the API server is running.',
        outcomeUnknown: method != 'GET',
      );
    } on TimeoutException {
      throw RequestTimeoutFailure(outcomeUnknown: method != 'GET');
    }
    if (status < 200 || status >= 300) {
      throw _failureForStatus(status, text);
    }
    if (text.isEmpty) return const {}; // 204-style empty success
    final Object decoded;
    try {
      decoded = jsonDecode(text);
    } on FormatException {
      // A 2xx with a non-JSON body is a contract problem, distinct from
      // connectivity and from a server error.
      throw const ResponseFormatFailure(
        'The server returned a body that is not valid JSON.',
      );
    }
    if (decoded is Map<String, dynamic>) return decoded;
    // Bare arrays are wrapped the same way the web bridge wraps them, so
    // every repository sees one response shape on both platforms.
    return {'data': decoded};
  }

  /// Maps a non-2xx status to the shared failure taxonomy. The backend's
  /// own user-facing `detail` message is carried through where present —
  /// no stack, header or URL detail is ever included.
  AppFailure _failureForStatus(int status, String body) {
    final message = _failureMessage(body);
    String? code;
    try {
      final decoded = jsonDecode(body);
      final detail = decoded is Map ? decoded['detail'] : null;
      if (detail is Map && detail['code'] is String) {
        code = detail['code'] as String;
      }
    } catch (_) {}
    // FastAPI uses 413 for a photo above the configured upload limit. Treat
    // it as an input problem so the user sees the server's safe explanation
    // instead of the generic service-outage message.
    if (status == 413) {
      return ValidationFailure.response(
        message,
        statusCode: status,
        backendCode: code,
      );
    }
    return apiOperationFailure(status: status, code: code, message: message);
  }

  @override
  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query}) =>
      _send('GET', _uri(path, query));

  @override
  Future<Map<String, dynamic>> post(String path, Map<String, dynamic> body) =>
      _send('POST', _uri(path), body);

  @override
  Future<Map<String, dynamic>> patch(String path, Map<String, dynamic> body) =>
      _send('PATCH', _uri(path), body);

  @override
  Future<Map<String, dynamic>> put(String path, Map<String, dynamic> body) =>
      _send('PUT', _uri(path), body);

  @override
  Future<Map<String, dynamic>> delete(String path) =>
      _send('DELETE', _uri(path));

  @override
  Future<Map<String, dynamic>> uploadMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required List<int> bytes,
    required String contentType,
  }) => uploadMultipartWithMethod(
    path,
    method: 'POST',
    fields: fields,
    fileField: fileField,
    filename: filename,
    bytes: bytes,
    contentType: contentType,
  );

  @override
  Future<Map<String, dynamic>> uploadMultipartWithMethod(
    String path, {
    required String method,
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required List<int> bytes,
    required String contentType,
  }) async {
    final token = _bearer();
    if (token == null) {
      throw const NetworkFailure('No authenticated session is available.');
    }
    final request = http.MultipartRequest(method, _uri(path))
      ..fields.addAll(fields)
      ..files.add(
        http.MultipartFile.fromBytes(
          fileField,
          bytes,
          filename: filename,
          // The part MUST carry the caller's content type. `fromBytes`
          // defaults to `application/octet-stream`, and the document endpoint
          // accepts a file only when the declared MIME type matches the
          // extension, so omitting this made every PDF/PNG/JPEG upload fail
          // with 422 "The file content does not match its extension."
          contentType: _mediaType(contentType),
        ),
      )
      ..headers[HttpHeaders.authorizationHeader] = 'Bearer $token';
    final streamed = await request.send().timeout(const Duration(seconds: 30));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw _failureForStatus(response.statusCode, response.body);
    }
    return _decodePayload(response.body);
  }

  @override
  Future<Map<String, dynamic>> uploadFileMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required String filePath,
    required String contentType,
  }) async {
    final token = _bearer();
    if (token == null) {
      throw const NetworkFailure('No authenticated session is available.');
    }
    final request = http.MultipartRequest('POST', _uri(path))
      ..fields.addAll(fields)
      ..files.add(
        await http.MultipartFile.fromPath(
          fileField,
          filePath,
          filename: filename,
          contentType: _mediaType(contentType),
        ),
      )
      ..headers[HttpHeaders.authorizationHeader] = 'Bearer $token';
    final streamed = await request.send().timeout(const Duration(minutes: 3));
    final response = await http.Response.fromStream(streamed);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw _failureForStatus(response.statusCode, response.body);
    }
    return _decodePayload(response.body);
  }

  @override
  Future<List<int>> downloadBinary(String path) async {
    final token = _bearer();
    if (token == null) {
      throw const NetworkFailure('No authenticated session is available.');
    }
    final response = await _http
        .openUrl('GET', _uri(path))
        .then((r) async {
          r.headers.set(HttpHeaders.authorizationHeader, 'Bearer $token');
          return r.close();
        })
        .timeout(const Duration(seconds: 30));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final text = await response.transform(utf8.decoder).join();
      throw _failureForStatus(response.statusCode, text);
    }
    return await response.fold<List<int>>(
      <int>[],
      (acc, chunk) => acc..addAll(chunk),
    );
  }

  /// Parses a declared content type, falling back to the generic binary type.
  ///
  /// A malformed or absent declaration must not abort the upload with a
  /// `FormatException` the UI can only report as "something went wrong": the
  /// backend verifies the file by its magic bytes, so an honest-but-vague part
  /// still succeeds while a mismatched one is refused there.
  MediaType _mediaType(String value) {
    try {
      return MediaType.parse(value);
    } on FormatException {
      return MediaType('application', 'octet-stream');
    }
  }

  /// FastAPI error shape: `{detail: string}` or `{detail: {code, message}}`.
  String _failureMessage(String body) {
    try {
      final decoded = jsonDecode(body);
      final detail = decoded is Map ? decoded['detail'] : null;
      if (detail is String && detail.isNotEmpty) return detail;
      if (detail is List) {
        final messages = detail
            .whereType<Map>()
            .map((entry) {
              final location = entry['loc'];
              final field = location is List && location.length > 1
                  ? location.last.toString().replaceAll('_', ' ')
                  : '';
              final message = entry['msg'];
              if (message is! String) return '';
              return "${field.isEmpty ? '' : '$field: '}${message.replaceFirst('Value error, ', '')}";
            })
            .where((message) => message.isNotEmpty)
            .join(' ');
        if (messages.isNotEmpty) return messages;
      }
      if (detail is Map && detail['message'] is String) {
        return detail['message'] as String;
      }
    } on Object {
      // Non-JSON error body: the generic message stands.
    }
    return 'The data service could not complete this request.';
  }

  Map<String, dynamic> _decodePayload(String text) {
    if (text.isEmpty) return const {};
    final decoded = jsonDecode(text);
    if (decoded is Map<String, dynamic>) return decoded;
    return {'data': decoded};
  }
}
