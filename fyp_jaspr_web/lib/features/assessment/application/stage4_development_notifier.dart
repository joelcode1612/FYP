/// Riverpod state for Stage 4 — Question Development.
///
/// Why a notifier and not component state
/// --------------------------------------
/// The surface has three groups of state that must not disagree with each other:
///
/// * the objective set and which objectives are ticked for this batch;
/// * the requested count and the batch that was actually run;
/// * the generated questions and which of them the owner has selected.
///
/// They are coupled: running a batch re-reads the candidates, and confirming a
/// selection re-reads them again. Holding that in `setState` meant the rail could
/// count six selected objectives while the request carried four, and a failed
/// read could leave a stale count looking like a live one. Here every transition
/// is one method that publishes one immutable state.
///
/// What this layer does **not** do
/// -------------------------------
/// It never decides that a question may be used. Eligibility, authorization,
/// generation, review and selection are all server acts; this file calls the
/// existing routes and renders their answers. In particular it does not
/// fabricate a candidate, retry a spent attempt, or treat a failed read as an
/// empty result.
library;

import 'dart:math';
import 'dart:async';

import 'package:jaspr_riverpod/jaspr_riverpod.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';

/// The owner's confirmed ceiling for the final questionnaire.
///
/// This is a *pool* maximum, not a respondent-time budget. Adaptive journeys
/// still present only the questions their routing rules make ready.
const int kStage4ConfirmedQuestionnaireMaximum = 15;

/// The generation request range the backend accepts today.
const int kStage4GenerationRequestMinimum = 1;
const int kStage4GenerationRequestMaximum = 20;

/// The identities one Stage 4 surface is bound to.
///
/// Every field comes from the assessment record the page already holds; none is
/// derived here. The revision and the confirmation are the pair the server
/// re-verifies, so a page that guessed either would be refused — correctly.
final class Stage4DevelopmentArgs {
  const Stage4DevelopmentArgs({
    required this.assessmentId,
    required this.expectedRevision,
    required this.contextId,
    required this.confirmationId,
  });

  final String assessmentId;
  final int expectedRevision;
  final String contextId;
  final String confirmationId;

  /// Value equality, so `start()` can tell "same binding" from "a different
  /// assessment" without the component tracking that itself.
  @override
  bool operator ==(Object other) =>
      other is Stage4DevelopmentArgs &&
      other.assessmentId == assessmentId &&
      other.expectedRevision == expectedRevision &&
      other.contextId == contextId &&
      other.confirmationId == confirmationId;

  @override
  int get hashCode =>
      Object.hash(assessmentId, expectedRevision, contextId, confirmationId);
}

/// Resolves the M2 identities a Stage 4 surface is bound to.
///
/// Stage 4 is addressed by the *marketplace* assessment id the workspace holds,
/// but every governed route is keyed on the linked M2 assessment, its current
/// confirmation, that confirmation's revision and the persisted business
/// context. Those four are read, never inferred: an id guessed from the owner,
/// the creation time or list ordering would be a different assessment's record.
///
/// A port rather than a direct call so a component test can supply a recorded
/// binding without reaching the network.
abstract interface class Stage4BindingPort {
  /// The binding for one marketplace assessment, or null when the assessment has
  /// no verified linked M2 record yet.
  Future<Stage4DevelopmentArgs?> resolve(String marketplaceAssessmentId);
}

/// The live resolver, over the same repository calls the Stage 3/4 panel makes.
final class LiveStage4Binding implements Stage4BindingPort {
  const LiveStage4Binding();

  @override
  Future<Stage4DevelopmentArgs?> resolve(String marketplaceAssessmentId) async {
    final linked = await AppLocator.m2.linkForMarketplace(
      marketplaceAssessmentId,
    );
    final m2Id = linked?['m2_assessment_id'];
    if (m2Id is! String || m2Id.isEmpty) return null;

    final draft = await AppLocator.m2.read(m2Id);
    final conf = await AppLocator.m2.currentConfirmation(m2Id);
    // A confirmation that no longer describes the current revision cannot
    // authorise anything: the server refuses the pair, so binding to it would
    // produce a refusal the page could not explain.
    if (conf == null || conf['assessment_revision'] != draft.revision) {
      return null;
    }
    final confirmationId = conf['id'];
    if (confirmationId is! String || confirmationId.isEmpty) return null;

    // The business context the objectives were proposed under. Without a
    // persisted, current context the proposal read is bound to nothing, so there
    // is no objective to select and no batch to run.
    final status = await AppLocator.m2.contextStatus(
      m2Id,
      confirmationId,
      draft.revision,
    );
    final contextId = status['context_id'];
    if (status['status'] != 'PERSISTED' ||
        status['source_is_current'] != true ||
        contextId is! String ||
        contextId.isEmpty) {
      final reason =
          status['context_incompatible_reason'] ??
          status['last_code'] ??
          'CURRENT_CONTEXT_REQUIRED';
      throw StateError(
        'The saved business context cannot be used for this confirmation ($reason). '
        'Rebuild the context from the current confirmed declaration before selecting questions.',
      );
    }

    return Stage4DevelopmentArgs(
      assessmentId: m2Id,
      expectedRevision: draft.revision,
      contextId: contextId,
      confirmationId: confirmationId,
    );
  }
}

/// The transports this notifier reads and writes through.
///
/// Separated from the notifier so a component test can render a recorded payload
/// without reaching the network — the same pattern `Project1ResearchStagePanel`
/// uses for its three ports.
final class Stage4DevelopmentPorts {
  const Stage4DevelopmentPorts({
    this.binding = const LiveStage4Binding(),
    this.proposals = const BdjObjectiveProposalApi(),
    this.stageFourFive = const StageFourFiveApi(),
    this.generation = const QgGenerationApi(),
  });

  final Stage4BindingPort binding;
  final BdjObjectiveProposalPort proposals;
  final StageFourFivePort stageFourFive;
  final QgGenerationPort generation;
}

/// Overridden in tests; the default is the live transport set.
final stage4DevelopmentPortsProvider = Provider<Stage4DevelopmentPorts>(
  (ref) => const Stage4DevelopmentPorts(),
);

/// The execution an authorized generation request is currently running.
///
/// This is deliberately separate from [Stage4DevelopmentState.recovery]: a
/// campaign report describes what the server already knows, while this states
/// which single activity is allowed to claim "Processing". A retry starts a new
/// execution without erasing the rounds the previous campaign actually ran.
enum Stage4ExecutionKind { initial, automaticRecovery, manualRecovery }

/// The honest state of the one current execution.
///
/// `validating` and `saving` are included because they are distinct phases the
/// engine can report; when the deployed status read does not name a phase, the
/// page stays at `processing` rather than inventing one.
enum Stage4ExecutionState {
  notStarted,
  preparing,
  awaitingConsent,
  processing,
  validating,
  saving,
  completed,
  actionRequired,
  failed,
  unavailable,
  unknown,
}

final class Stage4ActiveExecution {
  const Stage4ActiveExecution({
    required this.kind,
    required this.quantity,
    this.round,
    this.campaignId,
  });

  final Stage4ExecutionKind kind;
  final int quantity;

  /// The campaign round this execution belongs to, when the server's round
  /// contract establishes one. A manual retry is a new campaign and has no
  /// round in the original campaign's activity list.
  final int? round;
  final String? campaignId;

  bool get isManual => kind == Stage4ExecutionKind.manualRecovery;

  Stage4ActiveExecution copyWith({String? campaignId}) => Stage4ActiveExecution(
    kind: kind,
    quantity: quantity,
    round: round,
    campaignId: campaignId ?? this.campaignId,
  );
}

/// One question as the surface shows it.
///
/// A thin view over [QgCandidate] rather than a copy: the card needs the wording,
/// the options, the persisted review and the two authority flags, and rebuilding
/// those into a second model is how the two would drift.
final class Stage4Question {
  const Stage4Question({
    required this.candidate,
    required this.objectiveId,
    required this.eligibleForSelection,
    this.blockedReason = '',
    this.intentionOverride,
  });

  final QgCandidate candidate;
  final List<String>? intentionOverride;
  final String objectiveId;

  /// Whether the server would accept a selection for this candidate.
  ///
  /// Both conditions are the server's own (`qg_candidate_read.select_qg_candidate`
  /// and `readback.record_review`): the one-live-selection cap is scoped to the
  /// `proposal:` identity space, and a selection requires the candidate to be
  /// `VALIDATED` *and* already approved for review. Offering the act anywhere
  /// else would produce a 409 the page could have predicted.
  final bool eligibleForSelection;

  /// Why a selection is not offered, in words. Empty when it is.
  final String blockedReason;

  String get candidateId => candidate.candidateId;

  /// The owner's recorded intended answer, from the candidate envelope.
  List<String> get intendedAnswer =>
      intentionOverride ?? candidate.review.expectedOptionCodes;

  bool get hasIntendedAnswer => intendedAnswer.isNotEmpty;

  bool get approvedForReview =>
      candidate.review.decision == 'APPROVE_FOR_REVIEW';

  bool get alreadySelected => candidate.selectionConfirmed;
}

/// Everything the Stage 4 surface renders from.
final class Stage4DevelopmentState {
  const Stage4DevelopmentState({
    this.marketplaceAssessmentId,
    this.binding,
    this.loading = false,
    this.refreshing = false,
    this.error,
    this.objectives = Stage4ObjectiveSet.empty,
    this.selectedObjectiveIds = const {},
    this.quantity = 10,
    this.generating = false,
    this.batch,
    this.recovery,
    this.activeExecution,
    this.priorRecovery,
    this.priorCampaignId,
    this.generationScope,
    this.executionStatus,
    this.generationMessage,
    this.generationFailed = false,
    this.questions = const [],
    this.questionsRead = false,
    this.questionsError,
    this.selectedQuestionIds = const {},
    this.confirming = false,
    this.confirmLines = const [],
    this.questionErrors = const {},
    this.busyQuestionId,
    this.confirmed = false,
    this.consentRequired,
    this.consentGrantedFor,
    this.consentQuantity,
    this.consentBusy = false,
    this.consentAcknowledged = false,
    this.consentError,
    this.requiredInputs,
    this.blockingUnknownDispatchIds = const [],
  });

  static const initial = Stage4DevelopmentState();

  /// The workspace assessment this state belongs to, so [bind] can tell a
  /// re-render from a different assessment.
  final String? marketplaceAssessmentId;

  /// The M2 identities this state was built for. Null until the binding has
  /// resolved.
  final Stage4DevelopmentArgs? binding;

  /// True only while the *initial* read is in flight.
  ///
  /// The panel and the rail render skeletons while this is set, so it must not
  /// be raised for a targeted re-read: doing that replaced verified objectives,
  /// questions and the confirmed pool with a skeleton every time a decision was
  /// saved.
  final bool loading;

  /// True while a targeted re-read is in flight over content already on screen.
  ///
  /// The previous payload stays rendered; this only drives a quiet "refreshing"
  /// note, so a refresh never looks like the page losing what it knew.
  final bool refreshing;

  /// A page-level read failure. Distinct from an empty objective set, which is a
  /// real answer.
  final String? error;

  final Stage4ObjectiveSet objectives;

  /// Objectives ticked for this batch. Unticking a permanent objective removes it
  /// from *this batch*; it stays in the research scope, which the rail states
  /// from the server's own counts.
  final Set<String> selectedObjectiveIds;

  /// The number of new questions the owner asked for.
  final int quantity;

  final bool generating;

  /// The last batch that ran, or null before the first one.
  final QgBatchResult? batch;

  /// The campaign report: requested, persisted, remaining, rounds, yield and
  /// failure categories, all as the server stated them. Survives a reload
  /// because the status read returns the same shape.
  final QgRecoveryReport? recovery;

  /// The one execution that may currently claim "Processing". A terminal
  /// status read clears this while leaving the campaign report in place.
  final Stage4ActiveExecution? activeExecution;

  /// The campaign report superseded by a manual retry. It is kept so the
  /// original rounds stay truthful and a separately accounted retry is shown
  /// as its own scope rather than silently merged into the first campaign.
  final QgRecoveryReport? priorRecovery;
  final String? priorCampaignId;

  /// The backend's cumulative account across every campaign in this scope.
  ///
  /// When present, this — not a single campaign report and not a locally added
  /// sum — is the authority for requested/saved/outstanding and retry scope.
  final QgGenerationScope? generationScope;

  /// The server's last execution status token (`NOT_STARTED`, `GENERATING`,
  /// `UNKNOWN`, `COMPLETED`, `COMPLETED_WITH_ERRORS`, …), or a local read
  /// failure token. Kept separate from flags so a failed read cannot be shown
  /// as processing.
  final String? executionStatus;

  /// The sentence under the Generate control, reporting what came back.
  final String? generationMessage;

  /// True when that sentence reports a refusal rather than a result.
  final bool generationFailed;

  final List<Stage4Question> questions;

  /// True once the candidate read succeeded. Without it a count of zero would
  /// claim "nothing was generated" about a list that was never read.
  final bool questionsRead;

  final String? questionsError;

  /// Questions ticked for use.
  final Set<String> selectedQuestionIds;

  final bool confirming;

  /// One line per question whose confirmation was attempted, in the server's own
  /// words. Kept as a list rather than a boolean because a batch can partially
  /// succeed and each refusal names a different act.
  final List<String> confirmLines;

  final Map<String, String> questionErrors;

  /// The question whose own request is in flight, so one card's spinner cannot
  /// read as every card being busy.
  final String? busyQuestionId;

  /// True once every ticked question is held by the confirmed-pool readback.
  final bool confirmed;

  /// The exact, read-only execution disclosure for the pending generation.
  ///
  /// Non-null only while the owner still has to decide. Nothing is granted
  /// from this state: the owner must read it and press the grant control.
  final Map<String, dynamic>? consentRequired;

  /// The manifest hash the owner explicitly granted, if any. A change in the
  /// request produces a different hash and therefore a fresh decision.
  final String? consentGrantedFor;

  /// The exact number of questions this disclosure may create.
  ///
  /// Kept outside the manifest because the manifest hash is byte-bound and
  /// must not be edited. A retry whose eligible scope is smaller than the
  /// shortfall shows this number instead of the original missing count.
  final int? consentQuantity;

  final bool consentBusy;

  /// The owner's explicit acknowledgement on the disclosure panel.
  final bool consentAcknowledged;

  final String? consentError;
  final Map<String, dynamic>? requiredInputs;

  /// Dispatches whose provider outcome was never confirmed, as named by the
  /// server (`blocking_unknown_authorization_ids`).
  ///
  /// These are the only ids an acknowledgement may name, and they are the only
  /// reason the workflow can be held with nothing left to retry: a timed-out
  /// dispatch may or may not have been billed, so its output cannot be claimed
  /// and its consumed authority cannot be refunded. Non-empty means the owner
  /// must decide, explicitly, to abandon them before generation can continue.
  final List<String> blockingUnknownDispatchIds;

  bool get hasBlockingUnknownDispatches => blockingUnknownDispatchIds.isNotEmpty;

  bool get hasBatch => batch != null;

  /// One state for the status chip and the primary action to share.
  ///
  /// A failed or unreadable status read never resolves to `processing`: no
  /// request is dispatched from this getter, and the previous campaign report
  /// is still available for review.
  Stage4ExecutionState get executionState {
    if (consentBusy) return Stage4ExecutionState.preparing;
    if (consentRequired != null) return Stage4ExecutionState.awaitingConsent;
    if (generating) return Stage4ExecutionState.processing;
    switch (executionStatus) {
      case 'VALIDATING':
        return Stage4ExecutionState.validating;
      case 'SAVING':
        return Stage4ExecutionState.saving;
      case 'GENERATING':
      case 'RUNNING':
        return Stage4ExecutionState.processing;
      case 'UNKNOWN':
        return Stage4ExecutionState.unknown;
      case 'STATUS_READ_FAILED':
        return Stage4ExecutionState.unavailable;
      case 'COMPLETED':
        return (questionsRead && questions.isNotEmpty) ||
                (generationScope?.persistedUnique ?? 0) > 0
            ? Stage4ExecutionState.completed
            : Stage4ExecutionState.notStarted;
      case 'COMPLETED_WITH_ERRORS':
      case 'ACKNOWLEDGED_UNAVAILABLE_OUTPUTS':
        if ((generationScope?.eligible ?? 0) > 0) {
          return Stage4ExecutionState.actionRequired;
        }
        // A deployment with no campaign artifacts reports neither a scope nor a
        // recovery report, only the reservation and persisted counts. The
        // shortfall is then the campaign receipt's own number. Reporting it as
        // `failed` would be a terminal claim about a campaign that did persist
        // questions and still has work the owner can act on.
        final shortfall =
            (batch?.shortfall ?? 0) > 0 ||
            (recovery?.remaining ?? 0) > 0 ||
            (generationScope?.outstanding ?? 0) > 0;
        return shortfall
            ? Stage4ExecutionState.actionRequired
            : Stage4ExecutionState.failed;
      case 'NOT_STARTED':
        return Stage4ExecutionState.notStarted;
      // CP11: the attempt stopped after the authorization was issued and before
      // it was reserved. Nothing was sent and no budget was spent, so the
      // authorization is still spendable and a retry reuses it. This is an
      // action the owner can take, not an unknown outcome and not a failure.
      case 'INTERRUPTED_BEFORE_DISPATCH':
        return Stage4ExecutionState.actionRequired;
      // Tracking stopped without a terminal verdict. This is recoverable by
      // reading the server again, so it is "action required", not "failed":
      // calling it failed would claim the generation itself failed, which the
      // evidence does not support.
      case 'RECONCILIATION_REQUIRED':
        return Stage4ExecutionState.actionRequired;
      // These did fail, and each names its own stage.
      case 'DISPATCH_FAILED':
      case 'PREVIEW_FAILED':
      case 'RETRY_SCOPE_REFUSED':
      case 'RECOVERY_REFUSED':
        return Stage4ExecutionState.failed;
    }
    if (generationFailed) return Stage4ExecutionState.failed;
    if ((generationScope?.outstanding ?? 0) > 0 ||
        (recovery?.remaining ?? 0) > 0) {
      return Stage4ExecutionState.actionRequired;
    }
    if (questionsRead && questions.isNotEmpty) {
      return Stage4ExecutionState.completed;
    }
    return Stage4ExecutionState.notStarted;
  }

  List<Stage4Question> get selectedQuestions => [
    for (final question in questions)
      if (selectedQuestionIds.contains(question.candidateId)) question,
  ];

  /// Questions that may be ticked. A candidate already approved and selected is
  /// still listed, but ticking it again would ask the server to repeat an act it
  /// has already recorded.
  List<Stage4Question> get selectableQuestions => [
    for (final question in questions)
      if (question.eligibleForSelection) question,
  ];

  /// True when every ticked question carries a recorded intended answer, which
  /// the server requires before it will record an approval.
  bool get selectionReady =>
      selectedQuestions.every((question) => question.hasIntendedAnswer);

  /// The first ticked question with no intended answer, so the page can name it
  /// instead of saying "some question is incomplete".
  Stage4Question? get firstQuestionWithoutIntention {
    for (final question in selectedQuestions) {
      if (!question.hasIntendedAnswer) return question;
    }
    return null;
  }

  /// The single, exact reason Confirm is currently unavailable.
  ///
  /// A disabled control with no reason reads as a broken button. There are
  /// three distinct gates and each names a different next act; report the one
  /// that actually applies rather than a generic hint.
  String get confirmBlockReason {
    if (confirming) return 'A confirmation pass is already running.';
    final overMaximum =
        selectedQuestionIds.length - kStage4ConfirmedQuestionnaireMaximum;
    if (overMaximum > 0) {
      return '${selectedQuestionIds.length} questions are selected, but the '
          'confirmed questionnaire maximum is '
          '$kStage4ConfirmedQuestionnaireMaximum. Deselect $overMaximum before '
          'confirming; required measurements will not be dropped automatically.';
    }
    if (selectedQuestionIds.isEmpty) {
      return 'No question is ticked. Tick the questions you want in the '
          'confirmed pool before confirming.';
    }
    final incomplete = firstQuestionWithoutIntention;
    if (incomplete != null) {
      return 'Question ${incomplete.candidateId} has no intended answer. Open '
          'its response options and choose the expected response — the server '
          'refuses a selection with no intention.';
    }
    return '';
  }

  Stage4DevelopmentState copyWith({
    String? marketplaceAssessmentId,
    Stage4DevelopmentArgs? binding,
    bool? loading,
    bool? refreshing,
    String? error,
    bool clearError = false,
    Stage4ObjectiveSet? objectives,
    Set<String>? selectedObjectiveIds,
    int? quantity,
    bool? generating,
    QgBatchResult? batch,
    QgRecoveryReport? recovery,
    Stage4ActiveExecution? activeExecution,
    bool clearActiveExecution = false,
    QgRecoveryReport? priorRecovery,
    bool clearPriorRecovery = false,
    String? priorCampaignId,
    bool clearPriorCampaignId = false,
    QgGenerationScope? generationScope,
    bool clearGenerationScope = false,
    String? executionStatus,
    bool clearExecutionStatus = false,
    String? generationMessage,
    bool clearGenerationMessage = false,
    bool clearBatch = false,
    bool clearRecovery = false,
    bool? generationFailed,
    List<Stage4Question>? questions,
    bool? questionsRead,
    String? questionsError,
    bool clearQuestionsError = false,
    Set<String>? selectedQuestionIds,
    bool? confirming,
    List<String>? confirmLines,
    Map<String, String>? questionErrors,
    String? busyQuestionId,
    bool clearBusyQuestion = false,
    bool? confirmed,
    Map<String, dynamic>? consentRequired,
    bool clearConsentRequired = false,
    String? consentGrantedFor,
    bool clearConsentGrantedFor = false,
    int? consentQuantity,
    bool clearConsentQuantity = false,
    bool? consentBusy,
    bool? consentAcknowledged,
    String? consentError,
    Map<String, dynamic>? requiredInputs,
    bool clearConsentError = false,
    List<String>? blockingUnknownDispatchIds,
  }) => Stage4DevelopmentState(
    marketplaceAssessmentId:
        marketplaceAssessmentId ?? this.marketplaceAssessmentId,
    binding: binding ?? this.binding,
    loading: loading ?? this.loading,
    refreshing: refreshing ?? this.refreshing,
    error: clearError ? null : (error ?? this.error),
    objectives: objectives ?? this.objectives,
    selectedObjectiveIds: selectedObjectiveIds ?? this.selectedObjectiveIds,
    quantity: quantity ?? this.quantity,
    generating: generating ?? this.generating,
    batch: clearBatch ? null : (batch ?? this.batch),
    recovery: clearRecovery ? null : (recovery ?? this.recovery),
    activeExecution: clearActiveExecution
        ? null
        : (activeExecution ?? this.activeExecution),
    priorRecovery: clearPriorRecovery
        ? null
        : (priorRecovery ?? this.priorRecovery),
    priorCampaignId: clearPriorCampaignId
        ? null
        : (priorCampaignId ?? this.priorCampaignId),
    generationScope: clearGenerationScope
        ? null
        : (generationScope ?? this.generationScope),
    executionStatus: clearExecutionStatus
        ? null
        : (executionStatus ?? this.executionStatus),
    generationMessage: clearGenerationMessage
        ? null
        : (generationMessage ?? this.generationMessage),
    generationFailed: generationFailed ?? this.generationFailed,
    questions: questions ?? this.questions,
    questionsRead: questionsRead ?? this.questionsRead,
    questionsError: clearQuestionsError
        ? null
        : (questionsError ?? this.questionsError),
    selectedQuestionIds: selectedQuestionIds ?? this.selectedQuestionIds,
    confirming: confirming ?? this.confirming,
    confirmLines: confirmLines ?? this.confirmLines,
    questionErrors: questionErrors ?? this.questionErrors,
    busyQuestionId: clearBusyQuestion
        ? null
        : (busyQuestionId ?? this.busyQuestionId),
    confirmed: confirmed ?? this.confirmed,
    consentRequired: clearConsentRequired
        ? null
        : (consentRequired ?? this.consentRequired),
    consentGrantedFor: clearConsentGrantedFor
        ? null
        : (consentGrantedFor ?? this.consentGrantedFor),
    consentQuantity: clearConsentQuantity
        ? null
        : (consentQuantity ?? this.consentQuantity),
    consentBusy: consentBusy ?? this.consentBusy,
    consentAcknowledged: consentAcknowledged ?? this.consentAcknowledged,
    requiredInputs: requiredInputs ?? this.requiredInputs,
    consentError: clearConsentError
        ? null
        : (consentError ?? this.consentError),
    blockingUnknownDispatchIds:
        blockingUnknownDispatchIds ?? this.blockingUnknownDispatchIds,
  );
}

/// The state published when execution tracking stops without a terminal verdict.
///
/// Pure, so the transition is testable without waiting out a poll budget. This
/// is the one place "we stopped watching" becomes a state, and it is what keeps
/// the spinner from outliving the watcher that was supposed to clear it. It is
/// `actionRequired`, not `failed`: nothing here is evidence that the generation
/// itself failed, only that this page is no longer watching it.
Stage4DevelopmentState trackingStoppedState(
  Stage4DevelopmentState current, {
  String? message,
}) => current.copyWith(
  generating: false,
  clearActiveExecution: true,
  executionStatus: 'RECONCILIATION_REQUIRED',
  generationFailed: false,
  generationMessage:
      message ??
      'Execution tracking stopped before the backend reported a terminal '
          'status. Refresh to reconcile it against the saved questions; no '
          'repeat request was sent.',
);

/// The state published when the dispatch transport throws.
///
/// The flag release itself is structural (`finally` in the dispatcher); this is
/// only the state the owner sees, so the page never sits on a spinner after a
/// transport failure.
Stage4DevelopmentState dispatchFailedState(
  Stage4DevelopmentState current,
  Object error,
) => current.copyWith(
  generating: false,
  clearActiveExecution: true,
  generationFailed: true,
  executionStatus: 'DISPATCH_FAILED',
  generationMessage:
      'The generation request did not complete: $error. Reconcile before '
      'requesting again; no repeat request was sent.',
);

/// The one place Stage 4's state changes.
class Stage4DevelopmentNotifier extends Notifier<Stage4DevelopmentState> {
  bool _progressReadBusy = false;
  bool _dispatchInFlight = false;
  String? _previousCampaign;
  Stage4DevelopmentArgs? _consentBinding;
  List<String> _consentObjectives = const [];
  int _consentQuantity = 0;
  String? _consentRequestId;

  /// The exact server-derived scope behind a retry. Carried unchanged through
  /// preview → consent → dispatch so the granted descriptor is the one spent.
  String? _consentRecoveryOfCampaignId;
  Map<String, int>? _consentQuestionCounts;
  Map<String, List<String>>? _consentRequestPurposes;

  /// The dispatches this consent is being prepared to abandon, if any.
  ///
  /// Carried from the abandonment decision through the disclosure to the grant,
  /// so the exact ids the owner saw are the exact ids the consent block records.
  /// Cleared as soon as the decision is no longer being prepared.
  List<String>? _recoveryAcknowledgementIds;
  Stage4ExecutionKind? _pendingExecutionKind;
  int _pollEpoch = 0;

  /// Revisions this notifier has already refreshed after its own write.
  ///
  /// The component's change-sync listener would otherwise re-read the same
  /// candidate list the write handler just re-read. The revision is consumed
  /// once; every later write still schedules its own refresh.
  final Map<String, int> _handledChangeRevisions = {};

  bool consumeHandledAssessmentChange(String assessmentId) {
    final handled = _handledChangeRevisions[assessmentId] ?? 0;
    if (handled <= 0) return false;
    _handledChangeRevisions.remove(assessmentId);
    return handled >= AssessmentChangeBus.instance.revisionOf(assessmentId);
  }

  /// Re-reads only the question list and the counts derived from it.
  ///
  /// Returns the authoritative candidates so a caller can report the outcome of
  /// an operation without issuing a second candidate request. Concurrent calls
  /// collapse onto the one in flight; a failed read keeps the existing cards
  /// and their locally entered intentions visible and offers Retry in the UI.
  Future<List<QgCandidate>?> refreshQuestions() async {
    final args = state.binding;
    if (args == null || _progressReadBusy) return null;
    final epoch = _pollEpoch;
    _progressReadBusy = true;
    if (!state.loading) {
      state = state.copyWith(refreshing: true);
    }
    try {
      final result = await _ports.stageFourFive.candidates(
        assessmentId: args.assessmentId,
      );
      if (!ref.mounted || state.binding != args || epoch != _pollEpoch) {
        return null;
      }
      if (!result.ok) {
        final preserved = _project(
          state.questions.map((q) => q.candidate).toList(),
        );
        state = state.copyWith(
          questions: [
            for (final question in preserved)
              Stage4Question(
                candidate: question.candidate,
                objectiveId: question.objectiveId,
                eligibleForSelection: false,
                blockedReason:
                    'Saved eligibility could not be verified. Retry the refresh before changing the selection.',
                intentionOverride: question.intendedAnswer,
              ),
          ],
          questionsError:
              'Saved questions may be out of date. ${result.failure?.message ?? 'Read failed.'}',
        );
        return null;
      }
      final byId = {
        for (final candidate in result.value!) candidate.candidateId: candidate,
      };
      final candidates = byId.values.toList();
      final previouslyVisible = state.questions
          .map((q) => q.candidateId)
          .toSet();
      final availableIds = byId.keys.toSet();
      state = state.copyWith(
        questions: _project(candidates),
        questionsRead: true,
        clearQuestionsError: true,
        objectives: Stage4ObjectiveSet(
          objectives: [
            for (final objective in state.objectives.objectives)
              objective.copyWith(
                existingQuestions: candidates
                    .where((c) => c.objectiveId == objective.objectiveId)
                    .length,
              ),
          ],
          permanentCount: state.objectives.permanentCount,
          approvedAdditionalCount: state.objectives.approvedAdditionalCount,
          heldCount: state.objectives.heldCount,
        ),
        // Drop ids the authoritative list no longer contains; keep a local
        // deselection for a candidate that is still present, and hydrate only
        // newly visible selections from the server.
        selectedQuestionIds: {
          for (final id in state.selectedQuestionIds)
            if (availableIds.contains(id)) id,
          for (final candidate in candidates)
            if (candidate.selectionActive &&
                !previouslyVisible.contains(candidate.candidateId))
              candidate.candidateId,
        },
      );
      return candidates;
    } finally {
      _progressReadBusy = false;
      if (ref.mounted) state = state.copyWith(refreshing: false);
    }
  }

  /// Watches one dispatch until the backend reports a terminal status.
  ///
  /// Two rules make this safe. First, a superseded watcher must never touch
  /// state: the epoch check is repeated after every await, so a late response
  /// from an older campaign cannot overwrite a newer execution. Second, no exit
  /// path may leave the processing claim behind. The previous version returned
  /// silently once the loop budget ran out, which left `generating` true with
  /// no watcher left alive to clear it — a spinner that could never stop.
  void _watchProgress(Stage4DevelopmentArgs args) {
    final epoch = ++_pollEpoch;
    bool superseded() =>
        !ref.mounted || state.binding != args || epoch != _pollEpoch;
    unawaited(() async {
      try {
        for (var i = 0; i < 40; i++) {
          await Future<void>.delayed(const Duration(seconds: 3));
          if (superseded()) return;
          await refreshQuestions();
          if (superseded()) return;
          // The epoch guards the response, not just the caller. A status read
          // that was already in flight when a retry finished must not publish a
          // pre-terminal report over the newer one.
          await _reconcileGeneration(args, epoch: epoch);
          if (superseded()) return;
          if (!state.generating) return;
        }
        // The budget is spent and the backend still reports activity. Ask once
        // more with the final state published, then stop claiming to work: a
        // poll that ran out is a reconciliation problem for the owner, not an
        // operation this page is performing.
        await _reconcileGeneration(args, epoch: epoch);
        if (superseded()) return;
        if (!state.generating) return;
        state = trackingStoppedState(
          state,
          message:
              'The execution is still running after two minutes of checks. '
              'Refresh to reconcile it against the saved questions; nothing '
              'was cancelled and no repeat request was sent.',
        );
      } finally {
        // Every other exit path lands here. It must not run for a superseded
        // watcher, because the newer execution owns the state.
        if (!superseded() && state.generating) {
          state = trackingStoppedState(state);
        }
      }
    }());
  }

  final Map<String, List<String>> _intentionOverrides = {};
  Stage4DevelopmentPorts get _ports => ref.read(stage4DevelopmentPortsProvider);

  @override
  Stage4DevelopmentState build() => Stage4DevelopmentState.initial;

  /// Announces a *persisted* Stage 4 write to the workspace's change bus.
  ///
  /// The notifier's own state is not progress: the workspace stepper reads the
  /// assessment record the backend derives from those persisted rows. Without
  /// this signal a confirmation finishes in Riverpod and the shared indicator
  /// stays on its old class until the page is reloaded. The bus carries no
  /// completion claim — the workspace re-reads the server, so a refused write
  /// never paints a blue step.
  void _announcePersistedChange(String reason) {
    final marketplaceId = state.marketplaceAssessmentId;
    if (marketplaceId == null || marketplaceId.isEmpty) return;
    final revision = AssessmentChangeBus.instance.notify(
      marketplaceId,
      reason: reason,
    );
    // This notifier re-reads the candidate list as part of the write. Mark the
    // revision so the mounted Stage 4 listener does not issue the same read a
    // second time; other listeners (the workspace stepper) still see it.
    _handledChangeRevisions[marketplaceId] = revision;
  }

  /// Binds to one marketplace assessment and reads its objective set.
  ///
  /// Idempotent for the same assessment: calling it twice would otherwise
  /// re-issue every eligibility read on every rebuild. A *different* assessment
  /// resets everything, because carrying a selection across assessments would
  /// let a request name an objective the new assessment does not have.
  Future<void> bind(
    String marketplaceAssessmentId, {
    bool refresh = false,
  }) async {
    if (state.marketplaceAssessmentId == marketplaceAssessmentId &&
        (state.loading ||
            state.binding != null ||
            state.objectives.objectives.isNotEmpty)) {
      if (refresh && state.binding != null) {
        try {
          final refreshed = await _ports.binding.resolve(
            marketplaceAssessmentId,
          );
          if (!ref.mounted ||
              state.marketplaceAssessmentId != marketplaceAssessmentId) {
            return;
          }
          if (refreshed != null) {
            state = state.copyWith(binding: refreshed);
            await load();
          } else {
            state = state.copyWith(
              error:
                  'The current confirmed context could not be refreshed. Refresh before generating.',
            );
          }
        } catch (error) {
          if (ref.mounted &&
              state.marketplaceAssessmentId == marketplaceAssessmentId) {
            state = state.copyWith(
              error: 'Research objectives could not be refreshed: $error',
            );
          }
        }
      }
      return;
    }
    ++_pollEpoch;
    _previousCampaign = null;
    _pendingExecutionKind = null;
    state = Stage4DevelopmentState.initial.copyWith(
      marketplaceAssessmentId: marketplaceAssessmentId,
      loading: true,
    );
    Stage4DevelopmentArgs? args;
    String? failure;
    try {
      args = await _ports.binding.resolve(marketplaceAssessmentId);
    } catch (error) {
      failure = 'The assessment binding could not be read: $error';
    }
    if (!ref.mounted ||
        state.marketplaceAssessmentId != marketplaceAssessmentId) {
      return;
    }
    if (args == null) {
      // Missing declarations may invalidate the confirmation itself. Still show
      // authoritative required-input guidance without opening generation.
      if (_ports.stageFourFive is StageFourFiveApi) {
        try {
          final linked = await AppLocator.m2.linkForMarketplace(
            marketplaceAssessmentId,
          );
          final id = linked?['m2_assessment_id'];
          if (id is String && id.isNotEmpty) {
            final inputs =
                await (_ports.stageFourFive as Stage4RequiredInputsPort)
                    .requiredInputs(id);
            if (!ref.mounted ||
                state.marketplaceAssessmentId != marketplaceAssessmentId) {
              return;
            }
            state = state.copyWith(
              requiredInputs: inputs.ok
                  ? inputs.value!
                  : {
                      'verified': false,
                      'message': 'Required inputs could not be verified.',
                    },
            );
          }
        } catch (_) {
          if (!ref.mounted ||
              state.marketplaceAssessmentId != marketplaceAssessmentId) {
            return;
          }
          state = state.copyWith(
            requiredInputs: {
              'verified': false,
              'message': 'Required inputs could not be verified.',
            },
          );
        }
      }
      state = state.copyWith(
        loading: false,
        refreshing: false,
        error:
            failure ??
            'This assessment has no current confirmed business context, so there '
                'is no approved objective to develop a question from. Confirm '
                'the declaration at Stage 2 and approve an objective at Stage 3.',
      );
      return;
    }
    state = state.copyWith(binding: args);
    await load();
  }

  /// Reads the objective set, the existing questions, and the per-objective
  /// eligibility reports.
  Future<void> load() async {
    if (_objectiveLoadBusy) {
      _objectiveLoadQueued = true;
      return;
    }
    _objectiveLoadBusy = true;
    try {
      do {
        _objectiveLoadQueued = false;
        await _loadObjectives();
      } while (_objectiveLoadQueued && ref.mounted);
    } finally {
      _objectiveLoadBusy = false;
    }
  }

  bool _objectiveLoadBusy = false;
  bool _objectiveLoadQueued = false;

  Future<void> _loadObjectives() async {
    final args = state.binding;
    if (args == null) return;
    // Only the *initial* read replaces the page with skeletons. A targeted
    // re-read keeps the objectives, questions and pool that are already
    // verified on screen and just marks itself as refreshing.
    final firstRead = state.objectives.objectives.isEmpty;
    state = state.copyWith(
      loading: firstRead,
      refreshing: !firstRead,
      clearError: true,
      clearQuestionsError: true,
    );

    // The legacy objective-proposal readback is *optional* since the Stage 3
    // redesign, and it must stay optional.
    //
    // It is a BDJ artefact: it exists only where the objective output arm is
    // selected and a governed pass has actually run. The objective set Stage 4
    // renders comes from the canonical registry read below, which needs neither
    // BDJ execution nor BDJ contract selection. Treating this read as a
    // precondition turned a disabled generation arm into an unusable Stage 4 —
    // the page showed "The research objectives could not be read" on an
    // assessment whose six permanent objectives were available all along.
    //
    // So a failure here is recorded and stepped over, never returned from. The
    // only thing that can make the objective set unreadable is the canonical
    // read failing, or -- for a transport that has no canonical read -- this
    // read failing, which is handled below.
    // The production transport has a canonical objective read, so the legacy
    // BDJ endpoint is NOT called at all on the live Stage 4 path. It survives
    // only for transports that have no canonical read (recorded fixtures and a
    // genuine legacy readback), where its failure is still the page's failure.
    final transport = _ports.stageFourFive;
    final hasCanonical = transport is StageFourFiveApi;
    ApiResult<BdjObjectiveProposalList>? legacy;
    if (!hasCanonical) {
      legacy = await _ports.proposals.list(
        assessmentId: args.assessmentId,
        expectedRevision: args.expectedRevision,
        contextId: args.contextId,
      );
      if (!ref.mounted || state.binding != args) return;
    }
    final proposals = legacy?.ok == true
        ? legacy!.value!.proposals
        : const <BdjObjectiveProposal>[];
    final capacity = legacy?.ok == true
        ? legacy!.value!.capacity
        : BdjObjectiveCapacity.unknown;

    // The candidate read and the per-objective eligibility reads are
    // independent of each other, so they run together. A waterfall here is what
    // previously left this surface reading for the better part of a minute on a
    // six-objective assessment, which reads as a hang rather than as a load.
    final inputPort = _ports.stageFourFive;
    final requiredFuture = inputPort is Stage4RequiredInputsPort
        ? (inputPort as Stage4RequiredInputsPort).requiredInputs(
            args.assessmentId,
          )
        : Future<ApiResult<Map<String, dynamic>>>.value(
            const ApiResult.error(
              AssessmentFailure(
                message: 'Required inputs could not be verified.',
              ),
            ),
          );
    final candidatesFuture = _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    // Eligibility is asked per *proposal*, addressed by the `proposal:<uuid>`
    // identity the route resolves to the objective it derives. Asking by bare
    // objective code would answer a different question — the legacy admission-
    // bound report — and its refusals would be read as this objective's.
    final eligibilityFuture = Future.wait([
      for (final proposal in proposals)
        _ports.stageFourFive
            .eligibility(
              assessmentId: args.assessmentId,
              objectiveId: 'proposal:${proposal.proposalId}',
            )
            .then<MapEntry<String, QgEligibility>?>((result) {
              final report = result.value;
              return report == null
                  ? null
                  : MapEntry(proposal.proposalId, report);
            })
            .catchError((Object _) => null),
    ]);

    final candidatesResult = await candidatesFuture;
    final requiredResult = await requiredFuture;
    if (!ref.mounted || state.binding != args) return;
    state = state.copyWith(
      requiredInputs: requiredResult.ok
          ? requiredResult.value!
          : {
              'verified': false,
              'message':
                  requiredResult.failure?.message ??
                  'Required inputs could not be verified.',
            },
    );
    final eligibilityEntries = await eligibilityFuture;
    if (!ref.mounted || state.binding != args) return;

    final eligibilityByProposal = <String, QgEligibility>{
      for (final entry in eligibilityEntries)
        if (entry != null) entry.key: entry.value,
    };

    final candidates = candidatesResult.ok
        ? candidatesResult.value!
        : state.questions.map((q) => q.candidate).toList();
    final counts = <String, int>{};
    for (final candidate in candidates) {
      if (candidate.objectiveId.isEmpty) continue;
      counts[candidate.objectiveId] = (counts[candidate.objectiveId] ?? 0) + 1;
    }

    var set = buildStage4ObjectiveSet(
      proposals: proposals,
      eligibilityByProposal: eligibilityByProposal,
      capacity: capacity,
      candidatesByObjective: counts,
      candidatesRead: candidatesResult.ok,
    );

    if (!hasCanonical && legacy?.ok != true) {
      // No canonical read on this transport, so the legacy readback is the only
      // source the page has. Its failure is then the page's failure, and the
      // message is the one it produced rather than a generic substitute.
      state = state.copyWith(
        loading: false,
        refreshing: false,
        error:
            legacy?.failure?.message ??
            'The research objectives could not be read for this assessment.',
      );
      return;
    }
    if (hasCanonical) {
      final canonical = await transport.canonicalObjectives(
        assessmentId: args.assessmentId,
        confirmationId: args.confirmationId,
        contextId: args.contextId,
      );
      if (!ref.mounted || state.binding != args) return;
      if (!canonical.ok) {
        state = state.copyWith(
          loading: false,
          refreshing: false,
          error:
              canonical.failure?.message ?? 'Canonical objective read failed.',
        );
        return;
      }
      final canonicalRows = [
        for (final row in canonical.value!)
          Stage4Objective(
            objectiveId: '${row['objective_id']}',
            label: '${row['name']}',
            description: '${row['construct']}',
            scope: '${row['objective_id']}'.startsWith('O')
                ? Stage4ObjectiveScope.permanent
                : Stage4ObjectiveScope.additional,
            approved: row['approved'] == true,
            generatable:
                row['eligible'] == true && row['execution_ready'] != false,
            measurementReady: row['measurement_ready'] == true,
            // Two purposes, two verdicts. `validation_ready` is authoritative
            // when present; the older `measurement_ready` is the same value and
            // is kept as the fallback so an un-updated server still reads
            // correctly. Exploration is never inferred locally.
            validationReady:
                row['validation_ready'] == true ||
                row['measurement_ready'] == true,
            explorationReady: row['exploration_ready'] == true,
            measurementIntents: [
              for (final intent
                  in (row['measurement_intents'] as List? ?? const []))
                Map<String, dynamic>.from(intent as Map),
            ],
            validationHoldReason: '${row['validation_hold_reason'] ?? ''}',
            existingQuestions: counts['${row['objective_id']}'] ?? 0,
            eligibilityRead: true,
            holdReason: row['execution_ready'] == false
                ? '${row['execution_hold_reason'] ?? 'Execution authorization is unavailable.'}'
                : row['eligible'] == true
                ? ''
                : '${row['hold_reason'] ?? 'Current objective authorization, revalidation or measurement readiness is required.'}',
          ),
      ];
      set = Stage4ObjectiveSet(
        objectives: canonicalRows,
        permanentCount: canonicalRows
            .where((o) => o.scope == Stage4ObjectiveScope.permanent)
            .length,
        approvedAdditionalCount: canonicalRows
            .where(
              (o) => o.scope == Stage4ObjectiveScope.additional && o.approved,
            )
            .length,
        heldCount: canonicalRows.where((o) => !o.generatable).length,
      );
    }

    // The tick list starts at "every objective that can actually be generated
    // for", which is what the owner means by opening the page. It is never
    // pre-ticked with an objective the server would refuse, because a tick that
    // cannot be honoured is a promise the page cannot keep.
    final preselected = {
      for (final objective in set.generatable) objective.objectiveId,
    };

    state = state.copyWith(
      loading: false,
      refreshing: false,
      objectives: set,
      selectedObjectiveIds: preselected,
      questions: _project(candidates),
      selectedQuestionIds: {
        ...state.selectedQuestionIds,
        for (final candidate in candidates)
          if (candidate.selectionActive) candidate.candidateId,
      },
      confirmed:
          candidates.any((c) => c.selectionActive) &&
          candidates
              .where((c) => c.selectionActive)
              .every((c) => c.selectionConfirmed),
      questionsRead: candidatesResult.ok || state.questionsRead,
      questionsError: candidatesResult.ok
          ? null
          : candidatesResult.failure?.message ??
                'The generated questions could not be read.',
      clearQuestionsError: candidatesResult.ok,
    );
    if (await _reconcileGeneration(args)) _watchProgress(args);
  }

  /// Reconcile persisted execution receipts; never dispatch or renew consent.
  Future<bool> _reconcileGeneration(
    Stage4DevelopmentArgs args, {
    bool refresh = false,
    int? epoch,
  }) async {
    final transport = _ports.generation;
    if (transport is! QgExecutionStatusPort) return false;
    final result = await (transport as QgExecutionStatusPort).generationStatus(
      assessmentId: args.assessmentId,
      confirmationId: args.confirmationId,
      contextId: args.contextId,
    );
    // A late response belongs to an old poll epoch. Ignore it completely:
    // publishing even its "generating" flag would undo a terminal retry read.
    if (epoch != null && epoch != _pollEpoch) return false;
    if (!ref.mounted || state.binding != args) return true;
    if (!result.ok) {
      if (_dispatchInFlight) {
        // The dispatch is still running. A failed status read is not evidence
        // that it stopped, and the dispatch's own completion publishes the
        // outcome. Leave the claim in place and say the check failed, so a
        // transient 500 cannot make a live request look abandoned.
        state = state.copyWith(
          generationMessage:
              'Execution status could not be read'
              '${result.failure?.code == null ? '.' : ': ${result.failure!.code}.'} '
              'The request is still in flight; its own result will be reported.',
        );
        return true;
      }
      // A status read that failed is not evidence of a running campaign.
      // Clear the processing claim, keep the last server report untouched and
      // require an explicit refresh/reconciliation before any new request.
      state = state.copyWith(
        generating: false,
        clearActiveExecution: true,
        generationFailed: true,
        executionStatus: 'STATUS_READ_FAILED',
        generationMessage:
            'Execution status could not be read'
            '${result.failure?.code == null ? '.' : ': ${result.failure!.code}.'} '
            'The previous campaign report is preserved. Refresh to reconcile '
            'before generating again; nothing was dispatched.',
      );
      return false;
    }
    final data = result.value!;
    final campaignId = data['campaign_id'] as String?;
    if (_dispatchInFlight &&
        (campaignId == null || campaignId == _previousCampaign)) {
      return true;
    }
    // While a newly authorized execution is being tracked, a status read for
    // the superseded campaign is history, not progress. It must not replace the
    // current execution's activity or its rounds.
    if (state.activeExecution != null &&
        _previousCampaign != null &&
        campaignId == _previousCampaign) {
      return true;
    }
    final unresolved = data['unresolved'] == true;
    final accounting = Map<String, dynamic>.from(
      data['accounting'] as Map? ?? {},
    );
    // Durable evidence that a governed execution was authorized. `accounting`
    // above is the *campaign* receipt and carries no reservation counts, so it
    // cannot answer "was this ever authorized". These two can:
    // `reserved_attempts` counts the authorizations issued for this
    // assessment/confirmation/context, and `dispatch_accounting` counts how many
    // of them reached the provider.
    final dispatchAccounting = Map<String, dynamic>.from(
      data['dispatch_accounting'] as Map? ?? {},
    );
    final authorizedExecutions =
        (data['reserved_attempts'] as num?)?.toInt() ?? 0;
    final attemptedDispatches =
        (dispatchAccounting['confirmed_attempted_dispatches'] as num?)?.toInt() ??
        0;
    final rawScope = data['generation_scope'];
    final scope = QgGenerationScope.fromJson(
      rawScope is Map ? Map<String, dynamic>.from(rawScope) : null,
    );
    final campaignCount =
        (accounting['requested_count'] as num?)?.toInt() ??
        (data['reserved_attempts'] as num?)?.toInt() ??
        0;
    // The cumulative scope is the only count that survives a manual retry.
    // Without it, fall back to the campaign receipt this status read describes.
    // ``persisted_questions`` is a per-execution measurement: it sums only the
    // attempts the status receipt tracks, so an assessment whose questions were
    // saved across two campaigns reported 5 while actually holding 11. The
    // backend now reports the active-generation count separately, and that is
    // the number this surface must show.
    final saved =
        scope?.persistedUnique ??
        (data['active_question_count'] as num?)?.toInt() ??
        (accounting['persisted_count'] as num?)?.toInt() ??
        (data['persisted_questions'] as num?)?.toInt() ??
        0;
    // With no campaign plan the requested total is unknown, and a receipt's
    // reserved-attempt count can be smaller than the questions that actually
    // persisted. Flooring the denominator at ``saved`` stops the panel reading
    // "11 of 10 questions saved"; it invents no plan count, it only refuses a
    // total below what was demonstrably saved.
    final requestedFromScope = scope?.originalRequested;
    final count =
        requestedFromScope ?? (campaignCount < saved ? saved : campaignCount);
    final remaining = scope?.outstanding ?? (count - saved).clamp(0, count);
    // ``status`` is the backend's own verdict and the only thing that may claim
    // activity. ``unresolved`` is a different fact: work is outstanding and
    // needs attention. A dispatch whose outcome is unknown stays outstanding
    // forever until the owner decides, so treating ``unresolved`` as
    // "processing" is what rendered a terminal unknown outcome as a spinner
    // that never stops.
    final status = '${data['status'] ?? ''}';
    final running =
        status == 'GENERATING' ||
        status == 'RUNNING' ||
        status == 'VALIDATING' ||
        status == 'SAVING';
    final busy = running || _dispatchInFlight;
    if (count == 0 && !busy) {
      // Nothing has been requested yet. Publish that instead of returning
      // early: an early return left whatever the previous campaign claimed in
      // place, which is how a stale "processing" survived a zero-count read.
      state = state.copyWith(
        generating: false,
        clearActiveExecution: true,
        executionStatus: status.isEmpty ? 'NOT_STARTED' : status,
        generationScope: scope,
        recovery: QgRecoveryReport.fromJson(data),
      );
      return false;
    }
    // The status read returns the same report shape, so a reload shows the
    // rounds the campaign actually ran rather than an empty panel.
    final report = QgRecoveryReport.fromJson(data);
    var active = state.activeExecution;
    if (busy) {
      final current = report?.currentRound;
      active =
          active?.copyWith(campaignId: campaignId) ??
          Stage4ActiveExecution(
            kind: current != null && current.isRecovery
                ? Stage4ExecutionKind.automaticRecovery
                : Stage4ExecutionKind.initial,
            quantity: current?.requested ?? count,
            round: current?.round ?? 0,
            campaignId: campaignId,
          );
    }
    state = state.copyWith(
      generating: busy,
      // Only the active execution may claim "Processing"; once the status is
      // terminal that claim is withdrawn while the report and saved cards stay.
      activeExecution: active,
      clearActiveExecution: !busy,
      recovery: report,
      generationScope: scope,
      executionStatus: status,
      // The server names exactly which dispatches are still blocking. The
      // surface offers the abandonment decision from this list and nowhere
      // else, so it can never name an authorization the workflow does not own.
      blockingUnknownDispatchIds:
          (data['blocking_unknown_authorization_ids'] as List? ?? const [])
              .map((entry) => '$entry')
              .toList(growable: false),
      batch: QgBatchResult(
        contractVersion: 'generation-status/1',
        accounting: accounting,
        campaignId: data['campaign_id'] as String?,
        results: const [],
        requested: count,
        completed: (data['attempts'] as List? ?? [])
            .where((a) => a is Map && a['run_id'] != null)
            .length,
        refused: (data['attempts'] as List? ?? [])
            .where(
              (a) => a is Map && a['run_id'] != null && a['result'] != 'VALID',
            )
            .length,
        persisted: saved,
        combinedPrompt: false,
        questionsRequested: count,
        questionsReturned: saved,
        shortfall: remaining,
        objectivesAttempted: 0,
        // A status read is the only evidence that survives a reload. Reporting
        // `false` here made the completion checklist lose its authorization tick
        // the moment reconciliation ran — immediately after a successful grant —
        // so the owner was asked for the same consent again on the next action.
        dispatchesModel: authorizedExecutions > 0 || attemptedDispatches > 0,
      ),
      generationFailed:
          data['status'] == 'COMPLETED_WITH_ERRORS' ||
          data['status'] == 'STATUS_READ_FAILED',
      // `consentGrantedFor` is deliberately *not* cleared here. A status read
      // reports what an execution did; it is not evidence that the owner's grant
      // was revoked. Clearing it made the recorded grant vanish one poll after it
      // was given — the consent that appeared to withdraw itself.
      clearConsentQuantity: true,
      generationMessage: busy
          ? 'Checking the existing execution. No repeat request will be sent.'
          : unresolved
          ? '$saved of $count question${count == 1 ? '' : 's'} saved. '
                '$remaining still unresolved — this execution needs your '
                'decision before it can continue.'
          : '$saved new question${saved == 1 ? '' : 's'} saved. '
                '$remaining still unresolved across the original request.',
    );
    if (refresh) await refreshQuestions();
    return unresolved;
  }

  /// Projects persisted candidates into the surface's question rows.
  ///
  /// Ordered by objective, then newest first within an objective: the reference
  /// groups the cards by objective, and a retry that produced a second candidate
  /// for one objective belongs directly under the first.
  List<Stage4Question> _project(List<QgCandidate> candidates) =>
      _projectWithPreservedIntentions(candidates);

  /// Re-projects candidates without losing a locally recorded expected answer.
  ///
  /// A refresh replaces the candidate envelope; the owner's typed intention is
  /// page state until the server accepts it. Keeping it here means a read after
  /// a review, a recovery round or a confirmation never clears a valid answer.
  List<Stage4Question> _projectWithPreservedIntentions(
    List<QgCandidate> candidates,
  ) {
    final previous = <String, List<String>>{
      for (final question in state.questions)
        if (question.intendedAnswer.isNotEmpty)
          question.candidateId: question.intendedAnswer,
    };
    final ordered = [...candidates]
      ..sort((a, b) {
        final byObjective = a.objectiveId.compareTo(b.objectiveId);
        if (byObjective != 0) return byObjective;
        return (b.createdAt ?? '').compareTo(a.createdAt ?? '');
      });
    return [
      for (final candidate in ordered)
        _question(
          candidate,
          preservedIntention:
              _intentionOverrides[candidate.candidateId] ??
              (candidate.review.expectedOptionCodes.isEmpty
                  ? previous[candidate.candidateId]
                  : null),
        ),
    ];
  }

  Stage4Question _question(
    QgCandidate candidate, {
    List<String>? preservedIntention,
  }) {
    final intention =
        _intentionOverrides[candidate.candidateId] ?? preservedIntention;
    if (candidate.candidateId.startsWith('v7:')) {
      return Stage4Question(
        candidate: candidate,
        objectiveId: candidate.objectiveId,
        eligibleForSelection: candidate.eligibleForSelection == true,
        intentionOverride: intention,
        blockedReason: candidate.selectionBlockers.join(', '),
      );
    }
    final additional = candidate.objectiveId.startsWith('proposal:');
    final validated = candidate.candidateState == 'VALIDATED';
    final approved = candidate.review.decision == 'APPROVE_FOR_REVIEW';
    String reason = '';
    if (candidate.eligibleForSelection == false) {
      reason = candidate.selectionBlockers.join(', ');
    } else if (candidate.executionMode != 'LIVE' ||
        candidate.modelRequested == 'deterministic-fixture') {
      reason = 'Test or unverified questions cannot enter the confirmed pool.';
    } else if (!additional) {
      reason =
          'This question belongs to a permanent objective. The one-live-question '
          'cap applies to additional objectives only, so there is no selection '
          'record to create for it.';
    } else if (!validated) {
      reason =
          'The server has not validated this question (state '
          '${candidate.candidateState}), and only a validated question can be '
          'selected.';
    } else if (!approved) {
      reason =
          'Approve this question for review before selecting it. A selection on '
          'a technically valid but never-reviewed question is refused.';
    }
    return Stage4Question(
      candidate: candidate,
      objectiveId: candidate.objectiveId,
      eligibleForSelection: reason.isEmpty,
      blockedReason: reason,
      intentionOverride: intention,
    );
  }

  // -- objective selection ---------------------------------------------------

  void toggleObjective(String objectiveId) {
    if (state.generating ||
        state.consentBusy ||
        state.consentRequired != null) {
      return;
    }
    final objective = state.objectives.byId(objectiveId);
    if (objective == null || !objective.selectable) return;
    final next = {...state.selectedObjectiveIds};
    if (!next.remove(objectiveId)) next.add(objectiveId);
    state = state.copyWith(
      selectedObjectiveIds: next,
      clearGenerationMessage: true,
    );
  }

  /// Ticks every objective a batch can draw from.
  ///
  /// "Eligible" is the server's verdict, not the page's: an objective that would
  /// be refused is not selectable and is therefore not ticked.
  void selectAllObjectives() {
    if (state.generating ||
        state.consentBusy ||
        state.consentRequired != null) {
      return;
    }
    state = state.copyWith(
      selectedObjectiveIds: {
        for (final objective in state.objectives.generatable)
          objective.objectiveId,
      },
      clearGenerationMessage: true,
    );
  }

  void clearObjectives() {
    if (state.generating ||
        state.consentBusy ||
        state.consentRequired != null) {
      return;
    }
    state = state.copyWith(
      selectedObjectiveIds: const {},
      clearGenerationMessage: true,
    );
  }

  void setQuantity(int quantity) {
    if (state.generating ||
        state.consentBusy ||
        state.consentRequired != null) {
      return;
    }
    // Clamped to the range the backend accepts today (1–20). This is the
    // generated-candidate request, not the 15-question final pool ceiling.
    final next = quantity.clamp(
      kStage4GenerationRequestMinimum,
      kStage4GenerationRequestMaximum,
    );
    state = state.copyWith(quantity: next, clearGenerationMessage: true);
  }

  // -- generation ------------------------------------------------------------

  /// Runs one governed batch for the ticked objectives.
  ///
  /// The request carries the selected objective ids and the requested count, and
  /// nothing else the server would have to trust: no admission id, no
  /// authorization id, no measurement id. Every one of those is the server's
  /// conclusion, derived again on this request.
  Future<void> generate() async {
    final args = state.binding;
    // `hasBatch` is deliberately absent from this guard. A stored batch is a
    // *result*, not a lock: the server owns the pass ceiling, the consent grant
    // and the per-revision budget, and it refuses a pass it will not allow.
    // Keeping a finished batch in the guard meant one generation permanently
    // disabled the control until the page was reloaded, with no server-side
    // reason behind it.
    if (args == null) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'This assessment has no current Stage 4 binding, so '
            'no generation request can be addressed.',
      );
      return;
    }
    if (state.consentRequired != null) {
      state = state.copyWith(
        generationMessage:
            'Approve or close the displayed execution '
            'disclosure before starting another generation.',
      );
      return;
    }
    if (state.generating || state.consentBusy) {
      state = state.copyWith(
        generationMessage:
            'A generation step is already running. No second '
            'request was sent.',
      );
      return;
    }

    final selected = [
      for (final objective in state.objectives.objectives)
        if (state.selectedObjectiveIds.contains(objective.objectiveId))
          objective,
    ];
    if (selected.isEmpty) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'Tick at least one generatable research objective '
            'before requesting questions.',
      );
      return;
    }
    if (selected.any((o) => !o.objectiveId.startsWith('proposal:'))) {
      await _generateCanonical(args, selected);
      return;
    }
    final proposalIds = [
      for (final objective in selected)
        if (objective.proposalId != null) objective.proposalId!,
    ];
    if (proposalIds.isEmpty) {
      state = state.copyWith(
        generationMessage:
            'None of the ticked objectives is bound to a proposal, so there is '
            'nothing the generation route can address.',
        generationFailed: true,
      );
      return;
    }

    state = state.copyWith(
      generating: true,
      executionStatus: 'GENERATING',
      clearGenerationMessage: true,
      generationFailed: false,
      clearQuestionsError: true,
    );

    final result = await _ports.generation.generateForObjectives(
      assessmentId: args.assessmentId,
      confirmationId: args.confirmationId,
      contextId: args.contextId,
      proposalIds: proposalIds,
      quantity: state.quantity,
    );
    if (!ref.mounted) return;

    if (!result.ok) {
      state = state.copyWith(
        generating: false,
        generationFailed: true,
        generationMessage:
            result.failure?.message ??
            'The generation request could not be completed.',
      );
      return;
    }

    final batch = result.value!;
    // Re-read rather than reconstruct: the batch reports what it attempted, and
    // only the candidate list says what is actually persisted. The shared
    // refresh deduplicates this against the progress poller's read.
    await refreshQuestions();
    if (!ref.mounted) return;
    state = state.copyWith(
      generating: false,
      batch: batch,
      generationFailed: batch.shortfall > 0 && batch.questionsReturned == 0,
      generationMessage: _batchSentence(batch),
      confirmLines: const [],
      confirmed: false,
    );
    // Only a run that actually persisted rows can have moved the assessment
    // record. A run that returned nothing changes no stage, so it announces
    // nothing and costs the workspace no read.
    if (batch.questionsReturned > 0) {
      _announcePersistedChange('qg-generation-finished');
    }
  }

  Future<void> _generateCanonical(
    Stage4DevelopmentArgs args,
    List<Stage4Objective> selected,
  ) async {
    if (selected.isEmpty) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'No canonical objective was selected. No request '
            'was sent.',
      );
      return;
    }
    if (selected.any(
      (o) => !o.generatable || o.objectiveId.startsWith('proposal:'),
    )) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'At least one selected objective is not currently '
            'generatable. Review its hold reason before requesting questions.',
      );
      return;
    }
    final objectiveIds = selected.map((o) => o.objectiveId).toList();
    final requestedQuantity = state.quantity;
    if (await _reconcileGeneration(args, refresh: true)) {
      if (!ref.mounted || state.binding != args) return;
      // A silent return here left the Generate control looking broken: it was
      // offered, the press did nothing, and nothing said why.
      if (state.hasBlockingUnknownDispatches) {
        await abandonUnavailableDispatches();
        return;
      }
      state = state.copyWith(
        generationFailed: !state.generating,
        generationMessage: state.generating
            ? 'A generation step is already running. No second request was sent.'
            : 'The previous execution is still unresolved. Refresh to '
                  'reconcile it before starting another generation.',
      );
      return;
    }

    // A governed pass needs an exact, single-use consent bound to the manifest
    // it is about to execute. The generation route does not create consent: it
    // resolves one that the owner granted for precisely these bytes. Without
    // this preflight the owner only saw a bare 409 and had no way to grant it
    // from this page.
    _pendingExecutionKind = Stage4ExecutionKind.initial;
    state = state.copyWith(
      generating: true,
      executionStatus: 'PREPARING',
      clearGenerationMessage: true,
    );
    ApiResult<Map<String, dynamic>> preview;
    try {
      preview = await _ports.generation.executionPreview(
        assessmentId: args.assessmentId,
        objectiveIds: objectiveIds,
        quantity: requestedQuantity,
      );
    } catch (error) {
      // ``generating`` was set above to show the disclosure is being prepared.
      // If the read throws, that claim has to be withdrawn here; there is no
      // watcher running yet to do it.
      _pendingExecutionKind = null;
      if (ref.mounted && state.binding == args) {
        state = state.copyWith(
          generating: false,
          generationFailed: true,
          executionStatus: 'PREVIEW_FAILED',
          generationMessage:
              'The execution disclosure could not be read: $error. '
              'Nothing was sent.',
        );
      }
      return;
    }
    if (!ref.mounted || state.binding != args) return;
    if (!preview.ok) {
      _pendingExecutionKind = null;
      state = state.copyWith(
        generating: false,
        generationFailed: true,
        generationMessage:
            preview.failure?.message ??
            'The execution disclosure could not be read.',
      );
      return;
    }
    final manifest = preview.value!;
    if (manifest['ready_for_consent'] != true) {
      _pendingExecutionKind = null;
      state = state.copyWith(
        generating: false,
        generationFailed: true,
        executionStatus: 'NOT_READY',
        generationMessage: _refusalSentence(
          manifest,
          'No objective in this selection has a current authority and '
              'measurement for generation.',
        ),
        // A refusal is not a consent request. Opening the disclosure here
        // offered a decision the server had just reported as unavailable, so
        // the owner read it, confirmed it, and the next read opened it again:
        // a consent that appeared to withdraw itself.
        clearConsentRequired: true,
        clearConsentQuantity: true,
      );
      return;
    }
    _consentBinding = args;
    _consentObjectives = List.unmodifiable(objectiveIds);
    _consentQuantity = requestedQuantity;
    _consentRequestId = _newRequestId();
    state = state.copyWith(
      generating: false,
      consentRequired: manifest,
      consentQuantity: requestedQuantity,
      consentAcknowledged: false,
      clearConsentGrantedFor: true,
      clearConsentError: true,
      clearGenerationMessage: true,
    );
  }

  Future<void> _dispatchCanonical(
    Stage4DevelopmentArgs args,
    List<String> objectiveIds,
    int requestedQuantity, {
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
  }) async {
    if (_dispatchInFlight || state.binding != args) return;
    final kind = _pendingExecutionKind ?? Stage4ExecutionKind.initial;
    _pendingExecutionKind = null;
    final supersededCampaign = state.batch?.campaignId;
    final supersededReport = state.recovery;
    _previousCampaign = supersededCampaign;
    state = state.copyWith(
      generating: true,
      clearGenerationMessage: true,
      executionStatus: 'GENERATING',
      clearGenerationScope: kind == Stage4ExecutionKind.initial,
      activeExecution: Stage4ActiveExecution(
        kind: kind,
        quantity: requestedQuantity,
        round: kind == Stage4ExecutionKind.initial ? 0 : null,
        campaignId: null,
      ),
      // A manual retry starts a new campaign. Keep the previous campaign's
      // rounds and counts visible, but never let them claim this execution.
      priorRecovery: kind == Stage4ExecutionKind.manualRecovery
          ? supersededReport
          : null,
      clearPriorRecovery: kind == Stage4ExecutionKind.manualRecovery
          ? false
          : state.priorRecovery != null,
      priorCampaignId: kind == Stage4ExecutionKind.manualRecovery
          ? supersededCampaign
          : null,
      clearPriorCampaignId: kind == Stage4ExecutionKind.manualRecovery
          ? false
          : state.priorCampaignId != null,
    );
    _dispatchInFlight = true;
    state = state.copyWith(clearBatch: true);
    _watchProgress(args);
    ApiResult<QgV7Result> result;
    try {
      result = await _ports.generation.generateV7(
        assessmentId: args.assessmentId,
        confirmationId: args.confirmationId,
        contextId: args.contextId,
        objectiveIds: objectiveIds,
        quantity: requestedQuantity,
        recoveryOfCampaignId: recoveryOfCampaignId,
        questionCounts: questionCounts,
        requestPurposes: requestPurposes,
      );
    } catch (error) {
      // A transport that throws must not leave the page permanently busy. The
      // in-flight flag gates retry, consent, recovery and the primary action,
      // so leaking it here disables every control for the rest of the session
      // and leaves the spinner running with no watcher able to clear it.
      _dispatchInFlight = false;
      ++_pollEpoch;
      if (ref.mounted && state.binding == args) {
        state = dispatchFailedState(state, error);
      }
      await _reconcileGeneration(args, refresh: true);
      return;
    } finally {
      // Structural guarantee, not a convention: every exit path — success,
      // refusal, throw, early return — releases the flag here. It gates retry,
      // consent, recovery and the primary action, so a leak disables the page.
      _dispatchInFlight = false;
    }
    if (!ref.mounted || state.binding != args) return;
    ++_pollEpoch;
    await refreshQuestions();
    if (!result.ok) {
      // A consumed or expired grant is not a generation defect: return to the
      // disclosure so the owner can grant a fresh one for the new manifest.
      final code = result.failure?.code ?? '';
      final consentFailure =
          code.startsWith('QG_V7_EXECUTION_CONSENT') ||
          code == 'QG_AUTHORIZATION_CONSUMED' ||
          code == 'QG_CONSENT_ALREADY_CONSUMED';
      state = state.copyWith(
        generating: false,
        clearActiveExecution: true,
        generationFailed: true,
        generationMessage:
            '$code: ${result.failure?.message ?? 'Generation refused.'}',
        clearConsentGrantedFor: consentFailure,
        consentRequired: consentFailure ? state.consentRequired : null,
      );
      await _reconcileGeneration(args, refresh: true);
      return;
    }
    final run = result.value!;
    // The post-dispatch read at the top of this method may already have picked
    // these rows up. The guarded refresh collapses the two into one request.
    await refreshQuestions();
    if (!ref.mounted || state.binding != args) return;
    state = state.copyWith(
      generating: false,
      clearActiveExecution: true,
      batch: QgBatchResult(
        contractVersion: 'P1-QG-FIXED-OPTION-1.0',
        accounting: run.accounting,
        campaignId: run.campaignId,
        results: const [],
        requested: run.requestedCount,
        completed: run.dispatches,
        refused: run.failedRequests,
        persisted: run.questions.length,
        combinedPrompt: false,
        questionsRequested: run.requestedCount,
        questionsReturned: run.generatedCount,
        shortfall: run.shortfall,
        objectivesAttempted: objectiveIds.length,
        dispatchesModel: true,
      ),
      // The round-by-round report, not a second count computed here.
      recovery: run.recovery,
      generationMessage:
          '${run.generatedCount} new question${run.generatedCount == 1 ? '' : 's'} '
          'saved in this campaign. Reconciling the cumulative scope…',
      generationFailed: false,
    );
    // A finished run has persisted question rows, and the assessment record the
    // workspace derives from them can have moved with it — the stage counters
    // and the stepper ticks come from the record, never from the candidate list
    // re-read above. Without this announcement the run finishes inside
    // Riverpod and the step keeps the class it was painted with until the
    // reader reloads the page.
    _announcePersistedChange('qg-generation-finished');
    // The dispatch receipt is a campaign, not the cumulative account. When the
    // backend emits a cumulative scope (the only case where a retry happened),
    // re-read status so the dashboard returns to whole-scope counts. Older
    // transports keep the campaign receipt they just produced.
    if (state.generationScope != null || recoveryOfCampaignId != null) {
      await _reconcileGeneration(args, refresh: true);
    }
  }

  /// The owner's explicit decision about dispatches whose outcome never arrived.
  ///
  /// A dispatch that timed out may or may not have been billed. Its output
  /// cannot be claimed and its consumed authority cannot be refunded, so
  /// without this decision the assessment is held forever: the server refuses
  /// every later preview with `QG_EXECUTION_UNRESOLVED_CHECK_STATUS`, and the
  /// retry scope reports nothing eligible, so no control on this page can
  /// clear it.
  ///
  /// Recording the decision releases that hold. It authorizes nothing: the
  /// ordinary disclosure follows, and no request is dispatched until the owner
  /// grants it. The abandoned dispatches keep their receipts and their place in
  /// the dispatch accounting.
  Future<void> abandonUnavailableDispatches() async {
    final args = state.binding;
    if (args == null || state.consentBusy || _dispatchInFlight) return;
    final abandoned = List<String>.of(state.blockingUnknownDispatchIds);
    if (abandoned.isEmpty) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'There is no dispatch with an unconfirmed outcome to abandon.',
      );
      return;
    }
    // The scope is deliberately not consulted here. It still describes the
    // pre-decision world, where these slots are `RECONCILE_FIRST` and therefore
    // ineligible; gating on it would refuse the only action that can change it.
    // The campaign report is the authority for what was asked for.
    final report = state.recovery;
    final objectives = <String>[];
    if (report != null) {
      for (final round in report.rounds.reversed) {
        for (final verdict in round.verdicts) {
          final id = verdict.objectiveId.trim();
          if (id.isNotEmpty && !objectives.contains(id)) objectives.add(id);
        }
      }
    }
    if (objectives.isEmpty) objectives.addAll(state.selectedObjectiveIds);
    objectives.sort();
    final outstanding =
        report?.remaining ?? state.generationScope?.outstanding ?? 0;
    final requested = outstanding > 0
        ? (outstanding < objectives.length ? objectives.length : outstanding)
        : objectives.length;
    if (objectives.isEmpty || requested <= 0) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'The previous campaign names no objective to recover. Refresh the '
            'page and try again.',
      );
      return;
    }
    _recoveryAcknowledgementIds = abandoned;
    _pendingExecutionKind = Stage4ExecutionKind.manualRecovery;
    state = state.copyWith(
      generating: false,
      generationFailed: false,
      executionStatus: 'PREPARING_RECOVERY',
      generationMessage:
          'Acknowledging ${abandoned.length} unresolved attempt'
          '${abandoned.length == 1 ? '' : 's'} whose outcome was never '
          'confirmed. Their consumed authority is retained. Preparing the '
          'replacement request…',
    );
    ApiResult<Map<String, dynamic>> preview;
    try {
      preview = await _ports.generation.executionPreview(
        assessmentId: args.assessmentId,
        objectiveIds: objectives,
        quantity: requested,
        recoveryAcknowledgementAuthorizationIds: abandoned,
      );
    } catch (error) {
      _recoveryAcknowledgementIds = null;
      _pendingExecutionKind = null;
      if (ref.mounted && state.binding == args) {
        state = state.copyWith(
          generating: false,
          generationFailed: true,
          executionStatus: 'RECOVERY_REFUSED',
          generationMessage:
              'The recovery request could not be prepared: $error. '
              'Nothing was dispatched and nothing was acknowledged.',
        );
      }
      return;
    }
    if (!ref.mounted || state.binding != args) return;
    if (!preview.ok) {
      _recoveryAcknowledgementIds = null;
      _pendingExecutionKind = null;
      state = state.copyWith(
        generationFailed: true,
        executionStatus: 'RECOVERY_REFUSED',
        generationMessage:
            preview.failure?.message ??
            'The recovery request was refused. Nothing was dispatched.',
      );
      return;
    }
    final manifest = preview.value!;
    final disclosure = Map<String, dynamic>.from(
      manifest['manifest'] as Map? ?? {},
    );
    final calls = (disclosure['calls'] as List? ?? const []).length;
    if (manifest['ready_for_consent'] != true || calls == 0) {
      _recoveryAcknowledgementIds = null;
      _pendingExecutionKind = null;
      state = state.copyWith(
        generationFailed: true,
        executionStatus: 'RECOVERY_NOT_READY',
        // Same rule as the first disclosure: nothing to authorize means no
        // authorization form. The holds are named in the message instead, so
        // the owner is told why rather than asked again.
        clearConsentRequired: true,
        clearConsentQuantity: true,
        consentAcknowledged: false,
        generationMessage: _retryNotReadyMessage(manifest),
      );
      return;
    }
    final dispatchable = calls < requested ? calls : requested;
    _consentBinding = args;
    _consentObjectives = List<String>.unmodifiable(objectives);
    _consentQuantity = dispatchable;
    _consentRequestId = _newRequestId();
    _consentRecoveryOfCampaignId = null;
    _consentQuestionCounts = null;
    _consentRequestPurposes = null;
    state = state.copyWith(
      generating: false,
      consentRequired: manifest,
      consentQuantity: dispatchable,
      consentAcknowledged: false,
      clearConsentGrantedFor: true,
      clearConsentError: true,
      generationFailed: false,
      executionStatus: 'AWAITING_CONSENT',
    );
  }

  /// Prepares a bounded retry of the outstanding eligible scope.
  ///
  /// Nothing is dispatched here. The current campaign is re-read first, the
  /// server's recoverable verdicts name the only objectives that may be asked
  /// again, and the existing execution-preview route decides how many of them
  /// are actually executable. A fresh, explicit consent is still required
  /// before [grantExecutionConsent] can dispatch it.
  Future<void> retryShortfall() async {
    final args = state.binding;
    if (args == null) {
      state = state.copyWith(
        generationFailed: true,
        generationMessage:
            'This assessment has no current Stage 4 binding. '
            'Rebind it before requesting a retry.',
      );
      return;
    }
    if (state.generating ||
        state.consentBusy ||
        state.consentRequired != null) {
      state = state.copyWith(
        generationMessage: state.consentRequired != null
            ? 'Resolve the displayed execution disclosure before retrying.'
            : 'A generation step is already running. No second request was sent.',
      );
      return;
    }
    if (await _reconcileGeneration(args, refresh: true)) {
      if (!ref.mounted || state.binding != args) return;
      // Returning silently here is what made Retry look like a dead button: the
      // control was offered, the press did nothing, and no message explained
      // why. Each unresolved condition now names its own next step.
      if (state.hasBlockingUnknownDispatches) {
        await abandonUnavailableDispatches();
        return;
      }
      state = state.copyWith(
        generationFailed: !state.generating,
        generationMessage: state.generating
            ? 'A generation step is already running. No second request was sent.'
            : 'The execution is still unresolved. Refresh to reconcile it '
                  'against the saved questions before retrying.',
      );
      return;
    }

    final report = state.recovery;
    final scope = state.generationScope;
    final outstanding = scope?.outstanding ?? report?.remaining ?? 0;
    if (outstanding <= 0) {
      state = state.copyWith(
        generationMessage: 'There is no outstanding shortfall to retry.',
        generationFailed: false,
      );
      return;
    }

    // Backend-owned scope is the authority. A retry names exact measurement
    // slots (objective + purpose + ordinal), never just unique objective ids.
    late final List<String> objectiveIds;
    late final int requested;
    late final String? recoveryOf;
    late final Map<String, int>? questionCounts;
    late final Map<String, List<String>>? requestPurposes;
    if (scope != null) {
      final plan = scope.retryPlan;
      objectiveIds = plan.objectiveIds;
      questionCounts = plan.questionCounts;
      requestPurposes = plan.requestPurposes;
      recoveryOf = scope.activeCampaignId.isEmpty
          ? null
          : scope.activeCampaignId;
      requested = scope.eligible;
      if (requested <= 0 || objectiveIds.isEmpty || recoveryOf == null) {
        state = state.copyWith(
          generationFailed: true,
          generationMessage:
              'Retry is not available for the remaining slots. '
              '${retryBlockReason(state)}',
        );
        return;
      }
    } else {
      // No cumulative scope. That is not a licence to retry without one.
      //
      // The backend's recovery contract requires the scope. `rebind_requests`
      // pins each request to the slot the server says is eligible, and
      // `assert_plan_matches_scope` refuses a recovery whose campaign is not in
      // the server's own scope. A plan sent without it is therefore *not* a
      // narrower retry: it is a new generation campaign carrying
      // `recovery_of_campaign_id: null`, with its ordinals never rebound. The
      // campaign is unlinked from the original's cumulative account, and the
      // wrong ordinal can be presented for a slot — spending budget on work
      // that is already saved.
      //
      // Reporting the unavailable scope is the only honest outcome. The owner
      // can refresh, which either restores the scope or states that this
      // deployment does not publish one. Nothing is dispatched here.
      state = state.copyWith(
        generationFailed: true,
        executionStatus: 'RECOVERY_SCOPE_UNAVAILABLE',
        generationMessage:
            'The server did not publish a recovery scope for this campaign, so '
            'a targeted retry cannot be authorised. Refresh to re-read the '
            'campaign. No request was sent and no budget was spent.',
      );
      return;
    }

    _pendingExecutionKind = Stage4ExecutionKind.manualRecovery;
    state = state.copyWith(
      generating: true,
      executionStatus: 'PREPARING_RETRY',
      clearGenerationMessage: true,
      generationFailed: false,
    );
    ApiResult<Map<String, dynamic>> preview;
    try {
      preview = await _ports.generation.executionPreview(
        assessmentId: args.assessmentId,
        objectiveIds: objectiveIds,
        quantity: requested,
        recoveryOfCampaignId: recoveryOf,
        questionCounts: questionCounts,
        requestPurposes: requestPurposes,
        recoveryAcknowledgementAuthorizationIds: _recoveryAcknowledgementIds,
      );
    } catch (error) {
      _pendingExecutionKind = null;
      _recoveryAcknowledgementIds = null;
      if (ref.mounted && state.binding == args) {
        state = state.copyWith(
          generating: false,
          generationFailed: true,
          executionStatus: 'RETRY_SCOPE_REFUSED',
          generationMessage:
              'The retry scope could not be verified: $error. '
              'No request was sent.',
        );
      }
      return;
    }
    if (!ref.mounted || state.binding != args) return;
    if (!preview.ok) {
      _pendingExecutionKind = null;
      state = state.copyWith(
        generating: false,
        generationFailed: true,
        executionStatus: 'RETRY_SCOPE_REFUSED',
        generationMessage:
            preview.failure?.message ??
            'The retry scope could not be verified. No request was sent.',
      );
      return;
    }

    final manifest = preview.value!;
    // The disclosure wraps the plan in `manifest`; reading calls from the
    // wrapper would count the wrapper rather than the planned calls.
    final disclosure = Map<String, dynamic>.from(
      manifest['manifest'] as Map? ?? {},
    );
    final calls = (disclosure['calls'] as List? ?? []).length;
    // One governed call persists at most one question. The disclosure also
    // includes automatic recovery slots, so never let its call count widen the
    // owner-visible retry quantity.
    final dispatchable = calls > 0 && calls < requested ? calls : requested;
    final ready = manifest['ready_for_consent'] == true && calls > 0;
    if (!ready) {
      _pendingExecutionKind = null;
      state = state.copyWith(
        generating: false,
        generationFailed: true,
        executionStatus: 'RETRY_NOT_READY',
        // Retry is refused, not pending authorization. Presenting the
        // disclosure here is what made Retry look like it had forgotten the
        // consent just recorded.
        clearConsentRequired: true,
        clearConsentQuantity: true,
        consentAcknowledged: false,
        generationMessage: _retryNotReadyMessage(manifest),
      );
      return;
    }

    // Every slot is already covered by an exact, unused consent: dispatch the
    // same bound scope without asking for a redundant grant.
    if (manifest['ready_for_covered_dispatch'] == true) {
      final covered = manifest['covered_by_existing_consent'];
      _pendingExecutionKind = Stage4ExecutionKind.manualRecovery;
      state = state.copyWith(
        generating: false,
        clearGenerationMessage: true,
        generationFailed: false,
        executionStatus: 'GENERATING',
        generationMessage:
            'Retry covered by $covered existing unused authorization slot'
            '${covered == 1 ? '' : 's'} — no new consent needed. Dispatching '
            'the same bound scope.',
      );
      await _dispatchCanonical(
        args,
        objectiveIds,
        dispatchable,
        recoveryOfCampaignId: recoveryOf,
        questionCounts: questionCounts,
        requestPurposes: requestPurposes,
      );
      return;
    }

    _consentBinding = args;
    _consentObjectives = List<String>.unmodifiable(objectiveIds);
    _consentQuantity = dispatchable;
    _consentRequestId = _newRequestId();
    _consentRecoveryOfCampaignId = recoveryOf;
    _consentQuestionCounts = questionCounts;
    _consentRequestPurposes = requestPurposes;
    state = state.copyWith(
      generating: false,
      consentRequired: manifest,
      consentQuantity: dispatchable,
      consentAcknowledged: false,
      clearConsentGrantedFor: true,
      clearConsentError: true,
      clearGenerationMessage: true,
      generationFailed: false,
      executionStatus: 'AWAITING_CONSENT',
    );
  }

  String retryBlockReason(Stage4DevelopmentState state) {
    final scope = state.generationScope;
    if (scope != null) {
      final reasons = <String>{};
      for (final slot in scope.outstandingSlots) {
        final text =
            (slot.reason?.trim().isNotEmpty == true
                ? slot.reason
                : slot.label ?? slot.category) ??
            '';
        if (text.isNotEmpty) reasons.add('${slot.key}: $text');
      }
      if (reasons.isNotEmpty) {
        return '${scope.unknown} need reconciliation, ${scope.terminal} are '
            'terminal, ${scope.blocked - scope.terminal} are otherwise blocked. '
            '${reasons.join('; ')}';
      }
      return '${scope.unknown} slot(s) need reconciliation, '
          '${scope.terminal} are terminal and '
          '${scope.blocked - scope.terminal} are otherwise blocked.';
    }
    final report = state.recovery;
    if (report == null) {
      return 'The server reported no eligible remaining slot.';
    }
    final reasons = <String>{};
    for (final round in report.rounds.reversed) {
      for (final verdict in round.verdicts) {
        final reason = verdict.reason?.trim() ?? '';
        final label = verdict.label.trim();
        final text = reason.isNotEmpty ? reason : label;
        if (text.isNotEmpty) reasons.add(text);
      }
    }
    if (reasons.isEmpty) {
      for (final entry in report.failureCategories.entries) {
        reasons.add('${entry.key} (${entry.value})');
      }
    }
    if (reasons.isEmpty) {
      return 'The server reported no eligible remaining scope.';
    }
    return reasons.join('; ');
  }

  /// Names why the server refused the disclosure, without showing a form.
  ///
  /// `execution_preview` reports the holds at the top level (`blockers`) and per
  /// call (`manifest.held`). Both are read here so a refusal explains itself in
  /// the same words the server used, instead of falling back to a generic
  /// sentence the owner cannot act on.
  String _refusalSentence(Map<String, dynamic> preview, String fallback) {
    final reasons = <String>{};
    for (final row in (preview['blockers'] as List?) ?? const []) {
      if (row is Map) {
        final text = (row['reason'] ?? row['code'])?.toString().trim();
        if (text != null && text.isNotEmpty) reasons.add(text);
      } else if (row is String && row.trim().isNotEmpty) {
        reasons.add(row.trim());
      }
    }
    final disclosure = Map<String, dynamic>.from(
      preview['manifest'] as Map? ?? {},
    );
    for (final row in (disclosure['held'] as List?) ?? const []) {
      if (row is! Map) continue;
      final text = (row['reason'] ?? row['code'] ?? row['scope'])
          ?.toString()
          .trim();
      if (text != null && text.isNotEmpty) reasons.add(text);
    }
    if (reasons.isEmpty) return '$fallback Nothing was sent.';
    return '$fallback Held by: ${reasons.join('; ')}. Nothing was sent.';
  }

  String _retryNotReadyMessage(Map<String, dynamic> preview) {
    final disclosure = Map<String, dynamic>.from(
      preview['manifest'] as Map? ?? {},
    );
    final held = disclosure['held'] as List? ?? const [];
    final reasons = <String>{};
    for (final row in held) {
      if (row is! Map) continue;
      final text = (row['reason'] ?? row['code'] ?? row['scope'])
          ?.toString()
          .trim();
      if (text != null && text.isNotEmpty) reasons.add(text);
    }
    if (reasons.isEmpty) {
      return 'No executable retry scope is available. No request was sent.';
    }
    return 'No executable retry scope is available: ${reasons.join('; ')}. '
        'No request was sent.';
  }

  /// What the pass produced, stated in the terms the owner asked in.
  ///
  /// A shortfall is named as a shortfall. One governed attempt yields one
  /// question, so a request for 20 against three eligible objectives is a
  /// shortfall of 17 — and smoothing that into "generation completed" is exactly
  /// the kind of claim this surface exists to avoid.
  String _batchSentence(QgBatchResult batch) {
    final refused = batch.refused;
    if (batch.questionsReturned == 0) {
      String? firstRefusal;
      for (final row in batch.results) {
        if (row.completed) continue;
        final text = row.message ?? row.code ?? '';
        if (text.isEmpty) continue;
        firstRefusal = text;
        break;
      }
      return firstRefusal == null
          ? 'No question was returned for the selected objectives.'
          : 'No question was returned. The server refused the first objective: '
                '$firstRefusal';
    }
    final returned =
        'Returned ${batch.questionsReturned} of ${batch.questionsRequested} '
        'requested question${batch.questionsRequested == 1 ? '' : 's'}';
    final suffix = refused == 0
        ? '.'
        : '; $refused objective${refused == 1 ? ' was' : 's were'} refused, '
              'and each refusal is reported under its objective.';
    if (!batch.hasShortfall) return '$returned$suffix';
    return '$returned — a shortfall of ${batch.shortfall}. One governed attempt '
        'yields at most one question, so the count can only be met by selecting '
        'more eligible objectives.$suffix';
  }

  // -- generation consent ----------------------------------------------------

  void cancelExecutionConsent() {
    if (state.consentBusy || _dispatchInFlight) return;
    _consentBinding = null;
    _consentObjectives = const [];
    _consentRequestId = null;
    _consentRecoveryOfCampaignId = null;
    _consentQuestionCounts = null;
    _consentRequestPurposes = null;
    _pendingExecutionKind = null;
    _recoveryAcknowledgementIds = null;
    state = state.copyWith(
      clearConsentRequired: true,
      executionStatus: 'NOT_STARTED',
      clearConsentError: true,
      consentAcknowledged: false,
      clearConsentGrantedFor: true,
      clearConsentQuantity: true,
    );
  }

  void setConsentAcknowledged(bool value) {
    state = state.copyWith(consentAcknowledged: value);
  }

  /// Records the owner's explicit consent to the exact displayed manifest.
  ///
  /// This is an act, not a side effect of generating: it runs only from the
  /// grant control, after the owner has read the disclosure and ticked the
  /// acknowledgement. The server re-derives the manifest and refuses a stale
  /// hash, so a changed request can never inherit this decision.
  Future<void> grantExecutionConsent() async {
    final args = state.binding;
    final manifest = state.consentRequired;
    if (args == null || manifest == null) {
      state = state.copyWith(
        consentError: 'There is no execution disclosure to authorize.',
      );
      return;
    }
    if (state.consentBusy) {
      state = state.copyWith(
        consentError: 'The execution authorization is already being prepared.',
      );
      return;
    }
    if (!state.consentAcknowledged) {
      state = state.copyWith(
        consentError:
            'Read the disclosure and tick the acknowledgement before granting.',
      );
      return;
    }
    final manifestSha = '${manifest['manifest_sha256'] ?? ''}';
    if (manifestSha.isEmpty ||
        _consentBinding != args ||
        _consentObjectives.isEmpty ||
        _consentRequestId == null) {
      state = state.copyWith(
        consentError:
            'The disclosure is no longer bound to this request. '
            'Close it and prepare a fresh one.',
        clearConsentRequired: true,
      );
      return;
    }
    final objectiveIds = List<String>.of(_consentObjectives);
    final quantity = _consentQuantity;
    state = state.copyWith(consentBusy: true, clearConsentError: true);
    final result = await _ports.generation.grantExecutionConsent(
      assessmentId: args.assessmentId,
      objectiveIds: objectiveIds,
      quantity: quantity,
      manifestSha256: manifestSha,
      requestId: _consentRequestId!,
      recoveryOfCampaignId: _consentRecoveryOfCampaignId,
      questionCounts: _consentQuestionCounts,
      requestPurposes: _consentRequestPurposes,
      recoveryAcknowledgementAuthorizationIds: _recoveryAcknowledgementIds,
    );
    if (!ref.mounted || state.binding != args) return;
    if (!result.ok ||
        result.value?['granted'] != true ||
        result.value?['manifest_sha256'] != manifestSha) {
      state = state.copyWith(
        consentBusy: false,
        consentError:
            result.failure?.message ??
            'The execution consent could not be recorded.',
      );
      return;
    }
    state = state.copyWith(
      consentBusy: false,
      consentGrantedFor: manifestSha,
      clearConsentRequired: true,
      consentAcknowledged: false,
      clearConsentQuantity: true,
      clearGenerationMessage: true,
      generationFailed: false,
    );
    // The decision is now recorded in the consent block itself; carrying it
    // forward would let a later campaign abandon dispatches the owner never
    // reviewed.
    _recoveryAcknowledgementIds = null;
    await _dispatchCanonical(
      args,
      objectiveIds,
      quantity,
      recoveryOfCampaignId: _consentRecoveryOfCampaignId,
      questionCounts: _consentQuestionCounts,
      requestPurposes: _consentRequestPurposes,
    );
  }

  // -- question selection ----------------------------------------------------

  void toggleQuestion(String candidateId) {
    final question = _questionById(candidateId);
    if (state.confirming ||
        question == null ||
        (!question.eligibleForSelection &&
            !state.selectedQuestionIds.contains(candidateId))) {
      return;
    }
    final next = {...state.selectedQuestionIds};
    if (!next.remove(candidateId)) next.add(candidateId);
    state = state.copyWith(selectedQuestionIds: next, confirmed: false);
  }

  void selectAllQuestions() {
    if (state.confirming) return;
    state = state.copyWith(
      confirmed: false,
      selectedQuestionIds: {
        ...state.selectedQuestionIds,
        for (final question in state.selectableQuestions) question.candidateId,
      },
    );
  }

  void clearQuestions() {
    if (state.confirming) return;
    state = state.copyWith(selectedQuestionIds: const {}, confirmed: false);
  }

  void editConfirmedSelection() {
    if (state.confirming) return;
    state = state.copyWith(confirmed: false, confirmLines: const []);
  }

  Stage4Question? _questionById(String candidateId) {
    for (final question in state.questions) {
      if (question.candidateId == candidateId) return question;
    }
    return null;
  }

  /// Records the owner's intended answer for one question.
  ///
  /// This is not a respondent answer and is never counted in a CQ or EE-01
  /// calculation — but it *is* required: the server refuses an approval that
  /// carries no intention (`QG_OWNER_INTENTION_REQUIRED`), because a decision and
  /// the answer it judges are one act. Recording it here is what makes the
  /// Confirm control possible at all.
  Future<void> recordIntention(String candidateId, List<String> codes) async {
    final args = state.binding;
    if (args == null || state.busyQuestionId != null) return;
    if (candidateId.startsWith('v7:')) {
      _intentionOverrides[candidateId] = codes;
      state = state.copyWith(
        questions: _project(state.questions.map((q) => q.candidate).toList()),
        confirmed: false,
      );
      return;
    }
    // Remember the typed intention before the write so a subsequent refresh -
    // whether from this call, the progress poller or the change bus - cannot
    // clear it while the server round-trip is in flight.
    _intentionOverrides[candidateId] = codes;
    state = state.copyWith(busyQuestionId: candidateId);
    final result = await _ports.stageFourFive.setExpectedAnswer(
      assessmentId: args.assessmentId,
      candidateId: candidateId,
      optionCodes: codes.isEmpty ? null : codes,
      expectedRevision: args.expectedRevision,
    );
    if (!ref.mounted) return;
    if (!result.ok) {
      state = state.copyWith(
        clearBusyQuestion: true,
        questionErrors: {
          ...state.questionErrors,
          candidateId:
              result.failure?.message ??
              'The intended answer could not be recorded.',
        },
      );
      return;
    }
    // One authoritative read, through the shared guarded refresh. The local
    // intention survives it through _intentionOverrides.
    await refreshQuestions();
    if (!ref.mounted) return;
    state = state.copyWith(
      clearBusyQuestion: true,
      questionErrors: {
        for (final entry in state.questionErrors.entries)
          if (entry.key != candidateId) entry.key: entry.value,
      },
    );
  }

  Future<void> reviewV7Question(String candidateId, String decision) async {
    final args = state.binding;
    if (args == null || state.busyQuestionId != null || state.confirming) {
      return;
    }
    final reviewPort = _ports.stageFourFive;
    if (reviewPort is! Stage4QuestionReviewPort) return;
    state = state.copyWith(busyQuestionId: candidateId);
    final result = await (reviewPort as Stage4QuestionReviewPort).v7Review(
      assessmentId: args.assessmentId,
      candidateId: candidateId,
      decision: decision,
    );
    if (!ref.mounted || state.binding != args) return;
    if (!result.ok) {
      state = state.copyWith(
        clearBusyQuestion: true,
        questionErrors: {
          ...state.questionErrors,
          candidateId: result.failure?.message ?? 'Review refused.',
        },
      );
      return;
    }
    await refreshQuestions();
    if (!ref.mounted || state.binding != args) return;
    state = state.copyWith(
      clearBusyQuestion: true,
      questionErrors: {
        for (final entry in state.questionErrors.entries)
          if (entry.key != candidateId) entry.key: entry.value,
      },
    );
  }

  Future<void> rejectQuestion(String candidateId) async {
    final args = state.binding;
    if (args == null ||
        state.busyQuestionId != null ||
        candidateId.startsWith('v7:')) {
      return;
    }
    state = state.copyWith(busyQuestionId: candidateId);
    final result = await _ports.stageFourFive.reviewCandidate(
      assessmentId: args.assessmentId,
      candidateId: candidateId,
      decision: 'REJECT',
      rationale: 'Rejected by the owner in Stage 4.',
      expectedRevision: args.expectedRevision,
    );
    if (!ref.mounted) return;
    if (!result.ok) {
      state = state.copyWith(
        clearBusyQuestion: true,
        questionErrors: {
          ...state.questionErrors,
          candidateId: result.failure?.message ?? 'Rejection refused.',
        },
      );
      return;
    }
    // A rejection can remove the last coverage for an objective, so the shared
    // indicator must be allowed to fall back from blue as well as rise to it.
    _announcePersistedChange('stage4-question-rejected');
    await refreshQuestions();
    if (!ref.mounted) return;
    state = state.copyWith(
      clearBusyQuestion: true,
      selectedQuestionIds: {...state.selectedQuestionIds}..remove(candidateId),
    );
  }

  /// Confirms the ticked questions through the existing QG persistence services.
  ///
  /// Three server acts, in the order the server requires them:
  ///
  /// 1. `review` with `APPROVE_FOR_REVIEW`, carrying the intention recorded on
  ///    the card. Without that intention the server refuses, so a question with
  ///    none is reported rather than silently skipped.
  /// 2. `select`, for candidates the server can accept a selection for. This is
  ///    the act that puts a question in scope for its objective.
  ///
  /// Legacy candidates retain their existing selection route. Canonical V7
  /// rows use separate selection and confirmation events; approval is never
  /// inferred from a checkbox.
  ///
  /// What "confirmed" means afterwards is the server's answer, not this loop's:
  /// the confirmed-question-pool readback is re-read and every ticked question
  /// must appear in it. Before this change any report line containing
  /// ": confirmed." marked the entire pool confirmed, so one success — or even
  /// one question the server had already confirmed — locked every checkbox,
  /// every response option and the generation controls on the page.
  Future<void> confirmSelected() async {
    final args = state.binding;
    if (args == null || state.confirming) return;
    final selected = state.selectedQuestions;
    if (selected.isEmpty) return;
    // Defence in depth: the button is disabled for this, but a state change
    // between render and click must not send an empty intention to the server
    // and present its refusal as if confirmation itself were broken.
    if (!state.selectionReady) {
      state = state.copyWith(
        confirmLines: [state.confirmBlockReason],
        questionErrors: {
          for (final question in selected.where((q) => !q.hasIntendedAnswer))
            question.candidateId:
                'No intended answer is recorded for this question.',
        },
      );
      return;
    }

    state = state.copyWith(
      confirming: true,
      confirmLines: const [],
      confirmed: false,
      clearGenerationMessage: true,
    );

    final lines = <String>[];
    final errors = <String, String>{};
    final requestedIds = {...state.selectedQuestionIds};
    if (selected.every((q) => q.candidateId.startsWith('v7:'))) {
      final port = _ports.stageFourFive;
      if (port is! AtomicQuestionPoolPort) {
        state = state.copyWith(
          confirming: false,
          confirmLines: [
            'Atomic confirmation is unavailable; no pool changes were sent.',
          ],
        );
        return;
      }
      final result = await (port as AtomicQuestionPoolPort).confirmQuestionPool(
        assessmentId: args.assessmentId,
        confirmationId: args.confirmationId,
        expectedRevision: args.expectedRevision,
        questions: [
          for (final q in selected)
            {
              'question_id': q.candidateId,
              'expected_option_codes': q.intendedAnswer,
            },
        ],
      );
      if (!ref.mounted || state.binding != args) return;
      if (!result.ok) {
        state = state.copyWith(
          confirming: false,
          selectedQuestionIds: requestedIds,
          confirmLines: [
            'Requested ${requestedIds.length} questions. The previous confirmed pool and all draft selections are preserved.',
            result.failure?.message ?? 'Confirmation refused.',
          ],
        );
        return;
      }
      lines.add(
        'Requested: ${requestedIds.length}; compatible: ${result.value!['compatible_count']}; confirmed: ${result.value!['confirmed_count']}; unresolved: ${result.value!['unresolved_count']}.',
      );
      _announcePersistedChange('stage4-pool-confirmed');
      await _settleConfirmation(args, selected, lines, errors);
      return;
    }
    try {
      // Changes become server decisions only after the owner's Confirm click.
      // Unchecking an existing item must not leave it silently in the pool.
      for (final question in state.questions.where(
        (q) =>
            q.candidate.selectionActive &&
            !state.selectedQuestionIds.contains(q.candidateId),
      )) {
        if (!question.candidateId.startsWith('v7:')) continue;
        final result = await const StageFourFiveApi().v7Selection(
          assessmentId: args.assessmentId,
          candidateId: question.candidateId,
          confirmationId: args.confirmationId,
          expectedRevision: args.expectedRevision,
          action: 'DESELECT',
          expectedOptionCodes: question.intendedAnswer,
        );
        if (!ref.mounted) return;
        if (!result.ok) {
          errors[question.candidateId] =
              result.failure?.message ?? 'Removal refused.';
        } else {
          _announcePersistedChange('stage4-question-deselected');
          lines.add(
            '${question.candidateId}: removed from the current selection.',
          );
        }
      }
      await _confirmEach(args, selected, lines, errors);
      await _settleConfirmation(args, selected, lines, errors);
    } catch (error) {
      // The busy flag is released on a thrown failure too. Leaving `confirming`
      // true after an unexpected exception held the whole page on "Confirming…"
      // with no way out and no sentence explaining it.
      if (!ref.mounted) return;
      state = state.copyWith(
        confirming: false,
        confirmLines: [...lines, 'The confirmation pass stopped early: $error'],
        questionErrors: errors,
        confirmed: false,
      );
    }
  }

  /// The per-question server acts. Appends one report line per question and
  /// records per-question failures; never throws for a refused question.
  Future<void> _confirmEach(
    Stage4DevelopmentArgs args,
    List<Stage4Question> selected,
    List<String> lines,
    Map<String, String> errors,
  ) async {
    for (final question in selected) {
      final savedIntention = question.candidate.review.expectedOptionCodes
          .toSet();
      final intentionUnchanged =
          savedIntention.length == question.intendedAnswer.toSet().length &&
          savedIntention.containsAll(question.intendedAnswer);
      if (question.alreadySelected && intentionUnchanged) {
        // Worded without ": confirmed." on purpose: nothing in the report may
        // decide what the pool state is.
        lines.add(
          '${question.candidateId}: already in the confirmed pool — existing '
          'selection preserved.',
        );
        continue;
      }
      if (question.candidateId.startsWith('v7:')) {
        final api = const StageFourFiveApi();
        final selection = await api.v7Selection(
          assessmentId: args.assessmentId,
          candidateId: question.candidateId,
          confirmationId: args.confirmationId,
          expectedRevision: args.expectedRevision,
          action: 'SELECT',
          expectedOptionCodes: question.intendedAnswer,
        );
        if (!ref.mounted) return;
        if (!selection.ok) {
          errors[question.candidateId] =
              selection.failure?.message ?? 'Selection refused.';
          continue;
        }
        _announcePersistedChange('stage4-question-selected');
        final confirmation = await api.v7Selection(
          assessmentId: args.assessmentId,
          candidateId: question.candidateId,
          confirmationId: args.confirmationId,
          expectedRevision: args.expectedRevision,
          action: 'CONFIRM',
          expectedOptionCodes: question.intendedAnswer,
        );
        if (!ref.mounted) return;
        if (!confirmation.ok) {
          errors[question.candidateId] =
              confirmation.failure?.message ?? 'Confirmation refused.';
        } else {
          _announcePersistedChange('stage4-question-confirmed');
          lines.add('${question.candidateId}: confirmation requested.');
        }
        continue;
      }
      if (!question.hasIntendedAnswer) {
        errors[question.candidateId] =
            'No intended answer is recorded for this question, and the server '
            'refuses an approval without one.';
        lines.add(
          '${question.candidateId}: not confirmed — no intended answer recorded.',
        );
        continue;
      }
      final review = await _ports.stageFourFive.reviewCandidate(
        assessmentId: args.assessmentId,
        candidateId: question.candidateId,
        decision: 'APPROVE_FOR_REVIEW',
        rationale: '',
        expectedRevision: args.expectedRevision,
        expectedOptionCodes: question.intendedAnswer,
      );
      if (!ref.mounted) return;
      if (!review.ok) {
        final message =
            review.failure?.message ?? 'The approval could not be recorded.';
        errors[question.candidateId] = message;
        lines.add('${question.candidateId}: not confirmed — $message');
        continue;
      }
      _announcePersistedChange('stage4-question-approved');
      // A review that ever reported authority would be a change in what the
      // record means, so it is reported instead of passed over.
      if (review.value!.fieldingAuthorized ||
          review.value!.scientificallyAccepted) {
        lines.add(
          '${question.candidateId}: approved, but the server reported fielding '
          'authorisation or scientific acceptance on the decision. Stop and '
          'review that before continuing.',
        );
      }

      if (!question.eligibleForSelection) {
        lines.add(
          '${question.candidateId}: approved for review. '
          '${question.blockedReason}',
        );
        continue;
      }
      final selection = await _ports.stageFourFive.selectCandidate(
        assessmentId: args.assessmentId,
        candidateId: question.candidateId,
        rationale: 'Selected by the owner in Stage 4 for this objective.',
      );
      if (!ref.mounted) return;
      if (!selection.ok) {
        final message =
            selection.failure?.message ??
            'The question could not be selected for its objective.';
        errors[question.candidateId] = message;
        lines.add(
          '${question.candidateId}: approved for review, but not selected — '
          '$message',
        );
        continue;
      }
      _announcePersistedChange('stage4-question-selected');
      lines.add(
        '${question.candidateId}: selection '
        '${selection.value!.selectionId} recorded for '
        '${selection.value!.objectiveId}.',
      );
    }
  }

  /// Refreshes the list and then asks the server which of the ticked questions
  /// it actually holds as confirmed.
  ///
  /// `state.confirmed` is true only when **every** ticked question is in the
  /// authoritative accepted pool. A question that is missing is named in the
  /// report and left selectable, so a partial pass never locks the questions
  /// that did not make it and never implies Stage 5 is reached.
  Future<void> _settleConfirmation(
    Stage4DevelopmentArgs args,
    List<Stage4Question> selected,
    List<String> lines,
    Map<String, String> errors,
  ) async {
    if (!ref.mounted) return;
    await refreshQuestions();
    if (!ref.mounted || state.binding != args) return;

    // A failed refresh is said out loud. Silently keeping the old list would
    // show a selection state the server has already moved past. The shared
    // refresh already placed the recoverable message on state.
    final refreshError = state.questionsError;

    final verification = await _verifyConfirmedPool(args, selected);
    if (!ref.mounted) return;
    for (final id in verification.missing) {
      lines.add(
        '$id: not confirmed — the confirmed-question-pool readback does not '
        'contain it.',
      );
      errors[id] ??= 'The server does not hold this question as confirmed.';
    }
    if (verification.readFailed) {
      lines.add(
        'The confirmed-question-pool readback failed: '
        '${verification.readError}. Pool confirmation is unknown, so nothing is '
        'marked confirmed.',
      );
    }

    state = state.copyWith(
      confirming: false,
      confirmLines: lines,
      questionErrors: errors,
      questionsError: refreshError,
      clearQuestionsError: refreshError == null,
      confirmed: verification.allConfirmed && errors.isEmpty,
    );
  }

  /// The server's own answer to "which of these are confirmed?".
  Future<_PoolVerification> _verifyConfirmedPool(
    Stage4DevelopmentArgs args,
    List<Stage4Question> selected,
  ) async {
    final pool = await const StageFourFiveApi().confirmedPool(
      assessmentId: args.assessmentId,
      expectedRevision: args.expectedRevision,
      confirmationId: args.confirmationId,
    );
    if (!ref.mounted) return const _PoolVerification(readFailed: true);
    if (!pool.ok) {
      return _PoolVerification(
        readFailed: true,
        readError: pool.failure?.message ?? 'the read could not be completed.',
      );
    }
    final accepted = {for (final row in pool.value!) '${row['candidate_id']}'};
    final missing = [
      for (final question in selected)
        if (!accepted.contains(question.candidateId)) question.candidateId,
    ];
    return _PoolVerification(allConfirmed: missing.isEmpty, missing: missing);
  }
}

/// The outcome of the authoritative pool readback after a confirmation pass.
final class _PoolVerification {
  const _PoolVerification({
    this.allConfirmed = false,
    this.missing = const [],
    this.readFailed = false,
    this.readError,
  });

  /// True only when every ticked question is in the accepted pool.
  final bool allConfirmed;

  /// Ticked questions the pool does not hold.
  final List<String> missing;

  final bool readFailed;
  final String? readError;
}

/// A RFC 4122 v4 request id for a one-use consent decision. No UUID package is
/// needed for sixteen random bytes with the version and variant bits pinned.
final Random _consentRandom = Random.secure();

String _newRequestId() {
  final bytes = List<int>.generate(16, (_) => _consentRandom.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

/// Page-scoped: destroyed once no screen is watching it.
final stage4DevelopmentProvider =
    NotifierProvider.autoDispose<
      Stage4DevelopmentNotifier,
      Stage4DevelopmentState
    >(Stage4DevelopmentNotifier.new);
