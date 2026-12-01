// Reproduces dart2js number semantics on the VM: after `jsonDecode` in the
// browser every JSON number is a JS double, so `value is double` is true even
// for integral values. Converting ints to doubles here makes the VM canonicalise
// the packet exactly as the browser does, which is the difference the native
// probe could not see.
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';

import '../lib/src/data/repositories/api_m2_repository.dart';

Object? asBrowserNumbers(Object? v) {
  if (v is Map) {
    return {for (final e in v.entries) e.key as String: asBrowserNumbers(e.value)};
  }
  if (v is List) return [for (final e in v) asBrowserNumbers(e)];
  if (v is int) return v.toDouble();
  return v;
}

void main(List<String> args) {
  final payload = jsonDecode(File(args[0]).readAsStringSync()) as Map<String, dynamic>;
  final packet = payload['packet'] as Map<String, dynamic>;
  final stored = packet['packet_hash'] as String;
  final body = {...packet}..remove('packet_hash');

  final native = canonicalBusinessContextJson(body);
  final browser = canonicalBusinessContextJson(asBrowserNumbers(body));

  final nativeHash = sha256.convert(utf8.encode(native)).toString();
  final browserHash = sha256.convert(utf8.encode(browser)).toString();

  stdout.writeln(jsonEncode({
    'stored_packet_hash': stored,
    'native_hash': nativeHash,
    'browser_hash': browserHash,
    'native_matches': nativeHash == stored,
    'browser_matches': browserHash == stored,
  }));

  // First differing byte, and the JSON path it belongs to.
  final a = utf8.encode(native), b = utf8.encode(browser);
  var i = 0;
  while (i < a.length && i < b.length && a[i] == b[i]) {
    i++;
  }
  if (i < a.length && i < b.length) {
    final from = i < 90 ? 0 : i - 90;
    stdout.writeln(jsonEncode({
      'first_difference_byte': i,
      'native_context': utf8.decode(a.sublist(from, i + 40), allowMalformed: true),
      'browser_context': utf8.decode(b.sublist(from, i + 40), allowMalformed: true),
      'path_hint': _pathAt(native, i),
    }));
  } else {
    stdout.writeln('canonical strings are identical in length/prefix');
  }
}

/// Walks the canonical string tracking the JSON path at a byte offset.
String _pathAt(String canonical, int offset) {
  final stack = <String>[];
  String? lastKey;
  var inString = false;
  var escaped = false;
  var expectingKey = false;
  for (var i = 0; i < offset && i < canonical.length; i++) {
    final ch = canonical[i];
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (ch == r'\') {
        escaped = true;
      } else if (ch == '"') {
        inString = false;
        if (expectingKey) {
          final end = i;
          final start = canonical.lastIndexOf('"', end - 1);
          lastKey = canonical.substring(start + 1, end);
          expectingKey = false;
        }
      }
      continue;
    }
    switch (ch) {
      case '"':
        inString = true;
        final next = canonical.indexOf(':', i);
        final comma = canonical.indexOf(',', i);
        expectingKey = next != -1 && (comma == -1 || next < comma);
      case '{':
      case '[':
        if (lastKey != null) stack.add(lastKey!);
        lastKey = null;
      case '}':
      case ']':
        if (stack.isNotEmpty) stack.removeLast();
    }
  }
  return '/${stack.join('/')}';
}
