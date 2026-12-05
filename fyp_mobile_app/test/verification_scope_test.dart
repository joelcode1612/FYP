// Verification navigation scope.
//
// The Verification tab must list exactly the outstanding verification
// workflow: active Agent work plus a submission the administrator holds.
// Approved, declined, finally rejected and unclassifiable records are closed
// and stay in Listings only.
import 'package:flutter_test/flutter_test.dart';

import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';

void main() {
  group('Verification scope predicate', () {
    test('every active verification state is outstanding', () {
      const included = [
        AgentLifecycle.request,
        AgentLifecycle.accepted,
        AgentLifecycle.draft,
        AgentLifecycle.inspecting,
        AgentLifecycle.awaitingOwnerProof,
        AgentLifecycle.awaitingOwnerCorrection,
        AgentLifecycle.awaitingEnrichment,
        AgentLifecycle.readyToSubmit,
        AgentLifecycle.corrections,
        AgentLifecycle.pendingReview,
      ];
      for (final lifecycle in included) {
        expect(
          lifecycle.isOutstanding,
          isTrue,
          reason: '$lifecycle must appear in Verification',
        );
      }
    });

    test('completed and closed states are excluded', () {
      const excluded = [
        AgentLifecycle.approvedUnpublished,
        AgentLifecycle.published,
        AgentLifecycle.declined,
        AgentLifecycle.rejected,
        AgentLifecycle.unknown,
      ];
      for (final lifecycle in excluded) {
        expect(
          lifecycle.isOutstanding,
          isFalse,
          reason: '$lifecycle must not appear in Verification',
        );
      }
    });

    test('scope is the union of active work and administrator review', () {
      for (final lifecycle in AgentLifecycle.values) {
        expect(
          lifecycle.isOutstanding,
          lifecycle.isActiveWork || lifecycle == AgentLifecycle.pendingReview,
          reason: '$lifecycle disagrees with the composition rule',
        );
      }
    });

    test('no lifecycle is both outstanding and approved', () {
      for (final lifecycle in AgentLifecycle.values) {
        if (lifecycle.isApproved) {
          expect(lifecycle.isOutstanding, isFalse);
        }
      }
    });
  });
}
