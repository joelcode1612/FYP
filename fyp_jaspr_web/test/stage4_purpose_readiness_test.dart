import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';

/// Purpose-specific readiness is a *presentation* of two server booleans.
///
/// The backend decides whether VALIDATION, EXPLORATION or both are authorized.
/// The page must not infer a purpose from business facts it happens to hold, and
/// it must not collapse the two verdicts into one label: "ready" for an
/// exploratory pricing question is not "ready" for exact-price acceptability.
Stage4Objective objective({
  bool validation = false,
  bool exploration = false,
  String validationHold = '',
}) => Stage4Objective(
  objectiveId: 'O03',
  label: 'Price Acceptability',
  description: 'Stated acceptability of an exact specified priced offer',
  scope: Stage4ObjectiveScope.permanent,
  approved: true,
  generatable: validation || exploration,
  measurementReady: validation,
  validationReady: validation,
  explorationReady: exploration,
  validationHoldReason: validationHold,
  existingQuestions: 0,
  eligibilityRead: true,
);

void main() {
  test('both purposes authorized names both', () {
    expect(
      objective(validation: true, exploration: true).readinessLabel,
      'Ready for validation and exploration',
    );
  });

  test('exploration without an exact offer says so, and is not a hold', () {
    final row = objective(exploration: true, validationHold: 'MISSING_STIMULUS');
    expect(row.readinessLabel, 'Ready for exploration');
    expect(row.explorationOnly, isTrue);
    expect(row.selectable, isTrue, reason: 'the server said eligible');
    expect(row.holdReason, isEmpty);
  });

  test('validation only is not labelled exploratory', () {
    final row = objective(validation: true);
    expect(row.readinessLabel, 'Ready for validation');
    expect(row.explorationOnly, isFalse);
  });

  test('neither purpose stays held and keeps its reason', () {
    final row = objective();
    expect(row.readinessLabel, 'More information required');
    expect(row.selectable, isFalse);
  });
}
