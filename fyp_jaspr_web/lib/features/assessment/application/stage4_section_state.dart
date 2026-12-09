/// The two dashboard section summaries for Stage 4.
///
/// These are the `span.s4d-dash__summary-state` strings beside "2 · Adaptive
/// design" and "3 · EGD-CS execution policy". They are derived here rather than
/// inline in the component for one reason: a summary is a *claim about the
/// workflow*, and a claim that cannot be tested is a claim that drifts. The
/// previous versions said `confirmed pool read` and `waiting: adaptive design
/// review` regardless of whether routing had actually finished or the policy
/// had actually been adopted, which is why they are now pure functions over
/// authoritative inputs.
///
/// **What "complete" is allowed to mean.** A section is only reported finished
/// from the same evidence publication uses:
///
/// - Section 2 reads the confirmed-pool policy (`assemble()`), so "all
///   dispositions resolved" means every confirmed question has exactly one
///   current owner disposition — not that some number of design cards exist.
/// - Section 3 additionally reads `ready_set_policy_adopted` from the execution
///   contract, and treats a failed contract read as *unknown* rather than as
///   adopted or as not adopted.
///
/// A failed read never becomes a verdict in either direction.
library;

import 'routing_disposition_readiness.dart';

/// Section 2 — adaptive design.
///
/// [designValidated] is the generation precondition the dashboard already uses
/// (questions read, none outstanding, no failed pass). [confirmed] is the
/// owner's confirmation of the pool. [readiness] is the `assemble()`-derived
/// readiness. [outdatedResultCount] is the pool input's own count of results
/// recorded for a different pool, question version or context.
String adaptiveSectionSummary({
  required bool designValidated,
  required bool confirmed,
  required RoutingDispositionReadiness readiness,
  required int outdatedResultCount,
}) {
  if (!designValidated) {
    return confirmed
        ? 'waiting: whole-pool dispositions'
        : 'waiting: confirm a question selection';
  }
  if (!confirmed) return 'ready for the confirmed-pool read';
  if (readiness.stage == RoutingDispositionStage.readFailed) {
    return 'routing readiness could not be read';
  }
  if (readiness.stage == RoutingDispositionStage.processing) {
    return 'reading routing readiness…';
  }
  if (!readiness.ready) {
    final unresolved = readiness.unresolved;
    return 'waiting: $unresolved unresolved '
        'disposition${unresolved == 1 ? '' : 's'}';
  }
  // Resolved routing with results recorded against an older pool is still
  // resolved for *this* pool; the outdated count is named so the summary does
  // not read as though nothing has ever been superseded.
  if (outdatedResultCount > 0) {
    return 'all dispositions resolved · earlier results outdated';
  }
  return 'all dispositions resolved';
}

/// Section 3 — EGD-CS execution policy.
///
/// Two independent facts, in the order the workflow reaches them: every
/// confirmed question must have a current disposition, and then the execution
/// policy must be adopted for this exact release.
String policySectionSummary({
  required bool designValidated,
  required RoutingDispositionReadiness readiness,
  required String? contractReadError,
  required bool policyAdopted,
}) {
  if (!designValidated) return 'waiting: whole-pool dispositions';
  if (readiness.stage == RoutingDispositionStage.readFailed) {
    return 'routing readiness could not be read';
  }
  if (!readiness.ready) return 'waiting: routing dispositions';
  // Checked before adoption: a cached `ready_set_policy_adopted` must not be
  // presented while the contract read that would confirm it is failing.
  if (contractReadError != null) return 'execution policy could not be read';
  return policyAdopted
      ? 'execution policy adopted'
      : 'waiting: execution policy adoption';
}
