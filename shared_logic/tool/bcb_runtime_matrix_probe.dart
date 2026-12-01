// Proves the fix in both runtimes: native (ints decode as int) and browser
// (every JSON number decodes as a double). Run against a payload with and
// without `canonical_packet`.
import 'dart:convert';
import 'dart:io';

import '../lib/src/data/repositories/api_m2_repository.dart';

Object? asBrowserNumbers(Object? v) {
  if (v is Map) {
    return {for (final e in v.entries) e.key as String: asBrowserNumbers(e.value)};
  }
  if (v is List) return [for (final e in v) asBrowserNumbers(e)];
  if (v is int) return v.toDouble();
  return v;
}

String attempt(Map<String, dynamic> payload, String label) {
  final aid = payload['assessment_id'] as String;
  final cid = payload['confirmation_id'] as String;
  final rev = (payload['assessment_revision'] as num).toInt();
  try {
    M2BusinessContext.parse(payload, aid, cid, rev);
    return '$label: PASS';
  } on FormatException catch (e) {
    return '$label: FAIL -> ${e.message}';
  } catch (e) {
    return '$label: FAIL (${e.runtimeType}) -> $e';
  }
}

void main(List<String> args) {
  final payload = jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final browser = asBrowserNumbers(payload) as Map<String, dynamic>;
  final withCanonical = {...payload}..remove('canonical_packet');

  stdout.writeln(attempt(payload, 'native   + canonical_packet'));
  stdout.writeln(attempt(browser, 'browser  + canonical_packet'));
  stdout.writeln(attempt(withCanonical, 'native   - canonical_packet'));
  stdout.writeln(attempt(asBrowserNumbers(withCanonical) as Map<String, dynamic>,
      'browser  - canonical_packet'));
}
