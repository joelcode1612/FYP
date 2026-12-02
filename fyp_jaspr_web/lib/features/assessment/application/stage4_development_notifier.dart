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

import 'package:jaspr_riverpod/jaspr_riverpod.dart';

import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';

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
    this.error,
    this.objectives = Stage4ObjectiveSet.empty,
    this.selectedObjectiveIds = const {},
    this.quantity = 10,
    this.generating = false,
    this.batch,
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
  });

  static const initial = Stage4DevelopmentState();

  /// The workspace assessment this state belongs to, so [bind] can tell a
  /// re-render from a different assessment.
  final String? marketplaceAssessmentId;

  /// The M2 identities this state was built for. Null until the binding has
  /// resolved.
  final Stage4DevelopmentArgs? binding;

  final bool loading;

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

  /// True once at least one question has been confirmed in this session.
  final bool confirmed;

  bool get hasBatch => batch != null;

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

  Stage4DevelopmentState copyWith({
    String? marketplaceAssessmentId,
    Stage4DevelopmentArgs? binding,
    bool? loading,
    String? error,
    bool clearError = false,
    Stage4ObjectiveSet? objectives,
    Set<String>? selectedObjectiveIds,
    int? quantity,
    bool? generating,
    QgBatchResult? batch,
    String? generationMessage,
    bool clearGenerationMessage = false,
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
  }) => Stage4DevelopmentState(
    marketplaceAssessmentId:
        marketplaceAssessmentId ?? this.marketplaceAssessmentId,
    binding: binding ?? this.binding,
    loading: loading ?? this.loading,
    error: clearError ? null : (error ?? this.error),
    objectives: objectives ?? this.objectives,
    selectedObjectiveIds: selectedObjectiveIds ?? this.selectedObjectiveIds,
    quantity: quantity ?? this.quantity,
    generating: generating ?? this.generating,
    batch: batch ?? this.batch,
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
  );
}

/// The one place Stage 4's state changes.
class Stage4DevelopmentNotifier extends Notifier<Stage4DevelopmentState> {
  final Map<String, List<String>> _v7Intentions = {};
  Stage4DevelopmentPorts get _ports => ref.read(stage4DevelopmentPortsProvider);

  @override
  Stage4DevelopmentState build() => Stage4DevelopmentState.initial;

  /// Binds to one marketplace assessment and reads its objective set.
  ///
  /// Idempotent for the same assessment: calling it twice would otherwise
  /// re-issue every eligibility read on every rebuild. A *different* assessment
  /// resets everything, because carrying a selection across assessments would
  /// let a request name an objective the new assessment does not have.
  Future<void> bind(String marketplaceAssessmentId) async {
    if (state.marketplaceAssessmentId == marketplaceAssessmentId &&
        (state.loading || state.objectives.objectives.isNotEmpty)) {
      return;
    }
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
    if (!ref.mounted) return;
    if (args == null) {
      state = state.copyWith(
        loading: false,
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
    final args = state.binding;
    if (args == null) return;
    state = state.copyWith(
      loading: true,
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
    final listed = await _ports.proposals.list(
      assessmentId: args.assessmentId,
      expectedRevision: args.expectedRevision,
      contextId: args.contextId,
    );
    if (!ref.mounted) return;
    final proposals = listed.ok
        ? listed.value!.proposals
        : const <BdjObjectiveProposal>[];
    final capacity = listed.ok
        ? listed.value!.capacity
        : BdjObjectiveCapacity.unknown;

    // The candidate read and the per-objective eligibility reads are
    // independent of each other, so they run together. A waterfall here is what
    // previously left this surface reading for the better part of a minute on a
    // six-objective assessment, which reads as a hang rather than as a load.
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
    final eligibilityEntries = await eligibilityFuture;
    if (!ref.mounted) return;

    final eligibilityByProposal = <String, QgEligibility>{
      for (final entry in eligibilityEntries)
        if (entry != null) entry.key: entry.value,
    };

    final candidates = candidatesResult.ok
        ? candidatesResult.value!
        : const <QgCandidate>[];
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

    final transport = _ports.stageFourFive;
    if (transport is! StageFourFiveApi) {
      // No canonical read on this transport, so the legacy readback is the only
      // source the page has. Its failure is then the page's failure, and the
      // message is the one it produced rather than a generic substitute.
      if (!listed.ok) {
        state = state.copyWith(
          loading: false,
          error:
              listed.failure?.message ??
              'The research objectives could not be read for this assessment.',
        );
        return;
      }
    }
    if (transport is StageFourFiveApi) {
      final canonical = await transport.canonicalObjectives(
        assessmentId: args.assessmentId,
        confirmationId: args.confirmationId,
        contextId: args.contextId,
      );
      if (!ref.mounted) return;
      if (!canonical.ok) {
        state = state.copyWith(
          loading: false,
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
            generatable: row['eligible'] == true,
            measurementReady: row['measurement_ready'] == true,
            existingQuestions: counts['${row['objective_id']}'] ?? 0,
            eligibilityRead: true,
            holdReason: row['eligible'] == true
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
      objectives: set,
      selectedObjectiveIds: preselected,
      questions: _project(candidates),
      selectedQuestionIds: {
        for (final candidate in candidates)
          if (candidate.selectionActive) candidate.candidateId,
      },
      confirmed:
          candidates.any((c) => c.selectionActive) &&
          candidates
              .where((c) => c.selectionActive)
              .every((c) => c.selectionConfirmed),
      questionsRead: candidatesResult.ok,
      questionsError: candidatesResult.ok
          ? null
          : candidatesResult.failure?.message ??
                'The generated questions could not be read.',
      clearQuestionsError: candidatesResult.ok,
    );
  }

  /// Projects persisted candidates into the surface's question rows.
  ///
  /// Ordered by objective, then newest first within an objective: the reference
  /// groups the cards by objective, and a retry that produced a second candidate
  /// for one objective belongs directly under the first.
  List<Stage4Question> _project(List<QgCandidate> candidates) {
    final ordered = [...candidates]
      ..sort((a, b) {
        final byObjective = a.objectiveId.compareTo(b.objectiveId);
        if (byObjective != 0) return byObjective;
        return (b.createdAt ?? '').compareTo(a.createdAt ?? '');
      });
    return [for (final candidate in ordered) _question(candidate)];
  }

  Stage4Question _question(QgCandidate candidate) {
    if (candidate.candidateId.startsWith('v7:')) {
      return Stage4Question(
        candidate: candidate,
        objectiveId: candidate.objectiveId,
        eligibleForSelection: candidate.eligibleForSelection == true,
        intentionOverride: _v7Intentions[candidate.candidateId],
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
    );
  }

  // -- objective selection ---------------------------------------------------

  void toggleObjective(String objectiveId) {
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
    state = state.copyWith(
      selectedObjectiveIds: {
        for (final objective in state.objectives.generatable)
          objective.objectiveId,
      },
      clearGenerationMessage: true,
    );
  }

  void clearObjectives() {
    state = state.copyWith(
      selectedObjectiveIds: const {},
      clearGenerationMessage: true,
    );
  }

  void setQuantity(int quantity) {
    // Clamped to the range the server accepts (1–20). A value outside it is a
    // request the server refuses, and the control cannot express it anyway.
    final next = quantity.clamp(1, 20);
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
    if (args == null || state.generating) return;

    final selected = [
      for (final objective in state.objectives.objectives)
        if (state.selectedObjectiveIds.contains(objective.objectiveId))
          objective,
    ];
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
    // only the candidate list says what is actually persisted. Building the
    // cards from the batch response is how a refused objective would render as
    // an empty question rather than as a refusal.
    final refreshed = await _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    if (!ref.mounted) return;

    final candidates = refreshed.ok ? refreshed.value! : const <QgCandidate>[];
    state = state.copyWith(
      generating: false,
      batch: batch,
      generationFailed: batch.shortfall > 0 && batch.questionsReturned == 0,
      generationMessage: _batchSentence(batch),
      questions: refreshed.ok ? _project(candidates) : state.questions,
      questionsRead: refreshed.ok,
      questionsError: refreshed.ok
          ? null
          : refreshed.failure?.message ??
                'The generated questions could not be re-read after the batch.',
      clearQuestionsError: refreshed.ok,
      selectedQuestionIds: const {},
      confirmLines: const [],
      confirmed: false,
    );
  }

  Future<void> _generateCanonical(
    Stage4DevelopmentArgs args,
    List<Stage4Objective> selected,
  ) async {
    if (selected.isEmpty ||
        selected.any(
          (o) => !o.generatable || o.objectiveId.startsWith('proposal:'),
        ))
      return;
    state = state.copyWith(generating: true, clearGenerationMessage: true);
    final result = await _ports.generation.generateV7(
      assessmentId: args.assessmentId,
      confirmationId: args.confirmationId,
      contextId: args.contextId,
      objectiveIds: selected.map((o) => o.objectiveId).toList(),
      quantity: state.quantity,
    );
    if (!ref.mounted) return;
    if (!result.ok) {
      state = state.copyWith(
        generating: false,
        generationFailed: true,
        generationMessage: result.failure?.message ?? 'Generation refused.',
      );
      return;
    }
    final run = result.value!;
    final refreshed = await _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    if (!ref.mounted) return;
    state = state.copyWith(
      generating: false,
      batch: QgBatchResult(
        contractVersion: 'P1-QG-FIXED-OPTION-1.0',
        results: const [],
        requested: state.quantity,
        completed: run.dispatches,
        refused: run.failedRequests,
        persisted: run.questions.length,
        combinedPrompt: false,
        questionsRequested: run.requestedCount,
        questionsReturned: run.generatedCount,
        shortfall: run.shortfall,
        objectivesAttempted: selected.length,
        dispatchesModel: true,
      ),
      generationMessage:
          'Sequential individual requests returned ${run.generatedCount} of ${run.requestedCount} requested new questions. Shortfall: ${run.shortfall}. Review is required before selection.',
      generationFailed: false,
      questions: refreshed.ok ? _project(refreshed.value!) : state.questions,
      questionsRead: refreshed.ok,
      questionsError: refreshed.ok ? null : refreshed.failure?.message,
      clearQuestionsError: refreshed.ok,
    );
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

  // -- question selection ----------------------------------------------------

  void toggleQuestion(String candidateId) {
    final question = _questionById(candidateId);
    if (question == null || !question.eligibleForSelection) return;
    final next = {...state.selectedQuestionIds};
    if (!next.remove(candidateId)) next.add(candidateId);
    state = state.copyWith(selectedQuestionIds: next);
  }

  void selectAllQuestions() {
    state = state.copyWith(
      selectedQuestionIds: {
        for (final question in state.selectableQuestions) question.candidateId,
      },
    );
  }

  void clearQuestions() {
    state = state.copyWith(selectedQuestionIds: const {});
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
      _v7Intentions[candidateId] = codes;
      state = state.copyWith(
        questions: _project(state.questions.map((q) => q.candidate).toList()),
      );
      return;
    }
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
    final refreshed = await _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    if (!ref.mounted) return;
    state = state.copyWith(
      clearBusyQuestion: true,
      questions: refreshed.ok ? _project(refreshed.value!) : state.questions,
      // A refresh that fails is stated, never swallowed: the card would
      // otherwise show a review state the server has already moved past.
      questionsError: refreshed.ok
          ? null
          : refreshed.failure?.message ??
                'The question list could not be refreshed. Reload the page '
                    'before acting on it.',
      clearQuestionsError: refreshed.ok,
      questionErrors: {
        for (final entry in state.questionErrors.entries)
          if (entry.key != candidateId) entry.key: entry.value,
      },
    );
  }

  Future<void> reviewV7Question(String candidateId, String decision) async {
    final args = state.binding;
    if (args == null || state.busyQuestionId != null) return;
    state = state.copyWith(busyQuestionId: candidateId);
    final result = await const StageFourFiveApi().v7Review(
      assessmentId: args.assessmentId,
      candidateId: candidateId,
      decision: decision,
    );
    if (!ref.mounted) return;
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
    final refreshed = await _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    if (!ref.mounted) return;
    state = state.copyWith(
      clearBusyQuestion: true,
      questions: refreshed.ok ? _project(refreshed.value!) : state.questions,
      questionsError: refreshed.ok
          ? null
          : refreshed.failure?.message ??
                'The question list could not be refreshed. Reload the page '
                    'before acting on it.',
      clearQuestionsError: refreshed.ok,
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
    final refreshed = await _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    if (!ref.mounted) return;
    state = state.copyWith(
      clearBusyQuestion: true,
      questions: refreshed.ok ? _project(refreshed.value!) : state.questions,
      questionsError: refreshed.ok
          ? null
          : refreshed.failure?.message ??
                'The question list could not be refreshed. Reload the page '
                    'before acting on it.',
      clearQuestionsError: refreshed.ok,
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

    state = state.copyWith(
      confirming: true,
      confirmLines: const [],
      confirmed: false,
      clearGenerationMessage: true,
    );

    final lines = <String>[];
    final errors = <String, String>{};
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
        if (!result.ok)
          errors[question.candidateId] =
              result.failure?.message ?? 'Removal refused.';
        else
          lines.add(
            '${question.candidateId}: removed from the current selection.',
          );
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
    final refreshed = await _ports.stageFourFive.candidates(
      assessmentId: args.assessmentId,
    );
    if (!ref.mounted) return;

    // A failed refresh is said out loud. Silently keeping the old list would
    // show a selection state the server has already moved past.
    final refreshError = refreshed.ok
        ? null
        : refreshed.failure?.message ??
              'The question list could not be refreshed after confirmation. '
                  'Reload the page before acting on it.';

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
      questions: refreshed.ok ? _project(refreshed.value!) : state.questions,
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

/// Page-scoped: destroyed once no screen is watching it.
final stage4DevelopmentProvider =
    NotifierProvider.autoDispose<
      Stage4DevelopmentNotifier,
      Stage4DevelopmentState
    >(Stage4DevelopmentNotifier.new);
