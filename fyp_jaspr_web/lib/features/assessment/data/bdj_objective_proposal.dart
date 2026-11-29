/// Typed model of the governed BDJ research-objective proposal contract
/// (`bdj-objective-proposal/1`).
///
/// Everything here is decoded from a persisted server response. Nothing is
/// defaulted into existence: a proposal that the server did not return is not
/// rendered, and a field the server omitted stays `null` rather than being
/// filled with a plausible value.
///
/// Two vocabularies matter and must not be conflated:
///
/// * [BdjRecommendationStatus] — how strongly the *source* supports the
///   proposal (`MOST_SUGGESTED` needs a confirmed information gap,
///   `SUGGESTED` is exploratory).
/// * [BdjReviewState] / [BdjAdmission] — what the *entrepreneur* decided, and
///   separately whether the objective may proceed downstream. An `APPROVED`
///   decision is never an admission: admission is computed server-side and
///   currently reports `HELD` with `M2_UNCERTAINTY_LINK_REQUIRED`.
library;

/// `MOST_SUGGESTED` | `SUGGESTED`. The server also uses these as the two
/// allowed `recommendation_status` values; any other string is preserved
/// verbatim so an unexpected value is visible rather than silently coerced.
enum BdjRecommendationStatus {
  mostSuggested,
  suggested,
  unrecognised;

  static BdjRecommendationStatus parse(String? raw) => switch (raw) {
    'MOST_SUGGESTED' => BdjRecommendationStatus.mostSuggested,
    'SUGGESTED' => BdjRecommendationStatus.suggested,
    _ => BdjRecommendationStatus.unrecognised,
  };

  String get wire => switch (this) {
    BdjRecommendationStatus.mostSuggested => 'MOST_SUGGESTED',
    BdjRecommendationStatus.suggested => 'SUGGESTED',
    BdjRecommendationStatus.unrecognised => 'UNRECOGNISED',
  };

  /// Only a source-confirmed gap may be shown as the stronger category.
  bool get isSourceConfirmed => this == BdjRecommendationStatus.mostSuggested;
}

/// `PENDING` | `APPROVED` | `REJECTED`, as the proposal row records it.
enum BdjReviewState {
  pending,
  approved,
  rejected,
  unrecognised;

  /// The persisted vocabulary is the database check constraint
  /// ``ck_proposal_review_state``: ``CANDIDATE | APPROVED | REJECTED |
  /// REVIEWED | WITHDRAWN``. ``CANDIDATE`` is the undecided state and is what an
  /// unreviewed proposal actually carries, so it maps to [pending].
  ///
  /// ``PENDING`` is kept as an accepted synonym for forward compatibility, but
  /// it is not what the database stores. Before this mapping every unreviewed
  /// proposal rendered as "Review state unreadable", because the parser only
  /// knew ``PENDING``.
  static BdjReviewState parse(String? raw) => switch (raw) {
    'CANDIDATE' || 'PENDING' => BdjReviewState.pending,
    'APPROVED' => BdjReviewState.approved,
    'REJECTED' => BdjReviewState.rejected,
    _ => BdjReviewState.unrecognised,
  };

  bool get hasDecision =>
      this == BdjReviewState.approved || this == BdjReviewState.rejected;
}

/// `HELD` | `NOT_ADMISSIBLE`. Deliberately not a boolean: "held" means the
/// approval is valid but a separate requirement is unmet, which is not the
/// same as "not admissible".
enum BdjAdmissionState {
  /// The owner's approval has been recorded as an admission for this proposal.
  ///
  /// It is deliberately **not** an authority: an admission says the cited gap is
  /// worth researching, while question generation additionally needs its own
  /// exact-bound authorization. That distinction lives in `qgExecution` and in
  /// the QG authorization row, never in this state.
  admitted,
  held,
  notAdmissible,
  unrecognised;

  static BdjAdmissionState parse(String? raw) => switch (raw) {
    'ADMITTED' => BdjAdmissionState.admitted,
    'HELD' => BdjAdmissionState.held,
    'NOT_ADMISSIBLE' => BdjAdmissionState.notAdmissible,
    _ => BdjAdmissionState.unrecognised,
  };

  /// Admission was never granted, whatever the review state says.
  ///
  /// This stays `false` for [admitted] on purpose. Before 2026-11-25 the enum
  /// had no `admitted` member at all, so an admitted objective parsed as
  /// [unrecognised] and the Stage 3 card said "Admission unreadable" about a
  /// state the server had reported plainly. Adding the member fixes the
  /// reporting without turning an admission into a permission.
  bool get grantsDownstreamAuthority => false;
}

/// One citation from a proposal back to a confirmed M2 declaration.
///
/// `quote` is optional: the objective contract cites by identifier, and only
/// the legacy findings contract carries a verbatim quote.
final class BdjSourceRef {
  final String itemKey;
  final String answerRevisionId;
  final String itemVersionId;
  final String? quote;

  const BdjSourceRef({
    required this.itemKey,
    required this.answerRevisionId,
    required this.itemVersionId,
    this.quote,
  });

  factory BdjSourceRef.fromJson(Map<String, dynamic> json) => BdjSourceRef(
    itemKey: (json['item_key'] ?? '') as String,
    answerRevisionId: (json['answer_revision_id'] ?? '') as String,
    itemVersionId: (json['item_version_id'] ?? '') as String,
    quote: json['quote'] as String?,
  );

  /// Short form for dense UI: the item key plus the first block of the id.
  String get shortLabel =>
      '$itemKey · ${answerRevisionId.length > 8 ? answerRevisionId.substring(0, 8) : answerRevisionId}';
}

/// The model-authored content of one proposal, before any review state.
final class BdjRecommendation {
  final BdjRecommendationStatus status;
  final String problemType;

  /// Null for `SUGGESTED`. A non-null value here is the gap the source proves.
  final String? problem;

  final String researchObjective;
  final String reason;
  final List<BdjSourceRef> sourceRefs;

  const BdjRecommendation({
    required this.status,
    required this.problemType,
    required this.researchObjective,
    required this.reason,
    required this.sourceRefs,
    this.problem,
  });

  factory BdjRecommendation.fromJson(Map<String, dynamic> json) {
    final raw = json['source_refs'];
    return BdjRecommendation(
      status: BdjRecommendationStatus.parse(
        json['recommendation_status'] as String?,
      ),
      problemType: (json['problem_type'] ?? '') as String,
      problem: json['problem'] as String?,
      researchObjective: (json['research_objective'] ?? '') as String,
      reason: (json['reason'] ?? '') as String,
      sourceRefs: raw is List
          ? raw
                .whereType<Map>()
                .map(
                  (row) => BdjSourceRef.fromJson(row.cast<String, dynamic>()),
                )
                .toList(growable: false)
          : const [],
    );
  }

  /// A `MOST_SUGGESTED` proposal is only trustworthy when it names the answer
  /// that establishes the gap. The server enforces this; the UI re-checks so a
  /// malformed payload can never be presented as source-confirmed.
  bool get isProperlySourced =>
      !status.isSourceConfirmed || (problem != null && sourceRefs.isNotEmpty);
}

/// One persisted proposal plus the entrepreneur's review state for it.
final class BdjObjectiveProposal {
  final String proposalId;
  final BdjRecommendation recommendation;
  final BdjReviewState reviewState;

  /// True when this evaluate call inserted the row, false when it already
  /// existed. Null when the response came from a list/read rather than an
  /// evaluation.
  final bool? created;

  /// Whether the objective still applies to the confirmed source, as decided by
  /// the server. Null when the server did not report it — an older payload, or a
  /// single-row read — and never assumed to be applicable.
  final BdjObjectiveApplicability? applicability;

  const BdjObjectiveProposal({
    required this.proposalId,
    required this.recommendation,
    required this.reviewState,
    this.created,
    this.applicability,
  });

  factory BdjObjectiveProposal.fromJson(Map<String, dynamic> json) {
    final raw = json['applicability'];
    return BdjObjectiveProposal(
      proposalId: (json['proposal_id'] ?? '') as String,
      recommendation: BdjRecommendation.fromJson(json),
      reviewState: BdjReviewState.parse(json['review_state'] as String?),
      created: json['created'] as bool?,
      applicability: raw is Map
          ? BdjObjectiveApplicability.fromJson(raw.cast<String, dynamic>())
          : null,
    );
  }

  /// Rebuilds the same proposal with a new review state, so a decision can be
  /// reflected without refetching and without inventing any other field.
  BdjObjectiveProposal withReviewState(BdjReviewState state) =>
      BdjObjectiveProposal(
        proposalId: proposalId,
        recommendation: recommendation,
        reviewState: state,
        created: created,
        applicability: applicability,
      );
}

/// How the governed attempt was produced. `dispatched` is false for every
/// simulated run, which is the only mode currently authorised.
final class BdjExecution {
  final String executionMode;
  final String modelProvider;
  final bool dispatched;
  final String runId;
  final int? attemptNo;
  final String promptVersion;
  final String? promptSha256;
  final String? requestSha256;
  final String? outputSha256;
  final String? receiptOutcome;
  final bool reused;
  final String? contextPacketHash;

  const BdjExecution({
    required this.executionMode,
    required this.modelProvider,
    required this.dispatched,
    required this.runId,
    required this.promptVersion,
    required this.reused,
    this.attemptNo,
    this.promptSha256,
    this.requestSha256,
    this.outputSha256,
    this.receiptOutcome,
    this.contextPacketHash,
  });

  factory BdjExecution.fromJson(Map<String, dynamic> json) => BdjExecution(
    executionMode: (json['execution_mode'] ?? '') as String,
    modelProvider: (json['model_provider'] ?? '') as String,
    dispatched: json['dispatched'] == true,
    runId: (json['run_id'] ?? '') as String,
    attemptNo: (json['attempt_no'] as num?)?.toInt(),
    promptVersion: (json['prompt_version'] ?? '') as String,
    promptSha256: json['prompt_sha256'] as String?,
    requestSha256: json['request_sha256'] as String?,
    outputSha256: json['output_sha256'] as String?,
    receiptOutcome: json['receipt_outcome'] as String?,
    reused: json['reused'] == true,
    contextPacketHash: json['context_packet_hash'] as String?,
  );

  /// A simulated attempt never reaches a provider; the UI must say so rather
  /// than implying a live model produced the text.
  bool get isSimulated => executionMode.toUpperCase() == 'SIMULATED';
}

/// The envelope returned by `POST …/objective-proposals[/evaluate]`.
/// An objective a pass proposed that the assessment already held.
///
/// The server does not store a repeat, so the pass can return fewer proposals
/// than it asked for — including none. Without this block an empty result would
/// read as "the pass found no gap", which is a different and wrong conclusion.
///
/// [proposalId] names the row that already holds the objective, so the page can
/// point at it instead of describing it in the abstract. [reviewState] is why it
/// was blocked: `APPROVED` is committed scope, `CANDIDATE` is a decision already
/// in progress, `REJECTED` is a decision already made.
final class BdjObjectiveDuplicate {
  final int index;
  final String proposalId;
  final String reviewState;

  const BdjObjectiveDuplicate({
    required this.index,
    required this.proposalId,
    required this.reviewState,
  });

  factory BdjObjectiveDuplicate.fromJson(Map<String, dynamic> json) =>
      BdjObjectiveDuplicate(
        index: (json['index'] as num?)?.toInt() ?? 0,
        proposalId: (json['proposal_id'] ?? '') as String,
        reviewState: ((json['review_state'] ?? '') as String).toUpperCase(),
      );
}

final class BdjObjectiveEvaluation {
  final String contractVersion;
  final String assessmentId;
  final String confirmationId;
  final int confirmationRevision;
  final String contextId;
  final String? contextPacketHash;
  final String sourceFingerprint;
  final String outcome;
  final int proposalCount;
  final List<BdjObjectiveProposal> proposals;
  final List<BdjObjectiveDuplicate> duplicates;
  final BdjExecution? execution;
  final String findingAuthority;
  final String statusContract;

  const BdjObjectiveEvaluation({
    required this.contractVersion,
    required this.assessmentId,
    required this.confirmationId,
    required this.confirmationRevision,
    required this.contextId,
    required this.sourceFingerprint,
    required this.outcome,
    required this.proposalCount,
    required this.proposals,
    required this.findingAuthority,
    required this.statusContract,
    this.duplicates = const [],
    this.contextPacketHash,
    this.execution,
  });

  factory BdjObjectiveEvaluation.fromJson(Map<String, dynamic> json) {
    final raw = json['proposals'];
    final execution = json['execution'];
    return BdjObjectiveEvaluation(
      contractVersion: (json['contract_version'] ?? '') as String,
      assessmentId: (json['assessment_id'] ?? '') as String,
      confirmationId: (json['confirmation_id'] ?? '') as String,
      confirmationRevision:
          (json['confirmation_revision'] as num?)?.toInt() ?? 0,
      contextId: (json['context_id'] ?? '') as String,
      contextPacketHash: json['context_packet_hash'] as String?,
      sourceFingerprint: (json['source_fingerprint'] ?? '') as String,
      outcome: (json['outcome'] ?? '') as String,
      proposalCount: (json['proposal_count'] as num?)?.toInt() ?? 0,
      proposals: raw is List
          ? raw
                .whereType<Map>()
                .map(
                  (row) => BdjObjectiveProposal.fromJson(
                    row.cast<String, dynamic>(),
                  ),
                )
                .toList(growable: false)
          : const [],
      execution: execution is Map
          ? BdjExecution.fromJson(execution.cast<String, dynamic>())
          : null,
      duplicates: json['duplicates'] is List
          ? (json['duplicates'] as List)
                .whereType<Map>()
                .map(
                  (row) => BdjObjectiveDuplicate.fromJson(
                    row.cast<String, dynamic>(),
                  ),
                )
                .toList(growable: false)
          : const [],
      findingAuthority: (json['finding_authority'] ?? '') as String,
      statusContract: (json['status_contract'] ?? '') as String,
    );
  }

  /// Nothing was proposed. Distinct from a failure: the source may simply
  /// contain no information gap, which is a valid outcome.
  bool get isEmpty => proposals.isEmpty;
}

/// Why a governed objective pass may or may not still be performed.
///
/// The server decides this, and the interface renders the control from the
/// answer. It is deliberately not derivable from anything the client holds: an
/// empty proposal list, a remembered run id or an assessment-wide proposal count
/// can each disagree with what the evaluate route will actually do.
///
/// Contract `bdj-objective-generation/2`. The vocabulary changed on 2026-11-28
/// with the owner's cardinality instruction: eligibility is now a fact about
/// **capacity and outstanding decisions**, not about whether a pass has ever run.
/// `NOT_STARTED` and `ATTEMPT_SPENT` are gone, and their absence is the point —
/// a spent pass no longer withholds a new legitimate request. A client that still
/// parsed the old names would disable the control for every assessment that had
/// ever generated once, which is exactly the defect this contract replaces.
enum BdjGenerationReason {
  /// Capacity remains, nothing is pending, nothing is in flight. The only reason
  /// that offers the control.
  available,

  /// A generated objective has not been decided yet. Offering a second pass here
  /// would make "two of three approved" and "one slot left" true at once.
  awaitingDecision,

  /// A request is reserved and its receipt has not arrived. Dispatch would be
  /// refused, and the honest advice is to wait.
  inProgress,

  /// Three current applicable additional objectives are already approved.
  capacityExhausted,

  /// The ledger could not be read, or currentness/consent/authorization is
  /// unsatisfied. Treated as unavailable, never as available.
  unavailable,

  /// Every attempt slot this run holds is spent (``MAX_ATTEMPT_SLOT``). The
  /// route refuses a further pass with
  /// ``BDJ_OBJECTIVE_ATTEMPT_SLOTS_EXHAUSTED`` before dispatch, so the control
  /// must not be offered. Distinct from [capacityExhausted]: approval capacity
  /// may still remain, and only a new confirmed revision starts a fresh run.
  attemptsExhausted,

  /// A reason this client does not recognise. Rendered as unavailable.
  unrecognised;

  static BdjGenerationReason parse(Object? value) => switch (value) {
    'AVAILABLE' => BdjGenerationReason.available,
    'AWAITING_DECISION' => BdjGenerationReason.awaitingDecision,
    'IN_PROGRESS' => BdjGenerationReason.inProgress,
    'CAPACITY_EXHAUSTED' => BdjGenerationReason.capacityExhausted,
    'ATTEMPTS_EXHAUSTED' => BdjGenerationReason.attemptsExhausted,
    'UNAVAILABLE' => BdjGenerationReason.unavailable,
    _ => BdjGenerationReason.unrecognised,
  };

  /// Only this reason draws the generate control.
  bool get allowsGenerate => this == BdjGenerationReason.available;

  /// The copy shown when the control is withheld for this reason. Null when the
  /// reason offers the control, so a disabled control always has a stated cause.
  String? get withheldBecause => switch (this) {
    BdjGenerationReason.available => null,
    BdjGenerationReason.awaitingDecision =>
      'A generated objective is awaiting your decision.',
    BdjGenerationReason.inProgress => 'A generation request is still running.',
    BdjGenerationReason.capacityExhausted =>
      'Three additional objectives are already approved. Reject one to free a slot.',
    BdjGenerationReason.attemptsExhausted =>
      'An operational limit on generation spend has been reached for this '
          'declaration. Approving a proposal resets it; your declaration does '
          'not need to change.',
    BdjGenerationReason.unavailable =>
      'Objective generation is not currently available for this assessment.',
    BdjGenerationReason.unrecognised =>
      'Objective generation is not currently available for this assessment.',
  };
}

/// The server's answer to "can this context still be generated?".
final class BdjObjectiveGeneration {
  final String contract;
  final bool eligible;
  final BdjGenerationReason reason;
  final int attempts;

  /// The operational provider-cost budget, when a deployment adopts one.
  ///
  /// Zero means no breaker is adopted, which is the default: the entrepreneur
  /// may run as many passes as the approval capacity requires. This is NOT a
  /// cardinality rule and it is not derived from the approval cap — the server
  /// sends both numbers so the page can state them without inventing either.
  final int passAllowance;

  /// Passes reserved since the last approval. An approval resets it.
  final int passesSinceApproval;

  /// Null when the ledger could not be read, so "no run" is not inferred.
  final bool? runRecorded;

  /// The ledger state of the spent attempt, when there is one.
  final String? executionState;

  const BdjObjectiveGeneration({
    required this.contract,
    required this.eligible,
    required this.reason,
    required this.attempts,
    this.passAllowance = 0,
    this.passesSinceApproval = 0,
    this.runRecorded,
    this.executionState,
  });

  /// Absent block. A server that does not send this cannot authorise a dispatch,
  /// so the control is withheld rather than guessed at.
  static const unknown = BdjObjectiveGeneration(
    contract: '',
    eligible: false,
    reason: BdjGenerationReason.unrecognised,
    attempts: 0,
  );

  /// The control is drawn from [reason], not from [eligible] alone: a server
  /// that reports `eligible: true` with an unrecognised reason is not trusted.
  bool get canGenerate => eligible && reason.allowsGenerate;

  /// Whether an operational cost breaker is adopted at all.
  bool get hasPassBudget => passAllowance > 0;

  /// Passes left under the operational budget; null when no breaker is adopted.
  int? get passesRemaining =>
      hasPassBudget ? (passAllowance - passesSinceApproval).clamp(0, passAllowance) : null;

  factory BdjObjectiveGeneration.fromJson(Map<String, dynamic> json) {
    final attempts = (json['attempts'] as num?)?.toInt() ?? 0;
    final runRecorded = json['run_recorded'];
    return BdjObjectiveGeneration(
      contract: (json['contract'] ?? '') as String,
      eligible: json['eligible'] == true,
      reason: BdjGenerationReason.parse(json['reason']),
      attempts: attempts,
      passAllowance: (json['pass_allowance'] as num?)?.toInt() ?? 0,
      passesSinceApproval:
          (json['passes_since_approval'] as num?)?.toInt() ?? 0,
      runRecorded: runRecorded is bool ? runRecorded : null,
      executionState: json['execution_state'] as String?,
    );
  }
}

/// The server's approval budget for one confirmation.
///
/// Two numbers, and the interface must not merge them: [propose] is how many a
/// pass may propose (one, since the 2026-11-28 owner instruction), [approveCap]
/// is the most that may ever be approved (three). [remaining] is what is left of
/// the cap, and it is the only number a selection control may be measured
/// against — a client that allowed `propose` approvals per pass could offer a
/// fourth.
///
/// `approveCap` counts **additional** objectives only. The six fixed objectives
/// `O1..O6` are not part of this budget and cannot be approved or retired here,
/// so the active maximum is nine (six fixed plus three additional) and never
/// `approveCap` alone.
///
/// [unknown] is the absent case and is deliberately *not* an optimistic default:
/// a page that has not been told the budget cannot claim there is room, so the
/// selection control is withheld rather than allowed to fail at the server.
final class BdjObjectiveCapacity {
  final String contract;
  final int approved;
  final int approveCap;
  final int perPass;
  final int propose;
  final int remaining;

  /// The permanent fixed objectives the server counts. Sent by the server
  /// (`capacity.fixed`) so the page never has to know that the number is six.
  final int fixed;

  /// The ceiling on **active** objectives: `fixed + approveCap`. Sent by the
  /// server (`capacity.active_cap`) and used verbatim; the page must not
  /// recompute a maximum it was given, or the two can disagree.
  final int activeCap;

  const BdjObjectiveCapacity({
    required this.contract,
    required this.approved,
    required this.approveCap,
    required this.perPass,
    required this.propose,
    required this.remaining,
    this.fixed = 0,
    this.activeCap = 0,
  });

  static const unknown = BdjObjectiveCapacity(
    contract: '',
    approved: 0,
    approveCap: 0,
    perPass: 0,
    propose: 0,
    remaining: 0,
  );

  /// Whether this reading came from the server at all.
  bool get known => contract.isNotEmpty;

  /// How many further approvals the server will accept.
  int get canApproveMore => known ? remaining : 0;

  /// The cap has been reached: no pass is offered and no approval is accepted.
  bool get exhausted => known && remaining <= 0;

  /// The ceiling to show beside the current count, or null when unknown.
  ///
  /// Server-first: `active_cap` when it was sent, otherwise derived from the two
  /// halves the same response carries. Never a literal, and never a guess when
  /// the budget could not be read at all.
  int? get scopeCeiling {
    if (!known) return null;
    if (activeCap > 0) return activeCap;
    if (fixed > 0) return fixed + approveCap;
    return null;
  }

  factory BdjObjectiveCapacity.fromJson(Map<String, dynamic> json) =>
      BdjObjectiveCapacity(
        contract: (json['contract'] ?? '') as String,
        approved: (json['approved'] as num?)?.toInt() ?? 0,
        approveCap: (json['approve_cap'] as num?)?.toInt() ?? 0,
        perPass: (json['per_pass'] as num?)?.toInt() ?? 0,
        propose: (json['propose'] as num?)?.toInt() ?? 0,
        remaining: (json['remaining'] as num?)?.toInt() ?? 0,
        fixed: (json['fixed'] as num?)?.toInt() ?? 0,
        activeCap: (json['active_cap'] as num?)?.toInt() ?? 0,
      );
}

/// Whether an objective still applies to the source it would be researched on.
///
/// The server evaluates this per objective from the declarations it was
/// generated from, and reports it beside the decision rather than instead of it.
/// The two are different questions and the interface must keep them apart: an
/// `APPROVED` objective can be `AFFECTED`, and an objective can be
/// `STILL_APPLICABLE` and still be `REJECTED`.
///
/// `CANNOT_ESTABLISH` is not a failure to display. It is the honest answer when
/// the objective records no declarations, or when something it does not mention
/// moved — the page must say that rather than render an empty list and leave the
/// owner to guess whether the objective was judged or merely lost.
final class BdjObjectiveApplicability {
  static const stillApplicable = 'STILL_APPLICABLE';
  static const affected = 'AFFECTED';
  static const noLongerApplicable = 'NO_LONGER_APPLICABLE';
  static const cannotEstablish = 'CANNOT_ESTABLISH';

  final String outcome;
  final String reason;
  final List<String> items;

  /// Whether this applicability outcome leaves the objective holding the slot it
  /// already holds. It is **not** "this objective occupies a slot": decision
  /// state is a separate axis, and a REJECTED objective can reserve capacity
  /// while occupying none of it. Read `holds_slot` on the proposal row for the
  /// composed answer.
  final bool reservesCapacity;
  final int dependencyCount;
  final int changedCount;

  const BdjObjectiveApplicability({
    required this.outcome,
    required this.reason,
    this.items = const [],
    this.reservesCapacity = true,
    this.dependencyCount = 0,
    this.changedCount = 0,
  });

  factory BdjObjectiveApplicability.fromJson(Map<String, dynamic> json) =>
      BdjObjectiveApplicability(
        outcome: ((json['outcome'] ?? '') as String).toUpperCase(),
        reason: ((json['reason'] ?? '') as String).toUpperCase(),
        items:
            (json['items'] as List?)?.whereType<String>().toList(
              growable: false,
            ) ??
            const [],
        reservesCapacity: json['reserves_capacity'] != false,
        dependencyCount: (json['dependency_count'] as num?)?.toInt() ?? 0,
        changedCount: (json['changed_count'] as num?)?.toInt() ?? 0,
      );

  /// Only this outcome is silent. Everything else is stated on the card.
  bool get needsAttention => outcome != stillApplicable;

  /// `O1..O6` keys are what the business description calls these declarations,
  /// so they are the label; a bare uuid is the last resort.
  String get _named => items.isEmpty ? '' : items.join(', ');

  String get badgeLabel => switch (outcome) {
    affected => 'Needs review',
    noLongerApplicable => 'No longer applies',
    cannotEstablish => 'Scope unresolved',
    _ => 'Still applies',
  };

  String get tone => switch (outcome) {
    affected => 'warning',
    noLongerApplicable => 'danger',
    cannotEstablish => 'neutral',
    _ => 'success',
  };

  /// One sentence the owner can act on, naming the declarations that moved.
  String get explanation => switch ((outcome, reason)) {
    (affected, 'DEPENDENCY_SUPERSEDED') =>
      'Written against $_named, which has since been answered differently. '
          'Review it before relying on the result.',
    (noLongerApplicable, 'DEPENDENCY_WITHDRAWN') =>
      'The declaration it rests on was withdrawn: $_named. There is no ground '
          'left for this objective.',
    (cannotEstablish, 'NO_RECORDED_DEPENDENCIES') =>
      'It records no declarations, so whether it still applies cannot be '
          'checked. It is not being treated as current scope.',
    (cannotEstablish, 'UNCOVERED_CHANGE') =>
      'These declarations changed and this objective does not mention them: '
          '$_named. Whether it still applies cannot be established from its own '
          'references.',
    (cannotEstablish, 'SOURCE_FINGERPRINT_MISMATCH') =>
      'This objective was written against different confirmed content, so it '
          'cannot be placed against the current source.',
    (cannotEstablish, _) =>
      'The answer history could not be read, so whether this objective still '
          'applies cannot be established.',
    _ => 'Every declaration it was generated from is unchanged.',
  };
}

/// One objective from the confirmation that preceded this one.
///
/// Disclosure only. It is not in scope, cannot be acted on, and does not count
/// toward the approval budget.
final class BdjObjectivePriorObjective {
  final String proposalId;
  final String? researchObjective;
  final BdjObjectiveApplicability? applicability;

  const BdjObjectivePriorObjective({
    required this.proposalId,
    this.researchObjective,
    this.applicability,
  });

  factory BdjObjectivePriorObjective.fromJson(Map<String, dynamic> json) {
    final raw = json['applicability'];
    return BdjObjectivePriorObjective(
      proposalId: (json['proposal_id'] ?? '') as String,
      researchObjective: json['research_objective'] as String?,
      applicability: raw is Map
          ? BdjObjectiveApplicability.fromJson(raw.cast<String, dynamic>())
          : null,
    );
  }
}

/// One objective proposed under an earlier confirmation of this assessment.
///
/// Read-only, and never in scope. A confirmed revision is a rebuild, so the
/// objectives approved against older content do not consume the current
/// approval budget — but they are still part of the record and must not vanish
/// from the page. [originRevision] is what the card is labelled with.
final class BdjObjectiveHistoryEntry {
  final String proposalId;
  final int? originRevision;
  final String? researchObjective;
  final BdjReviewState reviewState;
  final BdjObjectiveApplicability? applicability;

  const BdjObjectiveHistoryEntry({
    required this.proposalId,
    required this.reviewState,
    this.originRevision,
    this.researchObjective,
    this.applicability,
  });

  factory BdjObjectiveHistoryEntry.fromJson(Map<String, dynamic> json) {
    final raw = json['applicability'];
    return BdjObjectiveHistoryEntry(
      proposalId: (json['proposal_id'] ?? '') as String,
      originRevision: (json['origin_revision'] as num?)?.toInt(),
      researchObjective: json['research_objective'] as String?,
      reviewState: BdjReviewState.parse(json['review_state'] as String?),
      applicability: raw is Map
          ? BdjObjectiveApplicability.fromJson(raw.cast<String, dynamic>())
          : null,
    );
  }
}

/// The complete record of earlier objectives, with its own counts.
///
/// The counts are stated by the server rather than derived here. "Nothing is in
/// force at this revision" and "nothing was ever proposed" are different facts,
/// and a page that computed its own total could render them identically.
final class BdjObjectiveHistory {
  final bool available;
  final bool complete;
  final int proposed;
  final int approved;
  final int rejected;
  final List<BdjObjectiveHistoryEntry> objectives;

  const BdjObjectiveHistory({
    this.available = false,
    this.complete = false,
    this.proposed = 0,
    this.approved = 0,
    this.rejected = 0,
    this.objectives = const [],
  });

  static const unknown = BdjObjectiveHistory();

  bool get isEmpty => objectives.isEmpty;

  factory BdjObjectiveHistory.fromJson(Map<String, dynamic> json) {
    final counts = json['counts'];
    int tally(String key) =>
        counts is Map ? ((counts[key] as num?)?.toInt() ?? 0) : 0;
    final rows = json['objectives'];
    return BdjObjectiveHistory(
      available: json['available'] == true,
      complete: json['complete'] == true,
      proposed: tally('proposed'),
      approved: tally('approved'),
      rejected: tally('rejected'),
      objectives: rows is List
          ? rows
                .whereType<Map>()
                .map(
                  (row) => BdjObjectiveHistoryEntry.fromJson(
                    row.cast<String, dynamic>(),
                  ),
                )
                .toList(growable: false)
          : const [],
    );
  }
}

/// What is in scope now, and what became of the scope that preceded it.
///
/// The two populations are kept apart on purpose. [current] is this
/// confirmation and is the only thing that contributes objectives or capacity.
/// [previousApproved] answers the question the page used to leave open — when
/// three approved objectives stopped being shown, were they judged inapplicable
/// or simply lost? — without promoting any of them.
///
/// [carryForward] states the policy in the payload so the interface cannot
/// present the disclosure as scope: automatic promotion across a confirmation is
/// not implemented, and an objective listed under [previousApproved] has no
/// decision surface here.
final class BdjObjectiveScope {
  final String confirmationId;
  final String carryForward;
  final int currentStillApplicable;
  final int currentAffected;
  final int currentNoLongerApplicable;
  final int currentCannotEstablish;
  final String? previousConfirmationId;
  final int? previousConfirmationRevision;
  final List<String> previousChangedItems;
  final List<BdjObjectivePriorObjective> previousApproved;
  final bool previousAvailable;

  /// The complete record of objectives proposed under earlier confirmations.
  /// Not in scope and not counted; shown so a rebuild never looks like loss.
  final BdjObjectiveHistory history;

  const BdjObjectiveScope({
    this.confirmationId = '',
    this.carryForward = '',
    this.currentStillApplicable = 0,
    this.currentAffected = 0,
    this.currentNoLongerApplicable = 0,
    this.currentCannotEstablish = 0,
    this.previousConfirmationId,
    this.previousConfirmationRevision,
    this.previousChangedItems = const [],
    this.previousApproved = const [],
    this.previousAvailable = false,
    this.history = BdjObjectiveHistory.unknown,
  });

  static const unknown = BdjObjectiveScope();

  bool get known => confirmationId.isNotEmpty;

  /// True when there is something to disclose: a previous confirmation that
  /// committed scope, or declarations that moved since it.
  bool get hasDisclosure =>
      known && (previousApproved.isNotEmpty || previousChangedItems.isNotEmpty);

  factory BdjObjectiveScope.fromJson(Map<String, dynamic> json) {
    final current = json['current'];
    final previous = json['previous_confirmation'];
    final previousMap = previous is Map
        ? previous.cast<String, dynamic>()
        : const <String, dynamic>{};
    final approved = previousMap['approved'];
    int tally(String key) =>
        current is Map ? ((current[key] as num?)?.toInt() ?? 0) : 0;
    return BdjObjectiveScope(
      confirmationId: (json['confirmation_id'] ?? '') as String,
      carryForward: (json['carry_forward'] ?? '') as String,
      currentStillApplicable: tally(BdjObjectiveApplicability.stillApplicable),
      currentAffected: tally(BdjObjectiveApplicability.affected),
      currentNoLongerApplicable: tally(
        BdjObjectiveApplicability.noLongerApplicable,
      ),
      currentCannotEstablish: tally(BdjObjectiveApplicability.cannotEstablish),
      previousConfirmationId: previousMap['confirmation_id'] as String?,
      previousConfirmationRevision:
          (previousMap['confirmation_revision'] as num?)?.toInt(),
      previousChangedItems:
          (previousMap['changed_items'] as List?)
              ?.whereType<Map>()
              .map(
                (row) => (row['item_key'] ?? row['item_version_id'] ?? '')
                    .toString(),
              )
              .where((label) => label.isNotEmpty)
              .toList(growable: false) ??
          const [],
      previousApproved: approved is List
          ? approved
                .whereType<Map>()
                .map(
                  (row) => BdjObjectivePriorObjective.fromJson(
                    row.cast<String, dynamic>(),
                  ),
                )
                .toList(growable: false)
          : const [],
      previousAvailable: previousMap['available'] == true,
      history: json['history'] is Map
          ? BdjObjectiveHistory.fromJson(
              (json['history'] as Map).cast<String, dynamic>(),
            )
          : BdjObjectiveHistory.unknown,
    );
  }
}

/// The list envelope from `GET …/objective-proposals`. It carries no execution
/// block because it reads persisted rows rather than performing a run.
final class BdjObjectiveProposalList {
  final String assessmentId;
  final String contextId;
  final int proposalCount;
  final List<BdjObjectiveProposal> proposals;

  /// Whether a governed pass can still be performed for this exact context.
  final BdjObjectiveGeneration generation;

  /// How many additional objectives may still be approved, per the server.
  final BdjObjectiveCapacity capacity;

  /// Scope stated rather than implied.
  final BdjObjectiveScope scope;

  const BdjObjectiveProposalList({
    required this.assessmentId,
    required this.contextId,
    required this.proposalCount,
    required this.proposals,
    this.generation = BdjObjectiveGeneration.unknown,
    this.capacity = BdjObjectiveCapacity.unknown,
    this.scope = BdjObjectiveScope.unknown,
  });

  factory BdjObjectiveProposalList.fromJson(Map<String, dynamic> json) {
    final raw = json['proposals'];
    final generation = json['generation'];
    final capacity = json['capacity'];
    return BdjObjectiveProposalList(
      assessmentId: (json['assessment_id'] ?? '') as String,
      contextId: (json['context_id'] ?? '') as String,
      proposalCount: (json['proposal_count'] as num?)?.toInt() ?? 0,
      proposals: raw is List
          ? raw
                .whereType<Map>()
                .map(
                  (row) => BdjObjectiveProposal.fromJson(
                    row.cast<String, dynamic>(),
                  ),
                )
                .toList(growable: false)
          : const [],
      generation: generation is Map
          ? BdjObjectiveGeneration.fromJson(generation.cast<String, dynamic>())
          : BdjObjectiveGeneration.unknown,
      capacity: capacity is Map
          ? BdjObjectiveCapacity.fromJson(capacity.cast<String, dynamic>())
          : BdjObjectiveCapacity.unknown,
      scope: json['scope'] is Map
          ? BdjObjectiveScope.fromJson(
              (json['scope'] as Map).cast<String, dynamic>(),
            )
          : BdjObjectiveScope.unknown,
    );
  }
}

/// Single-proposal readback. Adds the stored validation status and the
/// execution mode that produced the row.
final class BdjProposalReadback {
  final String contractVersion;
  final String proposalId;
  final String assessmentId;
  final int confirmationRevision;
  final String contextId;
  final String? contextPacketHash;
  final String sourceFingerprint;
  final BdjRecommendation recommendation;
  final String executionMode;
  final String validationStatus;
  final BdjReviewState reviewState;

  /// Persisted provenance of the row being displayed. `null` when the server
  /// did not report it (an older payload), never guessed from the page context.
  final String? modelProvider;
  final String? modelRequested;
  final String? modelReturned;
  final String? promptVersion;

  const BdjProposalReadback({
    required this.contractVersion,
    required this.proposalId,
    required this.assessmentId,
    required this.confirmationRevision,
    required this.contextId,
    required this.sourceFingerprint,
    required this.recommendation,
    required this.executionMode,
    required this.validationStatus,
    required this.reviewState,
    this.contextPacketHash,
    this.modelProvider,
    this.modelRequested,
    this.modelReturned,
    this.promptVersion,
  });

  factory BdjProposalReadback.fromJson(Map<String, dynamic> json) {
    final recommendation = json['recommendation'];
    return BdjProposalReadback(
      contractVersion: (json['contract_version'] ?? '') as String,
      proposalId: (json['proposal_id'] ?? '') as String,
      assessmentId: (json['assessment_id'] ?? '') as String,
      confirmationRevision:
          (json['confirmation_revision'] as num?)?.toInt() ?? 0,
      contextId: (json['context_id'] ?? '') as String,
      contextPacketHash: json['context_packet_hash'] as String?,
      sourceFingerprint: (json['source_fingerprint'] ?? '') as String,
      recommendation: recommendation is Map
          ? BdjRecommendation.fromJson(recommendation.cast<String, dynamic>())
          : BdjRecommendation.fromJson(const {}),
      executionMode: (json['execution_mode'] ?? '') as String,
      validationStatus: (json['validation_status'] ?? '') as String,
      reviewState: BdjReviewState.parse(json['review_state'] as String?),
      modelProvider: _executionText(json, 'model_provider'),
      modelRequested: _executionText(json, 'model_requested'),
      modelReturned: _executionText(json, 'model_returned'),
      promptVersion: _executionText(json, 'prompt_version'),
    );
  }

  /// Reads one provenance field from the additive `execution` block, falling
  /// back to the top level so a payload without the block still parses.
  static String? _executionText(Map<String, dynamic> json, String key) {
    final block = json['execution'];
    if (block is Map) {
      final value = block[key];
      if (value is String && value.isNotEmpty) return value;
    }
    final top = json[key];
    return top is String && top.isNotEmpty ? top : null;
  }
}

/// Approval and admission, kept as two separate facts.
///
/// `admissionState` is `HELD` while the approved objective has no confirmed
/// uncertainty link, and `NOT_ADMISSIBLE` when the proposal was not approved.
/// In both cases every downstream authority flag is false.
final class BdjAdmission {
  final BdjAdmissionState state;
  final String? reason;
  final String? pendingRequirement;
  final String? uncertaintyLink;
  final bool qjExecution;
  final bool qgExecution;
  final bool fieldingAuthorized;

  const BdjAdmission({
    required this.state,
    required this.qjExecution,
    required this.qgExecution,
    required this.fieldingAuthorized,
    this.reason,
    this.pendingRequirement,
    this.uncertaintyLink,
  });

  factory BdjAdmission.fromJson(Map<String, dynamic> json) => BdjAdmission(
    state: BdjAdmissionState.parse(json['admission_state'] as String?),
    reason: json['admission_reason'] as String?,
    pendingRequirement: json['pending_requirement'] as String?,
    uncertaintyLink: json['uncertainty_link'] as String?,
    qjExecution: json['qj_execution'] == true,
    qgExecution: json['qg_execution'] == true,
    fieldingAuthorized: json['fielding_authorized'] == true,
  );

  /// The one sentence a reviewer must see next to any APPROVED badge.
  String get summary => switch (state) {
    BdjAdmissionState.admitted =>
      'Approved by you and admitted for question generation'
          '${reason == null ? '' : ' ($reason)'}. Admission is not a fielding '
          'or publication permission.',
    BdjAdmissionState.held =>
      'Approved by you, but not admitted for question generation yet'
          '${reason == null ? '' : ' ($reason)'}.',
    BdjAdmissionState.notAdmissible =>
      'Not admissible${reason == null ? '' : ' ($reason)'}.',
    BdjAdmissionState.unrecognised =>
      'Admission state could not be read from the server.',
  };
}

/// The envelope returned by `POST …/{proposal_id}/decision` and by its GET.
final class BdjObjectiveDecision {
  final String contractVersion;
  final String proposalId;
  final String assessmentId;
  final int confirmationRevision;
  final String contextId;
  final String sourceFingerprint;

  /// `APPROVED` | `REJECTED` exactly as stored.
  final String decision;

  final String decisionId;
  final String? decidedAt;
  final String? note;

  /// True when this call inserted the decision, false when the same decision
  /// already existed. Null for a read.
  final bool? decisionCreated;

  final BdjReviewState reviewState;
  final BdjAdmission admission;

  const BdjObjectiveDecision({
    required this.contractVersion,
    required this.proposalId,
    required this.assessmentId,
    required this.confirmationRevision,
    required this.contextId,
    required this.sourceFingerprint,
    required this.decision,
    required this.decisionId,
    required this.reviewState,
    required this.admission,
    this.decidedAt,
    this.note,
    this.decisionCreated,
  });

  factory BdjObjectiveDecision.fromJson(Map<String, dynamic> json) {
    final admission = json['admission'];
    return BdjObjectiveDecision(
      contractVersion: (json['contract_version'] ?? '') as String,
      proposalId: (json['proposal_id'] ?? '') as String,
      assessmentId: (json['assessment_id'] ?? '') as String,
      confirmationRevision:
          (json['confirmation_revision'] as num?)?.toInt() ?? 0,
      contextId: (json['context_id'] ?? '') as String,
      sourceFingerprint: (json['source_fingerprint'] ?? '') as String,
      decision: (json['decision'] ?? '') as String,
      decisionId: (json['decision_id'] ?? '') as String,
      decidedAt: json['decided_at'] as String?,
      note: json['note'] as String?,
      decisionCreated: json['decision_created'] as bool?,
      reviewState: BdjReviewState.parse(json['review_state'] as String?),
      admission: admission is Map
          ? BdjAdmission.fromJson(admission.cast<String, dynamic>())
          : const BdjAdmission(
              state: BdjAdmissionState.unrecognised,
              qjExecution: false,
              qgExecution: false,
              fieldingAuthorized: false,
            ),
    );
  }

  bool get isApproved => decision == 'APPROVED';
  bool get isRejected => decision == 'REJECTED';
}
