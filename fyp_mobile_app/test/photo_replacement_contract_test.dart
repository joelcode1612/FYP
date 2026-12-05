// Contract coverage for the photo-management operations.
//
// The defect was that Replace called the collection POST (add) endpoint. These
// tests pin the method and path so a future edit cannot silently reintroduce
// that behaviour.
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/features/property_management/data/primary_property_photo_service.dart';

class _RecordingClient extends ApiClient {
  final List<String> calls = <String>[];
  Map<String, String>? lastFields;

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    calls.add('GET $path');
    return <String, dynamic>{
      'data': <Map<String, dynamic>>[
        <String, dynamic>{
          'id': 77,
          'url': 'https://example.test/a.jpg',
          'is_primary': true,
        },
      ],
    };
  }

  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('POST $path');
    return <String, dynamic>{'data': <String, dynamic>{}};
  }

  @override
  Future<Map<String, dynamic>> patch(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('PATCH $path');
    return <String, dynamic>{'data': <String, dynamic>{}};
  }

  @override
  Future<Map<String, dynamic>> delete(String path) async {
    calls.add('DELETE $path');
    return <String, dynamic>{'data': <String, dynamic>{}};
  }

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
    calls.add('$method $path');
    lastFields = fields;
    return <String, dynamic>{
      'data': <String, dynamic>{
        'id': 77,
        'url': 'https://example.test/replacement.jpg',
        'is_primary': true,
        'caption': fields['caption'] ?? '',
      },
    };
  }

  @override
  Future<List<int>> downloadBinary(String path) async => const <int>[];
}

void main() {
  final photo = SelectedPropertyPhoto(
    'replacement.jpg',
    Uint8List.fromList(<int>[1, 2, 3]),
    'image/jpeg',
  );

  test('replacing a saved photo uses PUT on the photo id', () async {
    final client = _RecordingClient();
    final service = PrimaryPropertyPhotoService(client);

    final row = await service.replacePhoto(
      '11992',
      '77',
      photo,
      caption: 'frontage',
    );

    expect(client.calls, <String>[
      'PUT /api/v1/properties/listings/11992/photos/77',
    ]);
    expect(client.lastFields, <String, String>{'caption': 'frontage'});
    expect(row['id'], 77);
  });

  test('adding a photo still uses POST on the collection', () async {
    final client = _RecordingClient();
    final service = PrimaryPropertyPhotoService(client);

    await service.addPhoto('11992', photo, isPrimary: false);

    expect(client.calls, <String>[
      'POST /api/v1/properties/listings/11992/photos',
    ]);
    expect(client.lastFields?['is_primary'], 'false');
  });

  test('cover and remove target one existing photo', () async {
    final client = _RecordingClient();
    final service = PrimaryPropertyPhotoService(client);

    await service.setPrimaryPhoto('11992', '77');
    await service.removePhoto('11992', '77');

    expect(client.calls, <String>[
      'POST /api/v1/properties/listings/11992/photos/77/primary',
      'DELETE /api/v1/properties/listings/11992/photos/77',
    ]);
  });
}
