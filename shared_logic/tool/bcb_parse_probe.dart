// Read-only validator probe: runs the real M2BusinessContext.parse against a
// captured payload, then re-runs it with deliberately wrong bindings to show
// which condition each one trips.
import 'dart:convert';
import 'dart:io';

import '../lib/src/data/repositories/api_m2_repository.dart';

void tryParse(String label, Map<String, dynamic> d, String aid, String cid, int rev) {
  try {
    M2BusinessContext.parse(d, aid, cid, rev);
    stdout.writeln('$label: PASS');
  } on FormatException catch (e) {
    stdout.writeln('$label: FAIL -> ${e.message}');
  } catch (e) {
    stdout.writeln('$label: FAIL (${e.runtimeType}) -> $e');
  }
}

void main(List<String> args) {
  final payload = jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final aid = payload['assessment_id'] as String;
  final cid = payload['confirmation_id'] as String;
  final rev = payload['assessment_revision'] as int;
  stdout.writeln(jsonEncode({'assessment_id': aid, 'confirmation_id': cid, 'revision': rev}));

  tryParse('exact bindings', payload, aid, cid, rev);
  tryParse('wrong confirmation', payload, aid, '00000000-0000-4000-8000-000000000000', rev);
  tryParse('wrong revision', payload, aid, cid, rev + 1);
  tryParse('wrong assessment', payload, '00000000-0000-4000-8000-000000000000', cid, rev);

  // The packet's own binding, independent of the envelope: this is what a stale
  // client-held confirmation would be compared against.
  final packet = payload['packet'] as Map<String, dynamic>;
  stdout.writeln(jsonEncode({
    'packet.confirmation.id': packet['confirmation']['id'],
    'packet.confirmation.revision': packet['confirmation']['revision'],
    'packet.confirmation.status': packet['confirmation']['status'],
    'packet.confirmation.digest': packet['confirmation']['digest'],
    'packet.schema_version': packet['schema_version'],
  }));
}
