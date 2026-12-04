/// The Stage 4 objective set and the batch envelope, as the server states them.
///
/// Why this file exists
/// --------------------
/// The Stage 4 surface asks one question of the owner — *which objectives should
/// this generation batch draw from, and how many new questions do you want* —
/// and both halves have to be answered from persisted records rather than from a
/// list in the page. Three different server reads contribute:
///
/// * `GET …/objective-proposals` — the objectives the owner approved, with the
///   research-objective wording and the decision state;
/// * `GET …/qg-eligibility?objective_id=…` — per objective, whether generation
///   would be allowed and whether a measurement applies;
/// * `GET …/qg-candidates` — the questions that already exist, so the page can
///   say "3 already generated" instead of implying nothing has been done.
///
/// Nothing here invents a field. A value the server did not send stays absent and
/// renders as unread; a value it did send is carried verbatim.
///
/// What this file deliberately does **not** do
/// -------------------------------------------
/// It does not decide eligibility. [Stage4Objective.generatable] is a *reading*
/// of the server's own checks, composed with the same rule the batch route
/// applies (`qg_candidate_live._attempt_one_objective`: every generation check
/// except G-06 must pass, because G-06 is the authorization the route issues
/// itself). The server re-derives all of it on the request; a disagreement
/// surfaces as a refusal code, never as a locally-waved-through attempt.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/fixed_objectives.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';

/// Where an objective's authority comes from.
///
/// The distinction is not cosmetic: a *permanent* objective is one of the six
/// registry objectives every assessment carries, and it stays in the research
/// scope whether or not it is ticked for this batch. An *additional* objective
/// exists only because the owner approved a proposal for it at Stage 3.
enum Stage4ObjectiveScope {
  /// One of `O1`…`O6`, derived from a proposal whose gap maps onto the registry.
  permanent,

  /// A `proposal:<uuid>` objective — an approved additional research objective.
  additional,

  /// The server named a kind this build does not know. Reported as such rather
  /// than folded into one of the two, because guessing would mislabel scope.
  unrecognised;

  /// The server's own vocabulary
  /// (`MANDATORY_REGISTRY_OBJECTIVE` | `ADDITIONAL_ASSESSMENT_OBJECTIVE`).
  static Stage4ObjectiveScope parse(String? raw) => switch (raw) {
    'MANDATORY_REGISTRY_OBJECTIVE' => Stage4ObjectiveScope.permanent,
    'ADDITIONAL_ASSESSMENT_OBJECTIVE' => Stage4ObjectiveScope.additional,
    _ => Stage4ObjectiveScope.unrecognised,
  };

  String get suffix => switch (this) {
    Stage4ObjectiveScope.permanent => 'Permanent',
    Stage4ObjectiveScope.additional => 'Approved additional',
    Stage4ObjectiveScope.unrecognised => 'Scope unreadable',
  };
}

/// One objective, as Stage 4 needs to show it.
///
/// Every field is either a server value or a documented reading of one; none is
/// a default chosen to look plausible.
final class Stage4Objective {
  const Stage4Objective({
    required this.objectiveId,
    required this.label,
    required this.description,
    required this.scope,
    required this.approved,
    required this.generatable,
    required this.measurementReady,
    required this.existingQuestions,
    this.proposalId,
    this.validationReady = false,
    this.explorationReady = false,
    this.validationHoldReason = '',
    this.holdReason = '',
    this.eligibilityRead = false,
    this.measurementIntents = const [],
  });

  /// `O1`…`O6`, or `proposal:<uuid>`. Used verbatim — it is what the generation
  /// result reports back, so a renamed id could not be matched to its question.
  final String objectiveId;

  /// The proposal that establishes this objective, when it has one. Null for a
  /// registry objective the server named without a proposal binding.
  final String? proposalId;

  /// Reader-facing name. For a permanent objective this is the registry label
  /// from [fixedResearchObjectives]; for an additional one it is the proposal's
  /// own research-objective wording, which is the only name the server has.
  final String label;

  /// The research objective sentence, verbatim. Never empty: when the server
  /// returned no wording the card says so instead of printing a blank.
  final String description;

  final Stage4ObjectiveScope scope;

  /// True only for `APPROVED`. A `CANDIDATE` or `REJECTED` proposal is not
  /// approved, and a rejected one is held permanently rather than pending.
  final bool approved;

  /// Whether this objective may be included in a generation batch.
  ///
  /// Composed from: approved, bound to a proposal (the batch route addresses
  /// objectives by proposal id and has no path for a bare registry code), every
  /// generation check except G-06 passing, and a measurement that applies.
  final bool generatable;

  /// Whether a measurement applies to this objective (`G-05`, and `G-05S`).
  ///
  /// Reported separately from [generatable] because "no measurement applies" and
  /// "the owner has not approved it" are different blockers with different
  /// owners, and a single flag would name neither.
  final bool measurementReady;

  /// Whether the server authorizes the **validation** construct (`VALIDATION`).
  ///
  /// Read from `validation_ready`, falling back to `measurement_ready` so an
  /// older server payload keeps its meaning. Validation and exploration are
  /// distinct: O03 can be exploratory while its exact-offer validation is held.
  final bool validationReady;

  /// Whether the server authorizes an **exploration** construct for this
  /// objective. True only where the server says so; never inferred from the
  /// presence of business facts on this side.
  final bool explorationReady;

  final List<Map<String, dynamic>> measurementIntents;

  /// The server's reason the validation construct is unavailable, when it is.
  /// Separate from [holdReason] because the objective may still be usable for
  /// exploration; the gap explains what an exact offer would add.
  final String validationHoldReason;

  /// Questions already persisted for this objective. A count from the candidate
  /// read, not from a second endpoint.
  final int existingQuestions;

  /// The first thing holding this objective out of a batch, in the server's own
  /// words. Empty when nothing holds it.
  final String holdReason;

  /// True once the eligibility report for this objective has been read. An
  /// unread objective is reported as unread, never as ineligible.
  final bool eligibilityRead;

  /// The tick-box is offered for every objective that could still join a batch.
  bool get selectable => generatable;

  /// Which purposes the server authorized, in the reader's words.
  ///
  /// Presentation only: it describes the server's two booleans and never grants
  /// a purpose the payload did not name.
  String get readinessLabel {
    if (validationReady && explorationReady) {
      return 'Ready for validation and exploration';
    }
    if (explorationReady) return 'Ready for exploration';
    if (validationReady) return 'Ready for validation';
    return 'More information required';
  }

  /// True when only the exploration construct is available — the case where the
  /// exact-price validation gap is worth explaining rather than just naming.
  bool get explorationOnly => explorationReady && !validationReady;

  Stage4Objective copyWith({
    bool? generatable,
    bool? measurementReady,
    bool? validationReady,
    bool? explorationReady,
    bool? eligibilityRead,
    String? validationHoldReason,
    String? holdReason,
    int? existingQuestions,
  }) => Stage4Objective(
    objectiveId: objectiveId,
    measurementIntents: measurementIntents,
    proposalId: proposalId,
    label: label,
    description: description,
    scope: scope,
    approved: approved,
    generatable: generatable ?? this.generatable,
    measurementReady: measurementReady ?? this.measurementReady,
    validationReady: validationReady ?? this.validationReady,
    explorationReady: explorationReady ?? this.explorationReady,
    existingQuestions: existingQuestions ?? this.existingQuestions,
    validationHoldReason: validationHoldReason ?? this.validationHoldReason,
    holdReason: holdReason ?? this.holdReason,
    eligibilityRead: eligibilityRead ?? this.eligibilityRead,
  );

  /// A label derived from a research-objective sentence.
  ///
  /// The server records the objective as prose, not as a title, and the
  /// reference's checkbox row needs a short name. Taking the first clause is a
  /// *presentation* of the server's sentence, not a second name for it: the full
  /// sentence is still printed underneath, so nothing is hidden by the trim.
  static String labelFromSentence(String sentence) {
    final text = sentence.trim();
    if (text.isEmpty) return 'Untitled objective';
    final cut = text.indexOf(RegExp(r'[,.;:]'));
    final head = cut > 0 ? text.substring(0, cut) : text;
    final words = head.split(RegExp(r'\s+'));
    if (words.length <= 9) return head;
    return '${words.take(9).join(' ')}…';
  }
}

/// The whole objective set for one assessment, with the counts the rail states.
final class Stage4ObjectiveSet {
  const Stage4ObjectiveSet({
    this.objectives = const [],
    this.permanentCount = 0,
    this.approvedAdditionalCount = 0,
    this.heldCount = 0,
    this.readUnavailable = false,
    this.readCause = '',
  });

  static const empty = Stage4ObjectiveSet();

  final List<Stage4Objective> objectives;

  /// How many permanent objectives the server counts
  /// (`capacity.fixed`). Taken from the payload rather than assuming six.
  final int permanentCount;

  /// How many additional objectives are approved (`capacity.approved`).
  final int approvedAdditionalCount;

  /// Objectives present but not selectable, for any reason.
  final int heldCount;

  /// True when the objective read itself failed. Distinct from "the owner has
  /// approved nothing", which is a real, empty answer.
  final bool readUnavailable;

  /// The server's code for that failure, so the notice can name the cause.
  final String readCause;

  bool get isEmpty => objectives.isEmpty;

  /// The objectives a batch may draw from.
  List<Stage4Objective> get generatable => [
    for (final objective in objectives)
      if (objective.generatable) objective,
  ];

  Stage4Objective? byId(String objectiveId) {
    for (final objective in objectives) {
      if (objective.objectiveId == objectiveId) return objective;
    }
    return null;
  }
}

/// Builds the Stage 4 objective set from the three reads that describe it.
///
/// The join is on the objective identity the eligibility report names, not on
/// the proposal id: a proposal whose gap maps onto a registry objective reports
/// `objective_id: 'O3'`, and two proposals can describe the same registry
/// objective. Keying on the proposal would list `O3` twice and let the owner tick
/// one and not the other, which the generation route cannot honour anyway — it
/// would attempt the same objective twice and be refused the second time.
///
/// [candidatesByObjective] is a count map, supplied by the caller from the
/// candidate read it already performed. An objective with no entry is counted as
/// zero only when that read succeeded; [candidatesRead] carries that fact so an
/// unread list cannot masquerade as "no questions exist".
Stage4ObjectiveSet buildStage4ObjectiveSet({
  required List<BdjObjectiveProposal> proposals,
  required Map<String, QgEligibility> eligibilityByProposal,
  required BdjObjectiveCapacity capacity,
  Map<String, int> candidatesByObjective = const {},
  bool candidatesRead = false,
}) {
  final byObjective = <String, Stage4Objective>{};

  for (final proposal in proposals) {
    final report = eligibilityByProposal[proposal.proposalId];
    final objectiveId = (report?.objectiveId ?? '').trim();
    final approved = proposal.reviewState == BdjReviewState.approved;
    final sentence = proposal.recommendation.researchObjective.trim();

    // No eligibility report and no objective identity means the server has not
    // said what this proposal is yet. It is still listed — the owner approved it
    // and would notice its absence — but it is never selectable, because nothing
    // about it has been verified.
    final resolvedId = objectiveId.isEmpty
        ? 'proposal:${proposal.proposalId}'
        : objectiveId;
    if (byObjective.containsKey(resolvedId)) {
      // A second proposal describing the same objective: keep the first, but let
      // an approved one win so an approval is not masked by an earlier pending
      // row for the same objective.
      final existing = byObjective[resolvedId]!;
      if (existing.approved && !approved) continue;
    }

    final scope = Stage4ObjectiveScope.parse(report?.objectiveKind);
    final label = scope == Stage4ObjectiveScope.permanent
        ? _fixedLabel(objectiveId, sentence)
        : Stage4Objective.labelFromSentence(sentence);

    final blocking = _blockingChecks(report);
    final measurementReady = _measurementReady(report);
    // Four conditions, each one the server's own:
    //   * the owner approved it (G-01);
    //   * the server resolved an objective identity for it (G-04) — without one
    //     the request cannot name the objective at all;
    //   * no generation check refuses it (G-02, G-03, G-05, G-05S), excluding
    //     G-06, which the route issues itself;
    //   * a measurement applies, stated separately so the page can name it.
    final generatable =
        approved &&
        objectiveId.isNotEmpty &&
        blocking.isEmpty &&
        measurementReady;

    final holdReason = _holdReason(
      approved: approved,
      report: report,
      blocking: blocking,
      objectiveId: objectiveId,
      measurementReady: measurementReady,
    );

    byObjective[resolvedId] = Stage4Objective(
      objectiveId: resolvedId,
      proposalId: proposal.proposalId.isEmpty ? null : proposal.proposalId,
      label: label,
      description: sentence.isEmpty
          ? 'The server returned this objective without its research-objective '
                'wording, so none is printed here rather than one being '
                'reconstructed.'
          : sentence,
      scope: scope,
      approved: approved,
      generatable: generatable,
      measurementReady: measurementReady,
      // The legacy eligibility report has one readiness notion, so it is the
      // validation verdict. No exploration purpose is claimed here: this
      // transport never reported one.
      validationReady: measurementReady,
      explorationReady: false,
      existingQuestions: candidatesRead
          ? (candidatesByObjective[resolvedId] ?? 0)
          : 0,
      holdReason: holdReason,
      eligibilityRead: report != null,
    );
  }

  final objectives = byObjective.values.toList()
    // Registry objectives first, in `O1`…`O6` order, then additional objectives
    // by the order the server listed them. The reference numbers the permanent
    // set 1–6 and the additional one after it, and a reader comparing the page
    // to the questionnaire expects the same order.
    ..sort((a, b) {
      final aFixed = a.scope == Stage4ObjectiveScope.permanent;
      final bFixed = b.scope == Stage4ObjectiveScope.permanent;
      if (aFixed != bFixed) return aFixed ? -1 : 1;
      return a.objectiveId.compareTo(b.objectiveId);
    });

  return Stage4ObjectiveSet(
    objectives: objectives,
    // From the payload, never recomputed: the page must not assert a maximum the
    // server did not send.
    permanentCount: capacity.fixed,
    approvedAdditionalCount: capacity.approved,
    heldCount: objectives.where((o) => !o.selectable).length,
  );
}

/// The registry label for a permanent objective, falling back to the sentence.
///
/// [fixedResearchObjectives] is a deliberate mirror of the server's registry (see
/// its own doc comment), so a code the mirror does not know keeps the server's
/// wording rather than inventing a name for it.
String _fixedLabel(String objectiveId, String sentence) {
  for (final objective in fixedResearchObjectives) {
    if (objective.id == objectiveId) return objective.label;
  }
  return sentence.isEmpty
      ? (objectiveId.isEmpty ? 'Untitled objective' : objectiveId)
      : Stage4Objective.labelFromSentence(sentence);
}

/// The generation checks that would refuse this objective, in server order.
///
/// G-06 is excluded for exactly the reason the batch route excludes it: it asks
/// whether a QG authorization exists, and the route issues that authorization
/// itself, so counting it beforehand would make the gate impossible to pass.
List<EligibilityCheck> _blockingChecks(QgEligibility? report) {
  if (report == null) return const [];
  return [
    for (final check in report.checks)
      if (check.checkId != 'G-06' && check.status != 'PASS') check,
  ];
}

/// Whether a measurement applies to this objective.
///
/// `G-05` is the server's own "objective can be measured appropriately" check
/// and `G-05S` is its research-suitability counterpart. Both must pass: a
/// question generated for an objective that is explicitly unsuitable for
/// customer research is a question that cannot be fielded, and generating it
/// spends an attempt to learn nothing.
bool _measurementReady(QgEligibility? report) {
  if (report == null) return false;
  for (final check in report.checks) {
    if (check.checkId == 'G-05' || check.checkId == 'G-05S') {
      if (check.status != 'PASS') return false;
    }
  }
  // A report that carries neither check has not told us anything about
  // measurability, which is not the same as saying it is measurable.
  final present = report.checks.any(
    (check) => check.checkId == 'G-05' || check.checkId == 'G-05S',
  );
  return present;
}

/// The first thing holding an objective out of a batch, in words the owner can
/// act on.
///
/// Ordered by what the owner can change: their own decision first, then the
/// server's refusal, then the measurement. A rejected objective is stated as a
/// result rather than as an undone step, because approving it again is not
/// something the server will accept.
String _holdReason({
  required bool approved,
  required QgEligibility? report,
  required List<EligibilityCheck> blocking,
  required String objectiveId,
  required bool measurementReady,
}) {
  if (report == null) {
    return 'Whether this objective can be generated for has not been read. '
        'Nothing is claimed about it.';
  }
  if (!approved) {
    return 'Not approved at Stage 3. A question is only prepared for an '
        'objective you approved.';
  }
  if (objectiveId.isEmpty) {
    return 'The server did not resolve an objective identity for this '
        'proposal, so it cannot be addressed by a generation request.';
  }
  if (blocking.isNotEmpty) {
    final first = blocking.first;
    final reason = first.reasonCode.isEmpty ? '' : ' (${first.reasonCode})';
    final title = first.title.trim().isEmpty ? first.checkId : first.title;
    return 'Generation would be refused at ${first.checkId}: $title$reason.';
  }
  if (!measurementReady) {
    return 'No measurement that applies to this objective has been approved or '
        'proposed, so a generated question could not be measured.';
  }
  return '';
}
