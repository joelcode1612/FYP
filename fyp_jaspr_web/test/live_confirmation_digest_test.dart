import 'dart:convert';
import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';

/// The confirmation receipt contract, checked against the real thing.
///
/// `ApiM2Repository.confirm()` refuses a 200 whose `snapshot_digest` it cannot
/// reproduce. That check is only honest if the client can reproduce it at all,
/// and for a Restored V3 snapshot it cannot from the JSON alone: the snapshot
/// carries `"rental_rm":900.0` beside `"assessment_revision":37` (identical once
/// a browser has decoded them) and genuine fractions such as
/// `"latitude":5.3513423`. The server therefore sends `canonical_snapshot` — the
/// exact bytes its digest was computed over — and the client hashes those.
///
/// The fixtures are the revision-37 confirmation exported from
/// `m2_confirmation_snapshots` for assessment `15ad0136-…`, with
/// `canonical_snapshot` produced by the server's own canonicaliser
/// (`json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`).
const assessmentId = '15ad0136-6b51-4ce7-aeb8-762f7db41119';
const instrumentId = '00000000-0000-4000-8000-0000000000e1';
const itemId = '00000000-0000-4000-8000-0000000000e2';

Map<String, dynamic> receiptFixture() =>
    jsonDecode(
          File('test/fixtures/confirmation_rev37_receipt.json').readAsStringSync(),
        )
        as Map<String, dynamic>;

M2Draft draftAt(int revision) => M2Draft.fromJson({
  'assessment': {
    'id': assessmentId,
    'instrument_id': instrumentId,
    'revision': revision,
    'confirmed_revision': null,
  },
  'instrument': {'id': instrumentId, 'version_tag': 'M2V3-RESTORED-06c074e10dc6'},
  'items': [
    {
      'id': itemId,
      'instrument_id': instrumentId,
      'item_key': 'F1',
      'answer_kind': 'TEXT',
      'effective_required': true,
    },
  ],
  'answers': <String, dynamic>{},
}, assessmentId: assessmentId);

/// Transport that answers the confirm POST with a fixed receipt.
class ReceiptClient extends ApiClient {
  ReceiptClient(this.receipt);

  final Map<String, dynamic> receipt;

  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async => receipt;

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw StateError('Unexpected call ${invocation.memberName}');
}

void main() {
  late ApiM2Repository original;
  setUp(() => original = AppLocator.m2);
  tearDown(() => AppLocator.m2 = original);

  test('the live revision 37 receipt verifies through the real confirm path', () async {
    final receipt = receiptFixture();
    AppLocator.m2 = ApiM2Repository(ReceiptClient(receipt));
    final confirmed = await AppLocator.m2.confirm(draftAt(37), const []);
    expect(confirmed['id'], receipt['id']);
    expect(confirmed['snapshot_digest'], receipt['snapshot_digest']);
  });

  test('receipt bytes that describe another snapshot are refused', () async {
    final receipt = receiptFixture();
    final snapshot = receipt['snapshot_json'] as Map<String, dynamic>;
    receipt['canonical_snapshot'] = jsonEncode({
      ...snapshot,
      'assessment_revision': 38,
    });
    AppLocator.m2 = ApiM2Repository(ReceiptClient(receipt));
    await expectLater(
      AppLocator.m2.confirm(draftAt(37), const []),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('do not describe this confirmation'),
        ),
      ),
    );
  });

  test('a tampered snapshot is refused even when the bytes are authentic', () async {
    final receipt = receiptFixture();
    (receipt['snapshot_json'] as Map<String, dynamic>)['review_event_id'] =
        '00000000-0000-4000-8000-0000000000ff';
    AppLocator.m2 = ApiM2Repository(ReceiptClient(receipt));
    await expectLater(
      AppLocator.m2.confirm(draftAt(37), const []),
      throwsA(isA<FormatException>()),
    );
  });

  test('a pre-canonical server refuses fractional snapshots by name, not untyped', () async {
    final receipt = receiptFixture();
    receipt.remove('canonical_snapshot');
    AppLocator.m2 = ApiM2Repository(ReceiptClient(receipt));
    // The old code threw ArgumentError here, which no failure class covered,
    // and the panel answered with a cause-less "held".
    await expectLater(
      AppLocator.m2.confirm(draftAt(37), const []),
      throwsA(isA<ResponseFormatFailure>()),
    );
  });
}
