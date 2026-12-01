import 'dart:convert';
import 'dart:io';
import 'package:test/test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:crypto/crypto.dart';

class RecordingClient extends ApiClient {
  Map<String, dynamic> response;
  int writes = 0;
  String? path;
  Map<String, dynamic>? body;
  RecordingClient(this.response);
  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    writes++;
    this.path = path;
    this.body = body;
    return response;
  }

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    this.path = path;
    return response;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw StateError('Unexpected request');
}

const _pythonCanonical =
    '{"confirmation":{"digest":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","id":"c","revision":27},"context_version":"BCB-RESTORED-V3/1","identity":{"assessment_id":"a"},"permissions":{"qg_execution":false,"qj_execution":false},"restored_v3":{"count":45,"revision":27},"restored_v3_inputs":{"property":{"fnb_competitors_500m":5.0,"rental_rm":900.0,"size_sqft":2460.0,"walk_m":111.9}},"restored_v3_source_sha256":"eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee","schema_version":"sitewise-business-context/1"}';
const _pythonDigest =
    '7a658e22c232212573dd6709054c0e1f5f3244177681b5dac3a06995fb671550';

Map<String, dynamic> _mixedPacket({String? canonical}) => {
      'contract_version': 'persisted-business-context/1',
      'assessment_id': 'a',
      'confirmation_id': 'c',
      'assessment_revision': 27,
      'lifecycle_status': 'PERSISTED',
      'context_id': '00000000-0000-4000-8000-000000000001',
      'replayed': false,
      'created_at': null,
      'qj_execution_authorized': false,
      'qg_execution_authorized': false,
      if (canonical != null) 'canonical_packet': canonical,
      'packet': {
        'schema_version': 'sitewise-business-context/1',
        'context_version': 'BCB-RESTORED-V3/1',
        'restored_v3_source_sha256': 'e' * 64,
        'identity': {'assessment_id': 'a'},
        'confirmation': {'id': 'c', 'revision': 27, 'digest': 'd' * 64},
        'restored_v3': {'revision': 27, 'count': 45},
        'restored_v3_inputs': {
          'property': {
            'size_sqft': 2460.0,
            'fnb_competitors_500m': 5.0,
            'rental_rm': 900.0,
            'walk_m': 111.9,
          },
        },
        'permissions': {'qg_execution': false, 'qj_execution': false},
        'packet_hash': _pythonDigest,
      },
    };


void main() {
  test('BCB 1.1 binds the explicitly selected objective', () async {
    const aid = '00000000-0000-4000-8000-000000000001';
    const cid = '00000000-0000-4000-8000-000000000002';
    const objective = '00000000-0000-4000-8000-000000000003';
    const context = '00000000-0000-4000-8000-000000000004';
    final packet = <String, dynamic>{
      'schema_version': 'business-context-package/1.1',
      'identity': {'assessment_id': aid},
      'confirmation': {'id': cid, 'revision': 3, 'status': 'CURRENT_CONFIRMED'},
      'confirmed_uncertainty': {'id': objective},
      'geography': null,
      'permissions': {'qj_execution': false, 'qg_execution': false},
    };
    packet['packet_hash'] = sha256
        .convert(utf8.encode(canonicalSourceJson(packet)))
        .toString();
    final client = RecordingClient({
      'contract_version': 'persisted-business-context/1',
      'assessment_id': aid,
      'confirmation_id': cid,
      'assessment_revision': 3,
      'lifecycle_status': 'PERSISTED',
      'context_id': context,
      'replayed': false,
      'created_at': '2026-01-01T00:00:00Z',
      'qj_execution_authorized': false,
      'qg_execution_authorized': false,
      'packet': packet,
    });
    final repository = ApiM2Repository(client);
    expect(
      (await repository.buildContext(aid, cid, 3, objectiveId: objective)).id,
      context,
    );
    expect(client.body!['objective_id'], objective);
    await expectLater(
      repository.buildContext(aid, cid, 3, objectiveId: aid),
      throwsFormatException,
    );
  });
  test('BCB 1.2 sections packet is readable without a confirmed uncertainty',
      () async {
    // A current M2 V2 packet carries the three sections outputs and no
    // confirmed_uncertainty. Rejecting 1.2 here made a PERSISTED packet
    // unreadable on Stage 4 and voided every generated-question count even
    // though the Direct-QG read had succeeded (DQG-02).
    const aid = '00000000-0000-4000-8000-000000000001';
    const cid = '00000000-0000-4000-8000-000000000002';
    const context = '00000000-0000-4000-8000-000000000004';
    final packet = <String, dynamic>{
      'schema_version': 'business-context-package/1.2',
      'context_version': 'BCB-V1-1.2.1',
      'identity': {'assessment_id': aid},
      'confirmation': {'id': cid, 'revision': 3, 'status': 'CURRENT_CONFIRMED'},
      'confirmed_uncertainty': null,
      'geography': null,
      'sections': {'contract': 'BCB-V1-1.2.1'},
      'permissions': {'qj_execution': false, 'qg_execution': false},
    };
    packet['packet_hash'] = sha256
        .convert(utf8.encode(canonicalSourceJson(packet)))
        .toString();
    final repository = ApiM2Repository(RecordingClient({
      'contract_version': 'persisted-business-context/1',
      'assessment_id': aid,
      'confirmation_id': cid,
      'assessment_revision': 3,
      'lifecycle_status': 'PERSISTED',
      'context_id': context,
      'replayed': false,
      'created_at': '2026-01-01T00:00:00Z',
      'qj_execution_authorized': false,
      'qg_execution_authorized': false,
      'packet': packet,
    }));
    final result = await repository.readContext(aid, cid, 3, context);
    expect(result.id, context);
    expect(result.data['packet']['confirmed_uncertainty'], isNull);
  });

  test('Restored V3 BCB envelope is readable by the same verified parser',
      () async {
    // Stage 2 submits straight to a persisted Restored V3 context. Rejecting
    // this schema here made the post-submit readback fail even though the
    // packet was PERSISTED, current and hash-bound.
    const aid = '00000000-0000-4000-8000-000000000001';
    const cid = '00000000-0000-4000-8000-000000000002';
    const context = '00000000-0000-4000-8000-000000000004';
    final packet = <String, dynamic>{
      'schema_version': 'sitewise-business-context/1',
      'context_version': 'BCB-RESTORED-V3/1',
      'identity': {'assessment_id': aid},
      // The real Restored V3 builder binds by snapshot digest; it does not
      // emit the legacy CURRENT_CONFIRMED status field.
      'confirmation': {'id': cid, 'revision': 7, 'digest': 'b' * 64},
      'permissions': {
        'report_admission': false,
        'report_release': false,
        'qj_execution': false,
        'qg_execution': false,
      },
      'restored_v3_source_sha256': 'a' * 64,
      'restored_v3_inputs': {'revision': 7},
      'restored_v3': {'schema': 'sitewise-restored-v3-projection/1'},
    };
    packet['packet_hash'] = sha256
        .convert(utf8.encode(canonicalBusinessContextJson(packet)))
        .toString();
    final result = await ApiM2Repository(RecordingClient({
      'contract_version': 'persisted-business-context/1',
      'assessment_id': aid,
      'confirmation_id': cid,
      'assessment_revision': 7,
      'lifecycle_status': 'PERSISTED',
      'context_id': context,
      // A recorded creation time is not guaranteed; absence must stay readable.
      'created_at': null,
      'replayed': true,
      'qj_execution_authorized': false,
      'qg_execution_authorized': false,
      'packet': packet,
    })).readContext(aid, cid, 7, context);
    expect(result.id, context);
    expect(result.data['packet']['context_version'], 'BCB-RESTORED-V3/1');
  });

  test('generic M2 actions cannot override the saved source revision', () {
    const aid = '00000000-0000-4000-8000-000000000001';
    const iid = '00000000-0000-4000-8000-000000000002';
    final d = M2Draft.fromJson({
      'assessment': {'id': aid, 'revision': 2, 'instrument_id': iid},
      'instrument': {'id': iid},
      'items': [
        {'item_key': 'M2-01', 'id': iid, 'instrument_id': iid},
      ],
      'answers': <String, dynamic>{},
    }, assessmentId: aid);
    final c = RecordingClient({});
    expect(
      () => ApiM2Repository(c).action(d, 'review', {'expected_revision': 9}),
      throwsArgumentError,
    );
    expect(c.writes, 0);
  });
  final file = Platform.environment['V13_CONTEXT_FIXTURE'];
  group(
    'actual private PostgreSQL/FastAPI BCB envelope',
    () {
      Map<String, dynamic> fixture() =>
          jsonDecode(File(file!).readAsStringSync()) as Map<String, dynamic>;
      test(
        'named build pins request and accepts the exact persisted UTF-8 packet hash',
        () async {
          final d = fixture(), c = RecordingClient(d);
          final result = await ApiM2Repository(c).buildContext(
            d['assessment_id'],
            d['confirmation_id'],
            d['assessment_revision'],
          );
          expect(result.id, d['context_id']);
          expect(c.writes, 1);
          expect(
            c.path,
            '/api/v1/m2/assessments/${d['assessment_id']}/business-context',
          );
          expect(c.body, {
            'confirmation_id': d['confirmation_id'],
            'expected_revision': d['assessment_revision'],
          });
          expect(result.data['qj_execution_authorized'], false);
          expect(
            () =>
                result.data['packet']['identity']['assessment_id'] = 'tampered',
            throwsUnsupportedError,
          );
        },
      );
      for (final mutation in [
        'revision',
        'confirmation',
        'payload',
        'authority',
      ]) {
        test('rejects context mismatch: $mutation', () {
          final d = fixture(),
              aid = d['assessment_id'] as String,
              cid = d['confirmation_id'] as String,
              rev = d['assessment_revision'] as int;
          if (mutation == 'revision') d['assessment_revision'] = rev + 1;
          if (mutation == 'confirmation')
            d['confirmation_id'] = '00000000-0000-4000-8000-000000000099';
          if (mutation == 'payload')
            d['packet']['identity']['assessment_id'] = 'tampered';
          if (mutation == 'authority') d['qj_execution_authorized'] = true;
          expect(
            () => M2BusinessContext.parse(d, aid, cid, rev),
            throwsFormatException,
          );
        });
      }
    },
    skip: file == null
        ? 'Set V13_CONTEXT_FIXTURE to an actual isolated FastAPI context receipt.'
        : false,
  );
  group('Python-generated canonical bytes', () {
    test('server canonical bytes hash to the Python digest', () {
      final ctx = M2BusinessContext.parse(
          _mixedPacket(canonical: _pythonCanonical), 'a', 'c', 27);
      expect(ctx.id, '00000000-0000-4000-8000-000000000001');
    });

    test('canonical bytes that describe another packet are refused', () {
      // Same shape, one number changed: the digest still matches the bytes, so
      // only the structural comparison can catch this.
      final tampered = _pythonCanonical.replaceFirst('"count":45', '"count":46');
      expect(
        () => M2BusinessContext.parse(
            _mixedPacket(canonical: tampered), 'a', 'c', 27),
        throwsA(isA<FormatException>()),
      );
    });

    test('a packet whose hash does not match its bytes is refused', () {
      final payload = _mixedPacket(canonical: _pythonCanonical);
      (payload['packet'] as Map)['packet_hash'] = '0' * 64;
      expect(
        () => M2BusinessContext.parse(payload, 'a', 'c', 27),
        throwsA(isA<FormatException>()),
      );
    });
  });
}
