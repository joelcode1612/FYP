/// Authoritative routing-disposition readiness for the confirmed question pool.
///
/// The numbers here come from one place: the backend's `assemble()` response
/// (`GET …/confirmed-pool-policy`), which is the same function publication uses
/// to decide whether the pool is ready. It walks every confirmed question and
/// asks whether exactly one *current* owner disposition exists for it, emitting
/// one blocker per question that does not:
///
/// ```
/// {'ready': false,
///  'blockers': [{'question_id': …, 'reason': 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
///                'available': 0 | 2 | …}],
///  'bundle': null}
/// ```
///
/// **Counting applied design cards is not readiness.** A card can be applied and
/// still be ineligible: `assemble()` re-checks the rule's binding fingerprint and
/// that the rule was adopted against *this* revision, and it accepts an
/// independent question only when a confirmation event matches the current
/// context digest and question version. A card list cannot answer any of that,
/// so this module never counts cards. Where a card is consulted at all it is only
/// to say *why* a blocked question has no disposition, and only for a question
/// `assemble()` already reported as blocked.
///
/// **What the backend can and cannot distinguish.** `available` is authoritative:
/// `0` means no current disposition, `>= 2` means more than one candidate
/// qualifies (a duplicate). The finer labels — awaiting review, awaiting
/// adoption, awaiting independent confirmation, outdated — come from the
/// candidate rows (`GET …/candidates`), which carry `status` and `decision`.
/// A label is only used when the rows support it; otherwise the gap stays
/// "no current disposition", which is the honest description.
library;

/// Why a confirmed question has no current owner disposition.
///
/// Each value is backed by a specific field, named in the comment beside it.
enum DispositionGap {
  /// `blockers[].available == 0` and no candidate row exists for the question.
  missing,

  /// A candidate exists with `status == 'CANDIDATE'` — the owner has not opened
  /// it for review yet.
  awaitingReview,

  /// A candidate exists with `status == 'UNDER_REVIEW'` and a conditional
  /// decision: reviewed, adoption is the remaining act.
  awaitingAdoption,

  /// An independent-question candidate at `UNDER_REVIEW` with
  /// `decision == 'ABSTAIN_NEEDS_REVIEW'`: independence itself must be confirmed.
  awaitingConfirmation,

  /// `available == 0` although an `ADOPTED` candidate exists, or the only rows
  /// are terminal (`SUPERSEDED` / `STALE` / `WITHDRAWN` / `REJECTED`). Either
  /// way the previously adopted design is no longer current for this revision.
  outdated,

  /// `blockers[].available >= 2`: more than one candidate qualifies.
  duplicate,

  /// The blocker carries a reason other than the one-current-disposition code.
  invalid,
}

/// The single situation the owner is in, in the order the workflow reaches it.
enum RoutingDispositionStage {
  /// No confirmed pool yet, or no routing candidate recorded at all.
  notStarted,

  /// A read or an owner action is in flight.
  processing,

  /// The policy read failed. Never reported as "no disposition".
  readFailed,

  /// Candidates exist and every blocked question is still `CANDIDATE`.
  proposalsGenerated,

  /// At least one blocked question needs an owner act that is not a first review.
  decisionsRequired,

  /// A previously adopted disposition no longer binds this revision.
  outdated,

  /// `assemble()` returned `ready: true`.
  resolved,
}

/// One blocked question with the reason it is blocked.
class BlockedDisposition {
  const BlockedDisposition({
    required this.questionId,
    required this.available,
    required this.reason,
    required this.gap,
  });

  final String questionId;

  /// How many candidate rows `assemble()` found eligible for this question.
  final int available;
  final String reason;
  final DispositionGap gap;
}

/// The readiness of the confirmed pool, derived only from backend evidence.
class RoutingDispositionReadiness {
  const RoutingDispositionReadiness({
    required this.stage,
    required this.confirmed,
    required this.blocked,
    this.readError,
  });

  final RoutingDispositionStage stage;

  /// Confirmed questions in the pool, as the backend counts them.
  final int confirmed;

  final List<BlockedDisposition> blocked;

  /// Set only for [RoutingDispositionStage.readFailed].
  final String? readError;

  bool get ready => stage == RoutingDispositionStage.resolved;

  /// Questions with exactly one current owner disposition.
  int get resolved => (confirmed - blocked.length).clamp(0, confirmed);

  /// Questions without one. Named after what it is, not after a guess at why:
  /// a missing disposition can come from incomplete generation, a missing
  /// adoption, an outdated binding or a failed validation.
  int get unresolved => blocked.length;

  int countOf(DispositionGap gap) =>
      blocked.where((b) => b.gap == gap).length;

  int get duplicates => countOf(DispositionGap.duplicate);

  int get outdated => countOf(DispositionGap.outdated);

  /// The gaps that are present, in a fixed reading order, for a breakdown list.
  List<({DispositionGap gap, int count, String label})> get breakdown {
    const labels = {
      DispositionGap.awaitingReview: 'Proposal awaiting review',
      DispositionGap.awaitingAdoption: 'Reviewed, awaiting adoption',
      DispositionGap.awaitingConfirmation: 'Awaiting independence confirmation',
      DispositionGap.missing: 'No disposition recorded',
      DispositionGap.outdated: 'Outdated — no longer current for this revision',
      DispositionGap.duplicate: 'Duplicate dispositions',
      DispositionGap.invalid: 'Invalid disposition',
    };
    return [
      for (final gap in DispositionGap.values)
        if (countOf(gap) > 0)
          (gap: gap, count: countOf(gap), label: labels[gap]!),
    ];
  }

  /// Whether the owner can act on this from Stage 4.
  bool get needsOwnerAction =>
      stage == RoutingDispositionStage.proposalsGenerated ||
      stage == RoutingDispositionStage.decisionsRequired ||
      stage == RoutingDispositionStage.outdated;

  String get headline => switch (stage) {
    RoutingDispositionStage.notStarted => 'Adaptive Routing has not started',
    RoutingDispositionStage.processing => 'Reading routing readiness…',
    RoutingDispositionStage.readFailed => 'Routing readiness could not be read',
    RoutingDispositionStage.proposalsGenerated =>
      'Routing proposals have been generated',
    RoutingDispositionStage.decisionsRequired =>
      'Routing dispositions require your decision',
    RoutingDispositionStage.outdated =>
      'Previously adopted designs are no longer current',
    RoutingDispositionStage.resolved => 'All routing dispositions are resolved',
  };

  String get detail => switch (stage) {
    RoutingDispositionStage.notStarted => confirmed == 0
        ? 'Confirm a question pool before routing dispositions can be recorded.'
        : 'No routing candidate is recorded for the confirmed pool yet, so no '
            'question has a disposition.',
    RoutingDispositionStage.processing =>
      'The readiness read is in flight. These counts are not final.',
    RoutingDispositionStage.readFailed =>
      'The confirmed-pool policy could not be read, so readiness is unknown. '
          'This is not a report that the pool is ready or that it is empty.',
    RoutingDispositionStage.proposalsGenerated =>
      '$unresolved of $confirmed confirmed questions have a proposal that has '
          'not been reviewed. No proposal is adopted on your behalf.',
    RoutingDispositionStage.decisionsRequired =>
      '$unresolved of $confirmed confirmed questions have no single current '
          'owner disposition. Publication is refused until each one is decided.',
    RoutingDispositionStage.outdated =>
      '$outdated of $confirmed confirmed questions were adopted against an '
          'earlier revision or context. They must be reviewed again before they '
          'bind this questionnaire.',
    RoutingDispositionStage.resolved =>
      '$confirmed of $confirmed confirmed questions have exactly one current '
          'owner disposition.',
  };

  /// The label for the one action that clears the current situation, or null
  /// when no owner act is required.
  String? get actionLabel => switch (stage) {
    RoutingDispositionStage.proposalsGenerated ||
    RoutingDispositionStage.decisionsRequired =>
      'Review $unresolved unresolved routing disposition'
          '${unresolved == 1 ? '' : 's'}',
    RoutingDispositionStage.outdated =>
      'Review $outdated outdated routing disposition'
          '${outdated == 1 ? '' : 's'}',
    RoutingDispositionStage.notStarted => 'Start Adaptive Routing',
    RoutingDispositionStage.readFailed => 'Retry the readiness read',
    _ => null,
  };
}

/// Derives readiness from the `assemble()` response plus the candidate rows.
///
/// [poolPolicy] is `GET …/confirmed-pool-policy` verbatim. [candidates] is the
/// `GET …/candidates` queue, used only to name the gap for a question the
/// backend already reported blocked.
RoutingDispositionReadiness deriveRoutingDispositionReadiness({
  required Map<String, dynamic>? poolPolicy,
  required List<Map<String, dynamic>> candidates,
  required int confirmed,
  bool loading = false,
  bool busy = false,
  String? readError,
}) {
  final blocked = <BlockedDisposition>[];
  final rawBlockers = (poolPolicy?['blockers'] as List?) ?? const [];
  for (final raw in rawBlockers) {
    if (raw is! Map) continue;
    final questionId = '${raw['question_id'] ?? ''}';
    final available = raw['available'] is int ? raw['available'] as int : 0;
    final reason = '${raw['reason'] ?? ''}';
    blocked.add(
      BlockedDisposition(
        questionId: questionId,
        available: available,
        reason: reason,
        gap: _gapFor(questionId, available, reason, candidates),
      ),
    );
  }

  final RoutingDispositionStage stage;
  if (readError != null) {
    stage = RoutingDispositionStage.readFailed;
  } else if (loading || busy) {
    stage = RoutingDispositionStage.processing;
  } else if (poolPolicy == null) {
    stage = RoutingDispositionStage.notStarted;
  } else if (poolPolicy['ready'] == true) {
    stage = RoutingDispositionStage.resolved;
  } else if (confirmed == 0) {
    stage = RoutingDispositionStage.notStarted;
  } else if (blocked.isEmpty) {
    // Not ready and nothing blocked: the read did not describe the pool.
    stage = RoutingDispositionStage.notStarted;
  } else if (blocked.any((b) => b.gap == DispositionGap.outdated)) {
    stage = RoutingDispositionStage.outdated;
  } else if (blocked.every((b) => b.gap == DispositionGap.missing)) {
    stage = RoutingDispositionStage.notStarted;
  } else if (blocked.every((b) => b.gap == DispositionGap.awaitingReview)) {
    stage = RoutingDispositionStage.proposalsGenerated;
  } else {
    stage = RoutingDispositionStage.decisionsRequired;
  }

  return RoutingDispositionReadiness(
    stage: stage,
    confirmed: confirmed,
    blocked: List.unmodifiable(blocked),
    readError: readError,
  );
}

DispositionGap _gapFor(
  String questionId,
  int available,
  String reason,
  List<Map<String, dynamic>> candidates,
) {
  // `available` is the backend's own count and outranks any inference below.
  if (available >= 2) return DispositionGap.duplicate;
  if (reason.isNotEmpty &&
      reason != 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED') {
    return DispositionGap.invalid;
  }
  final rows = [
    for (final row in candidates)
      if ('${row['question_id'] ?? ''}' == questionId) row,
  ];
  if (rows.isEmpty) return DispositionGap.missing;

  // An adopted candidate that `assemble()` still refuses is the outdated case:
  // the rule's binding or revision no longer matches this pool.
  if (rows.any((r) => r['status'] == 'ADOPTED')) return DispositionGap.outdated;

  const active = {'CANDIDATE', 'UNDER_REVIEW'};
  final live = rows.where((r) => active.contains(r['status'])).toList();
  if (live.isEmpty) return DispositionGap.outdated;

  if (live.any(
    (r) =>
        r['status'] == 'UNDER_REVIEW' &&
        '${r['abstention_code'] ?? ''}' == 'INDEPENDENT_QUESTION',
  )) {
    return DispositionGap.awaitingConfirmation;
  }
  if (live.any((r) => r['status'] == 'UNDER_REVIEW')) {
    return DispositionGap.awaitingAdoption;
  }
  return DispositionGap.awaitingReview;
}
