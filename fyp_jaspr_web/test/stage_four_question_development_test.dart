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
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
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
  Future<Stage4DevelopmentArgs?> resolve(
    String marketplaceAssessmentId,
  ) async => const Stage4DevelopmentArgs(
    assessmentId: 'm2-1',
    expectedRevision: 7,
    contextId: 'ctx-1',
    confirmationId: 'conf-0123456789abcdef',
  );
}

final class _FakeProposals implements BdjObjectiveProposalPort {
  _FakeProposals(this.proposals, {this.capacity = _capacity});
  final BdjObjectiveCapacity capacity;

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
      capacity: capacity,
    ),
  );

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _FailingProposals implements BdjObjectiveProposalPort {
  /// The server's own sentence for `BDJ_OBJECTIVE_CONTRACT_NOT_SELECTED`, which
  /// is what a deployment whose BDJ arm is `findings` returned on every Stage 4
  /// load before the read routes stopped consulting the generation contract.
  static const _message =
      'Objective proposals are not enabled for this workflow.';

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
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _FakeStageFourFive
    implements StageFourFivePort, Stage4RequiredInputsPort {
  Map<String, dynamic> inputData = {'verified': true, 'missing_inputs': []};
  @override
  Future<ApiResult<Map<String, dynamic>>> requiredInputs(
    String assessmentId,
  ) async => ApiResult.success(inputData);
  bool failCandidateRead = false;
  int candidateReads = 0;
  _FakeStageFourFive({this.reports = const {}, this.candidateRows = const []});

  List<QgCandidate> candidateRows;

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
  }) async {
    candidateReads++;
    return failCandidateRead
      ? const ApiResult.error(
          AssessmentFailure(
            code: 'TEMPORARY_READ_FAILURE',
            message: 'Temporary read failure',
          ),
        )
      : ApiResult<List<QgCandidate>>.success(candidateRows);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// A Stage 4/5 port that records the authoritative writes a confirmation pass
/// makes. It exists so the progress-sync test can prove the change bus moved
/// only after the server accepted a write, without reaching the network.
final class _SyncStageFourFive implements StageFourFivePort {
  _SyncStageFourFive(this.candidate, {this.failReview = false});

  final QgCandidate candidate;
  final bool failReview;

  @override
  Future<ApiResult<QgEligibility>> eligibility({
    required String assessmentId,
    required String objectiveId,
  }) async => ApiResult.success(
    QgEligibility.fromJson(
      _eligibility(
        objectiveId: objectiveId,
        kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
      ),
    ),
  );

  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async => ApiResult.success([candidate]);

  @override
  Future<ApiResult<CandidateReviewReceipt>> reviewCandidate({
    required String assessmentId,
    required String candidateId,
    required String decision,
    required String rationale,
    int? expectedRevision,
    List<String>? expectedOptionCodes,
  }) async => failReview
      ? const ApiResult.error(
          AssessmentFailure(
            code: 'QG_REVIEW_REFUSED',
            message: 'The approval was refused.',
          ),
        )
      : ApiResult.success(
          CandidateReviewReceipt(
            candidateId: candidateId,
            decision: decision,
            rationale: rationale,
            fieldingAuthorized: false,
            scientificallyAccepted: false,
          ),
        );

  @override
  Future<ApiResult<CandidateSelectionReceipt>> selectCandidate({
    required String assessmentId,
    required String candidateId,
    String rationale = 'Selected by the owner in Stage 4 for this objective.',
  }) async => ApiResult.success(
    CandidateSelectionReceipt(
      selectionId: 'sel-1',
      objectiveId: candidate.objectiveId,
      candidateId: candidateId,
      supersedes: null,
      replaced: false,
    ),
  );

  // Not on StageFourFivePort: the notifier's live readback is a separate route.
  // Kept here so the fake can answer it if the test later injects the readback.
  Future<ApiResult<List<Map<String, dynamic>>>> confirmedPool({
    required String assessmentId,
    required int expectedRevision,
    required String confirmationId,
  }) async => ApiResult.success([
    {'candidate_id': candidate.candidateId},
  ]);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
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
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

// ------------------------------------------------------------------- tests

final class _AtomicRefusal
    implements StageFourFivePort, AtomicQuestionPoolPort {
  int calls = 0;
  final rows = [
    for (var i = 0; i < 20; i++)
      QgCandidate.fromJson({
        'candidate_id': 'v7:test-$i',
        'assessment_id': 'm2-1',
        'objective_id': 'O01',
        'question': 'Question $i',
        'response_format': 'SINGLE_CHOICE',
        'candidate_state': 'VALIDATED',
        'execution_mode': 'LIVE',
        'dispatched': true,
        'eligible_for_selection': true,
        'selected': true,
        'selection_confirmed': i < 12,
        'compatibility': {'status': i < 12 ? 'COMPATIBLE' : 'REVIEW_REQUIRED'},
        'review': {
          'decision': 'APPROVE_FOR_REVIEW',
          'expected_option_codes': ['YES'],
        },
        'options': [
          {'code': 'YES', 'label': 'Yes', 'order': 0},
          {'code': 'NO', 'label': 'No', 'order': 1},
        ],
      }),
  ];
  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async => ApiResult.success(rows);
  @override
  Future<ApiResult<Map<String, dynamic>>> confirmQuestionPool({
    required String assessmentId,
    required String confirmationId,
    required int expectedRevision,
    required List<Map<String, dynamic>> questions,
  }) async {
    calls++;
    expect(questions.length, 20);
    return const ApiResult.error(
      AssessmentFailure(
        code: 'V7_POOL_VALIDATION_FAILED',
        message:
            '12 compatible; eight require review. Previous pool preserved.',
      ),
    );
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _ConsentGeneration implements QgGenerationPort {
  int previews = 0, grants = 0, dispatches = 0;
  bool failConsent = false;
  List<String>? dispatchedObjectives;
  int? dispatchedQuantity;
  @override
  Future<ApiResult<Map<String, dynamic>>> executionPreview({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) async {
    previews++;
    return ApiResult.success({
      'ready_for_consent': true,
      'manifest_sha256': 'exact-manifest',
      'manifest': {
        'assessment_id': assessmentId,
        'selected_objective_ids': objectiveIds,
        'requested_question_count': quantity,
        'calls': [
          {'model': 'recorded', 'endpoint': 'https://provider.invalid'},
        ],
        'data_shared': ['Confirmed business facts'],
        'execution_limits': {},
      },
    });
  }

  @override
  Future<ApiResult<Map<String, dynamic>>> grantExecutionConsent({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    required String manifestSha256,
    required String requestId,
    String? model,
  }) async {
    grants++;
    if (failConsent)
      return const ApiResult.error(
        AssessmentFailure(code: 'CONSENT_FAILED', message: 'Not recorded'),
      );
    return ApiResult.success({
      'granted': true,
      'manifest_sha256': manifestSha256,
    });
  }

  @override
  Future<ApiResult<QgV7Result>> generateV7({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) async {
    dispatches++;
    dispatchedObjectives = objectiveIds;
    dispatchedQuantity = quantity;
    return ApiResult.success(
      QgV7Result(
        runId: 'recorded',
        objectiveIds: objectiveIds,
        requestedCount: quantity,
        generatedCount: 0,
        shortfall: quantity,
        modelRequested: 'recorded',
        modelReturned: 'recorded',
        questions: const [],
        unresolvedRequirements: const [],
      ),
    );
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _ReviewCardsPort
    implements StageFourFivePort, Stage4QuestionReviewPort {
  _ReviewCardsPort({this.failReview = false, this.failReadback = false});
  final bool failReview, failReadback;
  bool reviewed = false;
  String decision = 'UNDER_REVIEW';
  int candidateReads = 0;
  QgCandidate row() => QgCandidate.fromJson({
    'candidate_id': 'v7:review-card',
    'assessment_id': 'm2-1',
    'objective_id': 'O01',
    'context_packet_hash': 'review-bcb',
    'applicability': {'current_context_hash': 'review-bcb'},
    'question': 'Which choice do you prefer?',
    'response_format': 'SINGLE_CHOICE',
    'candidate_state': 'VALIDATED',
    'execution_mode': 'LIVE',
    'dispatched': true,
    'model_provider': 'recorded',
    'review': {
      'decision': reviewed
          ? (decision == 'APPROVED' ? 'APPROVE_FOR_REVIEW' : 'REJECTED')
          : 'UNDER_REVIEW',
      'reviewed': reviewed,
      'expected_option_codes': [],
    },
    'options': [
      {'code': 'A', 'label': 'First choice', 'order': 0},
      {'code': 'B', 'label': 'Second choice', 'order': 1},
    ],
  });
  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async {
    candidateReads++;
    return reviewed && failReadback
        ? const ApiResult.error(
            AssessmentFailure(message: 'Readback unavailable'),
          )
        : ApiResult.success([row()]);
  }
  @override
  Future<ApiResult<Map<String, dynamic>>> v7Review({
    required String assessmentId,
    required String candidateId,
    required String decision,
  }) async {
    if (failReview)
      return const ApiResult.error(
        AssessmentFailure(message: 'Review refused'),
      );
    reviewed = true;
    this.decision = decision;
    return ApiResult.success({'decision': decision});
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  for (final scenario in [
    'approved',
    'rejected',
    'refused',
    'readback-failed',
  ]) {
    testComponents(
      'question card review $scenario requires persisted readback',
      (tester) async {
        final api = _ReviewCardsPort(
          failReview: scenario == 'refused',
          failReadback: scenario == 'readback-failed',
        );
        final container = ProviderContainer(
          overrides: [
            stage4DevelopmentPortsProvider.overrideWithValue(
              Stage4DevelopmentPorts(
                binding: _FakeBinding(),
                proposals: _FakeProposals(const []),
                stageFourFive: api,
                generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
              ),
            ),
          ],
        );
        addTearDown(container.dispose);
        tester.pumpComponent(
          UncontrolledProviderScope(
            container: container,
            child: const StageFourQuestionDevelopment(
              marketplaceAssessmentId: 'review-cards',
            ),
          ),
        );
        await tester.pump();
        await tester.pump();
        await tester.pump();
        expect(find.text('Question 1'), findsOneComponent);
        expect(find.text('Pending review'), findsOneComponent);
        final options = find.byComponentPredicate(
          (c) =>
              c is DomComponent &&
              c.classes?.contains('qoptions') == true &&
              c.attributes?['open'] == 'true',
        );
        expect(options, findsOneComponent);
        final notifier = container.read(stage4DevelopmentProvider.notifier);
        await notifier.reviewV7Question(
          'v7:review-card',
          scenario == 'rejected' ? 'REJECTED' : 'APPROVED',
        );
        await tester.pump();
        expect(find.text('Which choice do you prefer?'), findsOneComponent);
        expect(notifier.state.selectedQuestionIds, isEmpty);
        if (scenario == 'approved' || scenario == 'rejected') {
          expect(
            find.text(scenario == 'approved' ? 'Approved' : 'Rejected'),
            findsOneComponent,
          );
          expect(find.text('Approve question'), findsNothing);
          expect(find.text('Reject question'), findsNothing);
        } else {
          expect(find.text('Pending review'), findsOneComponent);
          expect(find.text('Approved'), findsNothing);
          expect(find.text('Approve question'), findsOneComponent);
        }
      },
    );
  }

  for (final missing in [false, true]) {
    testComponents('scope displays actual mandatory inputs: $missing', (
      tester,
    ) async {
      final api = _FakeStageFourFive()
        ..inputData = {
          'verified': true,
          'missing_inputs': missing
              ? [
                  {
                    'field_id': 'F2',
                    'name': 'Business concept',
                    'stage': 'Business Description',
                    'explanation': 'Complete and save the business concept.',
                  },
                ]
              : [],
        };
      final container = ProviderContainer(
        overrides: [
          stage4DevelopmentPortsProvider.overrideWithValue(
            Stage4DevelopmentPorts(
              binding: _FakeBinding(),
              proposals: _FakeProposals(
                const [],
                capacity: const BdjObjectiveCapacity(
                  contract: 'test',
                  approved: 0,
                  approveCap: 3,
                  perPass: 1,
                  propose: 0,
                  remaining: 3,
                  fixed: 6,
                  activeCap: 9,
                ),
              ),
              stageFourFive: api,
              generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
            ),
          ),
        ],
      );
      addTearDown(container.dispose);
      var navigations = 0;
      tester.pumpComponent(
        UncontrolledProviderScope(
          container: container,
          child: StageFourQuestionDevelopment(
            marketplaceAssessmentId: 'scope-check',
            onCompleteMissingInputs: () => navigations++,
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
      await tester.pump();
      expect(find.text('Approved additional objectives'), findsNothing);
      expect(find.text('Eligible in this batch'), findsNothing);
      expect(find.text('Held objectives'), findsNothing);
      if (missing) {
        expect(find.text('Missing required inputs (1)'), findsOneComponent);
        expect(find.text('Business concept'), findsOneComponent);
        await tester.click(
          find.ancestor(
            of: find.text('Complete missing inputs'),
            matching: find.tag('button'),
          ),
        );
        expect(navigations, 1);
      } else {
        expect(find.text('✓ All required inputs completed'), findsOneComponent);
        expect(find.text('Complete missing inputs'), findsNothing);
      }
    });
  }

  for (final scenario in ['approve', 'cancel', 'failure']) {
    test(
      'manifest consent $scenario dispatches only the exact approved campaign',
      () async {
        final generation = _ConsentGeneration()
          ..failConsent = scenario == 'failure';
        final api = _FakeStageFourFive(
          reports: {
            'proposal:p1': QgEligibility.fromJson(
              _eligibility(
                objectiveId: 'O01',
                kind: 'MANDATORY_REGISTRY_OBJECTIVE',
              ),
            ),
          },
        );
        final container = ProviderContainer(
          overrides: [
            stage4DevelopmentPortsProvider.overrideWithValue(
              Stage4DevelopmentPorts(
                binding: _FakeBinding(),
                proposals: _FakeProposals([
                  BdjObjectiveProposal.fromJson(
                    _proposal(
                      id: 'p1',
                      objective: 'Concept interest',
                      state: 'APPROVED',
                    ),
                  ),
                ]),
                stageFourFive: api,
                generation: generation,
              ),
            ),
          ],
        );
        addTearDown(container.dispose);
        container.listen(stage4DevelopmentProvider, (_, __) {});
        final notifier = container.read(stage4DevelopmentProvider.notifier);
        await notifier.bind('consent-workflow');
        notifier.setQuantity(10);
        await notifier.generate();
        expect(generation.previews, 1);
        expect(generation.dispatches, 0);
        expect(notifier.state.consentRequired, isNotNull);
        notifier.setQuantity(20);
        expect(
          notifier.state.quantity,
          10,
          reason: 'Open consent freezes the disclosed request',
        );
        if (scenario == 'cancel')
          notifier.cancelExecutionConsent();
        else {
          notifier.setConsentAcknowledged(true);
          await notifier.grantExecutionConsent();
        }
        expect(generation.dispatches, scenario == 'approve' ? 1 : 0);
        if (scenario == 'approve') {
          expect(generation.dispatchedObjectives, ['O01']);
          expect(generation.dispatchedQuantity, 10);
          await notifier.grantExecutionConsent();
          expect(generation.dispatches, 1);
        }
      },
    );
  }

  test(
    'atomic refusal retains twenty draft selections and twelve previous confirmations',
    () async {
      final api = _AtomicRefusal();
      final container = ProviderContainer(
        overrides: [
          stage4DevelopmentPortsProvider.overrideWithValue(
            Stage4DevelopmentPorts(
              binding: _FakeBinding(),
              proposals: _FakeProposals(const []),
              stageFourFive: api,
              generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
            ),
          ),
        ],
      );
      addTearDown(container.dispose);
      container.listen(stage4DevelopmentProvider, (_, __) {});
      final notifier = container.read(stage4DevelopmentProvider.notifier);
      await notifier.bind('integrity');
      expect(notifier.state.selectedQuestionIds.length, 20);
      await notifier.confirmSelected();
      expect(api.calls, 1);
      expect(notifier.state.selectedQuestionIds.length, 20);
      expect(
        notifier.state.questions.where((q) => q.alreadySelected).length,
        12,
      );
      expect(notifier.state.confirming, false);
      expect(notifier.state.confirmLines.join(' '), contains('preserved'));
      await notifier.refreshQuestions();
      expect(notifier.state.selectedQuestionIds.length, 20);
    },
  );
  test('persisted counts override provider generated output', () {
    final run = QgV7Result.fromJson({
      'generated_count': 3,
      'requested_count': 10,
      'persisted_question_ids': ['one', 'two'],
      'execution': {},
      'results': [
        {'validation_result': 'REJECTED'},
      ],
    });
    expect(run.generatedCount, 2);
    expect(run.failedRequests, 1);
  });

  testComponents(
    'card footer keeps one selector and authoritative applicability and pool state',
    (tester) async {
      Map<String, dynamic> row(String id, {bool held = false}) => {
        'candidate_id': id,
        'assessment_id': 'm2-1',
        'objective_id': 'proposal:b2',
        'question': 'Which service would you prefer?',
        'response_format': 'SINGLE_CHOICE',
        'candidate_state': 'VALIDATED',
        'execution_mode': 'LIVE',
        'model_provider': 'recorded',
        'dispatched': true,
        'assessment_revision': 3,
        'context_packet_hash': held ? 'old-hash' : 'same-hash',
        'eligible_for_selection': !held,
        'selection_blockers': held ? ['NEEDS_REVALIDATION'] : [],
        'selected': !held,
        'selection_confirmed': !held,
        'pool_membership': held ? 'NOT_CONFIRMED' : 'CONFIRMED',
        'question_purpose': held ? 'EXPLORATION' : 'VALIDATION',
        'run_id': 'generation-run-12345',
        'applicability': {
          'status': held ? 'NEEDS_REVALIDATION' : 'APPLICABLE',
          'reason': held
              ? 'The confirmed service declaration changed.'
              : 'The recorded context matches the current BCB.',
          'current_revision': 7,
          'current_context_hash': 'same-hash',
        },
        'review': {
          'decision': 'APPROVE_FOR_REVIEW',
          'reviewed': true,
          'expected_option_codes': ['YES'],
        },
        'options': [
          {'code': 'YES', 'label': 'Yes', 'order': 0},
          {'code': 'NO', 'label': 'No', 'order': 1},
        ],
      };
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
                      objective: 'Service preference',
                      state: 'APPROVED',
                    ),
                  ),
                ]),
                stageFourFive: _FakeStageFourFive(
                  candidateRows: [
                    QgCandidate.fromJson(row('historical-applicable')),
                    QgCandidate.fromJson(row('held-question', held: true)),
                  ],
                  reports: {
                    'proposal:b2': QgEligibility.fromJson(
                      _eligibility(
                        objectiveId: 'proposal:b2',
                        kind: 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
                      ),
                    ),
                  },
                ),
                generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
              ),
            ),
          ],
          child: StageFourQuestionDevelopment(
            marketplaceAssessmentId: 'cp06-cards',
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
      await tester.pump();
      final footers = find.byComponentPredicate(
        (c) => c is DomComponent && c.classes == 'qfooter',
      );
      final headers = find.byComponentPredicate(
        (c) => c is DomComponent && c.classes == 'qtop',
      );
      final selectors = find.byComponentPredicate(
        (c) =>
            c is DomComponent &&
            c.tag == 'input' &&
            (c.attributes?['aria-label'] ?? '').startsWith('Use question '),
      );
      // CP-F05: the list is grouped by research objective, so every question in
      // the objective is visible at once. A historical source pool is no longer
      // a collapsible gate over the questions it produced.
      expect(
        find.tag('article'),
        findsNComponents(2),
        reason: 'objective grouping shows every question in the objective',
      );
      // CP-V01: the revision is a property of the whole selection, so it is
      // stated once in the section header rather than repeated per objective.
      // The exact node is asserted because each card's own technical details
      // also name a revision.
      expect(
        find.text('Current confirmed revision: '),
        findsOneComponent,
        reason: 'the section header names the confirmed revision',
      );
      expect(selectors, findsNComponents(2));
      expect(
        find.descendant(of: footers, matching: selectors),
        findsNComponents(2),
      );
      expect(find.descendant(of: headers, matching: selectors), findsNothing);
      expect(
        find.text('Pool: Confirmed questionnaire pool'),
        findsOneComponent,
      );
      expect(
        find.text('Pool: Not in confirmed questionnaire pool'),
        findsOneComponent,
      );
      expect(find.text('Purpose: Validation'), findsOneComponent);
      expect(find.text('Purpose: Exploration'), findsOneComponent);
      expect(
        find.text('Applicability: Available for selection'),
        findsOneComponent,
      );
      expect(
        find.text('Applicability: Review required before reuse'),
        findsOneComponent,
      );
      expect(
        find.textContaining('The confirmed service declaration changed.'),
        findsComponents,
      );
      final available = find.byComponentPredicate(
        (c) =>
            c is DomComponent &&
            c.attributes?['aria-label'] == 'Use question historical-applicable',
      );
      final held = find.byComponentPredicate(
        (c) =>
            c is DomComponent &&
            c.attributes?['aria-label'] == 'Use question held-question',
      );
      expect(
        (available.evaluate().single.component as DomComponent)
            .attributes?['disabled'],
        isNull,
        reason:
            'an earlier revision remains selectable when the backend establishes applicability',
      );
      expect(
        (held.evaluate().single.component as DomComponent)
            .attributes?['disabled'],
        'true',
      );
      expect(
        find.text('Selected · confirmed in pool'),
        findsOneComponent,
        reason: 'saved selection hydrates on initial read',
      );
      // The native component runner cannot construct browser Event.target.
      // Invoke the same notifier action carried by the unchanged checkbox.
      final notifier = ProviderScope.containerOf(
        available.evaluate().single,
        listen: false,
      ).read(stage4DevelopmentProvider.notifier);
      notifier.toggleQuestion('historical-applicable');
      await tester.pump();
      await notifier.refreshQuestions();
      await tester.pump();
      expect(
        notifier.state.selectedQuestionIds,
        isNot(contains('historical-applicable')),
        reason: 'a read-only refresh must preserve the owner draft deselection',
      );
      expect(
        find.text(
          'Unselected locally · saved pool unchanged until confirmation',
        ),
        findsOneComponent,
      );
      notifier.toggleQuestion('historical-applicable');
      await tester.pump();
      expect(find.text('Selected · confirmed in pool'), findsOneComponent);
      final transport =
          ProviderScope.containerOf(
                available.evaluate().single,
                listen: false,
              ).read(stage4DevelopmentPortsProvider).stageFourFive
              as _FakeStageFourFive;
      transport.failCandidateRead = true;
      await notifier.refreshQuestions();
      await tester.pump();
      expect(
        notifier.state.questions.length,
        2,
        reason: 'temporary failure preserves cards',
      );
      expect(notifier.state.questionsError, contains('out of date'));
      expect(
        notifier.state.questions.every((q) => !q.eligibleForSelection),
        isTrue,
      );
      transport.failCandidateRead = false;
      await notifier.refreshQuestions();
      await tester.pump();
      expect(notifier.state.questionsError, isNull);
      expect(
        notifier.state.selectedQuestionIds,
        contains('historical-applicable'),
      );
    },
  );

  test(
    'confirmed selection hydrates and explicit editing unlocks only eligible questions',
    () async {
      final candidate = QgCandidate.fromJson({
        'candidate_id': 'v7:00000000-0000-4000-8000-000000000001',
        'assessment_id': 'm2-1',
        'objective_id': 'O01',
        'question': 'State recovery test',
        'response_format': 'SINGLE_CHOICE',
        'eligible_for_selection': true,
        'selected': true,
        'selection_confirmed': true,
        'execution_mode': 'LIVE',
        'review': {
          'decision': 'APPROVE_FOR_REVIEW',
          'reviewed': true,
          'expected_option_codes': ['YES'],
        },
        'options': [
          {'code': 'YES', 'label': 'Yes', 'order': 0},
          {'code': 'NO', 'label': 'No', 'order': 1},
        ],
      });
      final container = ProviderContainer(
        overrides: [
          stage4DevelopmentPortsProvider.overrideWithValue(
            Stage4DevelopmentPorts(
              binding: _FakeBinding(),
              proposals: _FakeProposals(const []),
              stageFourFive: _FakeStageFourFive(candidateRows: [candidate]),
              generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
            ),
          ),
        ],
      );
      addTearDown(container.dispose);
      container.listen(stage4DevelopmentProvider, (_, _) {});
      final notifier = container.read(stage4DevelopmentProvider.notifier);
      await notifier.bind('marketplace');
      expect(notifier.state.confirmed, isTrue);
      expect(
        notifier.state.selectedQuestionIds,
        contains(candidate.candidateId),
      );
      notifier.editConfirmedSelection();
      expect(notifier.state.confirmed, isFalse);
      notifier.toggleQuestion(candidate.candidateId);
      expect(notifier.state.selectedQuestionIds, isEmpty);
    },
  );

  // CP-UI: the shared stepper must repaint from the server without a manual
  // reload. This notifier owns Riverpod state; progress does not. The test
  // proves the notifier signals the existing per-assessment bus only after a
  // persisted Stage 4 write, and that a refused write leaves the bus silent.
  //
  // VM component tests have no authenticated session, so the hard-coded live
  // readback in `_settleConfirmation` returns `api_unavailable` locally. That
  // does not affect the contract under test: the two successful writes below
  // run through the injected port before that readback, and the refusal path
  // stops before any write.
  test(
    'a persisted Stage 4 write refreshes progress; a refusal does not',
    () async {
      Future<int> busDelta({
        required String key,
        required bool failReview,
      }) async {
        final candidate = QgCandidate.fromJson({
          'candidate_id': 'cand-sync',
          'assessment_id': 'm2-1',
          'objective_id': 'proposal:sync-1',
          'question': 'State recovery test',
          'response_format': 'SINGLE_CHOICE',
          'candidate_state': 'VALIDATED',
          'execution_mode': 'LIVE',
          'model_provider': 'recorded',
          'dispatched': true,
          'eligible_for_selection': true,
          'selection_blockers': const [],
          'selected': false,
          'selection_confirmed': false,
          'review': {
            'decision': 'APPROVE_FOR_REVIEW',
            'reviewed': true,
            'expected_option_codes': ['YES'],
          },
          'options': [
            {'code': 'YES', 'label': 'Yes', 'order': 0},
            {'code': 'NO', 'label': 'No', 'order': 1},
          ],
        });
        final container = ProviderContainer(
          overrides: [
            stage4DevelopmentPortsProvider.overrideWithValue(
              Stage4DevelopmentPorts(
                binding: _FakeBinding(),
                proposals: _FakeProposals(const []),
                stageFourFive: _SyncStageFourFive(
                  candidate,
                  failReview: failReview,
                ),
                generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
              ),
            ),
          ],
        );
        addTearDown(container.dispose);
        container.listen(stage4DevelopmentProvider, (_, _) {});
        final notifier = container.read(stage4DevelopmentProvider.notifier);
        final before = AssessmentChangeBus.instance.revisionOf(key);
        await notifier.bind(key);
        notifier.toggleQuestion(candidate.candidateId);
        expect(
          notifier.state.selectedQuestionIds,
          contains(candidate.candidateId),
        );
        await notifier.confirmSelected();
        return AssessmentChangeBus.instance.revisionOf(key) - before;
      }

      expect(
        await busDelta(key: 'cp-ui-stage4-sync-ok', failReview: false),
        greaterThan(0),
        reason: 'the workspace must re-read the record after a persisted write',
      );
      expect(
        AssessmentChangeBus.instance.reasonOf('cp-ui-stage4-sync-ok'),
        startsWith('stage4-'),
      );

      expect(
        await busDelta(key: 'cp-ui-stage4-sync-refused', failReview: true),
        0,
        reason: 'a refused review must not announce completion',
      );
      expect(
        AssessmentChangeBus.instance.reasonOf('cp-ui-stage4-sync-refused'),
        isEmpty,
      );
    },
  );

  test('an objective joins a batch only when the server would accept it', () {
    final set = buildStage4ObjectiveSet(
      proposals: [
        BdjObjectiveProposal.fromJson(
          _proposal(
            id: 'p3',
            objective:
                'What price will the target customer accept for the '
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
          _eligibility(objectiveId: 'O3', kind: 'MANDATORY_REGISTRY_OBJECTIVE'),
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
          _proposal(
            id: 'b2',
            objective: 'Service preference.',
            state: 'APPROVED',
          ),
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
          _proposal(
            id: 'b2',
            objective: 'Service preference.',
            state: 'APPROVED',
          ),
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
                    objective:
                        'What price will the target customer accept for '
                        'the exact priced offer?',
                    state: 'APPROVED',
                  ),
                ),
                BdjObjectiveProposal.fromJson(
                  _proposal(
                    id: 'b2',
                    objective:
                        'To establish which service format customers '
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
        child: StageFourQuestionDevelopment(marketplaceAssessmentId: 'mk-1'),
      ),
    );
    await tester.pump();
    await tester.pump();
    await tester.pump();

    // The stage heading belongs to this panel; the timeline does not. The
    // approved reference names it "Question Development & Preparation"; the
    // *short* form ("Question development") belongs to the stepper and to the
    // dashboard summary, so its absence as a page heading is itself evidence
    // the duplicate timeline is gone.
    expect(
      find.textContaining('Question Development & Preparation'),
      findsComponents,
    );

    // Regression guard for the duplicated header/timeline defect: the shared
    // `AssessmentJourneyStepper` and `_shell(...)` header are rendered by
    // `AssessmentWorkspacePage` for every checkpoint, so this component must
    // render neither. Before the fix it drew both, and Stage 4 showed two
    // property headers and two five-stage timelines.
    expect(find.tag('nav'), findsNothing);
    expect(find.tag('h1'), findsNothing);
    expect(find.text('In progress'), findsNothing);

    // Objectives: registry code, reader-facing label, scope suffix.
    expect(find.text('O3'), findsComponents);
    expect(find.textContaining('Price acceptability'), findsComponents);
    expect(find.textContaining('Permanent'), findsComponents);
    expect(find.textContaining('Approved additional'), findsComponents);

    // A held objective is listed with the server's reason, not dropped.
    expect(find.textContaining('Not approved at Stage 3'), findsOneComponent);

    // The rail's counts come from the payload's capacity block.
    expect(find.text('Permanent objectives'), findsOneComponent);
    expect(find.text('Approved additional objectives'), findsOneComponent);
    expect(find.text('Selected for generation'), findsOneComponent);

    // Nothing has been generated, so the shortfall is unknown rather than zero.
    // The nine-row checklist names the review requirement directly.
    expect(find.text('Questions saved and reviewed'), findsOneComponent);
    expect(find.text('Questions not generated'), findsNothing);
    expect(find.text('Not verified'), findsComponents);

    // The V2 preparation control states the requested quantity and the
    // questionnaire ceiling without repeating the old generation report.
    expect(find.text('Number of questions'), findsOneComponent);
    expect(
      find.text('Maximum 15 questions per questionnaire.'),
      findsOneComponent,
    );

    // The Generate control is present and enabled for a two-objective
    // selection; the request it sends is verified in the next test.
    expect(find.text('Generate questions'), findsOneComponent);
    expect(find.textContaining('2 / 3 selected'), findsOneComponent);
  });

  // The request contract, on a selection the batch route can address.
  //
  // Kept separate from the rendering test above because the two selections take
  // different routes: a selection containing a permanent (registry) objective
  // goes to the canonical `generateV7` path, while an additional-only selection
  // goes to the batch route. Testing the batch route here means the assertion
  // cannot be satisfied by the wrong path.
  testComponents(
    'Generate sends the ticked objective ids and the requested count',
    (tester) async {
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
                      objective:
                          'To establish which service format customers '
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
      expect(find.textContaining('2 / 3 selected'), findsOneComponent);

      // The V2 control starts at 10; no preset ladder is required.
      expect(find.text('Number of questions'), findsOneComponent);

      await tester.click(
        find.ancestor(
          of: find.text('Generate questions'),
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
    },
  );

  // A failed legacy proposal read must not be the page's failure.
  //
  // The legacy readback is a BDJ artefact: it exists only where the objective
  // output arm is selected and a governed pass has run. Before this change its
  // failure returned early, so an assessment whose objectives were available
  // through the canonical registry still showed "The research objectives could
  // not be read". The fix steps over the failure; the error is reported only
  // when the transport has no canonical read to fall back on, which is what
  // this fake exercises (`StageFourFivePort`, not `StageFourFiveApi`).
  test(
    'a failed legacy proposal read is stepped over, not returned from',
    () async {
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
    },
  );

  // CP-01..CP-05: the refreshed Stage 4 surface keeps one compact generation
  // input, states the final pool ceiling separately, and reduces the question
  // summary to the three counts the owner actually confirms against.
  Map<String, dynamic> cpCandidate(
    String id, {
    bool selected = false,
    bool withIntention = true,
  }) => {
    'candidate_id': 'v7:$id',
    'assessment_id': 'm2-1',
    'objective_id': 'O01',
    'context_packet_hash': 'cp-bcb',
    'applicability': {'current_context_hash': 'cp-bcb'},
    'question': 'Question $id?',
    'response_format': 'SINGLE_CHOICE',
    'candidate_state': 'VALIDATED',
    'execution_mode': 'LIVE',
    'model_provider': 'recorded',
    'dispatched': true,
    'eligible_for_selection': true,
    'selected': selected,
    'selection_confirmed': false,
    'review': {
      'decision': 'APPROVE_FOR_REVIEW',
      'reviewed': true,
      'expected_option_codes': withIntention ? ['YES'] : [],
    },
    'options': [
      {'code': 'YES', 'label': 'Yes', 'order': 0},
      {'code': 'NO', 'label': 'No', 'order': 1},
    ],
  };

  testComponents(
    'validated V2 pool uses owner-facing summary copy',
    (tester) async {
      final api = _FakeStageFourFive(
        candidateRows: [
          QgCandidate.fromJson(cpCandidate('00000000-0000-4000-8000-000000000001', selected: true)),
        ],
      );
      final container = ProviderContainer(
        overrides: [
          stage4DevelopmentPortsProvider.overrideWithValue(
            Stage4DevelopmentPorts(
              binding: _FakeBinding(),
              proposals: _FakeProposals(const []),
              stageFourFive: api,
              generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
            ),
          ),
        ],
      );
      addTearDown(container.dispose);
      tester.pumpComponent(
        UncontrolledProviderScope(
          container: container,
          child: const StageFourQuestionDevelopment(
            marketplaceAssessmentId: 'cp-ui-quantity',
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
      await tester.pump();

      expect(find.text('Refresh saved questions'), findsNothing);
      expect(find.text('Adaptive Questionnaire'), findsOneComponent);
      // The approved dashboard adds a status chip beside the section label.
      expect(find.text('Validated'), findsNComponents(2));
      // CP11/CP04: a validated design can still be extended, so the quantity
      // entry stays available for the next pass (bounded by the same 1–20
      // ceiling the backend enforces) beside the generate-more control.
      expect(find.text('Number of questions'), findsOneComponent);
      expect(find.text('Generate more questions'), findsOneComponent);
      expect(find.text('Maximum 15 questions per questionnaire.'), findsNothing);
      expect(find.text('Questions'), findsOneComponent);
      expect(find.text('Selected'), findsOneComponent);
      expect(find.text('Review required'), findsOneComponent);
      // Dashboard primary anchor + the section confirm button.
      expect(find.text('Confirm questions'), findsNComponents(2));
      expect(find.text('BCB cp-bcb'), findsNothing);
    },
  );

  test('selection above fifteen is blocked with an exact conflict', () async {
    final rows = [
      for (var i = 1; i <= 16; i++)
        QgCandidate.fromJson(
          cpCandidate('00000000-0000-4000-8000-${i.toString().padLeft(12, '0')}'),
        ),
    ];
    final api = _FakeStageFourFive(candidateRows: rows);
    final container = ProviderContainer(
      overrides: [
        stage4DevelopmentPortsProvider.overrideWithValue(
          Stage4DevelopmentPorts(
            binding: _FakeBinding(),
            proposals: _FakeProposals(const []),
            stageFourFive: api,
            generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    container.listen(stage4DevelopmentProvider, (_, _) {});
    final notifier = container.read(stage4DevelopmentProvider.notifier);
    await notifier.bind('cp15-conflict');
    notifier.selectAllQuestions();

    expect(notifier.state.selectedQuestionIds.length, 16);
    expect(notifier.state.confirmBlockReason, contains('16 questions'));
    expect(notifier.state.confirmBlockReason, contains('maximum is 15'));
    expect(
      notifier.state.confirmBlockReason,
      contains('required measurements will not be dropped'),
    );
  });

  test('targeted refresh deduplicates reads and removes stale selection ids',
      () async {
    final id = 'v7:00000000-0000-4000-8000-000000000009';
    final api = _FakeStageFourFive(
      candidateRows: [QgCandidate.fromJson(cpCandidate('00000000-0000-4000-8000-000000000009'))],
    );
    final container = ProviderContainer(
      overrides: [
        stage4DevelopmentPortsProvider.overrideWithValue(
          Stage4DevelopmentPorts(
            binding: _FakeBinding(),
            proposals: _FakeProposals(const []),
            stageFourFive: api,
            generation: _FakeGeneration(QgBatchResult.fromJson(const {})),
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    container.listen(stage4DevelopmentProvider, (_, _) {});
    final notifier = container.read(stage4DevelopmentProvider.notifier);
    await notifier.bind('cp-refresh');
    notifier.toggleQuestion(id);
    expect(notifier.state.selectedQuestionIds, contains(id));

    final reads = api.candidateReads;
    await Future.wait([
      notifier.refreshQuestions(),
      notifier.refreshQuestions(),
    ]);
    expect(
      api.candidateReads,
      reads + 1,
      reason: 'concurrent targeted refreshes share one authoritative read',
    );

    api.candidateRows = const [];
    await notifier.refreshQuestions();
    expect(notifier.state.selectedQuestionIds, isNot(contains(id)));
    expect(notifier.state.refreshing, isFalse);
  });
}
