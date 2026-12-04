/// P0 regression: the intended response must survive the Stage 4 confirmation
/// pathway for the owner's real V7 question. Uses the captured server payload,
/// not a synthetic candidate, and never contacts a provider.
library;

import 'dart:convert';
import 'dart:io';

import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';

const _assessment = '0f958d15-c629-4df4-90b1-ba444e042612';
const _targetId = 'v7:29d8501c-ed92-5687-9fe1-88eed9383ab2';

final class _Binding implements Stage4BindingPort {
  @override
  Future<Stage4DevelopmentArgs?> resolve(String id) async =>
      const Stage4DevelopmentArgs(
        assessmentId: _assessment,
        expectedRevision: 25,
        contextId: '6242e9b4-28e2-5e4c-95cf-591bf03513e9',
        confirmationId: 'b8fe59f4-7f2d-469d-a991-103e88d91677',
      );
}

final class _NoProposals implements BdjObjectiveProposalPort {
  @override
  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) async => ApiResult<BdjObjectiveProposalList>.success(
    BdjObjectiveProposalList(
      assessmentId: assessmentId,
      contextId: contextId,
      proposalCount: 0,
      proposals: const [],
    ),
  );

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _Questions implements StageFourFivePort {
  _Questions(this._rows);

  final List<QgCandidate> _rows;
  int reads = 0;

  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async {
    reads++;
    return ApiResult.success(_rows);
  }

  @override
  Future<ApiResult<QgEligibility>> eligibility({
    required String assessmentId,
    required String objectiveId,
  }) async =>
      const ApiResult<QgEligibility>.error(
        AssessmentFailure(code: 'NO_REPORT', message: 'no report'),
      );

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _Generation implements QgGenerationPort {
  @override
  Future<ApiResult<QgBatchResult>> generateForObjectives({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> proposalIds,
    String responseFormat = 'MULTIPLE_CHOICE',
    int quantity = 1,
  }) async =>
      const ApiResult<QgBatchResult>.error(
        AssessmentFailure(code: 'NOT_CALLED', message: 'not called'),
      );

  @override
  Future<ApiResult<QgV7Result>> generateV7({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) async =>
      const ApiResult<QgV7Result>.error(
        AssessmentFailure(code: 'NOT_CALLED', message: 'not called'),
      );

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

void main() {
  test('the owner\'s intended response survives projection and enables confirmation',
      () async {
    final file = File(
      '../backend/var/phase3_phase4_integration_20261202/'
      'stage4_0f958d15_readback.json',
    );
    final payload = jsonDecode(file.readAsStringSync()) as Map;
    final candidates = [
      for (final row in (payload['candidates'] as List? ?? const []))
        QgCandidate.fromJson(Map<String, dynamic>.from(row as Map)),
    ];
    expect(candidates.any((c) => c.candidateId == _targetId), isTrue);

    final questions = _Questions(candidates);
    final container = ProviderContainer(
      overrides: [
        stage4DevelopmentPortsProvider.overrideWithValue(
          Stage4DevelopmentPorts(
            binding: _Binding(),
            proposals: _NoProposals(),
            stageFourFive: questions,
            generation: _Generation(),
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    container.listen(stage4DevelopmentProvider, (_, _) {});
    final notifier = container.read(stage4DevelopmentProvider.notifier);
    await notifier.bind(_assessment);

    Stage4Question target() => notifier.state.questions.singleWhere(
          (q) => q.candidateId == _targetId,
        );

    // The exact starting state reported by the server: selectable, but no
    // intended answer recorded, so confirmation is legitimately blocked.
    expect(target().eligibleForSelection, isTrue);
    expect(target().hasIntendedAnswer, isFalse);
    expect(notifier.state.selectionReady, isTrue); // no question ticked yet
    notifier.toggleQuestion(_targetId);
    expect(notifier.state.selectionReady, isFalse);

    // The owner's click, chosen here explicitly for the regression — the
    // application must not choose one for them.
    await notifier.recordIntention(_targetId, const ['USEFUL_BOTH']);
    expect(target().intendedAnswer, const ['USEFUL_BOTH']);
    expect(target().hasIntendedAnswer, isTrue);
    expect(notifier.state.selectionReady, isTrue);

    final reads = questions.reads;
    await notifier.bind(_assessment, refresh: true);
    expect(questions.reads, greaterThan(reads), reason: 'Returning from Stage 3 must bypass the same-assessment cache.');
    expect(target().intendedAnswer, const ['USEFUL_BOTH']);
    expect(notifier.state.selectedQuestionIds, contains(_targetId));

    // Re-projection through the candidate list must not lose the intention.
    // recordIntention re-projects every card from its candidate envelope, which
    // is the same path a refresh takes.
    await notifier.recordIntention(_targetId, const ['USEFUL_BOTH']);
    expect(target().intendedAnswer, const ['USEFUL_BOTH']);
    expect(notifier.state.selectionReady, isTrue);
  });
}
