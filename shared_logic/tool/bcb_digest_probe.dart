// Read-only digest probe: recompute the BCB packet hash exactly as the browser
// does, and emit the canonical string so it can be diffed against the server's.
//
// Usage: dart run tool/bcb_digest_probe.dart <payload.json> <out-canonical.txt>
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';

import '../lib/src/data/repositories/api_m2_repository.dart';

void main(List<String> args) {
  final payload = jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final packet = payload['packet'] as Map<String, dynamic>;
  final body = {...packet}..remove('packet_hash');
  final canonical = canonicalBusinessContextJson(body);
  final hash = sha256.convert(utf8.encode(canonical)).toString();
  File(args[1]).writeAsStringSync(canonical);
  stdout.writeln(jsonEncode({
    'stored_packet_hash': packet['packet_hash'],
    'dart_hash': hash,
    'match': hash == packet['packet_hash'],
    'canonical_bytes': utf8.encode(canonical).length,
  }));
}
