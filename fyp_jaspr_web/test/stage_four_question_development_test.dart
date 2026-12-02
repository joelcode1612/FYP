/// Stage 4 — Question Development.
///
/// Two things are verified here, and they are deliberately separate:
///
/// * the pure builder, because "which objectives may join a batch" is a reading
///   of the server's own checks and must be right without a browser;
/// * the mounted surface, because the reference layout has to show those
///   readings and send the selected objective ids plus the requested count —
///   not the fixture the reference shipped with.
///
/// Nothing here reaches the network. Every port is a recorded payload, so a
/// green run proves the contract, not that a provider was called.
library;

import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage_four_question_development.dart';

// ---------------------------------------------------------------- fixtures

Map<String, dynamic> _proposal({
  required String id,
  required String objective,
  required String state,
}) => {
  'proposal_id': id,
  'recommendation_status': 'SUGGESTED',
  'problem_type': 'INFORMATION_GAP',
  'research_objective': objective,
  'reason': 'A confirmed information gap was recorded for this declaration.',
  'source_refs': const [],
  'review_state': state,
};

Map<String, dynamic> _check(String id, String status, [String reason = '']) => {
  'check_id': id,
  'title': 'check $id',
  'status': status,
  'reason_code': reason,
};

Map<String, dynamic> _eligibility({
  required String objectiveId,
  required String kind,
  List<Map<String, dynamic>>? checks,
}) => {
  'contract_version': 'sitewise-qg-generation-eligibility/2',
  'objective_id': objectiveId,
  'objective_kind': kind,
  'generation_status': 'PASS',
  'generation_refusal': '',
  'scientific_status': 'FAIL',
  'scientific_refusal': 'MEASUREMENT_NOT_APPROVED',
  'generation_checks':
      checks ??
      [
        _check('G-01', 'PASS'),
        _check('G-02', 'PASS'),
        _check('G-03', 'PASS'),
        _check('G-04', 'PASS'),
        _check('G-05', 'PASS'),
        _check('G-05S', 'PASS'),
        _check('G-06', 'FAIL', 'QG_AUTHORIZATION_NOT_FOUND'),
      ],
  'scientific_checks': const [],
  'dispatches_model': false,
  'fielding_authorized': false,
  'scientifically_approved': false,
};

const _capacity = BdjObjectiveCapacity(
  contract: 'bdj-objective-capacity/1',
  approved: 2,
  approveCap: 3,
  perPass: 1,
  propose: 0,
  remaining: 1,
  fixed: 6,
  activeCap: 9,
);

// ------------------------------------------------------------------- fakes

final class _FakeBinding implements Stage4BindingPort {
  @override
  Future<Stage4DevelopmentArgs?> resolve(String marketplaceAssessmentId) async =>
      const Stage4DevelopmentArgs(
        assessmentId: 'm2-1',
        expectedRevision: 7,
        contextId: 'ctx-1',
        confirmationId: 'conf-0123456789abcdef',
      );
}

final class _FakeProposals implements BdjObjectiveProposalPort {
  _FakeProposals(this.proposals);

  final List<BdjObjectiveProposal> proposals;

  @override
  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) async => ApiResult.success(
    BdjObjectiveProposalList(
      assessmentId: assessmentId,
      contextId: contextId,
      proposalCount: proposals.length,
      proposals: proposals,
      capacity: _capacity,
    ),
  );

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      super.noSuchMethod(invocation);
}

final class _FailingProposals implements BdjObjectiveProposalPort {
  /// The server's own sentence for `BDJ_OBJECTIVE_CONTRACT_NOT_SELECTED`, which
  /// is what a deployment whose BDJ arm is `findings` returned on every Stage 4
  /// load before the read routes stopped consulting the generation contract.
  static const _message = 'Objective proposals are not enabled for this workflow.';

  @override
  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) async => const ApiResult<BdjObjectiveProposalList>.error(
    AssessmentFailure(
      code: 'BDJ_OBJECTIVE_CONTRACT_NOT_SELECTED',
      message: _message,
    ),
  );

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      super.noSuchMethod(invocation);
}

final class _FakeStageFourFive implements StageFourFivePort {
  _FakeStageFourFive({this.reports = const {}});

  final Map<String, QgEligibility> reports;
  final List<String> readObjectiveIds = [];

  @override
  Future<ApiResult<QgEligibility>> eligibility({
    required String assessmentId,
    required String objectiveId,
  }) async {
    readObjectiveIds.add(objectiveId);
    final report = reports[objectiveId];
    if (report == null) {
      return const ApiResult<QgEligibility>.error(
        AssessmentFailure(
          code: 'QG_ELIGIBILITY_UNAVAILABLE',
          message: 'no recorded report',
        ),
      );
    }
    return ApiResult.success(report);
  }

  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async => const ApiResult<List<QgCandidate>>.success(<QgCandidate>[]);

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      super.noSuchMethod(invocation);
}

final class _FakeGeneration implements QgGenerationPort {
  _FakeGeneration(this.response);

  final QgBatchResult response;

  /// The batch route's requests: proposal ids + requested count.
  final List<(List<String>, int)> calls = [];

  /// The canonical route's requests: objective ids + requested count.
  ///
  /// `Stage4DevelopmentNotifier.generate` routes a selection that contains a
  /// permanent (registry) objective here, because the batch route addresses
  /// objectives only by proposal id. Both routes carry the owner's selection and
  /// the requested count; only the identifier vocabulary differs.
  final List<(List<String>, int)> canonicalCalls = [];

  @override
  Future<ApiResult<QgV7Result>> generateV7({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) async {
    canonicalCalls.add((objectiveIds, quantity));
    return ApiResult.success(
      QgV7Result(
        runId: 'run-1',
        objectiveIds: objectiveIds,
        requestedCount: quantity,
        generatedCount: 0,
        shortfall: quantity,
        modelRequested: 'recorded',
        modelReturned: null,
        questions: const [],
        unresolvedRequirements: const [],
      ),
    );
  }

  @override
  Future<ApiResult<QgBatchResult>> generateForObjectives({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> proposalIds,
    String responseFormat = 'MULTIPLE_CHOICE',
    int quantity = 1,
  }) async {
    calls.add((proposalIds, quantity));
    return ApiResult.success(response);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      super.noSuchMethod(invocation);
}

// ------------------------------------------------------------------- tests

void main() {
  test('an objective joins a batch only when the server would accept it', () {
    final set = buildStage4ObjectiveSet(
      proposals: [
        BdjObjectiveProposal.fromJson(
          _proposal(
            id: 'p3',
            objective: 'What price will the target customer accept for the '
                'exact priced offer?',
            state: 'APPROVED',
          ),
        ),
        BdjObjectiveProposal.fromJson(
          _proposal(
            id: 'b2',
            objective: 'To establish which service format customers prefer.',
            state: 'APPROVED',
          ),
        ),
        BdjObjectiveProposal.fromJson(
          _proposal(
            id: 'c3',
            objective: 'To establish how far customers will travel.',
            state: 'CANDIDATE',
          ),
        ),
      ],
      eligibilityByProposal: {
        'p3': QgEligibility.fromJson(
          _eligibility(
            objectiveId: 'O3',
            kind: 'MANDATORY_REGISTRY_OBJECTIVE',
          ),
        ),
        'b2': QgEligibility.fromJson(
          _eligibility(
            objectiveId: 'proposal:b2',
            kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
          ),
        ),
        'c3': QgEligibility.fromJson(
          _eligibility(
            objectiveId: 'proposal:c3',
            kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
          ),
        ),
      },
      capacity: _capacity,
    );

    // The registry objective keeps its registry label and is listed first, so
    // the page reads in the same order as the questionnaire it precedes.
    expect(set.objectives.first.objectiveId, 'O3');
    expect(set.objectives.first.label, 'Price acceptability');
    expect(set.objectives.first.scope, Stage4ObjectiveScope.permanent);
    expect(set.objectives.first.generatable, isTrue);

    final additional = set.byId('proposal:b2')!;
    expect(additional.scope, Stage4ObjectiveScope.additional);
    expect(additional.generatable, isTrue);

    // An unapproved proposal is listed, is not selectable, and says which
    // action would release it — it is not silently dropped.
    final pending = set.byId('proposal:c3')!;
    expect(pending.approved, isFalse);
    expect(pending.generatable, isFalse);
    expect(pending.holdReason, contains('Not approved at Stage 3'));

    expect(set.generatable.length, 2);
    expect(set.heldCount, 1);
    // Counts come from the payload, never recomputed from the list.
    expect(set.permanentCount, 6);
    expect(set.approvedAdditionalCount, 2);
  });

  test('G-06 alone never holds an objective out of a batch', () {
    final set = buildStage4ObjectiveSet(
      proposals: [
        BdjObjectiveProposal.fromJson(
          _proposal(id: 'b2', objective: 'Service preference.', state: 'APPROVED'),
        ),
      ],
      eligibilityByProposal: {
        'b2': QgEligibility.fromJson(
          _eligibility(
            objectiveId: 'proposal:b2',
            kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
          ),
        ),
      },
      capacity: _capacity,
    );
    // G-06 is FAIL in the fixture because the authorization is what the
    // generate route issues itself; counting it would make every objective look
    // ineligible.
    expect(set.objectives.single.generatable, isTrue);
    expect(set.objectives.single.holdReason, isEmpty);
  });

  test('a failed measurement check holds the objective and says so', () {
    final set = buildStage4ObjectiveSet(
      proposals: [
        BdjObjectiveProposal.fromJson(
          _proposal(id: 'b2', objective: 'Service preference.', state: 'APPROVED'),
        ),
      ],
      eligibilityByProposal: {
        'b2': QgEligibility.fromJson(
          _eligibility(
            objectiveId: 'proposal:b2',
            kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
            checks: [
              _check('G-01', 'PASS'),
              _check('G-04', 'PASS'),
              _check('G-05', 'FAIL', 'QG_OBJECTIVE_NOT_MEASURABLE'),
              _check('G-06', 'FAIL', 'QG_AUTHORIZATION_NOT_FOUND'),
            ],
          ),
        ),
      },
      capacity: _capacity,
    );
    final objective = set.objectives.single;
    expect(objective.measurementReady, isFalse);
    expect(objective.generatable, isFalse);
    expect(objective.holdReason, contains('G-05'));
    expect(objective.holdReason, contains('QG_OBJECTIVE_NOT_MEASURABLE'));
  });

  testComponents('the surface shows the recorded objectives, not a fixture', (
    tester,
  ) async {
    const emptyBatch = QgBatchResult(
      contractVersion: 'sitewise-qg-batch-generation/1',
      results: [],
      requested: 0,
      completed: 0,
      refused: 0,
      persisted: 0,
      combinedPrompt: false,
      questionsRequested: 0,
      questionsReturned: 0,
      shortfall: 0,
      objectivesAttempted: 0,
      dispatchesModel: false,
    );
    final generation = _FakeGeneration(emptyBatch);
    tester.pumpComponent(
      ProviderScope(
        overrides: [
          stage4DevelopmentPortsProvider.overrideWithValue(
            Stage4DevelopmentPorts(
              binding: _FakeBinding(),
              proposals: _FakeProposals([
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'p3',
                    objective: 'What price will the target customer accept for '
                        'the exact priced offer?',
                    state: 'APPROVED',
                  ),
                ),
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'b2',
                    objective: 'To establish which service format customers '
                        'prefer.',
                    state: 'APPROVED',
                  ),
                ),
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'c3',
                    objective: 'To establish how far customers will travel.',
                    state: 'CANDIDATE',
                  ),
                ),
              ]),
              stageFourFive: _FakeStageFourFive(
                reports: {
                  'proposal:p3': QgEligibility.fromJson(
                    _eligibility(
                      objectiveId: 'O3',
                      kind: 'MANDATORY_REGISTRY_OBJECTIVE',
                    ),
                  ),
                  'proposal:b2': QgEligibility.fromJson(
                    _eligibility(
                      objectiveId: 'proposal:b2',
                      kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
                    ),
                  ),
                  'proposal:c3': QgEligibility.fromJson(
                    _eligibility(
                      objectiveId: 'proposal:c3',
                      kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
                    ),
                  ),
                },
              ),
              generation: generation,
            ),
          ),
        ],
        child: StageFourQuestionDevelopment(
          marketplaceAssessmentId: 'mk-1',
        ),
      ),
    );
    await tester.pump();
    await tester.pump();
    await tester.pump();

    // The stage heading belongs to this panel; the timeline does not. The
    // heading is the long form ("Questionnaire Development"); the *short* form
    // ("Question Development") came from the stepper, so its absence below is
    // itself evidence the duplicate timeline is gone.
    expect(find.textContaining('Questionnaire Development'), findsComponents);

    // Regression guard for the duplicated header/timeline defect: the shared
    // `AssessmentJourneyStepper` and `_shell(...)` header are rendered by
    // `AssessmentWorkspacePage` for every checkpoint, so this component must
    // render neither. Before the fix it drew both, and Stage 4 showed two
    // property headers and two five-stage timelines.
    expect(find.tag('nav'), findsNothing);
    expect(find.tag('h1'), findsNothing);
    expect(find.text('In progress'), findsNothing);
    expect(find.text('Not started'), findsNothing);

    // Objectives: registry code, reader-facing label, scope suffix.
    expect(find.text('O3'), findsComponents);
    expect(find.textContaining('Price acceptability'), findsComponents);
    expect(find.textContaining('Permanent'), findsComponents);
    expect(find.textContaining('Approved additional'), findsComponents);

    // A held objective is listed with the server's reason, not dropped.
    expect(
      find.textContaining('Not approved at Stage 3'),
      findsOneComponent,
    );

    // The rail's counts come from the payload's capacity block.
    expect(find.text('Permanent objectives'), findsOneComponent);
    expect(find.text('Approved additional objectives'), findsOneComponent);
    expect(find.text('Selected for generation'), findsOneComponent);

    // Nothing has been generated, so the shortfall is unknown rather than zero.
    expect(find.text('Shortfall'), findsOneComponent);
    expect(find.text('—'), findsOneComponent);

    // The requested count starts at the reference's 5, and the presets expose
    // the reference's own ladder.
    expect(find.text('questions in this batch'), findsOneComponent);
    expect(find.text('20'), findsOneComponent);

    // The Generate control is present and enabled for a two-objective
    // selection; the request it sends is verified in the next test.
    expect(find.text('Generate Questions'), findsOneComponent);
    expect(find.text('2 selected'), findsOneComponent);
  });

  // The request contract, on a selection the batch route can address.
  //
  // Kept separate from the rendering test above because the two selections take
  // different routes: a selection containing a permanent (registry) objective
  // goes to the canonical `generateV7` path, while an additional-only selection
  // goes to the batch route. Testing the batch route here means the assertion
  // cannot be satisfied by the wrong path.
  testComponents('Generate sends the ticked objective ids and the requested count', (
    tester,
  ) async {
    const emptyBatch = QgBatchResult(
      contractVersion: 'sitewise-qg-batch-generation/1',
      results: [],
      requested: 0,
      completed: 0,
      refused: 0,
      persisted: 0,
      combinedPrompt: false,
      questionsRequested: 0,
      questionsReturned: 0,
      shortfall: 0,
      objectivesAttempted: 0,
      dispatchesModel: false,
    );
    final generation = _FakeGeneration(emptyBatch);
    tester.pumpComponent(
      ProviderScope(
        overrides: [
          stage4DevelopmentPortsProvider.overrideWithValue(
            Stage4DevelopmentPorts(
              binding: _FakeBinding(),
              proposals: _FakeProposals([
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'b2',
                    objective: 'To establish which service format customers '
                        'prefer.',
                    state: 'APPROVED',
                  ),
                ),
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'b4',
                    objective: 'To establish how far customers will travel.',
                    state: 'APPROVED',
                  ),
                ),
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'c3',
                    objective: 'To establish the preferred visit time.',
                    state: 'CANDIDATE',
                  ),
                ),
              ]),
              stageFourFive: _FakeStageFourFive(
                reports: {
                  'proposal:b2': QgEligibility.fromJson(
                    _eligibility(
                      objectiveId: 'proposal:b2',
                      kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
                    ),
                  ),
                  'proposal:b4': QgEligibility.fromJson(
                    _eligibility(
                      objectiveId: 'proposal:b4',
                      kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
                    ),
                  ),
                  'proposal:c3': QgEligibility.fromJson(
                    _eligibility(
                      objectiveId: 'proposal:c3',
                      kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
                    ),
                  ),
                },
              ),
              generation: generation,
            ),
          ),
        ],
        child: StageFourQuestionDevelopment(marketplaceAssessmentId: 'mk-1'),
      ),
    );
    await tester.pump();
    await tester.pump();
    await tester.pump();

    // Two eligible objectives are ticked; the unapproved one is not.
    expect(find.text('2 selected'), findsOneComponent);

    // The reference's 5 becomes 10 through its own preset control.
    await tester.click(
      find.ancestor(of: find.text('10'), matching: find.tag('button')),
    );
    await tester.pump();

    await tester.click(
      find.ancestor(
        of: find.text('Generate Questions'),
        matching: find.tag('button'),
      ),
    );
    await tester.pump();
    await tester.pump();

    expect(generation.calls, hasLength(1));
    final (proposalIds, quantity) = generation.calls.single;
    expect(quantity, 10);
    // Both eligible objectives, in the order the surface lists them, and not the
    // unapproved one.
    expect(proposalIds, ['b2', 'b4']);
  });

  // A failed legacy proposal read must not be the page's failure.
  //
  // The legacy readback is a BDJ artefact: it exists only where the objective
  // output arm is selected and a governed pass has run. Before this change its
  // failure returned early, so an assessment whose objectives were available
  // through the canonical registry still showed "The research objectives could
  // not be read". The fix steps over the failure; the error is reported only
  // when the transport has no canonical read to fall back on, which is what
  // this fake exercises (`StageFourFivePort`, not `StageFourFiveApi`).
  test('a failed legacy proposal read is stepped over, not returned from', () async {
    final container = ProviderContainer(
      overrides: [
        stage4DevelopmentPortsProvider.overrideWithValue(
          Stage4DevelopmentPorts(
            binding: _FakeBinding(),
            proposals: _FailingProposals(),
            stageFourFive: _FakeStageFourFive(),
            generation: _FakeGeneration(
              const QgBatchResult(
                contractVersion: 'sitewise-qg-batch-generation/1',
                results: [],
                requested: 0,
                completed: 0,
                refused: 0,
                persisted: 0,
                combinedPrompt: false,
                questionsRequested: 0,
                questionsReturned: 0,
                shortfall: 0,
                objectivesAttempted: 0,
                dispatchesModel: false,
              ),
            ),
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    container.listen(stage4DevelopmentProvider, (_, _) {});

    final notifier = container.read(stage4DevelopmentProvider.notifier);
    await notifier.bind('m2-1');

    // The load ran to completion rather than being abandoned at the legacy read.
    expect(notifier.state.loading, isFalse);
    // With no canonical transport, the legacy failure is still reported — the
    // failure is stepped over, not swallowed.
    expect(notifier.state.error, isNotNull);
    expect(notifier.state.error, contains('not enabled for this workflow'));
    // And no eligibility read was issued for a proposal that was never read.
    expect(notifier.state.objectives.objectives, isEmpty);
  });
}
