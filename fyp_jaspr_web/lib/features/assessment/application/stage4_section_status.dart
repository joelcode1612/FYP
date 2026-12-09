/// Stage 4 section completion — one vocabulary, one derivation.
///
/// The dashboard has three expandable sections, and each one is a claim about
/// whether that part of the workflow is finished:
///
/// 1. Generated questions
/// 2. Adaptive design
/// 3. EGD-CS execution policy
///
/// A claim the owner cannot check at a glance is not a claim, so each header
/// carries a status derived here. **Nothing in this file decides completion.**
/// Every status is a rendering of an authoritative verdict the backend already
/// produced:
///
/// - Section 1 — the confirmed question selection.
/// - Section 2 — `GET …/confirmed-pool-policy`, i.e. `assemble()`: `ready == true`
///   **and** no blockers. `assemble()` re-checks each rule's binding fingerprint
///   and revision and each independent confirmation event against the current
///   context digest, so "current routing bindings" is its answer, not ours.
/// - Section 3 — `ready_set_policy_adopted == true` on the current revision, and
///   only after routing is complete for this pool.
///
/// ## The one rule that matters
///
/// **Completed is never shown because data merely exists.** Generated questions
/// are not a confirmed selection; applied design cards are not a ready pool; an
/// adopted policy for a superseded revision is not an adopted policy. The
/// negative cases are therefore enumerated rather than left to a fallback:
/// a failed read, an unobserved verdict, a superseded binding and a
/// self-contradictory payload each have their own state, and none of them is
/// [Stage4SectionStatus.completed].
library;

import 'routing_disposition_readiness.dart';

/// The eight states a section header may report.
///
/// The set is deliberately small and mutually exclusive. Each value carries its
/// own label, icon and tone so that a section cannot invent a ninth wording, and
/// so the collapsed summary and the expanded panel badge read from the same
/// table instead of two switch statements that drift apart.
enum Stage4SectionStatus {
  /// Nothing has been recorded for this section yet.
  notStarted('Not started', null, 'is-muted'),

  /// A prerequisite is unmet: an earlier section, or a disposition not yet made.
  waiting('Waiting', null, 'is-muted'),

  /// A read or an owner action is in flight. Not a verdict in either direction.
  processing('Processing', 'progress_activity', 'is-muted'),

  /// Dispositions or a policy exist, but an owner act still remains.
  awaitingAdoption('Awaiting adoption', 'pending_actions', 'is-warn'),

  /// The section's requirement is satisfied for the current revision.
  completed('Completed', 'check_circle', 'is-done'),

  /// The authoritative read returned an error. An observed failure.
  failed('Failed', 'error', 'is-fail'),

  /// A previous result exists but no longer binds this pool, version or context.
  outdated('Outdated', 'update', 'is-warn'),

  /// The verdict has not been observed at all — no binding, or no read yet.
  /// Kept apart from [failed] because absence of an observation is not an error.
  unavailable('Unavailable', 'cloud_off', 'is-muted');

  const Stage4SectionStatus(this.label, this.icon, this.tone);

  /// The default wording. A section may add a short detail after it.
  final String label;

  /// The Material Symbol name, or `null` for the states that stay plain text.
  /// Only [completed] is iconified in blue; the rest reuse muted or existing
  /// amber/red tones so a completed section is the one thing that stands out.
  final String? icon;

  /// The CSS tone class applied beside `s4d-dash__summary-state`.
  final String tone;
}

/// One section's status plus the detail that qualifies it.
class Stage4SectionIndicator {
  const Stage4SectionIndicator(this.status, {this.text});

  final Stage4SectionStatus status;

  /// Full label, e.g. `Awaiting adoption — 3 of 12`. When `null` the status's
  /// own [Stage4SectionStatus.label] is used.
  final String? text;

  bool get isCompleted => status == Stage4SectionStatus.completed;

  String get label => text ?? status.label;

  String? get icon => status.icon;

  String get tone => status.tone;

  /// The completion check is the filled glyph; every other icon is outlined.
  bool get isFilled => isCompleted;

  @override
  String toString() => 'Stage4SectionIndicator(${status.name}, "$label")';
}

Stage4SectionIndicator _withDetail(Stage4SectionStatus status, String detail) =>
    Stage4SectionIndicator(
      status,
      text: detail.isEmpty ? null : '${status.label} — $detail',
    );

/// Whether routing is authoritative-complete for this pool.
///
/// `ready` is the backend's verdict, but a payload that reports `ready: true`
/// while still listing blockers contradicts itself. Neither half is trusted on
/// its own: both must agree before anything is called complete.
bool _routingComplete(
  RoutingDispositionReadiness readiness,
  Map<String, dynamic>? poolPolicy,
) {
  if (!readiness.ready) return false;
  final blockers = poolPolicy?['blockers'];
  return blockers is! List || blockers.isEmpty;
}

/// The shared "not ready yet" reading, so Sections 2 and 3 cannot word the same
/// situation differently.
Stage4SectionIndicator _incomplete(RoutingDispositionReadiness readiness) {
  if (readiness.stage == RoutingDispositionStage.outdated) {
    return _withDetail(
      Stage4SectionStatus.outdated,
      'adopted designs no longer bind this revision',
    );
  }
  final acts = readiness.countOf(DispositionGap.awaitingAdoption) +
      readiness.countOf(DispositionGap.awaitingConfirmation);
  if (acts > 0) {
    return _withDetail(
      Stage4SectionStatus.awaitingAdoption,
      '${readiness.unresolved} of ${readiness.confirmed}',
    );
  }
  final reviews = readiness.countOf(DispositionGap.awaitingReview);
  if (reviews > 0) {
    return _withDetail(
      Stage4SectionStatus.waiting,
      '$reviews proposal${reviews == 1 ? '' : 's'} awaiting review',
    );
  }
  final unresolved = readiness.unresolved;
  return _withDetail(
    Stage4SectionStatus.waiting,
    '$unresolved unresolved '
    'disposition${unresolved == 1 ? '' : 's'}',
  );
}

/// Section 1 — generated questions.
///
/// The directive names this section's satisfied state **Confirmed** rather than
/// Completed, because what has happened is a confirmation of the owner's
/// selection, not the completion of the questionnaire.
Stage4SectionIndicator questionsSectionIndicator({
  required bool confirmed,
  required int saved,
  required int selected,
}) {
  if (confirmed) {
    return const Stage4SectionIndicator(
      Stage4SectionStatus.completed,
      text: 'Confirmed',
    );
  }
  if (saved == 0) {
    return _withDetail(Stage4SectionStatus.notStarted, 'no questions saved');
  }
  return _withDetail(Stage4SectionStatus.waiting, '$selected of $saved selected');
}

/// Section 2 — adaptive design.
Stage4SectionIndicator adaptiveSectionIndicator({
  required bool designValidated,
  required bool confirmed,
  required RoutingDispositionReadiness readiness,
  required Map<String, dynamic>? poolPolicy,
}) {
  if (!designValidated) {
    return confirmed
        ? _withDetail(Stage4SectionStatus.waiting, 'question generation incomplete')
        : _withDetail(
            Stage4SectionStatus.notStarted,
            'confirm a question selection',
          );
  }
  if (!confirmed) {
    return _withDetail(Stage4SectionStatus.waiting, 'confirm the question pool');
  }
  if (readiness.stage == RoutingDispositionStage.readFailed) {
    return _withDetail(
      Stage4SectionStatus.failed,
      'readiness could not be read',
    );
  }
  if (readiness.stage == RoutingDispositionStage.processing) {
    return const Stage4SectionIndicator(Stage4SectionStatus.processing);
  }
  // A confirmed pool with no policy payload means the verdict has not been
  // observed. That is not an empty pool and not a ready one.
  if (poolPolicy == null) {
    return _withDetail(
      Stage4SectionStatus.unavailable,
      'readiness not reported',
    );
  }
  if (!_routingComplete(readiness, poolPolicy)) return _incomplete(readiness);
  return const Stage4SectionIndicator(Stage4SectionStatus.completed);
}

/// Section 3 — EGD-CS execution policy.
///
/// Two facts in workflow order: routing must be complete for this pool, and then
/// the policy must be adopted for this exact revision. A cached adoption whose
/// contract read failed is [Stage4SectionStatus.failed], never completed.
Stage4SectionIndicator policySectionIndicator({
  required bool designValidated,
  required bool confirmed,
  required RoutingDispositionReadiness readiness,
  required Map<String, dynamic>? poolPolicy,
  required String? contractReadError,
  required Map<String, dynamic>? executionContract,
  required bool policyAdopted,
}) {
  if (!designValidated) {
    return confirmed
        ? _withDetail(Stage4SectionStatus.waiting, 'question generation incomplete')
        : _withDetail(
            Stage4SectionStatus.notStarted,
            'confirm a question selection',
          );
  }
  if (!confirmed) {
    return _withDetail(Stage4SectionStatus.waiting, 'confirm the question pool');
  }
  if (readiness.stage == RoutingDispositionStage.readFailed) {
    return _withDetail(
      Stage4SectionStatus.failed,
      'readiness could not be read',
    );
  }
  if (readiness.stage == RoutingDispositionStage.processing) {
    return const Stage4SectionIndicator(Stage4SectionStatus.processing);
  }
  if (poolPolicy == null) {
    return _withDetail(
      Stage4SectionStatus.unavailable,
      'readiness not reported',
    );
  }
  // Routing first: an adopted policy over an incomplete pool is not completion.
  if (!_routingComplete(readiness, poolPolicy)) return _incomplete(readiness);
  if (contractReadError != null) {
    return _withDetail(
      Stage4SectionStatus.failed,
      'execution policy could not be read',
    );
  }
  if (executionContract == null) {
    return _withDetail(
      Stage4SectionStatus.unavailable,
      'execution contract not reported',
    );
  }
  return policyAdopted
      ? const Stage4SectionIndicator(Stage4SectionStatus.completed)
      : _withDetail(Stage4SectionStatus.awaitingAdoption, 'execution policy adoption');
}
