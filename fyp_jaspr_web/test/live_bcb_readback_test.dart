import 'dart:convert';
import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';

/// Reads the business context the live backend actually stored for the
/// Restored V3 assessment at revision 37 and feeds it through the same parser
/// the browser uses.
///
/// This is a readback of real data, not a synthetic fixture: the payload in
/// `test/fixtures/bcb_rev37_live.json` was exported in `ContextResponse` shape
/// (including `canonical_packet`) from `m2_business_contexts` for context
/// `3983b3c5-…`, revision 37.
///
/// The limitation this test cannot remove: `dart test` runs on the VM, where
/// `2460` and `2460.0` are different types, while dart2js collapses both to one
/// JS number. A payload that only verified because of that difference would
/// still fail in the browser — which is exactly why the server sends
/// `canonical_packet` and the parser hashes those bytes instead of rebuilding
/// them. Browser-side proof is the served-bundle check, not this.
const assessmentId = '15ad0136-6b51-4ce7-aeb8-762f7db41119';
const confirmationId = 'b2fffe21-d77a-4cd5-b54a-c475eee8dd66';
const contextId = '3983b3c5-0a29-58e1-aafe-3b4f0491dd93';
const revision = 37;

Map<String, dynamic> livePayload() =>
    jsonDecode(
          File('test/fixtures/bcb_rev37_live.json').readAsStringSync(),
        )
        as Map<String, dynamic>;

void main() {
  test('the live revision 37 packet parses with the production parser', () {
    final data = livePayload();
    final context = M2BusinessContext.parse(
      data,
      assessmentId,
      confirmationId,
      revision,
    );
    expect(context.id, contextId);
    expect(data['canonical_packet'], isA<String>());
  });

  test('canonical bytes that describe another packet are refused', () {
    final data = livePayload();
    final packet = data['packet'] as Map<String, dynamic>;
    // Same hash, different body: the bytes no longer describe this packet, so
    // the read must be refused rather than hashed on trust.
    data['canonical_packet'] = jsonEncode({
      ...packet,
      'concept': {'version': 'm2-confirmation:other'},
    });
    expect(
      () => M2BusinessContext.parse(data, assessmentId, confirmationId, revision),
      throwsA(
        isA<FormatException>().having(
          (e) => e.message,
          'message',
          contains('BCB_CANONICAL_MISMATCH'),
        ),
      ),
    );
  });

  test('a packet whose hash does not match its bytes is refused', () {
    final data = livePayload();
    (data['packet'] as Map<String, dynamic>)['packet_hash'] = 'f' * 64;
    expect(
      () => M2BusinessContext.parse(data, assessmentId, confirmationId, revision),
      throwsA(isA<FormatException>()),
    );
  });
}
