/// Stage 4 — integrated Question Generation panel and recovery popup.
///
/// These tests mount the real surface against recorded server payloads. Nothing
/// here calls a provider: the point is that counts, activity states, shortfall
/// notices and the popup come from the server's own campaign report.
library;

import 'dart:async';

import 'package:jaspr/jaspr.dart' show DomElement;
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage_four_question_development.dart';

// ---------------------------------------------------------------- fixtures

Finder withClass(String name) => find.byElementPredicate(
  (element) =>
      element is DomElement &&
      (element.component.classes ?? '').split(' ').contains(name),
  description: 'an element with class $name',
);

Map<String, dynamic> _partialCampaign() => {
  'unresolved': false,
  'status': 'COMPLETED_WITH_ERRORS',
  'campaign_id': 'campaign-1',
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

/// The isolated owner-verification fixture: 10 requested, 2 generated,
/// 8 missing and only 3 objectives the server marked recoverable.
Map<String, dynamic> _ownerObservationCampaign() {
  final payload = _partialCampaign();
  payload['campaign_id'] = 'campaign-owner-observation';
  final accounting = payload['accounting'] as Map<String, dynamic>;
  accounting['requested_count'] = 10;
  accounting['persisted_count'] = 2;
  accounting['shortfall'] = 8;
  accounting['yield_percent'] = 20;
  accounting['recovery_rounds_used'] = 2;
  accounting['maximum_recovery_rounds'] = 2;
  accounting['provider_calls_planned'] = 20;
  accounting['failure_categories'] = {
    'DUPLICATE': 3,
    'CORRECTABLE_VALIDATION': 3,
    'NON_CORRECTABLE': 2,
  };
  accounting['rounds'] = [
    {
      'round': 0,
      'label': 'Initial',
      'requested': 10,
      'dispatched': 10,
      'persisted': 1,
      'held': 0,
      'outcome_counts': {'SUCCESSFULLY_PERSISTED': 1},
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
        {
          'objective_id': 'O04',
          'purpose': 'VALIDATION',
          'category': 'NON_CORRECTABLE',
          'label': 'Measurement capacity reached',
          'disposition': 'TERMINAL',
          'recoverable': false,
          'reason': 'NO_MEASUREMENT_CAPACITY',
        },
      ],
    },
    {
      'round': 1,
      'label': 'Recovery 1',
      'requested': 9,
      'dispatched': 9,
      'persisted': 1,
      'held': 0,
      'stopped_because': 'MAXIMUM_RECOVERY_ROUNDS_REACHED',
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
        {
          'objective_id': 'O03',
          'purpose': 'VALIDATION',
          'category': 'CORRECTABLE_VALIDATION',
          'label': 'Answer scale was incomplete',
          'disposition': 'RECOVERABLE',
          'recoverable': true,
          'reason': 'QG_OPTIONS_INCOMPLETE',
        },
        {
          'objective_id': 'O05',
          'purpose': 'VALIDATION',
          'category': 'NON_CORRECTABLE',
          'label': 'Measurement capacity reached',
          'disposition': 'TERMINAL',
          'recoverable': false,
          'reason': 'NO_MEASUREMENT_CAPACITY',
        },
      ],
    },
  ];
  payload['yield'] = {
    'requested': 10,
    'persisted': 2,
    'shortfall': 8,
    'percent': 20,
    'outcome': 'PARTIAL',
    'by_objective': [
      {'objective_id': 'O01', 'requested': 4, 'persisted': 1, 'shortfall': 3},
      {'objective_id': 'O02', 'requested': 3, 'persisted': 1, 'shortfall': 2},
      {'objective_id': 'O03', 'requested': 3, 'persisted': 0, 'shortfall': 3},
    ],
  };
  (payload['execution'] as Map<String, dynamic>)['recovery_rounds_used'] = 2;
  return payload;
}

/// The investigated campaign: initial stopped on unknown provider outcomes and
/// no automatic recovery round was ever dispatched.
Map<String, dynamic> _unresolvedInitialCampaign() {
  final payload = _partialCampaign();
  payload['campaign_id'] = 'campaign-unresolved-initial';
  payload['unresolved'] = true;
  payload['status'] = 'UNKNOWN';
  final accounting = payload['accounting'] as Map<String, dynamic>;
  accounting['requested_count'] = 10;
  accounting['persisted_count'] = 2;
  accounting['shortfall'] = 8;
  accounting['yield_percent'] = 20;
  accounting['recovery_rounds_used'] = 0;
  accounting['maximum_recovery_rounds'] = 2;
  accounting['failure_categories'] = {
    'UNKNOWN_OUTCOME': 4,
    'CORRECTABLE_VALIDATION': 3,
    'STIMULUS_HELD': 1,
  };
  accounting['rounds'] = [
    {
      'round': 0,
      'label': 'Initial',
      'requested': 10,
      'dispatched': 9,
      'persisted': 2,
      'held': 1,
      'stopped_because': 'UNRESOLVED_EXECUTION',
      'detail': 'A previous dispatch has no reconciled outcome.',
      'outcome_counts': {
        'SUCCESSFULLY_PERSISTED': 2,
        'PROVIDER_EXECUTION_FAILED': 7,
        'HELD_BEFORE_DISPATCH': 1,
      },
      'verdicts': [
        {
          'objective_id': 'O02',
          'purpose': 'EXPLORATION',
          'category': 'CORRECTABLE_VALIDATION',
          'label': 'Response did not meet the measurement contract',
          'disposition': 'RECOVERABLE',
          'recoverable': true,
          'reason': 'PROVIDER_INCOMPLETE_RESPONSE',
        },
      ],
    },
  ];
  payload['yield'] = {
    'requested': 10,
    'persisted': 2,
    'shortfall': 8,
    'percent': 20,
    'outcome': 'PARTIAL',
    'by_objective': [
      {'objective_id': 'O01', 'requested': 2, 'persisted': 0, 'shortfall': 2},
      {'objective_id': 'O02', 'requested': 2, 'persisted': 1, 'shortfall': 1},
    ],
  };
  (payload['execution'] as Map<String, dynamic>)['recovery_rounds_used'] = 0;
  return payload;
}

Map<String, dynamic> _retrySuccessCampaign() {
  final payload = _ownerObservationCampaign();
  payload['campaign_id'] = 'campaign-retry';
  final accounting = payload['accounting'] as Map<String, dynamic>;
  accounting['requested_count'] = 3;
  accounting['persisted_count'] = 3;
  accounting['shortfall'] = 0;
  accounting['yield_percent'] = 100;
  accounting['recovery_rounds_used'] = 0;
  accounting['rounds'] = [
    {
      'round': 0,
      'label': 'Initial',
      'requested': 3,
      'dispatched': 3,
      'persisted': 3,
      'held': 0,
      'stopped_because': 'TARGET_MET',
      'verdicts': const [],
      'outcome_counts': {'SUCCESSFULLY_PERSISTED': 3},
    },
  ];
  payload['yield'] = {
    'requested': 3,
    'persisted': 3,
    'shortfall': 0,
    'percent': 100,
    'outcome': 'COMPLETE',
    'by_objective': [
      {'objective_id': 'O01', 'requested': 1, 'persisted': 1, 'shortfall': 0},
      {'objective_id': 'O02', 'requested': 1, 'persisted': 1, 'shortfall': 0},
      {'objective_id': 'O03', 'requested': 1, 'persisted': 1, 'shortfall': 0},
    ],
  };
  return payload;
}

QgV7Result _retrySuccessResult(Map<String, dynamic> payload) => QgV7Result(
  runId: 'run-retry',
  campaignId: 'campaign-retry',
  objectiveIds: const ['O01', 'O02', 'O03'],
  requestedCount: 3,
  generatedCount: 3,
  shortfall: 0,
  modelRequested: 'fixture',
  modelReturned: 'fixture',
  questions: const [],
  unresolvedRequirements: const [],
  dispatches: 3,
  recovery: QgRecoveryReport.fromJson(payload),
);

Map<String, dynamic> _completeCampaign() => {
  'unresolved': false,
  'status': 'COMPLETED',
  'campaign_id': 'campaign-complete',
  'persisted_questions': 4,
  'accounting': {
    'requested_count': 4,
    'persisted_count': 4,
    'shortfall': 0,
    'maximum_recovery_rounds': 2,
    'recovery_rounds_used': 0,
    'provider_calls_planned': 4,
    'yield_percent': 100,
    'failure_categories': <String, int>{},
    'rounds': [
      {
        'round': 0,
        'label': 'Initial',
        'requested': 4,
        'dispatched': 4,
        'persisted': 4,
        'held': 0,
        'verdicts': const [],
      },
    ],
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
};

Map<String, dynamic> _blockedCampaign() {
  final payload = _partialCampaign();
  final accounting = payload['accounting'] as Map<String, dynamic>;
  final rounds = accounting['rounds'] as List;
  for (final round in rounds) {
    if (round is! Map<String, dynamic>) continue;
    for (final verdict in (round['verdicts'] as List? ?? const [])) {
      if (verdict is Map<String, dynamic>) verdict['recoverable'] = false;
    }
  }
  return payload;
}

Map<String, dynamic> _processingRound(int roundIndex) {
  final payload = _partialCampaign();
  final accounting = payload['accounting'] as Map<String, dynamic>;
  final terminalVerdict = {
    'objective_id': 'O01',
    'purpose': 'VALIDATION',
    'category': 'DUPLICATE',
    'label': 'Measurement already exists',
    'disposition': 'TERMINAL',
    'recoverable': false,
    'reason': 'QG_DUPLICATE_EXISTING_QUESTION',
  };
  accounting['rounds'] = [
    {
      'round': 0,
      'label': 'Initial',
      'requested': 5,
      'dispatched': 5,
      'persisted': 2,
      'held': 3,
      'verdicts': const [],
      // Earlier rounds must carry terminal evidence; only the current round
      // is allowed to look in progress.
      if (roundIndex >= 1) ...{
        'stopped_because': 'NO_RECOVERABLE_FAILURE',
        'verdicts': [terminalVerdict],
        'outcome_counts': {'DUPLICATE_REJECTED': 1},
      },
    },
    if (roundIndex >= 1)
      {
        'round': 1,
        'label': 'Recovery 1',
        'requested': 3,
        'dispatched': 3,
        'persisted': 0,
        'held': 3,
        'verdicts': const [],
        if (roundIndex >= 2) ...{
          'stopped_because': 'NO_RECOVERABLE_FAILURE',
          'verdicts': [terminalVerdict],
          'outcome_counts': {'DUPLICATE_REJECTED': 1},
        },
      },
    if (roundIndex >= 2)
      {
        'round': 2,
        'label': 'Recovery 2',
        'requested': 3,
        'dispatched': 3,
        'persisted': 0,
        'held': 3,
        'verdicts': const [],
      },
  ];
  payload['unresolved'] = true;
  payload['status'] = 'RUNNING';
  return payload;
}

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

final class _CountingQuestions implements StageFourFivePort {
  int reads = 0;

  @override
  Future<ApiResult<List<QgCandidate>>> candidates({
    required String assessmentId,
  }) async {
    reads++;
    return ApiResult.success(const []);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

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

/// A controlled retry transport. The first two status reads are the original
/// campaign (bind and retry preflight); a third read can be held open to prove
/// a stale poll response cannot overwrite a newer terminal retry result.
final class _ManualRetryGeneration
    implements QgGenerationPort, QgExecutionStatusPort {
  _ManualRetryGeneration(this.statuses, this.preview, this.dispatch);

  final List<Map<String, dynamic>> statuses;
  final Map<String, dynamic> preview;
  final Future<ApiResult<QgV7Result>> Function() dispatch;
  int statusCalls = 0;
  Completer<Map<String, dynamic>>? heldStatus;

  @override
  Future<ApiResult<Map<String, dynamic>>> generationStatus({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
  }) async {
    final index = statusCalls++;
    if (index < statuses.length) return ApiResult.success(statuses[index]);
    final held = heldStatus;
    if (held != null) {
      heldStatus = null;
      return ApiResult.success(await held.future);
    }
    return ApiResult.success(statuses.last);
  }

  @override
  Future<ApiResult<Map<String, dynamic>>> executionPreview({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) async => ApiResult.success(preview);

  @override
  Future<ApiResult<Map<String, dynamic>>> grantExecutionConsent({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    required String manifestSha256,
    required String requestId,
    String? model,
  }) async => ApiResult.success({
    'granted': true,
    'manifest_sha256': manifestSha256,
  });

  @override
  Future<ApiResult<QgV7Result>> generateV7({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) => dispatch();

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

final class _RetryGeneration
    implements QgGenerationPort, QgExecutionStatusPort {
  _RetryGeneration(this.payload, this.preview);

  final Map<String, dynamic> payload;
  final Map<String, dynamic> preview;
  List<String>? previewObjectives;
  int? previewQuantity;

  @override
  Future<ApiResult<Map<String, dynamic>>> generationStatus({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
  }) async => ApiResult.success(payload);

  @override
  Future<ApiResult<Map<String, dynamic>>> executionPreview({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
  }) async {
    previewObjectives = objectiveIds;
    previewQuantity = quantity;
    return ApiResult.success(preview);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Future<void> _mount(
  ComponentTester tester,
  Map<String, dynamic> payload, {
  Map<String, dynamic>? workflowReadiness,
}) async {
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
      child: StageFourQuestionDevelopment(
        marketplaceAssessmentId: 'report-assessment',
        workflowReadiness: workflowReadiness,
      ),
    ),
  );
  for (var i = 0; i < 8; i++) {
    await tester.pump();
  }
}

// ------------------------------------------------------------------- tests

void main() {
  testComponents('the V2 panel replaces the old generation report cards', (
    tester,
  ) async {
    await _mount(tester, _completeCampaign());
    expect(find.text('Adaptive Questionnaire'), findsOneComponent);
    // The approved dashboard adds a status chip beside the section label.
    expect(find.text('Not started'), findsNComponents(2));
    expect(find.text('Number of questions'), findsOneComponent);
    expect(find.text('Generate questions'), findsOneComponent);
    expect(find.text('Question Generation'), findsNothing);
    expect(find.text('Initial generation'), findsNothing);
  });

  testComponents('a partial campaign exposes only the V2 failure actions', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(find.text('Adaptive Questionnaire'), findsOneComponent);
    expect(find.text('Action required'), findsComponents);
    // The dashboard primary retry replaces the in-panel Fix control.
    expect(find.text('Drop'), findsOneComponent);
    expect(find.textContaining('Retry 2 missing questions'), findsComponents);
    expect(find.text('Requested'), findsComponents);
    expect(find.text('Saved'), findsComponents);
    expect(find.text('Unresolved'), findsNComponents(2));
    expect(find.text('Initial generation'), findsNothing);
    expect(find.text('Automatic recovery — Round 1'), findsNothing);
    expect(find.text('Automatic recovery — Round 2'), findsNothing);
    expect(find.text('Not required'), findsNothing);
  });

  testComponents(
    'an unresolved initial campaign stays in the V2 failure state',
    (tester) async {
      await _mount(tester, _unresolvedInitialCampaign());
      expect(find.text('Preparing'), findsComponents);
      expect(find.textContaining('Checking the existing execution'), findsComponents);
      expect(find.text('Fix'), findsNothing);
      expect(find.text('Drop'), findsNothing);
      expect(find.text('Initial generation'), findsNothing);
      expect(find.text('Not executed'), findsNothing);
    },
  );

  testComponents('an in-flight campaign shows one indeterminate activity', (
    tester,
  ) async {
    for (final round in [0, 1, 2]) {
      await _mount(tester, _processingRound(round));
      expect(
        find.text('Preparing'),
        findsComponents,
        reason: 'round $round must be shown as preparing, not as a percentage',
      );
      expect(find.textContaining('Preparing your questionnaire'), findsComponents);
      expect(find.text('Processing'), findsNothing);
      expect(withClass('s4d-gen__activity--active'), findsNothing);
    }
  });

  testComponents('a partial shortfall offers Fix and Drop, not a report card', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(find.text('Action required'), findsComponents);
    // The dashboard primary retry replaces the in-panel Fix control.
    expect(find.text('Drop'), findsOneComponent);
    expect(find.textContaining('Retry 2 missing questions'), findsComponents);
    expect(
      find.textContaining(
        'You requested 5 questions. After automatic recovery, 3 questions '
        'have been successfully generated and saved.',
      ),
      findsOneComponent,
    );
    expect(find.text('Generate questions'), findsNothing);
    expect(find.text('Resolve generation shortfall'), findsNothing);
  });

  testComponents('the recovery popup uses the approved wording and actions', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    // One node is the shared dialog title that CSS hides; one is the visible
    // title in the recovery header beside the close icon.
    expect(
      find.text('Complete your question generation'),
      findsNComponents(2),
    );
    expect(
      find.textContaining(
        'You requested 5 questions. After automatic recovery, 3 questions '
        'have been successfully generated and saved.',
      ),
      findsOneComponent,
    );
    expect(
      find.textContaining('Your 3 saved questions will be preserved.'),
      findsOneComponent,
    );
    // This fixture has two eligible slots for two missing questions, so the
    // partial-retry scope note is correctly absent. The 10/2/8/3 fixture below
    // covers the partial-scope wording.
    expect(find.textContaining('available for retry'), findsNothing);
    expect(find.text('Retry 2 missing questions'), findsNComponents(2));
    expect(find.text('Review generated questions'), findsComponents);
    // CP07: "Decide later" was removed — it duplicated the dialog's own
    // close control. Closing (×) is the only deferral act, and it preserves
    // saved questions and the unresolved-generation information.
    expect(find.text('Decide later'), findsNothing);
    expect(find.text('Close recovery dialog'), findsComponents);
    expect(find.textContaining("You've requested"), findsNothing);
  });

  testComponents('owner observation 10/2/8/3 renders the corrected popup', (
    tester,
  ) async {
    await _mount(tester, _ownerObservationCampaign());
    expect(
      find.textContaining(
        'You requested 10 questions. After automatic recovery, 2 questions '
        'have been successfully generated and saved.',
      ),
      findsOneComponent,
    );
    expect(find.text('Recovery available'), findsOneComponent);
    expect(withClass('s4d-recovery-dialog'), findsOneComponent);
    expect(withClass('s4d-recovery__header'), findsOneComponent);
    expect(withClass('s4d-recovery__close'), findsOneComponent);
    expect(withClass('s4d-recovery__metrics'), findsOneComponent);
    expect(find.text('3 questions available for retry.'), findsOneComponent);
    expect(
      find.text(
        'The other 5 missing questions are not currently eligible for recovery.',
      ),
      findsOneComponent,
    );
    expect(find.text('Retry 3 missing questions'), findsOneComponent);
    expect(
      find.ancestor(
        of: find.text('Retry 3 missing questions'),
        matching: withClass('btn--accent'),
      ),
      findsOneComponent,
    );
    // CP07: the ghost "Decide later" twin of the close control is gone.
    expect(find.text('Decide later'), findsNothing);
    expect(
      find.ancestor(
        of: find.text('Close recovery dialog'),
        matching: withClass('s4d-recovery__close'),
      ),
      findsOneComponent,
    );
  });

  testComponents('closing the popup preserves it and it can be reopened', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(
      find.text('Complete your question generation'),
      findsNComponents(2),
    );

    await tester.click(
      find.ancestor(
        of: find.text('Close recovery dialog'),
        matching: find.tag('button'),
      ),
    );
    await tester.pump();
    expect(find.text('Complete your question generation'), findsNothing);
    expect(find.text('Action required'), findsComponents);
    // The dashboard primary retry replaces the in-panel Fix control.
    expect(find.text('Drop'), findsOneComponent);
    expect(find.textContaining('Retry 2 missing questions'), findsComponents);

    await tester.click(
      find.ancestor(
        of: find.text('Retry 2 missing questions'),
        matching: find.tag('button'),
      ).first,
    );
    await tester.pump();
    expect(
      find.text('Complete your question generation'),
      findsNComponents(2),
    );
  });

  testComponents('the V2 surface does not repeat the internal failure ledger', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(find.text('Why these questions are missing'), findsNothing);
    expect(find.text('Measurement already exists'), findsNothing);
    expect(find.text('QG_REFERENCE_PERIOD_REQUIRED'), findsNothing);
    expect(find.text('Unresolved'), findsNComponents(2));
  });

  testComponents('a complete campaign offers only the entry state', (
    tester,
  ) async {
    await _mount(tester, _completeCampaign());
    expect(find.text('Why these questions are missing'), findsNothing);
    expect(find.text('questions still missing'), findsNothing);
    expect(find.text('Generate questions'), findsOneComponent);
    expect(find.text('Automatic recovery — Round 1'), findsNothing);
  });

  testComponents('generation alone never claims review completion', (
    tester,
  ) async {
    await _mount(tester, _partialCampaign());
    expect(
      find.textContaining('Generated questions still need your review'),
      findsNothing,
    );
    expect(find.text('Action required'), findsComponents);
    // The dashboard primary retry replaces the in-panel Fix control.
    expect(find.text('Drop'), findsOneComponent);
    expect(find.textContaining('Retry 2 missing questions'), findsComponents);
  });

  testComponents('a campaign granted no recovery still requires an owner act', (
    tester,
  ) async {
    final payload = _partialCampaign();
    final accounting = payload['accounting'] as Map<String, dynamic>;
    accounting['maximum_recovery_rounds'] = 0;
    accounting['recovery_rounds_used'] = 0;
    await _mount(tester, payload);
    expect(find.text('No automatic recovery was authorized'), findsNothing);
    expect(find.text('Action required'), findsComponents);
    // The dashboard primary retry replaces the in-panel Fix control.
    expect(find.text('Drop'), findsOneComponent);
    expect(find.textContaining('Retry 2 missing questions'), findsComponents);
  });

  testComponents('a blocked shortfall opens no popup', (tester) async {
    await _mount(tester, _blockedCampaign());
    expect(find.text('Complete your question generation'), findsNothing);
    expect(find.text('Action required'), findsComponents);
    // The dashboard primary retry replaces the in-panel Fix control.
    expect(find.text('Drop'), findsOneComponent);
    expect(find.textContaining('Retry 2 missing questions'), findsComponents);
  });

  testComponents('authoritative Stage 4 completion drives the rail tick', (
    tester,
  ) async {
    await _mount(
      tester,
      _completeCampaign(),
      workflowReadiness: {'stage_4': {'complete': true}},
    );
    expect(find.text('Questionnaire preparation completed'), findsOneComponent);
    expect(find.text('Question generation completed'), findsNothing);
    expect(find.text('Intended answers completed'), findsNothing);
  });

  test('retry uses only the server-recoverable scope and actual quantity', () async {
    final generation = _RetryGeneration(
      _partialCampaign(),
      {
        'manifest': {
          'calls': [
            {'objective_id': 'O01'},
          ],
          'manifest_sha256': 'a' * 64,
          'ready_for_consent': true,
          'selected_objective_ids': ['O01', 'O02'],
          'requested_question_count': 2,
        },
        'manifest_sha256': 'a' * 64,
        'ready_for_consent': true,
      },
    );
    final container = ProviderContainer(
      overrides: [
        stage4DevelopmentPortsProvider.overrideWithValue(
          Stage4DevelopmentPorts(
            binding: _Binding(),
            proposals: _NoProposals(),
            stageFourFive: _NoQuestions(),
            generation: generation,
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    final notifier = container.read(stage4DevelopmentProvider.notifier);
    await notifier.bind('retry-assessment');
    await notifier.retryShortfall();

    expect(generation.previewObjectives, ['O01', 'O02']);
    expect(generation.previewQuantity, 2);
    expect(notifier.state.consentRequired, isNotNull);
    // One authorized call means one question, not the full missing count.
    expect(notifier.state.consentQuantity, 1);
  });

  test('manual retry tracks only the new execution and rejects a stale status', () async {
    final original = _ownerObservationCampaign();
    final retryPayload = _retrySuccessCampaign();
    final dispatch = Completer<ApiResult<QgV7Result>>();
    final heldStatus = Completer<Map<String, dynamic>>();
    final generation = _ManualRetryGeneration(
      [original, original],
      {
        'ready_for_consent': true,
        'manifest_sha256': 'a' * 64,
        'manifest': {
          'calls': [
            {'objective_id': 'O01'},
            {'objective_id': 'O02'},
            {'objective_id': 'O03'},
          ],
          'manifest_sha256': 'a' * 64,
          'ready_for_consent': true,
          'selected_objective_ids': ['O01', 'O02', 'O03'],
          'requested_question_count': 3,
        },
      },
      () => dispatch.future,
    );
    generation.heldStatus = heldStatus;
    final questions = _CountingQuestions();
    final container = ProviderContainer(
      overrides: [
        stage4DevelopmentPortsProvider.overrideWithValue(
          Stage4DevelopmentPorts(
            binding: _Binding(),
            proposals: _NoProposals(),
            stageFourFive: questions,
            generation: generation,
          ),
        ),
      ],
    );
    addTearDown(container.dispose);
    // This test deliberately spans several polling cycles. Keep the
    // auto-dispose notifier alive for the whole scenario; otherwise the
    // awaited delays allow the provider to lose its only listener.
    final subscription = container.listen(stage4DevelopmentProvider, (_, _) {});
    addTearDown(subscription.close);
    final notifier = container.read(stage4DevelopmentProvider.notifier);
    await notifier.bind('retry-assessment');
    expect(notifier.state.recovery!.requested, 10);
    final readsBeforeRetry = questions.reads;

    await notifier.retryShortfall();
    expect(notifier.state.consentRequired, isNotNull);
    expect(notifier.state.consentQuantity, 3);
    notifier.setConsentAcknowledged(true);
    final grant = notifier.grantExecutionConsent();
    for (var i = 0; i < 6; i++) {
      await Future<void>.delayed(Duration.zero);
    }

    // While the retry is in flight the old campaign keeps its terminal rounds.
    expect(notifier.state.activeExecution?.isManual, isTrue);
    expect(notifier.state.generating, isTrue);
    expect(notifier.state.priorRecovery?.requested, 10);
    expect(notifier.state.recovery!.requested, 10);
    expect(notifier.state.recovery!.persisted, 2);

    // Let the supported status poll place one old-campaign response in flight,
    // then finish the retry and release that stale response afterwards.
    await Future<void>.delayed(const Duration(milliseconds: 3250));
    expect(generation.statusCalls, greaterThanOrEqualTo(3));
    dispatch.complete(ApiResult.success(_retrySuccessResult(retryPayload)));
    await grant;
    heldStatus.complete(original);
    for (var i = 0; i < 6; i++) {
      await Future<void>.delayed(Duration.zero);
    }

    expect(notifier.state.activeExecution, isNull);
    expect(notifier.state.generating, isFalse);
    expect(notifier.state.batch?.campaignId, 'campaign-retry');
    expect(notifier.state.recovery!.requested, 3);
    expect(notifier.state.recovery!.persisted, 3);
    expect(notifier.state.priorRecovery!.requested, 10);
    expect(questions.reads, greaterThan(readsBeforeRetry));
  });
}
