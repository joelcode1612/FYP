import 'dart:io';

// `test` is not a direct dependency of this package; `jaspr_test` re-exports
// its matchers and `test`, which is what the rest of this suite imports.
import 'package:jaspr_test/jaspr_test.dart';

/// The objective wrapper is a *stylesheet* contract, not a markup one.
///
/// `each objective is one wrapper holding its own questions` proves the element
/// tree: one `p1-group`, a band, and a body holding the objective's wording and
/// its cards. It cannot prove that the wrapper is still *visible*. The boundary
/// the owner asked for lives entirely in CSS — delete `border` from
/// `.p1-group`, or give `.p1-group__head` its own `border-radius` back, and the
/// markup still passes every widget test while the page silently returns to a
/// floating band above loose cards.
///
/// So this file pins the three declarations that make the wrapper read as one
/// unit, and pins the one declaration that must *not* come back. It parses the
/// stylesheet the build copies to the served bundle, so it fails on the file the
/// browser actually receives.
void main() {
  final css = File('web/project1_research_stages.css').readAsStringSync();

  /// Every declaration block for [selector], concatenated.
  ///
  /// The selector is matched exactly (so `.p1-group` never matches
  /// `.p1-group__head`) and every occurrence is collected, because a later rule
  /// in this sheet legitimately adds to an earlier one.
  String declarationsFor(String selector) {
    final pattern = RegExp(
      '(?:^|\\})\\s*${RegExp.escape(selector)}\\s*\\{([^}]*)\\}',
      multiLine: true,
    );
    final bodies = pattern.allMatches(css).map((m) => m.group(1) ?? '');
    expect(
      bodies,
      isNotEmpty,
      reason: 'no rule found for $selector in the served stylesheet',
    );
    return bodies.join('\n');
  }

  test('the objective wrapper keeps a visible boundary', () {
    final wrapper = declarationsFor('.p1-group');
    expect(
      wrapper,
      contains('border:'),
      reason: 'without a border the objective box stops being a box',
    );
    expect(
      wrapper,
      contains('border-radius:'),
      reason: 'the wrapper owns the rounded corners the band used to carry',
    );
    expect(
      wrapper,
      contains('overflow: hidden'),
      reason:
          'the band is flush with the wrapper edges, so the corners have to be '
          'clipped by the wrapper rather than drawn by the band',
    );
  });

  test('the band is a header of the wrapper, not a box above it', () {
    final band = declarationsFor('.p1-group__head');
    expect(
      band,
      contains('border-bottom:'),
      reason: 'the band separates the objective identity from its questions',
    );
    expect(
      band,
      isNot(contains('border-radius')),
      reason:
          'a rounded band is the old floating box: it made the objective read '
          'as a heading above unrelated cards instead of as part of one unit',
    );
    expect(
      band,
      isNot(RegExp(r'(?<!-)border:\s')),
      reason: 'a full border on the band redraws the box the wrapper replaced',
    );
  });

  test('the body holds the questions inside the wrapper padding', () {
    final body = declarationsFor('.p1-group__body');
    expect(
      body,
      contains('padding:'),
      reason:
          'without inset padding the cards sit on the wrapper border and the '
          'band stops reading as a header',
    );
  });
}
