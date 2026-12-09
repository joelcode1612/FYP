/// Transport for the single governed Direct-QG generation step.
///
/// The route this calls performs eligibility, authorization issuance and
/// generation as one attempt. The client therefore sends only the objective the
/// owner approved: it never sends an admission id, an authorization id or a
/// measurement id, because those are the server's conclusions rather than the
/// caller's assertions.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

const String _base = '/api/v1/m2/assessments';

/// Refusal codes the panel branches on. Wording always comes from the server.
abstract final class QgGenerationCodes {
  /// Contract 2.1 persistence is additive and lives in migration
  /// `20261124_05_objective_authority`. Until a deployment applies it, this is
  /// the honest answer instead of a server error.
  static const schemaNotAdopted = 'QG_AUTHORITY_SCHEMA_NOT_ADOPTED';
  static const consentAbsent = 'AI_PROCESSING_QG_CONSENT_ABSENT';
  static const providerNotConfigured = 'PROVIDER_NOT_CONFIGURED';
  static const measurementNotFound = 'MEASUREMENT_NOT_FOUND';
  static const proposedFormatRequired =
      'QG_PROPOSED_MEASUREMENT_FORMAT_REQUIRED';

  /// The one attempt this objective is allowed has already been taken. Unlike
  /// the codes above this is not a malfunction and not a missing permission: the
  /// attempt happened and consumed both the authorization and the grant, so the
  /// only lawful next step is a recovery the owner authorises explicitly.
  static const alreadySpent = 'QG_AUTHORIZATION_ALREADY_SPENT';
  static const authorizationConsumed = 'QG_AUTHORIZATION_CONSUMED';
  static const consentConsumed = 'QG_CONSENT_ALREADY_CONSUMED';

  /// True when the refusal means "this objective has used its one attempt".
  static bool isSpent(String? code) =>
      code == alreadySpent ||
      code == authorizationConsumed ||
      code == consentConsumed;
}

/// Whether a separately authorised recovery of one objective is possible.
///
/// Read-only: fetching this grants nothing and reserves nothing. It exists so the
/// interface can show the exact act it is about to ask the owner to authorise,
/// instead of offering a "try again" button that the server would refuse.
final class QgRecoveryState {
  final bool available;
  final String? priorAuthorizationId;
  final bool alreadyRequested;
  final bool consentGrantAvailable;

  /// The first unmet precondition, in the order dispatch would meet it.
  final String? blockedBy;

  /// The body to POST to the generate route, or null when nothing may be
  /// requested right now.
  final Map<String, dynamic>? request;

  const QgRecoveryState({
    required this.available,
    this.priorAuthorizationId,
    this.alreadyRequested = false,
    this.consentGrantAvailable = false,
    this.blockedBy,
    this.request,
  });

  /// The server could not describe a recovery for this objective.
  static const unavailable = QgRecoveryState(available: false);

  factory QgRecoveryState.fromJson(Map<String, dynamic> json) {
    final request = json['request'];
    return QgRecoveryState(
      available: json['recovery_available'] == true,
      priorAuthorizationId: json['prior_authorization_id'] as String?,
      alreadyRequested: json['already_requested'] == true,
      consentGrantAvailable: json['consent_grant_available'] == true,
      blockedBy: json['blocked_by'] as String?,
      request: request is Map<String, dynamic> ? request : null,
    );
  }
}

/// What one governed attempt produced.
final class QgGenerationResult {
  /// Null when the adapter abstained or held before persisting anything.
  final String? candidateId;
  final String outcome;
  final bool dispatched;
  final String? authorizationId;

  /// The refusal/hold reason the adapter itself reported, if any. Distinct from
  /// a transport failure: this is a governed outcome, not a broken request.
  final String? abstentionReason;

  const QgGenerationResult({
    required this.outcome,
    required this.dispatched,
    this.candidateId,
    this.authorizationId,
    this.abstentionReason,
  });

  factory QgGenerationResult.fromJson(Map<String, dynamic> json) =>
      QgGenerationResult(
        candidateId: json['candidate_id'] as String?,
        outcome: (json['outcome'] ?? 'UNKNOWN') as String,
        dispatched: json['dispatched'] == true,
        authorizationId: json['authorization_id'] as String?,
        abstentionReason: json['abstention_reason'] as String?,
      );
}

/// One objective's row inside a batch response.
final class QgBatchOutcome {
  final String proposalId;

  /// `COMPLETED` or `REFUSED`. There is no third state: an objective either
  /// produced its governed outcome or it was refused with a code.
  final String status;
  final String? code;
  final String? message;
  final String? checkId;

  /// True when the refusal means the one attempt was taken. A plain retry would
  /// be refused again, so the interface must not offer one.
  final bool attemptSpent;
  final String? candidateId;
  final String? outcome;
  final bool dispatched;

  const QgBatchOutcome({
    required this.proposalId,
    required this.status,
    required this.attemptSpent,
    required this.dispatched,
    this.code,
    this.message,
    this.checkId,
    this.candidateId,
    this.outcome,
  });

  bool get completed => status == 'COMPLETED';

  factory QgBatchOutcome.fromJson(Map<String, dynamic> json) => QgBatchOutcome(
    proposalId: (json['proposal_id'] ?? '') as String,
    status: (json['status'] ?? 'REFUSED') as String,
    attemptSpent: json['attempt_spent'] == true,
    dispatched: json['dispatched'] == true,
    code: json['code'] as String?,
    message: json['message'] as String?,
    checkId: json['check_id'] as String?,
    candidateId: json['candidate_id'] as String?,
    outcome: json['outcome'] as String?,
  );
}

/// What one owner action produced across every selected objective.
final class QgBatchResult {
  final Map<String, dynamic> accounting;
  final String? campaignId;
  final String contractVersion;
  final List<QgBatchOutcome> results;
  final int requested;
  final int completed;
  final int refused;
  final int persisted;

  /// False by contract: the batch is a loop over per-objective attempts, never
  /// one merged prompt. Carried in the payload so the interface can state it
  /// rather than assume it.
  final bool combinedPrompt;

  /// The number of new questions the owner asked for.
  ///
  /// Distinct from [requested], which counts *objectives* selected. One governed
  /// attempt yields at most one candidate, so this is a target: the pass attempts
  /// at most this many objectives and reports what came back.
  final int questionsRequested;

  /// How many questions the pass actually persisted.
  final int questionsReturned;

  /// `max(0, questionsRequested - questionsReturned)`, computed server-side so
  /// the page cannot disagree with it by rounding differently.
  final int shortfall;

  /// How many selected objectives were attempted. Equal to [requested] unless
  /// the requested count was smaller than the selection.
  final int objectivesAttempted;

  /// Proposal ids skipped because the requested count ran out, named rather than
  /// counted: a skipped objective is fixed by asking for more, a refused one is
  /// not.
  final List<String> objectivesNotAttempted;

  /// The server's own statement that a provider was called. False for a pass in
  /// which every objective was refused before dispatch.
  final bool dispatchesModel;

  const QgBatchResult({
    this.accounting = const {},
    this.campaignId,
    required this.contractVersion,
    required this.results,
    required this.requested,
    required this.completed,
    required this.refused,
    required this.persisted,
    required this.combinedPrompt,
    this.questionsRequested = 0,
    this.questionsReturned = 0,
    this.shortfall = 0,
    this.objectivesAttempted = 0,
    this.objectivesNotAttempted = const [],
    this.dispatchesModel = false,
  });

  bool get hasShortfall => shortfall > 0;

  QgBatchOutcome? forProposal(String proposalId) {
    for (final row in results) {
      if (row.proposalId == proposalId) return row;
    }
    return null;
  }

  factory QgBatchResult.fromJson(Map<String, dynamic> json) {
    final summary = json['summary'] is Map
        ? Map<String, dynamic>.from(json['summary'] as Map)
        : const <String, dynamic>{};
    final raw = json['results'];
    final skipped = summary['objectives_not_attempted'];
    return QgBatchResult(
      contractVersion: (json['contract_version'] ?? '') as String,
      results: raw is List
          ? [
              for (final row in raw)
                if (row is Map)
                  QgBatchOutcome.fromJson(Map<String, dynamic>.from(row)),
            ]
          : const <QgBatchOutcome>[],
      requested: (summary['requested'] as num?)?.toInt() ?? 0,
      completed: (summary['completed'] as num?)?.toInt() ?? 0,
      refused: (summary['refused'] as num?)?.toInt() ?? 0,
      persisted: (summary['persisted'] as num?)?.toInt() ?? 0,
      combinedPrompt: json['combined_prompt'] == true,
      questionsRequested:
          (summary['questions_requested'] as num?)?.toInt() ?? 0,
      questionsReturned: (summary['questions_returned'] as num?)?.toInt() ?? 0,
      shortfall: (summary['shortfall'] as num?)?.toInt() ?? 0,
      objectivesAttempted:
          (summary['objectives_attempted'] as num?)?.toInt() ??
          (summary['requested'] as num?)?.toInt() ??
          0,
      objectivesNotAttempted: skipped is List
          ? [for (final id in skipped) '$id']
          : const [],
      dispatchesModel: json['dispatches_model'] == true,
    );
  }
}

/// Transport port so the Stage 4 panel can be rendered against a recorded
/// response in a component test without reaching the network.
abstract interface class QgGenerationPort {
  Future<ApiResult<QgGenerationResult>> generateForObjective({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required String proposalId,
    String responseFormat,
    String? recoveryOf,
  });

  /// One action, one governed attempt per selected objective.
  ///
  /// The list is the owner's selection. The server walks it in order and
  /// reports each objective separately, so a refusal on one does not remove
  /// another's result.
  ///
  /// [quantity] is the number of new questions the owner asked for. It bounds
  /// how many objectives the pass attempts — one attempt yields at most one
  /// question — and never widens what an attempt may do. Defaulting it to 1
  /// keeps every pre-existing caller's meaning exactly: one question per
  /// selected objective.
  Future<ApiResult<QgBatchResult>> generateForObjectives({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> proposalIds,
    String responseFormat,
    int quantity,
  });

  /// One objective, up to [quantity] new questions, one cloud attempt.
  Future<ApiResult<QgV7Result>> generateV7({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
  });

  /// The exact, read-only disclosure for the requests a pass would make.
  ///
  /// Defaulted so test transports that predate consent keep working: they
  /// report the capability as unavailable rather than silently granting
  /// anything.
  Future<ApiResult<Map<String, dynamic>>> executionPreview({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
    List<String>? recoveryAcknowledgementAuthorizationIds,
  }) async => const ApiResult<Map<String, dynamic>>.error(
    AssessmentFailure(
      code: 'QG_CONSENT_PREVIEW_UNAVAILABLE',
      message: 'This transport does not expose the execution disclosure.',
    ),
  );

  /// Records the owner's explicit consent to that exact manifest.
  ///
  /// Never called unless the owner has read the disclosure and pressed the
  /// grant control. The default refuses; only the live transport grants.
  Future<ApiResult<Map<String, dynamic>>> grantExecutionConsent({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    required String manifestSha256,
    required String requestId,
    String? model,
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
    List<String>? recoveryAcknowledgementAuthorizationIds,
  }) async => const ApiResult<Map<String, dynamic>>.error(
    AssessmentFailure(
      code: 'QG_CONSENT_GRANT_UNAVAILABLE',
      message: 'This transport cannot record execution consent.',
    ),
  );

  Future<ApiResult<QgRecoveryState>> readRecovery({
    required String assessmentId,
    required String contextId,
    required String proposalId,
  });
}

/// One QG V7 generation: a single objective, up to N questions, one attempt.
///
/// Distinct from [QgBatchResult] on purpose. The batch walks objectives and can
/// return at most one question each; this carries a *list* of questions for one
/// objective, produced by one cloud call.
final class QgV7Result {
  const QgV7Result({
    required this.runId,
    required this.objectiveIds,
    required this.requestedCount,
    required this.generatedCount,
    required this.shortfall,
    required this.modelRequested,
    required this.modelReturned,
    required this.questions,
    required this.unresolvedRequirements,
    this.dispatches = 0,
    this.failedRequests = 0,
    this.accounting = const {},
    this.campaignId,
    this.recovery,
  });

  final String runId;
  final Map<String, dynamic> accounting;
  final String? campaignId;
  final int dispatches;
  final int failedRequests;
  final List<String> objectiveIds;
  final int requestedCount;
  final int generatedCount;
  final int shortfall;
  final String modelRequested;
  final String? modelReturned;

  /// The generated question bodies, in the V7 contract's own shape. They are
  /// temporary-keyed drafts: no persistent id exists until the server stores
  /// them, and none is approved by generating them.
  final List<Map<String, dynamic>> questions;

  /// Why fewer than [requestedCount] came back, as the model stated it.
  final List<Map<String, dynamic>> unresolvedRequirements;

  /// The campaign report, including any automatic recovery round. Null for a
  /// response that carried no accounting at all.
  final QgRecoveryReport? recovery;

  factory QgV7Result.fromJson(Map<String, dynamic> json) {
    final execution = Map<String, dynamic>.from(
      json['execution'] as Map? ?? const {},
    );
    return QgV7Result(
      runId: '${json['run_id'] ?? ''}',
      accounting: Map<String, dynamic>.from(json['accounting'] as Map? ?? {}),
      campaignId: json['campaign_id'] as String?,
      dispatches: (execution['dispatches'] as num?)?.toInt() ?? 1,
      failedRequests: (json['results'] as List? ?? const [])
          .where(
            (r) =>
                r is Map &&
                (r['persistence_error'] != null ||
                    r['validation_result'] != 'VALID'),
          )
          .length,
      objectiveIds: [
        for (final id in (json['objective_ids'] as List? ?? [])) '$id',
      ],
      requestedCount: (json['requested_count'] as num?)?.toInt() ?? 0,
      generatedCount:
          (json['accounting']?['persisted_count'] as num?)?.toInt() ??
          (json['persisted_question_ids'] as List? ?? []).length,
      shortfall: (json['shortfall'] as num?)?.toInt() ?? 0,
      modelRequested: '${execution['model_requested'] ?? ''}',
      modelReturned: execution['model_returned'] as String?,
      questions: [
        for (final q in (json['questions'] as List? ?? []))
          if (q is Map<String, dynamic>) q,
      ],
      unresolvedRequirements: [
        for (final u in (json['unresolved_requirements'] as List? ?? []))
          if (u is Map<String, dynamic>) u,
      ],
      recovery: QgRecoveryReport.fromJson(json),
    );
  }
}

abstract interface class QgExecutionStatusPort {
  Future<ApiResult<Map<String, dynamic>>> generationStatus({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
  });
}

/// One requested slot's verdict, as the server classified it.
///
/// The category is the server's, not a label chosen here: the page groups by it
/// and shows the reason, so a failure the backend would recover is never shown
/// as one the owner must fix.
final class QgRoundVerdict {
  const QgRoundVerdict({
    required this.objectiveId,
    required this.purpose,
    required this.category,
    required this.label,
    required this.disposition,
    required this.recoverable,
    this.reason,
  });

  final String objectiveId;
  final String? purpose;
  final String category;
  final String label;
  final String disposition;
  final bool recoverable;
  final String? reason;

  static QgRoundVerdict fromJson(Map<String, dynamic> json) => QgRoundVerdict(
    objectiveId: '${json['objective_id'] ?? ''}',
    purpose: json['purpose'] as String?,
    category: '${json['category'] ?? 'UNKNOWN'}',
    label: '${json['label'] ?? ''}',
    disposition: '${json['disposition'] ?? 'TERMINAL'}',
    recoverable: json['recoverable'] == true,
    reason: json['reason'] as String?,
  );
}

/// One generation round: the initial pass or an automatic recovery.
final class QgGenerationRound {
  const QgGenerationRound({
    required this.round,
    required this.label,
    required this.requested,
    required this.dispatched,
    required this.persisted,
    required this.held,
    this.stoppedBecause,
    this.detail,
    this.verdicts = const [],
    this.outcomeCounts = const {},
  });

  /// 0 is the pass the owner asked for; 1..n are automatic recovery rounds.
  final int round;
  final String label;
  final int requested;
  final int dispatched;
  final int persisted;
  final int held;
  final String? stoppedBecause;
  final String? detail;
  final List<QgRoundVerdict> verdicts;
  final Map<String, int> outcomeCounts;

  bool get isRecovery => round > 0;

  static QgGenerationRound fromJson(Map<String, dynamic> json) =>
      QgGenerationRound(
        round: (json['round'] as num?)?.toInt() ?? 0,
        label: '${json['label'] ?? ''}',
        requested: (json['requested'] as num?)?.toInt() ?? 0,
        dispatched: (json['dispatched'] as num?)?.toInt() ?? 0,
        persisted: (json['persisted'] as num?)?.toInt() ?? 0,
        held: (json['held'] as num?)?.toInt() ?? 0,
        stoppedBecause: json['stopped_because'] as String?,
        detail: json['detail'] as String?,
        verdicts: [
          for (final v in (json['verdicts'] as List? ?? const []))
            if (v is Map<String, dynamic>) QgRoundVerdict.fromJson(v),
        ],
        outcomeCounts: {
          for (final entry
              in (json['outcome_counts'] as Map? ?? const {}).entries)
            if (entry.value is num) '${entry.key}': (entry.value as num).toInt(),
        },
      );
}

/// Per-objective yield, so a shortfall names which objective fell short.
final class QgObjectiveYield {
  const QgObjectiveYield({
    required this.objectiveId,
    required this.requested,
    required this.persisted,
    required this.shortfall,
  });

  final String objectiveId;
  final int requested;
  final int persisted;
  final int shortfall;

  static QgObjectiveYield fromJson(Map<String, dynamic> json) => QgObjectiveYield(
    objectiveId: '${json['objective_id'] ?? ''}',
    requested: (json['requested'] as num?)?.toInt() ?? 0,
    persisted: (json['persisted'] as num?)?.toInt() ?? 0,
    shortfall: (json['shortfall'] as num?)?.toInt() ?? 0,
  );
}

/// What the campaign actually did, including any automatic recovery.
///
/// Every number here is read from the server. The page never recomputes a
/// shortfall, a yield or a remaining count: a second calculation is a second
/// answer, and the two would eventually disagree in front of the owner.
final class QgRecoveryReport {
  const QgRecoveryReport({
    required this.requested,
    required this.persisted,
    required this.shortfall,
    required this.percent,
    required this.outcome,
    this.byObjective = const [],
    this.rounds = const [],
    this.failureCategories = const {},
    this.maximumRecoveryRounds = 0,
    this.recoveryRoundsUsed = 0,
    this.providerCallsPlanned = 0,
    this.providerCallsAuthorized,
    this.outcomeCounts = const {},
  });

  final int requested;
  final int persisted;
  final int shortfall;

  /// `COMPLETE` | `PARTIAL` | `NONE`, as the server stated it.
  final String outcome;

  /// Persisted as a percentage of requested.
  final int percent;

  final List<QgObjectiveYield> byObjective;
  final List<QgGenerationRound> rounds;

  /// Category id → number of slots, from the server's classification.
  final Map<String, int> failureCategories;

  final int maximumRecoveryRounds;
  final int recoveryRoundsUsed;
  final int providerCallsPlanned;
  final int? providerCallsAuthorized;
  final Map<String, int> outcomeCounts;

  int get remaining => shortfall > 0 ? shortfall : 0;

  bool get recovered => recoveryRoundsUsed > 0;

  bool get exhausted =>
      maximumRecoveryRounds > 0 && recoveryRoundsUsed >= maximumRecoveryRounds;

  /// The round currently running, or the last one that ran.
  QgGenerationRound? get currentRound => rounds.isEmpty ? null : rounds.last;

  /// Reads either the generation response or the status read, so a browser
  /// reload shows the same report as the pass that produced it.
  static QgRecoveryReport? fromJson(Map<String, dynamic> json) {
    final yield = json['yield'] as Map?;
    final accounting = json['accounting'] as Map?;
    final execution = json['execution'] as Map?;
    if (yield == null && accounting == null) return null;
    // The generation response carries the rounds at the top level; the status
    // read nests them inside its accounting block. Both describe the same
    // campaign, so both are read here rather than in two places.
    final rawRounds = (json['rounds'] as List?) ?? (accounting?['rounds'] as List?);
    final rounds = [
      for (final r in (rawRounds ?? const []))
        if (r is Map<String, dynamic>) QgGenerationRound.fromJson(r),
    ];
    final requested =
        (yield?['requested'] as num?)?.toInt() ??
        (accounting?['requested_count'] as num?)?.toInt() ??
        0;
    final persisted =
        (yield?['persisted'] as num?)?.toInt() ??
        (accounting?['persisted_count'] as num?)?.toInt() ??
        0;
    final categories = <String, int>{
      for (final entry
          in (accounting?['failure_categories'] as Map? ?? const {}).entries)
        if (entry.value is num) '${entry.key}': (entry.value as num).toInt(),
    };
    final outcomeCounts = <String, int>{
      for (final entry
          in (accounting?['outcome_counts'] as Map? ?? const {}).entries)
        if (entry.value is num) '${entry.key}': (entry.value as num).toInt(),
    };
    final budget = execution?['budget'] as Map?;
    return QgRecoveryReport(
      requested: requested,
      persisted: persisted,
      shortfall:
          (yield?['shortfall'] as num?)?.toInt() ??
          (accounting?['shortfall'] as num?)?.toInt() ??
          0,
      percent:
          (yield?['percent'] as num?)?.toInt() ??
          (accounting?['yield_percent'] as num?)?.toInt() ??
          0,
      outcome:
          '${yield?['outcome'] ?? (persisted >= requested && requested > 0 ? 'COMPLETE' : (persisted > 0 ? 'PARTIAL' : 'NONE'))}',
      byObjective: [
        for (final o in (yield?['by_objective'] as List? ?? const []))
          if (o is Map<String, dynamic>) QgObjectiveYield.fromJson(o),
      ],
      rounds: rounds,
      failureCategories: categories,
      maximumRecoveryRounds:
          (json['maximum_recovery_rounds'] as num?)?.toInt() ??
          (accounting?['maximum_recovery_rounds'] as num?)?.toInt() ??
          (execution?['automatic_recovery_rounds'] as num?)?.toInt() ??
          0,
      recoveryRoundsUsed:
          (execution?['recovery_rounds_used'] as num?)?.toInt() ??
          (accounting?['recovery_rounds_used'] as num?)?.toInt() ??
          (rounds.where((r) => r.isRecovery).length),
      providerCallsPlanned:
          (accounting?['provider_calls_planned'] as num?)?.toInt() ??
          rounds.fold<int>(0, (sum, r) => sum + r.dispatched),
      providerCallsAuthorized:
          (budget?['maximum_provider_calls'] as num?)?.toInt() ??
          (accounting?['maximum_provider_calls'] as num?)?.toInt(),
      outcomeCounts: outcomeCounts,
    );
  }
}

/// One outstanding measurement slot, identified by objective, purpose and
/// ordinal. The ordinal is part of the identity: ten missing questions for one
/// objective are ten slots, not one objective.
final class QgGenerationSlot {
  const QgGenerationSlot({
    required this.objectiveId,
    required this.purpose,
    required this.ordinal,
    this.disposition,
    this.category,
    this.label,
    this.reason,
    this.campaignId,
    this.measurementIntentId,
    this.measurementIntent,
    this.measurementRole,
    this.applicability,
    this.applicabilityPrerequisites = const [],
    this.evidenceTier,
  });

  final String objectiveId;
  final String purpose;
  final int ordinal;
  final String? disposition;
  final String? category;
  final String? label;
  final String? reason;
  final String? campaignId;
  final String? measurementIntentId;
  final String? measurementIntent;
  final String? measurementRole;
  final String? applicability;
  final List<String> applicabilityPrerequisites;
  final String? evidenceTier;

  String get key => '$objectiveId|$purpose|$ordinal';

  static QgGenerationSlot fromJson(Map<String, dynamic> json) =>
      QgGenerationSlot(
        objectiveId: '${json['objective_id'] ?? ''}',
        purpose: '${json['purpose'] ?? ''}',
        ordinal: (json['ordinal'] as num?)?.toInt() ?? 0,
        disposition: json['disposition'] as String?,
        category: json['category'] as String?,
        label: json['label'] as String?,
        reason: json['reason'] as String?,
        campaignId: json['campaign_id'] as String?,
        measurementIntentId: json['measurement_intent_id'] as String?,
        measurementIntent: json['measurement_intent'] as String?,
        measurementRole: json['measurement_role'] as String?,
        applicability: json['applicability'] as String?,
        applicabilityPrerequisites: [
          for (final value in (json['applicability_prerequisites'] as List? ??
              const []))
            '$value',
        ],
        evidenceTier: json['evidence_tier'] as String?,
      );
}

/// The backend-owned cumulative account across the initial campaign, automatic
/// recovery rounds and manual retry campaigns.
///
/// This is deliberately the only source for the dashboard's requested/saved/
/// unresolved counts once it is present. A retry is a new campaign, so a report
/// that only describes that campaign must never look like the whole request.
final class QgGenerationScope {
  const QgGenerationScope({
    required this.scopeId,
    required this.activeCampaignId,
    required this.initialCampaignId,
    required this.campaignIds,
    required this.originalRequested,
    required this.persistedUnique,
    required this.outstanding,
    required this.eligible,
    required this.blocked,
    required this.unknown,
    required this.terminal,
    this.unattributed = 0,
    this.percent,
    this.eligibleSlots = const [],
    this.outstandingSlots = const [],
    this.campaignKind,
    this.manualRecoveryCampaigns = 0,
    this.outcome,
  });

  final String scopeId;
  final String activeCampaignId;
  final String initialCampaignId;
  final List<String> campaignIds;
  final int originalRequested;
  final int persistedUnique;
  final int outstanding;
  final int eligible;
  final int blocked;
  final int unknown;
  final int terminal;
  final int unattributed;
  final int? percent;
  final List<QgGenerationSlot> eligibleSlots;
  final List<QgGenerationSlot> outstandingSlots;
  final String? campaignKind;
  final int manualRecoveryCampaigns;
  final String? outcome;

  bool get isComplete => outstanding == 0;

  /// Exact retry plan derived from the server's eligible slots.
  ///
  /// The order is stable because the server sorted the slots. Preview, consent
  /// and dispatch all receive this same plan, so the descriptor granted is the
  /// descriptor spent.
  ({
    List<String> objectiveIds,
    Map<String, int> questionCounts,
    Map<String, List<String>> requestPurposes,
  }) get retryPlan {
    final counts = <String, int>{};
    final purposes = <String, List<String>>{};
    final objectiveIds = <String>[];
    for (final slot in eligibleSlots) {
      if (slot.objectiveId.isEmpty) continue;
      if (!objectiveIds.contains(slot.objectiveId)) {
        objectiveIds.add(slot.objectiveId);
      }
      counts[slot.objectiveId] = (counts[slot.objectiveId] ?? 0) + 1;
      (purposes[slot.objectiveId] ??= <String>[]).add(slot.purpose);
    }
    return (
      objectiveIds: objectiveIds,
      questionCounts: counts,
      requestPurposes: purposes,
    );
  }

  static QgGenerationScope? fromJson(Map<String, dynamic>? json) {
    if (json == null) return null;
    return QgGenerationScope(
      scopeId: '${json['scope_id'] ?? ''}',
      activeCampaignId: '${json['active_campaign_id'] ?? ''}',
      initialCampaignId: '${json['initial_campaign_id'] ?? ''}',
      campaignIds: [
        for (final id in (json['campaign_ids'] as List? ?? const [])) '$id',
      ],
      originalRequested:
          (json['original_requested'] as num?)?.toInt() ?? 0,
      persistedUnique: (json['persisted_unique'] as num?)?.toInt() ?? 0,
      outstanding: (json['outstanding'] as num?)?.toInt() ?? 0,
      eligible: (json['eligible'] as num?)?.toInt() ?? 0,
      blocked: (json['blocked'] as num?)?.toInt() ?? 0,
      unknown: (json['unknown'] as num?)?.toInt() ?? 0,
      terminal: (json['terminal'] as num?)?.toInt() ?? 0,
      unattributed: (json['unattributed'] as num?)?.toInt() ?? 0,
      percent: (json['percent'] as num?)?.toInt(),
      eligibleSlots: [
        for (final slot in (json['eligible_slots'] as List? ?? const []))
          if (slot is Map<String, dynamic>)
            QgGenerationSlot.fromJson(slot),
      ],
      outstandingSlots: [
        for (final slot in (json['outstanding_slots'] as List? ?? const []))
          if (slot is Map<String, dynamic>)
            QgGenerationSlot.fromJson(slot),
      ],
      campaignKind: json['campaign_kind'] as String?,
      manualRecoveryCampaigns:
          (json['manual_recovery_campaigns'] as num?)?.toInt() ?? 0,
      outcome: json['outcome'] as String?,
    );
  }
}

final class QgGenerationApi implements QgGenerationPort, QgExecutionStatusPort {
  @override
  Future<ApiResult<Map<String, dynamic>>> generationStatus({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
  }) async {
    final query = Uri(
      queryParameters: {
        'confirmation_id': confirmationId,
        'context_id': contextId,
      },
    ).query;
    final r = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-v7/generation-status?$query',
    );
    if (r['ok'] != true) {
      return ApiResult.error(
        AssessmentFailure(
          status: r['status'] as int?,
          code: r['code'] as String?,
          message:
              r['message'] as String? ?? 'Execution status could not be read.',
        ),
      );
    }
    return ApiResult.success(r['body'] as Map<String, dynamic>);
  }

  const QgGenerationApi();

  @override
  Future<ApiResult<QgBatchResult>> generateForObjectives({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> proposalIds,
    String responseFormat = 'MULTIPLE_CHOICE',
    int quantity = 1,
  }) async {
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-candidates/generate-batch',
      method: 'POST',
      body: {
        'confirmation_id': confirmationId,
        'context_id': contextId,
        'proposal_ids': proposalIds,
        'response_format': responseFormat,
        // The owner's requested count, sent verbatim. The server validates it
        // (1–20) and refuses anything outside that range rather than clamping a
        // number the owner chose, so the page must never pre-clamp it either.
        'quantity': quantity,
      },
    );
    if (response['ok'] != true) {
      return ApiResult<QgBatchResult>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The generation request could not be completed.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<QgBatchResult>.error(
        const AssessmentFailure(
          code: 'unexpected_response',
          message: 'The server returned a response this page cannot read.',
        ),
      );
    }
    return ApiResult<QgBatchResult>.success(QgBatchResult.fromJson(payload));
  }

  @override
  Future<ApiResult<QgRecoveryState>> readRecovery({
    required String assessmentId,
    required String contextId,
    required String proposalId,
  }) async {
    final query = Uri(
      queryParameters: {'proposal_id': proposalId, 'context_id': contextId},
    ).query;
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-candidates/recovery?$query',
    );
    if (response['ok'] != true) {
      return ApiResult<QgRecoveryState>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The recovery state could not be read.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<QgRecoveryState>.error(
        const AssessmentFailure(
          code: 'unexpected_response',
          message: 'The server returned a response this page cannot read.',
        ),
      );
    }
    return ApiResult<QgRecoveryState>.success(
      QgRecoveryState.fromJson(payload),
    );
  }

  @override
  Future<ApiResult<QgGenerationResult>> generateForObjective({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required String proposalId,
    String responseFormat = 'MULTIPLE_CHOICE',
    String? recoveryOf,
  }) async {
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-candidates/generate',
      method: 'POST',
      body: {
        'confirmation_id': confirmationId,
        'context_id': contextId,
        'proposal_id': proposalId,
        'response_format': responseFormat,
        // Present only for a recovery the owner has just authorised. The server
        // validates it against the spent row and refuses anything that does not
        // describe the same act, so this is a request to recover a named
        // attempt, not a retry switch. Omitted entirely when null, so an ordinary
        // generation request carries no recovery field at all.
        'recovery_of': ?recoveryOf,
      },
    );
    if (response['ok'] != true) {
      return ApiResult<QgGenerationResult>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The question-generation request could not be completed.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<QgGenerationResult>.error(
        const AssessmentFailure(
          code: 'unexpected_response',
          message: 'The server returned a response this page cannot read.',
        ),
      );
    }
    return ApiResult<QgGenerationResult>.success(
      QgGenerationResult.fromJson(payload),
    );
  }

  /// Original legacy requests, executed sequentially: one objective and at
  /// most one candidate per separately consented cloud call.
  @override
  Future<ApiResult<QgV7Result>> generateV7({
    required String assessmentId,
    required String confirmationId,
    required String contextId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
  }) async {
    final body = <String, dynamic>{
      'confirmation_id': confirmationId,
      'context_id': contextId,
      'objective_ids': objectiveIds,
      'quantity': quantity,
    };
    if (model != null) body['model'] = model;
    if (recoveryOfCampaignId != null) {
      body['recovery_of_campaign_id'] = recoveryOfCampaignId;
    }
    if (questionCounts != null) body['question_counts'] = questionCounts;
    if (requestPurposes != null) body['request_purposes'] = requestPurposes;
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-v7/generate',
      method: 'POST',
      body: body,
    );
    if (response['ok'] != true) {
      return ApiResult<QgV7Result>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The generation request could not be completed.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<QgV7Result>.error(
        const AssessmentFailure(
          message: 'The generation response was not readable.',
        ),
      );
    }
    return ApiResult<QgV7Result>.success(QgV7Result.fromJson(payload));
  }

  @override
  Future<ApiResult<Map<String, dynamic>>> executionPreview({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    String? model,
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
    List<String>? recoveryAcknowledgementAuthorizationIds,
  }) async {
    final body = <String, dynamic>{
      'objective_ids': objectiveIds,
      'quantity': quantity,
    };
    if (model != null) body['model'] = model;
    if (recoveryOfCampaignId != null) {
      body['recovery_of_campaign_id'] = recoveryOfCampaignId;
    }
    if (questionCounts != null) body['question_counts'] = questionCounts;
    if (requestPurposes != null) body['request_purposes'] = requestPurposes;
    if (recoveryAcknowledgementAuthorizationIds != null) {
      body['recovery_acknowledgement'] = {
        'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
        'authorization_ids': recoveryAcknowledgementAuthorizationIds,
      };
    }
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-v7/execution-preview',
      method: 'POST',
      body: body,
    );
    if (response['ok'] != true) {
      return ApiResult<Map<String, dynamic>>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The execution disclosure could not be read.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return const ApiResult<Map<String, dynamic>>.error(
        AssessmentFailure(
          message: 'The execution disclosure was not readable.',
        ),
      );
    }
    return ApiResult<Map<String, dynamic>>.success(payload);
  }

  @override
  Future<ApiResult<Map<String, dynamic>>> grantExecutionConsent({
    required String assessmentId,
    required List<String> objectiveIds,
    required int quantity,
    required String manifestSha256,
    required String requestId,
    String? model,
    String? recoveryOfCampaignId,
    Map<String, int>? questionCounts,
    Map<String, List<String>>? requestPurposes,
    List<String>? recoveryAcknowledgementAuthorizationIds,
  }) async {
    final body = <String, dynamic>{
      'objective_ids': objectiveIds,
      'quantity': quantity,
      'manifest_sha256': manifestSha256,
      'granted': true,
      'request_id': requestId,
    };
    if (model != null) body['model'] = model;
    if (recoveryOfCampaignId != null) {
      body['recovery_of_campaign_id'] = recoveryOfCampaignId;
    }
    if (questionCounts != null) body['question_counts'] = questionCounts;
    if (requestPurposes != null) body['request_purposes'] = requestPurposes;
    if (recoveryAcknowledgementAuthorizationIds != null) {
      body['recovery_acknowledgement'] = {
        'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
        'authorization_ids': recoveryAcknowledgementAuthorizationIds,
      };
    }
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-v7/execution-consent',
      method: 'POST',
      body: body,
    );
    if (response['ok'] != true) {
      return ApiResult<Map<String, dynamic>>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The execution consent could not be recorded.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return const ApiResult<Map<String, dynamic>>.error(
        AssessmentFailure(message: 'The consent receipt was not readable.'),
      );
    }
    return ApiResult<Map<String, dynamic>>.success(payload);
  }

  /// Persisted V7 questions for this assessment, newest run first.
  Future<ApiResult<List<Map<String, dynamic>>>> v7Questions(
    String assessmentId,
  ) async {
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}/qg-v7/questions',
    );
    if (response['ok'] != true) {
      return ApiResult<List<Map<String, dynamic>>>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The generated questions could not be read.',
        ),
      );
    }
    final payload = response['body'];
    final rows = payload is Map<String, dynamic> ? payload['questions'] : null;
    return ApiResult<List<Map<String, dynamic>>>.success([
      for (final row in (rows as List? ?? const []))
        if (row is Map<String, dynamic>) row,
    ]);
  }
}
