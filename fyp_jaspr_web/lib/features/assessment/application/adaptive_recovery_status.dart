/// Read-only Adaptive Routing recovery disclosure.
///
/// The backend already computes a bounded recovery path and returns it from the
/// existing `GET …/routing-design/assessments/{id}/confirmed-pool-input` route:
///
/// ```jsonc
/// {
///   "recovery_required": true,
///   "recovery_path": "SCOPED_AR_RECOVERY",
///   "outdated_result_count": 1,
///   "adaptive_execution_state": {
///     "outdated": [{ "category": "AR_SCHEMA_FAILURE", "recovery_path": "…" }]
///   }
/// }
/// ```
///
/// (`backend/src/sitewise/services/routing_pool_integration.py`, `prepare()`.)
/// The client already stores that whole payload as `Stage4AdaptiveRoutingState.poolInput`,
/// so this module only classifies what is already in hand. It performs no call,
/// dispatches nothing, and never infers a failure the backend did not report.
///
/// **What this module deliberately does not do.** It does not recommend, trigger
/// or predict a recovery. `SCOPED_AR_RECOVERY` names a path the evaluator chose;
/// executing it is an owner-initiated re-evaluation, and this screen must not
/// imply otherwise.
library;

/// What the current payload says about Adaptive Routing recovery.
enum AdaptiveRecoveryState {
  /// No recovery is required and the current result is authoritative.
  notRequired,

  /// The backend recorded a failed or unresolved outcome that needs recovery.
  required,

  /// Results exist but predate the current pool; not a failure, but not current.
  outdated,

  /// No Adaptive Routing result exists for this pool yet.
  notEvaluated,

  /// The payload is being read. Distinct from [unavailable]: a request in
  /// flight is not a failed read, and must not be reported as one.
  loading,

  /// The pool payload was not read, so no claim can be made.
  unavailable,
}

/// A classified recovery disclosure with the sentences the panel shows.
class AdaptiveRecoveryView {
  const AdaptiveRecoveryView({
    required this.state,
    required this.description,
    this.path,
    this.affectedResults = 0,
    this.categories = const [],
  });

  final AdaptiveRecoveryState state;

  /// The backend's own recovery path code, verbatim. Null when none was named.
  final String? path;

  final String description;
  final int affectedResults;

  /// Failure categories reported on the outdated results, verbatim.
  final List<String> categories;

  /// Whether the reader should see an attention treatment.
  bool get isAttention => state == AdaptiveRecoveryState.required;

  /// Whether the panel has anything to disclose at all.
  bool get isDisclosure =>
      state == AdaptiveRecoveryState.required ||
      state == AdaptiveRecoveryState.outdated ||
      state == AdaptiveRecoveryState.unavailable;

  @override
  String toString() => '${state.name}: $description';
}

/// Plain-language gloss for the recovery paths the evaluator can name
/// (`backend/src/sitewise/project1/targeted_adaptive_recovery.py`).
///
/// The gloss restates the code's own meaning; it never explains *why* the
/// evaluation failed, because that reason is the category's business and is
/// shown separately and verbatim. An unrecognised code returns null so the panel
/// can say it does not describe it rather than inventing a meaning.
String? adaptiveRecoveryPathGloss(String code) => switch (code) {
  'NONE' => 'No recovery action was recommended.',
  'SCOPED_AR_RECOVERY' => 'Re-run Adaptive Routing for the affected scope.',
  'SCOPED_AR_RECOVERY_IF_ALLOWED' =>
    'Re-run Adaptive Routing for the affected scope, subject to the existing '
        'dispatch rules.',
  'GENERATE_ONLY_MISSING_FOLLOW_UP' =>
    'Generate only the follow-up questions that are still missing.',
  'ACCEPT_INDEPENDENT_ROUTING' =>
    'Accept the independent routing that was already established.',
  'PREPARE_EGD_CS_INTEGRATION' => 'Prepare the EGD-CS integration.',
  'VERIFY_AND_CORRECT_RESPONSE_SCHEMA' =>
    'Verify and correct the response schema before re-running.',
  'INVESTIGATE_CONDITION_FACT_MECHANISM' =>
    'Investigate the condition-fact mechanism before re-running.',
  'REQUEST_OWNER_DECISION' => 'An owner decision is required before continuing.',
  _ => null,
};

/// Classifies the recovery fields of one `confirmed-pool-input` payload.
///
/// [loading] distinguishes "a read is in flight" from "the read failed". Only the
/// second is [AdaptiveRecoveryState.unavailable]; conflating them would report a
/// failure that has not happened.
AdaptiveRecoveryView deriveAdaptiveRecovery(
  Map<String, dynamic>? poolInput, {
  bool loading = false,
}) {
  if (poolInput == null) {
    if (loading) {
      return const AdaptiveRecoveryView(
        state: AdaptiveRecoveryState.loading,
        description: 'Reading the Adaptive Routing recovery status…',
      );
    }
    return const AdaptiveRecoveryView(
      state: AdaptiveRecoveryState.unavailable,
      description:
          'Recovery status has not been read. It is shown only when the '
          'Adaptive Routing result for this pool has been read.',
    );
  }

  final outdated = (poolInput['adaptive_execution_state'] is Map)
      ? ((poolInput['adaptive_execution_state'] as Map)['outdated'] as List?)
      : null;
  final categories = <String>[
    for (final row in outdated ?? const [])
      if (row is Map && row['category'] is String && (row['category'] as String).isNotEmpty)
        row['category'] as String,
  ];
  final affected = poolInput['outdated_result_count'] is int
      ? poolInput['outdated_result_count'] as int
      : (outdated?.length ?? 0);
  final path = poolInput['recovery_path'] is String
      ? poolInput['recovery_path'] as String
      : null;

  if (poolInput['recovery_required'] == true) {
    final named = path == null || path.isEmpty ? null : path;
    return AdaptiveRecoveryView(
      state: AdaptiveRecoveryState.required,
      path: named,
      affectedResults: affected,
      categories: categories,
      description: named == null
          ? 'Adaptive Routing requires recovery, but the backend did not name a '
              'recovery path for this result.'
          : 'Adaptive Routing requires recovery. The backend recommended '
              '$named.',
    );
  }

  if (poolInput['reuse_existing_results'] == true) {
    return AdaptiveRecoveryView(
      state: AdaptiveRecoveryState.notRequired,
      affectedResults: 0,
      categories: const [],
      description:
          'No Adaptive Routing recovery is required: the stored result matches '
          'the current pool.',
    );
  }

  if (affected > 0) {
    return AdaptiveRecoveryView(
      state: AdaptiveRecoveryState.outdated,
      affectedResults: affected,
      categories: categories,
      description:
          '$affected stored Adaptive Routing result(s) predate the current '
          'pool. Recovery is not required, but those results are not current.',
    );
  }

  return const AdaptiveRecoveryView(
    state: AdaptiveRecoveryState.notEvaluated,
    description:
        'No Adaptive Routing result has been evaluated for this pool yet, so '
        'there is nothing to recover.',
  );
}
