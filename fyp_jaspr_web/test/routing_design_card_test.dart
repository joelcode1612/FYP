/// The adaptive-routing card must state what the server said, and nothing else.
///
/// Why the fixtures are recorded server bodies
/// -------------------------------------------
/// These three JSON files were written by
/// ``backend/scripts/capture_routing_design_payloads.py``, which drives the real
/// routing-design API over HTTP against a database with the migration applied.
/// A hand-written fixture would be a second opinion about the payload shape, and
/// a card tested against a second opinion can agree with itself while disagreeing
/// with the server. Recorded bodies cannot: if the API changes shape, these tests
/// fail and the fixtures must be recaptured deliberately.
///
/// What is actually at risk here
/// -----------------------------
/// Not "does the number render". The failure modes this file exists for are the
/// ones that look like success:
///
///   * a TEST ONLY rule counted as a real adaptive rule (it exercises the engine;
///     it is not a scientific adoption);
///   * a rule the backend reports as `current: false` counted as applied (the
///     assessment moved after adoption, so the rule no longer describes it);
///   * a failed read rendered as zeros, which says "nothing exists" about a
///     question that was never answered;
///   * an abstention or a rejection presented as a design in force.
library;

import 'dart:convert';
import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_routing_card.dart';

Map<String, dynamic> _recorded(String name) =>
    jsonDecode(
          File('test/fixtures/routing_design/$name.json').readAsStringSync(),
        )
        as Map<String, dynamic>;

/// The summary the card would build from the recorded bodies.
///
/// ``rules`` selects which of the two recorded reads to feed it: the explicit
/// one (``rules``) or the default one (``rules_default``). Keeping both lets a
/// test prove the card *needs* the explicit read rather than assuming it.
RoutingDesignSummary _summaryOf(String name, {bool defaultRules = false}) {
  final payload = _recorded(name);
  return RoutingDesignSummary.from(
    payload['candidates'] as Map<String, dynamic>,
    payload[defaultRules ? 'rules_default' : 'rules'] as Map<String, dynamic>,
  );
}

void main() {
  group('figures derived from recorded server payloads', () {
    test('a current real rule is in force and a TEST ONLY rule is not', () {
      final summary = _summaryOf('populated');

      // The recorded body has exactly two ACTIVE rules: Q05 (a real adoption)
      // and Q09 (labelled TEST ONLY). Only Q05 may count as in force.
      expect(summary.adoptedInForce, 1);
      expect(summary.questionsAffected, ['Q05']);
      expect(summary.testOnlyRules, 1);

      // Nothing is stale: both rules still match the assessment as it stands.
      expect(summary.staleRules, 0);
      expect(summary.unknown, isFalse);
    });

    test('rejected designs are counted as not applied, not as designs', () {
      final summary = _summaryOf('populated');

      // counts: ADOPTED 2, CANDIDATE 1, REJECTED 1, UNDER_REVIEW 1.
      expect(summary.proposed, 1);
      expect(summary.underReview, 1);
      // Only REJECTED contributes: the adopted candidates became rules and are
      // not re-counted here, which would double-count them.
      expect(summary.notInForce, 1);
    });

    test('the default rules read silently omits the TEST ONLY rule', () {
      // This is why the card passes include_test_only=true. If it did not, the
      // test-only count would be 0 and the footnote disclosing it would vanish —
      // the card would look cleaner and be less honest.
      final explicit = _summaryOf('populated');
      final defaulted = _summaryOf('populated', defaultRules: true);

      expect(defaulted.testOnlyRules, 0);
      expect(explicit.testOnlyRules, 1);
      // The real rule is unaffected either way, so the difference is precisely
      // the disclosure and nothing else.
      expect(defaulted.adoptedInForce, explicit.adoptedInForce);
    });

    test('a rule that is no longer current is not in force', () {
      final summary = _summaryOf('stale');

      // The assessment moved from revision 7 to 8 after adoption. The server
      // reports current: false for both rules.
      expect(summary.adoptedInForce, 0);
      expect(summary.questionsAffected, isEmpty);
      expect(summary.staleRules, 1);

      // A stale TEST ONLY rule is reported as test-only, not also as stale: the
      // two labels answer different questions and one row must not be counted
      // twice.
      expect(summary.testOnlyRules, 1);

      // REJECTED (1) plus the stale real rule (1).
      expect(summary.notInForce, 2);
    });

    test(
      'an assessment with no design recorded reads as empty, not unknown',
      () {
        final summary = _summaryOf('empty');

        expect(summary.adoptedInForce, 0);
        expect(summary.questionsAffected, isEmpty);
        expect(summary.proposed, 0);
        expect(summary.underReview, 0);
        expect(summary.notInForce, 0);
        expect(summary.staleRules, 0);
        expect(summary.testOnlyRules, 0);

        // The distinction the card depends on: "we read it and there is none" is
        // not the same claim as "we could not read it".
        expect(summary.unknown, isFalse);
      },
    );

    test('an unread summary claims nothing rather than zero', () {
      const summary = RoutingDesignSummary.unread;
      expect(summary.unknown, isTrue);
      expect(summary.hasAdoptedRule, isFalse);
    });
  });

  group('the card renders the recorded state', () {
    testComponents(
      'adopted independent decisions do not claim fixed-core-only routing',
      (tester) async {
        tester.pumpComponent(
          AdaptiveRoutingCard(
            summary: _summaryOf('empty'),
            independentCount: 24,
            confirmedIndependentCount: 24,
          ),
        );
        expect(find.text('Independent design adopted'), findsOneComponent);
        expect(find.text('Fixed core only'), findsNothing);
        expect(find.text('Q01–Q13 unchanged'), findsNothing);
        expect(
          find.textContaining('No adaptive routing design has been adopted'),
          findsNothing,
        );
        expect(
          find.text('24 independently routed questions'),
          findsOneComponent,
        );
      },
    );

    testComponents('a populated assessment shows six labelled rows', (
      tester,
    ) async {
      tester.pumpComponent(
        AdaptiveRoutingCard(summary: _summaryOf('populated')),
      );

      expect(find.text('Adaptive routing'), findsOneComponent);
      expect(find.text('Applied'), findsOneComponent);

      for (final label in [
        'In force',
        'Questions decided',
        'Proposed, not adopted',
        'Under review',
        'Not applied',
        'Fixed core',
      ]) {
        expect(
          find.text(label),
          findsOneComponent,
          reason: 'missing row $label',
        );
      }

      expect(find.text('Q05'), findsOneComponent);
      // The fixed core is stated as unchanged, not as something routing replaced.
      expect(find.textContaining('Q01'), findsOneComponent);

      // The TEST ONLY rule is disclosed rather than counted as an adoption.
      expect(find.textContaining('test-only'), findsOneComponent);
    });

    testComponents('a stale assessment shows no rule as applied', (
      tester,
    ) async {
      tester.pumpComponent(AdaptiveRoutingCard(summary: _summaryOf('stale')));

      expect(find.text('Fixed core only'), findsOneComponent);
      expect(find.text('Applied'), findsNothing);
      expect(find.text('In force'), findsOneComponent);
      expect(find.text('None'), findsOneComponent);
      expect(find.textContaining('no longer current'), findsOneComponent);
    });

    testComponents('an empty assessment says so instead of drawing zeros', (
      tester,
    ) async {
      tester.pumpComponent(AdaptiveRoutingCard(summary: _summaryOf('empty')));

      expect(find.text('Fixed core only'), findsOneComponent);
      expect(
        find.textContaining('No adaptive routing design has been adopted'),
        findsOneComponent,
      );
      // No stale warning, because nothing is stale.
      expect(find.textContaining('no longer current'), findsNothing);
    });

    testComponents('a failed read shows the reason, never a figure', (
      tester,
    ) async {
      tester.pumpComponent(
        AdaptiveRoutingCard(
          summary: RoutingDesignSummary.unread,
          note: 'Adaptive routing could not be read: RD_TABLE_MISSING',
        ),
      );

      expect(find.text('Unreadable'), findsOneComponent);
      // Two separate sentences carry the failure: the server's message, and the
      // footnote that states what the card is therefore not claiming. Both must
      // be present and they must not be the same sentence repeated.
      expect(
        find.text('Adaptive routing could not be read: RD_TABLE_MISSING'),
        findsOneComponent,
      );
      expect(
        find.textContaining('Nothing is claimed about it'),
        findsOneComponent,
      );
      // The six rows are absent: a card that drew zeros here would report "none"
      // about a question the server never answered.
      expect(find.text('In force'), findsNothing);
      expect(find.text('Proposed, not adopted'), findsNothing);
    });
  });
}
