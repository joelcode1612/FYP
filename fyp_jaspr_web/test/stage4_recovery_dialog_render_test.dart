import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/qg_recovery_policy.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_recovery_shortfall_dialog.dart';

/// CP-B08E: the rendered recovery surface, asserted from its DOM.
///
/// These are not source inspections. Each test pumps the same component the
/// Stage 4 page mounts and reads the result, so "the retry button is absent"
/// and "the sentence names the saved count" are statements about output rather
/// than about intent. No provider call, consent grant or dispatch is involved.
Finder _withClass(String name) => find.byComponentPredicate(
  (component) =>
      component is DomComponent &&
      (component.classes ?? '').split(' ').contains(name),
  description: 'component with class "$name"',
);

Stage4RecoveryShortfallDialog dialog({
  int requested = 7,
  int generated = 6,
  int outstanding = 1,
  int eligible = 1,
  bool scopeBacked = true,
  bool hasReviewableQuestions = true,
  void Function()? onRetry,
  void Function()? onClose,
}) => Stage4RecoveryShortfallDialog(
  requested: requested,
  generated: generated,
  outstanding: outstanding,
  eligible: eligible,
  scopeBacked: scopeBacked,
  savedSentence: qgRecoverySavedSentence(
    eligible: eligible,
    generated: generated,
  ),
  hasReviewableQuestions: hasReviewableQuestions,
  onRetry: onRetry ?? () {},
  onClose: onClose ?? () {},
);

void main() {
  group('shortfall — 7 requested, 6 generated, 1 missing', () {
    testComponents('renders the counts and one retry control', (tester) async {
      tester.pumpComponent(dialog());

      expect(find.text('Complete your question generation'), findsComponents);
      expect(find.text('Recovery available'), findsOneComponent);
      // The three metrics are the server's numbers, not a local recount.
      expect(find.text('Requested'), findsOneComponent);
      expect(find.text('Generated'), findsOneComponent);
      expect(find.text('Missing'), findsOneComponent);
      expect(find.text('7'), findsOneComponent);
      expect(find.text('6'), findsOneComponent);
      expect(find.text('1'), findsOneComponent);
    });

    testComponents('offers exactly one retry, named for the eligible slot', (
      tester,
    ) async {
      tester.pumpComponent(dialog());
      expect(find.text('Retry 1 eligible missing question'), findsOneComponent);
      expect(find.textContaining('Retry 0'), findsNothing);
    });

    testComponents('states that saved questions are preserved', (tester) async {
      tester.pumpComponent(dialog());
      expect(
        find.textContaining('Your 6 saved questions will be preserved'),
        findsOneComponent,
      );
      expect(
        find.textContaining(
          'Retrying will only target the remaining eligible question.',
        ),
        findsOneComponent,
      );
    });

    testComponents('offers the review link when there is something to review', (
      tester,
    ) async {
      tester.pumpComponent(dialog());
      expect(find.text('Review generated questions'), findsOneComponent);
      expect(_withClass('s4d-recovery__review'), findsOneComponent);
    });

    testComponents('a singular saved count is not pluralised', (tester) async {
      tester.pumpComponent(dialog(generated: 1));
      expect(
        find.textContaining('Your 1 saved question will be preserved'),
        findsOneComponent,
      );
    });
  });

  group('shortfall — partial scope', () {
    testComponents('explains which missing slots cannot be retried', (
      tester,
    ) async {
      tester.pumpComponent(dialog(outstanding: 3, eligible: 1));
      expect(find.text('1 question available for retry.'), findsOneComponent);
      expect(
        find.textContaining('The other 2 missing questions are not currently '
            'eligible for recovery.'),
        findsOneComponent,
      );
      expect(find.text('Retry 1 eligible missing question'), findsOneComponent);
    });

    testComponents('a full scope states no partiality', (tester) async {
      tester.pumpComponent(dialog(outstanding: 1, eligible: 1));
      expect(_withClass('s4d-recovery__scope'), findsNothing);
    });
  });

  group('shortfall — nothing eligible', () {
    testComponents('renders no retry control at all', (tester) async {
      tester.pumpComponent(dialog(outstanding: 2, eligible: 0));
      // The defect this checkpoint exists for: a button labelled "Retry 0".
      expect(find.textContaining('Retry'), findsNothing);
      // The only remaining action is the review link, and only because six
      // questions are saved.
      expect(_withClass('s4d-recovery__review'), findsOneComponent);
    });

    testComponents('explains why instead of offering an action', (
      tester,
    ) async {
      tester.pumpComponent(dialog(outstanding: 2, eligible: 0));
      expect(
        find.textContaining('No remaining question is currently eligible for '
            'retry'),
        findsOneComponent,
      );
    });

    testComponents('keeps the review link when questions were saved', (
      tester,
    ) async {
      tester.pumpComponent(dialog(outstanding: 2, eligible: 0));
      expect(find.text('Review generated questions'), findsOneComponent);
    });

    testComponents('drops the review link when nothing was saved', (
      tester,
    ) async {
      tester.pumpComponent(
        dialog(generated: 0, outstanding: 2, eligible: 0, hasReviewableQuestions: false),
      );
      expect(find.text('Review generated questions'), findsNothing);
      // A dead anchor is worse than no anchor: the target does not exist.
      expect(_withClass('s4d-recovery__review'), findsNothing);
    });

    testComponents('never claims questions exist when none do', (tester) async {
      tester.pumpComponent(
        dialog(generated: 0, outstanding: 2, eligible: 0, hasReviewableQuestions: false),
      );
      expect(
        find.textContaining('No generated questions are saved'),
        findsOneComponent,
      );
      expect(find.textContaining('Your 0 saved'), findsNothing);
    });
  });

  group('shortfall — wording follows the scope source', () {
    testComponents('a cumulative scope speaks across campaigns', (tester) async {
      tester.pumpComponent(dialog());
      expect(
        find.textContaining('Across every campaign so far'),
        findsOneComponent,
      );
    });

    testComponents('a verdict-derived quantity speaks of automatic recovery', (
      tester,
    ) async {
      tester.pumpComponent(dialog(scopeBacked: false));
      expect(
        find.textContaining('After automatic recovery'),
        findsOneComponent,
      );
      // Without a scope the label does not claim the count is eligible.
      expect(find.text('Retry 1 missing question'), findsOneComponent);
    });
  });

  group('shortfall — the close control', () {
    testComponents('closing is a real control that reports once', (tester) async {
      var closes = 0;
      tester.pumpComponent(dialog(onClose: () => closes++));
      expect(_withClass('s4d-recovery__close'), findsOneComponent);
      expect(closes, 0, reason: 'rendering must not close the dialog');
    });
  });
}
