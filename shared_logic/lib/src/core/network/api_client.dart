/// Bearer-aware transport port for the authenticated REST layer.
///
/// The contract carries no credentials: the platform implementation attaches
/// the Supabase access token (web: the `WebAuth` bridge — session token in the
/// browser, the request's `sitewise_token` cookie during SSR). Authorization
/// (role + `aal2`) is decided by the FastAPI backend, never here.
///
/// `ApiUserRepository` consumes this port; the demo-data repositories do not.
/// A non-2xx response throws, so callers surface their normal error state.
abstract class ApiClient {
  Future<Map<String, dynamic>> put(String path, Map<String, dynamic> body) =>
      throw UnsupportedError('This transport does not support PUT.');
  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query});

  Future<Map<String, dynamic>> post(String path, Map<String, dynamic> body);

  Future<Map<String, dynamic>> patch(String path, Map<String, dynamic> body);

  Future<Map<String, dynamic>> delete(String path);

  /// Multipart form upload (used by the verification-evidence endpoint).
  /// [fields] are sent as plain form fields, [fileField] carries the bytes.
  Future<Map<String, dynamic>> uploadMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required List<int> bytes,
    required String contentType,
  });

  /// Multipart upload with an explicit HTTP method.
  ///
  /// Property-photo replacement uses `PUT`; existing callers keep using
  /// [uploadMultipart] (`POST`). Transports that only implement POST inherit
  /// this default and reject any other method, so test fakes do not need a new
  /// member.
  Future<Map<String, dynamic>> uploadMultipartWithMethod(
    String path, {
    required String method,
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required List<int> bytes,
    required String contentType,
  }) {
    if (method == 'POST') {
      return uploadMultipart(
        path,
        fields: fields,
        fileField: fileField,
        filename: filename,
        bytes: bytes,
        contentType: contentType,
      );
    }
    throw UnsupportedError('This transport does not support $method uploads.');
  }

  /// Multipart upload from a file path, streamed by the transport.
  ///
  /// Optional so existing test fakes and non-mobile transports do not need a
  /// new member; the mobile client implements it for capture photographs.
  Future<Map<String, dynamic>> uploadFileMultipart(
    String path, {
    required Map<String, String> fields,
    required String fileField,
    required String filename,
    required String filePath,
    required String contentType,
  }) => throw UnsupportedError(
    'This transport does not support streamed file uploads.',
  );

  /// Authenticated binary GET (used by the verification-document download
  /// endpoint); a non-2xx response throws with the backend's message.
  Future<List<int>> downloadBinary(String path);
}
