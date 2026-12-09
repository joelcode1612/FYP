import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';

/// Regression suite for the Stage 4 "indefinite Processing" defect.
///
/// The symptom was a spinner that never stopped. The cause was not a slow
/// backend: it was this page treating "the server reports something
/// outstanding" as "an operation is running". A dispatch whose outcome is
/// unknown is outstanding forever, so the surface claimed to be working
/// forever — and the watcher that should have corrected it returned silently
/// once its poll budget ran out.
///
/// These tests pin the mapping and the two terminal transitions, so the
/// conflation cannot come back.

QgGenerationScope scopeWith({
  int persisted = 0,
  int eligible = 0,
  int outstanding = 0,
  int original = 0,
}) => QgGenerationScope(
  scopeId: 'scope',
  activeCampaignId: 'campaign',
  initialCampaignId: 'campaign',
  campaignIds: const ['campaign'],
  originalRequested: original,
  persistedUnique: persisted,
  outstanding: outstanding,
  eligible: eligible,
  blocked: 0,
  unknown: 0,
  terminal: 0,
);

Stage4DevelopmentState stateWith({
  bool generating = false,
  String? executionStatus,
  QgGenerationScope? scope,
  QgBatchResult? batch,
  bool questionsRead = false,
  bool generationFailed = false,
  bool consentBusy = false,
  Map<String, dynamic>? consentRequired,
  List<String> blockingUnknown = const [],
}) => Stage4DevelopmentState(
  generating: generating,
  executionStatus: executionStatus,
  generationScope: scope,
  batch: batch,
  questionsRead: questionsRead,
  generationFailed: generationFailed,
  consentBusy: consentBusy,
  consentRequired: consentRequired,
  blockingUnknownDispatchIds: blockingUnknown,
);

QgBatchResult batchWith({
  int requested = 0,
  int persisted = 0,
  int shortfall = 0,
}) => QgBatchResult(
  accounting: const {},
  campaignId: null,
  contractVersion: 'generation-status/1',
  results: const [],
  requested: requested,
  completed: 0,
  refused: 0,
  persisted: persisted,
  combinedPrompt: false,
  questionsRequested: requested,
  questionsReturned: persisted,
  shortfall: shortfall,
  objectivesAttempted: 0,
  dispatchesModel: false,
);

void main() {
  group('execution state mapping', () {
    test('an active backend status is the only thing that renders Processing', () {
      for (final status in ['GENERATING', 'RUNNING']) {
        expect(
          stateWith(generating: true, executionStatus: status).executionState,
          Stage4ExecutionState.processing,
          reason: status,
        );
      }
      expect(
        stateWith(executionStatus: 'VALIDATING').executionState,
        Stage4ExecutionState.validating,
      );
      expect(
        stateWith(executionStatus: 'SAVING').executionState,
        Stage4ExecutionState.saving,
      );
    });

    test('an unknown outcome is Unknown, never Processing', () {
      // The regression: `unresolved` used to be written into `generating`, so
      // this state rendered as Processing and the `UNKNOWN` case was dead code.
      final state = stateWith(
        generating: false,
        executionStatus: 'UNKNOWN',
        blockingUnknown: const ['a', 'b'],
      );
      expect(state.executionState, Stage4ExecutionState.unknown);
      expect(state.hasBlockingUnknownDispatches, isTrue);
    });

    test('an unreadable status is Unavailable, never Processing', () {
      expect(
        stateWith(executionStatus: 'STATUS_READ_FAILED').executionState,
        Stage4ExecutionState.unavailable,
      );
    });

    test('a completed execution with saved questions is Completed', () {
      expect(
        stateWith(
          executionStatus: 'COMPLETED',
          scope: scopeWith(persisted: 6, original: 6),
          questionsRead: true,
        ).executionState,
        Stage4ExecutionState.completed,
      );
    });

    test('a shortfall asks for action rather than claiming completion', () {
      expect(
        stateWith(
          executionStatus: 'COMPLETED_WITH_ERRORS',
          scope: scopeWith(persisted: 3, eligible: 3, outstanding: 3, original: 6),
        ).executionState,
        Stage4ExecutionState.actionRequired,
      );
    });

    test('a shortfall without campaign artifacts is still actionable', () {
      // Live case: an assessment with no generation_scope and no recovery
      // report reports only reservations and persisted questions. It persisted
      // 5 of 10, so it is not a terminal failure — the owner can act on it.
      expect(
        stateWith(
          executionStatus: 'COMPLETED_WITH_ERRORS',
          batch: batchWith(requested: 10, persisted: 5, shortfall: 5),
          questionsRead: true,
        ).executionState,
        Stage4ExecutionState.actionRequired,
      );
    });

    test('a completed-with-errors campaign with nothing outstanding is failed', () {
      expect(
        stateWith(
          executionStatus: 'COMPLETED_WITH_ERRORS',
          batch: batchWith(requested: 5, persisted: 5, shortfall: 0),
          questionsRead: true,
        ).executionState,
        Stage4ExecutionState.failed,
      );
    });

    test('an acknowledged unknown with retryable slots asks for action', () {
      expect(
        stateWith(
          executionStatus: 'ACKNOWLEDGED_UNAVAILABLE_OUTPUTS',
          scope: scopeWith(persisted: 0, eligible: 6, outstanding: 8, original: 8),
        ).executionState,
        Stage4ExecutionState.actionRequired,
      );
    });

    test('not started and waiting are distinct from processing', () {
      expect(
        stateWith(executionStatus: 'NOT_STARTED').executionState,
        Stage4ExecutionState.notStarted,
      );
      expect(
        stateWith(consentBusy: true).executionState,
        Stage4ExecutionState.preparing,
      );
      expect(
        stateWith(consentRequired: const {'manifest': {}}).executionState,
        Stage4ExecutionState.awaitingConsent,
      );
    });
  });

  group('terminal transitions', () {
    test('stopping the watcher never leaves the processing claim behind', () {
      // The regression: the poll loop returned silently after its budget, so
      // `generating` stayed true with no watcher alive to clear it.
      final before = stateWith(generating: true, executionStatus: 'GENERATING');
      final after = trackingStoppedState(before);
      expect(after.generating, isFalse);
      expect(after.activeExecution, isNull);
      expect(after.executionStatus, 'RECONCILIATION_REQUIRED');
      expect(after.executionState, Stage4ExecutionState.actionRequired);
      expect(after.generationFailed, isFalse, reason: 'not evidence of failure');
      expect(after.generationMessage, isNotNull);
    });

    test('a transport failure releases the claim and names the stage', () {
      final before = stateWith(generating: true, executionStatus: 'GENERATING');
      final after = dispatchFailedState(before, 'SocketException');
      expect(after.generating, isFalse);
      expect(after.activeExecution, isNull);
      expect(after.executionState, Stage4ExecutionState.failed);
      expect(after.generationMessage, contains('SocketException'));
    });

    test('reconciliation required is recoverable, not failed', () {
      // A caller that can only re-read the server must not be told the
      // generation failed; the evidence does not support that claim.
      expect(
        stateWith(executionStatus: 'RECONCILIATION_REQUIRED').executionState,
        Stage4ExecutionState.actionRequired,
      );
      expect(
        stateWith(executionStatus: 'DISPATCH_FAILED').executionState,
        Stage4ExecutionState.failed,
      );
    });
  });
}
