/// Stage 4 — the generation result report.
///
/// The panel exists to answer, without leaving the page: how many questions did
/// I ask for, how many were validated and saved, how many are still missing, how
/// many rounds did that take, and why were the rest not saved.
///
/// These tests mount the real surface against recorded server payloads. Nothing
/// here calls a provider: the point is that the numbers on screen are the
/// server's own, including after a reload, which is the path a status read takes.
library;

import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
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

Map<String, dynamic> _partialCampaign() => {
  'unresolved': false,
  'status': 'COMPLETED_WITH_ERRORS',
  'persisted_questions': 3,
  'accounting': {
    'requested_count': 5,
    'persisted_count': 3,
    'shortfall': 2,
    'maximum_recovery_rounds': 2,
    'recovery_rounds_used': 1,
    'provider_calls_planned': 8,
    'yield_percent': 60,
    'failure_categories': {'DUPLICATE': 2, 'CORRECTABLE_VALIDATION': 1},
    'rounds': [
      {
        'round': 0,
        'label': 'Initial',
        'requested': 5,
        'dispatched': 5,
        'persisted': 2,
        'held': 0,
        'outcome_counts': {'SUCCESSFULLY_PERSISTED': 2, 'DUPLICATE_REJECTED': 2},
        'verdicts': [
          {
            'objective_id': 'O01',
            'purpose': 'VALIDATION',
            'category': 'DUPLICATE',
            'label': 'Measurement already exists',
            'disposition': 'RECOVERABLE',
            'recoverable': true,
            'reason': 'QG_DUPLICATE_EXISTING_QUESTION',
          },
        ],
      },
      {
        'round': 1,
        'label': 'Recovery 1',
        'requested': 2,
        'dispatched': 2,
        'persisted': 1,
        'held': 0,
        'stopped_because': 'NO_MEASUREMENT_CAPACITY',
        'outcome_counts': {'SUCCESSFULLY_PERSISTED': 1},
        'verdicts': [
          {
            'objective_id': 'O02',
            'purpose': 'VALIDATION',
            'category': 'CORRECTABLE_VALIDATION',
            'label': 'Response did not meet the measurement contract',
            'disposition': 'RECOVERABLE',
            'recoverable': true,
            'reason': 'QG_REFERENCE_PERIOD_REQUIRED',
          },
        ],
      },
    ],
  },
  'yield': {
    'requested': 5,
    'persisted': 3,
    'shortfall': 2,
    'percent': 60,
    'outcome': 'PARTIAL',
    'by_objective': [
      {'objective_id': 'O01', 'requested': 3, 'persisted': 2, 'shortfall': 1},
      {'objective_id': 'O02', 'requested': 2, 'persisted': 1, 'shortfall': 1},
    ],
  },
  'execution': {
    'recovery_rounds_used': 1,
    'automatic_recovery_rounds': 2,
    'budget': {'maximum_provider_calls': 15},
  },
};

// ------------------------------------------------------------------- fakes

final class _Binding implements Stage4BindingPort {
  @override
  Future<Stage4DevelopmentArgs?> resolve(String marketplaceAssessmentId) async =>
      const Stage4DevelopmentArgs(
        assessmentId: 'a-1',
        expectedRevision: 3,
        confirmationId: 'c-1',
        contextId: 'x-1',
      );
}

final class _NoProposals implements BdjObjectiveProposalPort {
  @override
  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) async => ApiResult.success(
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

final class _NoQuestions implements StageFourFivePort {
  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async => ApiResult.success(const []);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// A generation port that reports a finished campaign through the status read,
/// which is the same path a browser reload takes.
final class _ReportingGeneration
    implements QgGenerationPort, QgExecutionStatusPort {
  _ReportingGeneration(this.payload);

  final Map<String, dynamic> payload;

  @override
  Future<ApiResult<Map<String, dynamic>>> generationStatus({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
  }) async => ApiResult.success(payload);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Future<void> _mount(
  ComponentTester tester,
  Map<String, dynamic> payload,
) async {
  final container = ProviderContainer(
    overrides: [
      stage4DevelopmentPortsProvider.overrideWithValue(
        Stage4DevelopmentPorts(
          binding: _Binding(),
          proposals: _NoProposals(),
          stageFourFive: _NoQuestions(),
          generation: _ReportingGeneration(payload),
        ),
      ),
    ],
  );
  addTearDown(container.dispose);
  tester.pumpComponent(
    UncontrolledProviderScope(
      container: container,
      child: const StageFourQuestionDevelopment(
        marketplaceAssessmentId: 'report-assessment',
      ),
    ),
  );
  for (var i = 0; i < 6; i++) {
    await tester.pump();
  }
}

// ------------------------------------------------------------------- tests

void main() {
  testComponents('the report states requested, saved, remaining and yield', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(find.text('Generation result'), findsOneComponent);
    expect(find.text('Requested'), findsOneComponent);
    expect(find.text('Validated and saved'), findsOneComponent);
    expect(find.text('Remaining'), findsOneComponent);
    expect(find.text('Generation yield'), findsComponents);
    // The same number can legitimately appear twice (a count and a rail row),
    // so the assertion is that each is present, not that it is unique.
    expect(find.text('5'), findsComponents);
    expect(find.text('3'), findsComponents);
    expect(find.text('2'), findsComponents);
    expect(find.text('60%'), findsComponents);
  });

  testComponents('the report names the round the campaign reached', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(
      find.textContaining('Recovery 1 of 2'),
      findsOneComponent,
    );
    expect(
      find.textContaining('1 of 2 automatic recovery round(s) used'),
      findsOneComponent,
    );
  });

  testComponents('a partial campaign is reported as partial, not complete', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(find.text('Partial'), findsOneComponent);
    expect(find.text('Complete'), findsNothing);
    expect(
      find.textContaining('3 of 5 questions were saved; 2 could not be produced'),
      findsOneComponent,
    );
  });

  testComponents('per-objective results name which objective fell short', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(find.text('Per-objective results'), findsOneComponent);
    expect(find.textContaining('2 of 3 saved'), findsOneComponent);
    expect(find.textContaining('1 of 2 saved'), findsOneComponent);
  });

  testComponents('failure categories carry the server reason', (tester) async {
    await _mount(tester, _partialCampaign());
    expect(
      find.text('Why the remaining questions were not saved'),
      findsOneComponent,
    );
    expect(find.textContaining('Measurement already exists'), findsOneComponent);
    expect(
      find.textContaining('Response did not meet the measurement contract'),
      findsOneComponent,
    );
    // The actionable code, not a paraphrase of it.
    expect(find.text('QG_REFERENCE_PERIOD_REQUIRED'), findsOneComponent);
  });

  testComponents('the report is a report: it offers no second generate control', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    // Exactly one Generate control exists on the page, in the settings panel.
    expect(find.text('Generate questions'), findsOneComponent);
    // And the report starts nothing of its own.
    expect(find.text('Generate'), findsNothing);
    expect(find.text('Recover now'), findsNothing);
  });

  testComponents('a complete campaign says so and offers no failure section', (
    tester,
  ) async {
    await _mount(tester, {
      'unresolved': false,
      'status': 'COMPLETED',
      'accounting': {
        'requested_count': 4,
        'persisted_count': 4,
        'shortfall': 0,
        'maximum_recovery_rounds': 2,
        'recovery_rounds_used': 0,
        'provider_calls_planned': 4,
        'failure_categories': <String, int>{},
      },
      'yield': {
        'requested': 4,
        'persisted': 4,
        'shortfall': 0,
        'percent': 100,
        'outcome': 'COMPLETE',
        'by_objective': [
          {'objective_id': 'O01', 'requested': 4, 'persisted': 4, 'shortfall': 0},
        ],
      },
      'execution': {'recovery_rounds_used': 0, 'automatic_recovery_rounds': 2},
    });
    expect(find.text('Complete'), findsOneComponent);
    expect(find.text('100%'), findsComponents);
    expect(
      find.text('Why the remaining questions were not saved'),
      findsNothing,
    );
    expect(
      find.textContaining('Every requested question was validated and saved'),
      findsOneComponent,
    );
  });

  testComponents('generating them does not imply approval or fielding', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(
      find.textContaining(
        'does not approve, publish or authorize them for fielding',
      ),
      findsOneComponent,
    );
  });

  testComponents('a campaign granted no recovery says so instead of 0 of 0', (
    tester,
  ) async {
    // Legacy campaigns were granted under the previous consent contract, which
    // authorized no recovery round at all. Reporting "0 of 0 rounds used" reads
    // as a failed recovery rather than as an authorization that never existed.
    final payload = _partialCampaign();
    (payload['accounting'] as Map<String, dynamic>)
      ..['maximum_recovery_rounds'] = 0
      ..['recovery_rounds_used'] = 0;
    await _mount(tester, payload);
    expect(
      find.textContaining('No automatic recovery was authorized'),
      findsOneComponent,
    );
    expect(find.textContaining('0 of 0 automatic recovery'), findsNothing);
  });
}
