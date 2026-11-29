import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/question_generation_control.dart';

const _objectives = [
  GenerationObjectiveChoice(
    objectiveId: 'O3',
    descriptiveLabel: 'Price Acceptability',
    description: 'To establish whether customers accept the exact priced offer.',
    questionCount: 1,
    proposalId: 'p1',
  ),
  GenerationObjectiveChoice(
    objectiveId: 'proposal:p2',
    descriptiveLabel: 'Additional research objective',
    description: 'To establish which service format customers prefer.',
    questionCount: 0,
    proposalId: 'p2',
  ),
];

const _eligible = QgEligibility(
  prepareStatus: 'PASS',
  prepareRefusal: '',
  dispatchStatus: 'UNVERIFIED',
  dispatchRefusal: 'QG_LIVE_AUTHORIZATION_MISSING',
  checks: [],
  fieldingAuthorized: false,
  scientificallyAccepted: false,
  dispatchesModel: false,
);

void main() {
  testComponents('choosing an objective never dispatches generation', (
    tester,
  ) async {
    final generated = <String>[];
    tester.pumpComponent(
      ObjectiveGenerationSelector(
        objectives: _objectives,
        loadEligibility: (objectiveId, proposalId) async =>
            ApiResult.success(_eligible),
        onGenerate: (choice) => generated.add(choice.objectiveId),
      ),
    );
    await tester.pump();
    await tester.pump();

    // Mounting the chooser generates nothing.
    expect(generated, isEmpty);

    // §4: each objective carries its identifier, its descriptive label, the
    // research objective sentence itself, and what already exists for it.
    expect(find.text('O3'), findsOneComponent);
    expect(find.text('Price Acceptability'), findsOneComponent);
    expect(
      find.textContaining('exact priced offer'),
      findsOneComponent,
    );
    expect(
      find.textContaining('1 question already generated'),
      findsOneComponent,
    );
    expect(
      find.textContaining('No question generated yet'),
      findsOneComponent,
    );
    expect(find.textContaining('still eligible'), findsComponents);

    // Generate is inert until an objective is chosen, and pressing it does not
    // dispatch anything.
    await tester.click(
      find.ancestor(
        of: find.text('Generate questions for the selected objective'),
        matching: find.tag('button'),
      ),
    );
    await tester.pump();
    expect(generated, isEmpty);

    // Selecting moves the selection and nothing else.
    await tester.click(
      find.ancestor(
        of: find.text('Price Acceptability'),
        matching: find.tag('button'),
      ),
    );
    await tester.pump();
    expect(generated, isEmpty);
    expect(find.text('selected'), findsOneComponent);

    // The separate Generate action is the only thing that dispatches, and it
    // dispatches for the objective that was chosen.
    await tester.click(
      find.ancestor(
        of: find.textContaining('Generate a question for'),
        matching: find.tag('button'),
      ),
    );
    await tester.pump();
    expect(generated, ['O3']);
  });

  testComponents('an objective that cannot be used says why, in words', (
    tester,
  ) async {
    tester.pumpComponent(
      ObjectiveGenerationSelector(
        objectives: _objectives,
        loadEligibility: (objectiveId, proposalId) async =>
            ApiResult.success(
              const QgEligibility(
                prepareStatus: 'FAIL',
                prepareRefusal: 'QG_OBJECTIVE_NOT_MEASURABLE',
                dispatchStatus: 'UNVERIFIED',
                dispatchRefusal: '',
                checks: [
                  EligibilityCheck(
                    checkId: 'G-01',
                    title: 'Objective is measurable from the record',
                    status: 'FAIL',
                    reasonCode: 'QG_OBJECTIVE_NOT_MEASURABLE',
                  ),
                ],
                fieldingAuthorized: false,
                scientificallyAccepted: false,
                dispatchesModel: false,
              ),
            ),
        onGenerate: (_) {},
      ),
    );
    await tester.pump();
    await tester.pump();

    // The refusal is read through the copy module: no gate code is printed.
    expect(
      find.textContaining('not currently eligible'),
      findsComponents,
    );
    expect(find.textContaining('QG_OBJECTIVE_NOT_MEASURABLE'), findsNothing);
  });

  testComponents(
    'a deferred G-06 does not make an eligible objective look refused',
    (tester) async {
      // This is the state every real eligibility report is in before dispatch:
      // G-01..G-05S all PASS and G-06 reads UNVERIFIED, because G-06 is the
      // authorisation the generation route issues itself. Treating that as a
      // blocker labelled every objective "not currently eligible" and made the
      // control look broken even when Generate would have worked.
      tester.pumpComponent(
        ObjectiveGenerationSelector(
          objectives: _objectives,
          loadEligibility: (objectiveId, proposalId) async =>
              ApiResult.success(
                const QgEligibility(
                  prepareStatus: 'UNVERIFIED',
                  prepareRefusal: '',
                  dispatchStatus: 'UNVERIFIED',
                  dispatchRefusal: '',
                  checks: [
                    EligibilityCheck(
                      checkId: 'G-05',
                      title: 'Objective is research suitable',
                      status: 'PASS',
                      reasonCode: '',
                    ),
                    EligibilityCheck(
                      checkId: 'G-06',
                      title: 'No authorization exists yet',
                      status: 'UNVERIFIED',
                      reasonCode: 'QG_AUTHORIZATION_NOT_CHECKED',
                    ),
                  ],
                  // The scientific axis does not gate generation, so it must
                  // not turn the row into a refusal either.
                  scientificChecks: [
                    EligibilityCheck(
                      checkId: 'S-01',
                      title: 'Scientific acceptance',
                      status: 'FAIL',
                      reasonCode: 'QG_SCIENTIFIC_NOT_ACCEPTED',
                    ),
                  ],
                  fieldingAuthorized: false,
                  scientificallyAccepted: false,
                  dispatchesModel: false,
                ),
              ),
          onGenerate: (_) {},
        ),
      );
      await tester.pump();
      await tester.pump();

      expect(find.textContaining('still eligible for a question'), findsComponents);
      expect(find.textContaining('not currently eligible'), findsNothing);
      // And the deferred check's code is never printed to the owner.
      expect(find.textContaining('QG_AUTHORIZATION_NOT_CHECKED'), findsNothing);
    },
  );

  testComponents('a failing research-suitability check still refuses', (
    tester,
  ) async {
    // The mirror of the case above: G-05S is a real blocker, so relaxing G-06
    // must not have relaxed anything else.
    tester.pumpComponent(
      ObjectiveGenerationSelector(
        objectives: _objectives,
        loadEligibility: (objectiveId, proposalId) async =>
            ApiResult.success(
              const QgEligibility(
                prepareStatus: 'FAIL',
                prepareRefusal: 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
                dispatchStatus: 'UNVERIFIED',
                dispatchRefusal: '',
                checks: [
                  EligibilityCheck(
                    checkId: 'G-05S',
                    title: 'Objective is research suitable',
                    status: 'FAIL',
                    reasonCode: 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
                  ),
                  EligibilityCheck(
                    checkId: 'G-06',
                    title: 'No authorization exists yet',
                    status: 'UNVERIFIED',
                    reasonCode: 'QG_AUTHORIZATION_NOT_CHECKED',
                  ),
                ],
                fieldingAuthorized: false,
                scientificallyAccepted: false,
                dispatchesModel: false,
              ),
            ),
        onGenerate: (_) {},
      ),
    );
    await tester.pump();
    await tester.pump();

    expect(find.textContaining('not currently eligible'), findsComponents);
    expect(find.textContaining('still eligible for a question'), findsNothing);
  });

  testComponents('a spent attempt is stated before Generate is pressed', (
    tester,
  ) async {
    // The case the owner actually meets on an assessment whose objectives have
    // each used their one authorised attempt. Eligibility reports every check
    // PASS because G-06 is deferred, so without the attempt read the row says
    // "still eligible" and the button is refused every time.
    tester.pumpComponent(
      ObjectiveGenerationSelector(
        objectives: _objectives,
        loadEligibility: (objectiveId, proposalId) async => ApiResult.success(
          const QgEligibility(
            prepareStatus: 'UNVERIFIED',
            prepareRefusal: '',
            dispatchStatus: 'UNVERIFIED',
            dispatchRefusal: '',
            checks: [
              EligibilityCheck(
                checkId: 'G-05',
                title: 'Objective is research suitable',
                status: 'PASS',
                reasonCode: '',
              ),
              EligibilityCheck(
                checkId: 'G-06',
                title: 'No authorization exists yet',
                status: 'UNVERIFIED',
                reasonCode: 'QG_AUTHORIZATION_NOT_CHECKED',
              ),
            ],
            fieldingAuthorized: false,
            scientificallyAccepted: false,
            dispatchesModel: false,
          ),
        ),
        loadAttempt: (objectiveId, proposalId) async => ApiResult.success(
          const QgRecoveryState(
            available: false,
            priorAuthorizationId: 'a1b2c3d4-0000-0000-0000-000000000000',
            blockedBy: 'QG_RECOVERY_CHAIN_REFUSED',
          ),
        ),
        onGenerate: (_) {},
      ),
    );
    await tester.pump();
    await tester.pump();

    expect(find.textContaining('its one attempt is already used'), findsComponents);
    expect(find.textContaining('still eligible for a question'), findsNothing);
  });

  testComponents('an unused attempt is still offered', (tester) async {
    // The mirror: no prior authorization means the attempt is intact, so the
    // row must not claim it was used.
    tester.pumpComponent(
      ObjectiveGenerationSelector(
        objectives: _objectives,
        loadEligibility: (objectiveId, proposalId) async => ApiResult.success(
          const QgEligibility(
            prepareStatus: 'PASS',
            prepareRefusal: '',
            dispatchStatus: 'UNVERIFIED',
            dispatchRefusal: '',
            checks: [],
            fieldingAuthorized: false,
            scientificallyAccepted: false,
            dispatchesModel: false,
          ),
        ),
        loadAttempt: (objectiveId, proposalId) async =>
            ApiResult.success(QgRecoveryState.unavailable),
        onGenerate: (_) {},
      ),
    );
    await tester.pump();
    await tester.pump();

    expect(find.textContaining('still eligible for a question'), findsComponents);
    expect(find.textContaining('its one attempt is already used'), findsNothing);
  });
}
