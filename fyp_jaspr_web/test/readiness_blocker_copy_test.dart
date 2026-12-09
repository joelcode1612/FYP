/// The shared refusal-code catalogue.
///
/// This module is a dictionary, not a rule engine: it explains a code the
/// backend already returned and never decides whether the code applies. The
/// tests therefore pin two things only — that an entry answers the three owner
/// questions, and that an unknown code is admitted rather than invented.
library;

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/readiness_blocker_copy.dart';

void main() {
  group('explainReadinessBlocker', () {
    for (final code in const [
      'RD_CONFIRMED_POOL_EMPTY',
      'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
      'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED',
      'RD_ADAPTIVE_RESULTS_ALREADY_CURRENT',
      'RD_ADAPTIVE_EXECUTION_IN_PROGRESS',
      'AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED',
      'AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED',
    ]) {
      test('$code is explained in full', () {
        final copy = explainReadinessBlocker(code);

        expect(copy.explained, isTrue);
        expect(copy.code, code);
        expect(copy.title, isNotEmpty);
        expect(copy.title, isNot(code), reason: 'a code is not an explanation');
        expect(copy.incomplete, isNotEmpty);
        expect(copy.affects, isNotEmpty);
        expect(copy.nextStep, isNotEmpty);
      });
    }

    test('an unknown code is admitted, not given an invented cause', () {
      final copy = explainReadinessBlocker('RD_SOMETHING_NEW');

      expect(copy.explained, isFalse);
      expect(copy.code, 'RD_SOMETHING_NEW');
      // The title falls back to the code so the reader still sees what the
      // server said.
      expect(copy.title, 'RD_SOMETHING_NEW');
      expect(copy.incomplete, contains('no explanation'));
      expect(copy.nextStep, contains('Report this code'));
    });

    test('a current pool is told nothing is incomplete', () {
      final copy = explainReadinessBlocker('RD_ADAPTIVE_RESULTS_ALREADY_CURRENT');

      // This refusal is not a fault: it says generation would add nothing.
      expect(copy.incomplete, startsWith('Nothing is incomplete'));
      expect(copy.nextStep, contains('Review and adopt'));
    });

    test('an in-flight call says not to duplicate it', () {
      final copy = explainReadinessBlocker('RD_ADAPTIVE_EXECUTION_IN_PROGRESS');

      expect(copy.incomplete, contains('has not'));
      expect(copy.affects, contains('must not be'));
    });
  });
}
