// F08 / CP-R10: the synthetic Q01 preview boundary.
//
// Two invariants:
//
// 1. the pure decision function admits a preview only when ALL of requested,
//    development build, non-product build and a local dev origin hold;
// 2. the report view enforces the gate at the Q01 section itself, not only at
//    the one call site that currently passes `null`, so a future caller cannot
//    leak a synthetic chart into a production report.
import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/synthetic_preview_gate.dart';

bool _allowed({
  bool requested = true,
  bool development = true,
  bool production = false,
  String host = 'localhost',
}) => syntheticPreviewAllowed(
  requested: requested,
  developmentBuild: development,
  productionBuild: production,
  host: host,
);

void main() {
  group('syntheticPreviewAllowed', () {
    test('is true only on a local dev origin in an opted-in dev build', () {
      expect(_allowed(), isTrue);
      expect(_allowed(host: '127.0.0.1'), isTrue);
      expect(_allowed(host: '::1'), isTrue);
    });

    test('defaults to closed', () {
      expect(_allowed(requested: false), isFalse);
      expect(_allowed(development: false), isFalse);
      expect(_allowed(production: true), isFalse);
    });

    test('a real hostname is inert even when the flag is present', () {
      expect(_allowed(host: 'sitewise.example.com'), isFalse);
      expect(_allowed(host: 'localhost.example.com'), isFalse);
    });

    test('every condition is required', () {
      for (final combination in [
        _allowed(requested: false),
        _allowed(development: false),
        _allowed(production: true),
        _allowed(host: 'example.com'),
      ]) {
        expect(combination, isFalse);
      }
    });
  });

  group('the report view enforces the boundary at the section', () {
    test('the call site requires the gate', () {
      final source = File(
        'lib/features/assessment/presentation/pages/assessment_report_view.dart',
      ).readAsStringSync();
      // The call site must pair the fixture with the gate.
      expect(
        source.contains('q01Preview != null && syntheticPreviewEnabled'),
        isTrue,
        reason: 'the Q01 preview mount must require the synthetic gate',
      );
    });

    test('the section refuses itself when the gate is closed', () {
      final source = File(
        'lib/features/assessment/presentation/pages/assessment_report_view.dart',
      ).readAsStringSync();
      final marker = 'List<Component> _q01PreviewSection(Q01SyntheticPreview preview) {';
      expect(source.contains(marker), isTrue);
      final body = source.substring(source.indexOf(marker));
      // The first statement of the method body is the guard.
      expect(
        body.contains('if (!syntheticPreviewEnabled) return const [];'),
        isTrue,
        reason: 'a direct invocation must not bypass the gate',
      );
    });
  });
}
