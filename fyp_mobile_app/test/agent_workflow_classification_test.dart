// SITEWISE_AGENT_LIFECYCLE_TEST_V1
//
// Focused verification of the Agent lifecycle classification. Every case here
// is a state the previous build mis-reported; each expectation is stated in
// terms of the authoritative fields, not of the UI.
import 'package:flutter_test/flutter_test.dart';

import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';

ProviderListing listing({
  String status = 'draft',
  bool published = false,
  String? assignmentStatus,
  String? taskState,
  String? nextAction,
  String? nextActionOwner,
  String? inspectionUpdatedAt,
  int? checksCompleted,
  bool? panoramaConfirmed,
  String? correctionNote,
  String? correctionAction,
  String? ownerUserId = '11111111-1111-1111-1111-111111111111',
}) => ProviderListing(
  id: 7,
  title: 'Jalan Ampang Corner Lot',
  address: 'Jalan Ampang, Kuala Lumpur',
  status: status,
  isPublished: published,
  rent: 6500,
  sizeSqft: 1200,
  propertyType: 'Retail',
  assignmentStatus: assignmentStatus,
  taskState: taskState,
  nextAction: nextAction,
  nextActionOwner: nextActionOwner,
  inspectionUpdatedAt: inspectionUpdatedAt,
  inspectionChecksCompleted: checksCompleted,
  panoramaConfirmed: panoramaConfirmed,
  correctionNote: correctionNote,
  correctionAction: correctionAction,
  ownerUserId: ownerUserId,
);

void main() {
  group('administrator approval outranks historical assignment records', () {
    test('approved + published + submitted assignment reads Published', () {
      final workflow = AgentWorkflow.of(
        listing(
          status: 'approved',
          published: true,
          assignmentStatus: 'submitted',
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.published);
      expect(workflow.action, AgentAction.viewListing);
      expect(workflow.showExtra, isTrue);
      // The review queue must not claim an approved property.
      expect(
        AgentPropertyFilter.review.matches(workflow),
        isFalse,
        reason: 'an approved property is not pending review',
      );
      expect(AgentPropertyFilter.completed.matches(workflow), isTrue);
    });

    test('approved + unpublished reads Approved · not published', () {
      final workflow = AgentWorkflow.of(
        listing(
          status: 'approved',
          published: false,
          assignmentStatus: 'submitted',
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.approvedUnpublished);
      expect(workflow.displayLabel, 'Approved · not published');
      expect(workflow.showExtra, isFalse);
      expect(AgentPropertyFilter.completed.matches(workflow), isTrue);
    });
  });

  group('acceptance is not physical inspection', () {
    test('an accepted assignment with no evidence is only accepted', () {
      final workflow = AgentWorkflow.of(listing(assignmentStatus: 'accepted'));
      expect(workflow.lifecycle, AgentLifecycle.accepted);
      expect(workflow.action, AgentAction.arrangeAccess);
      expect(workflow.displayLabel, 'Assignment accepted');
    });

    test('saved checklist evidence moves it to in progress', () {
      final workflow = AgentWorkflow.of(
        listing(
          assignmentStatus: 'accepted',
          inspectionUpdatedAt: '2026-11-30T09:00:00Z',
          checksCompleted: 2,
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.inspecting);
      expect(workflow.action, AgentAction.continueInspection);
    });

    test('a server-confirmed panorama alone is evidence of on-site work', () {
      final workflow = AgentWorkflow.of(
        listing(assignmentStatus: 'accepted', panoramaConfirmed: true),
      );
      expect(workflow.lifecycle, AgentLifecycle.inspecting);
    });
  });

  group('requests and closed records', () {
    test('a requested assignment is a request, not an inspection', () {
      final workflow = AgentWorkflow.of(listing(assignmentStatus: 'requested'));
      expect(workflow.lifecycle, AgentLifecycle.request);
      expect(workflow.action, AgentAction.reviewRequest);
      // The Agent route must be the Agent workspace, never the Owner form.
      expect(workflow.route, '/provider/inspection');
      expect(AgentPropertyFilter.requests.matches(workflow), isTrue);
      expect(AgentPropertyFilter.inspection.matches(workflow), isFalse);
    });

    test('a declined assignment is closed history, never active work', () {
      final workflow = AgentWorkflow.of(listing(assignmentStatus: 'declined'));
      expect(workflow.lifecycle, AgentLifecycle.declined);
      expect(workflow.lifecycle.isActiveWork, isFalse);
      expect(AgentPropertyFilter.declined.matches(workflow), isTrue);
      expect(AgentPropertyFilter.inspection.matches(workflow), isFalse);
    });

    test('an administrator rejection is not an Agent decline', () {
      final workflow = AgentWorkflow.of(
        listing(
          status: 'rejected',
          correctionAction: 'listing_rejected',
          correctionNote: 'Ownership document unreadable.',
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.rejected);
      expect(workflow.action, AgentAction.viewReason);
      expect(AgentPropertyFilter.rejected.matches(workflow), isTrue);
      expect(AgentPropertyFilter.declined.matches(workflow), isFalse);
    });

    test('an information request is a correction, not a rejection', () {
      final workflow = AgentWorkflow.of(
        listing(
          status: 'rejected',
          correctionAction: 'listing_information_requested',
          correctionNote: 'Add the unit number.',
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.corrections);
      expect(workflow.action, AgentAction.viewFeedback);
      expect(AgentPropertyFilter.corrections.matches(workflow), isTrue);
      expect(AgentPropertyFilter.rejected.matches(workflow), isFalse);
    });
  });

  group('submission and readiness', () {
    test('a submitted assignment is with the administrator', () {
      final workflow = AgentWorkflow.of(listing(assignmentStatus: 'submitted'));
      expect(workflow.lifecycle, AgentLifecycle.pendingReview);
      expect(workflow.action, AgentAction.viewProgress);
      expect(workflow.route, '/provider/inspection');
    });

    test('ready to submit is its own state', () {
      final workflow = AgentWorkflow.of(
        listing(
          assignmentStatus: 'accepted',
          nextAction: 'submit_for_review',
          nextActionOwner: 'agent',
          checksCompleted: 4,
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.readyToSubmit);
      expect(workflow.action, AgentAction.reviewInspection);
    });

    test('an owner-owned blocker on an Owner-created listing is read-only', () {
      final workflow = AgentWorkflow.of(
        listing(
          assignmentStatus: 'accepted',
          nextAction: 'await_owner_proof',
          nextActionOwner: 'owner',
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.awaitingOwnerProof);
      expect(workflow.lifecycle.awaitingOwnerEvidence, isTrue);
      expect(workflow.lifecycle.awaitingAnotherRole, isTrue);
      // No contextual action: the card already shows the status and reason.
      expect(workflow.action, AgentAction.none);
      expect(workflow.lifecycle.allowsInspectionEditing, isFalse);
    });

    test('an Agent-created listing keeps its previous status action', () {
      final workflow = AgentWorkflow.of(
        listing(
          assignmentStatus: 'accepted',
          nextAction: 'await_owner_proof',
          nextActionOwner: 'owner',
          ownerUserId: null,
        ),
      );
      expect(workflow.lifecycle, AgentLifecycle.awaitingOwnerProof);
      expect(workflow.action, AgentAction.viewStatus);
    });

    test('an unknown state fails closed to a read-only action', () {
      final workflow = AgentWorkflow.of(listing(status: 'something_new'));
      expect(workflow.lifecycle, AgentLifecycle.unknown);
      expect(workflow.action, AgentAction.viewProperty);
      expect(workflow.route, '/provider/property-detail');
    });
  });

  group('verification card actions', () {
    test('a request offers both authorized responses, not View Status', () {
      final workflow = AgentWorkflow.of(listing(assignmentStatus: 'requested'));
      expect(agentVerificationCardActions(workflow), const [
        AgentVerificationCardAction.reject,
        AgentVerificationCardAction.accept,
      ]);
      expect(
        agentVerificationCardActions(workflow).map((action) => action.label),
        ['Reject', 'Accept'],
      );
      expect(workflow.route, '/provider/inspection');
    });

    for (final testCase in <(String, ProviderListing)>[
      ('accepted', listing(assignmentStatus: 'accepted')),
      (
        'owner evidence',
        listing(
          assignmentStatus: 'accepted',
          nextAction: 'await_owner_proof',
          nextActionOwner: 'owner',
        ),
      ),
      (
        'owner correction',
        listing(
          assignmentStatus: 'accepted',
          nextAction: 'await_owner_proof',
          correctionNote: 'Please replace the document.',
        ),
      ),
      (
        'geospatial processing',
        listing(
          assignmentStatus: 'accepted',
          nextAction: 'wait_enrichment',
          nextActionOwner: 'system',
        ),
      ),
      ('administrator review', listing(assignmentStatus: 'submitted')),
      (
        'corrections',
        listing(
          status: 'rejected',
          correctionAction: 'listing_information_requested',
          correctionNote: 'Add the unit number.',
        ),
      ),
    ]) {
      test('${testCase.$1} offers one Continue into verification', () {
        final workflow = AgentWorkflow.of(testCase.$2);
        expect(agentVerificationCardActions(workflow), const [
          AgentVerificationCardAction.continueVerification,
        ]);
        expect(workflow.route, '/provider/inspection');
      });
    }

    test('closed and unclassifiable records offer no verification action', () {
      for (final closed in <ProviderListing>[
        listing(assignmentStatus: 'declined'),
        listing(
          status: 'rejected',
          correctionAction: 'listing_rejected',
          correctionNote: 'Not acceptable.',
        ),
        listing(status: 'approved', published: true),
        listing(status: 'something_new'),
      ]) {
        expect(
          agentVerificationCardActions(AgentWorkflow.of(closed)),
          isEmpty,
          reason: 'closed record ${closed.id} must not offer a workflow action',
        );
      }
    });
  });

  group('filter counts use the same predicates as the rows', () {
    test('every row lands in exactly one lifecycle bucket', () {
      final rows = [
        listing(assignmentStatus: 'requested'),
        listing(assignmentStatus: 'accepted'),
        listing(assignmentStatus: 'submitted'),
        listing(assignmentStatus: 'declined'),
        listing(
          status: 'approved',
          published: true,
          assignmentStatus: 'submitted',
        ),
      ];
      final classified = [for (final row in rows) (row, AgentWorkflow.of(row))];
      final total = AgentPropertyFilter.values
          .where((filter) => filter != AgentPropertyFilter.all)
          .fold<int>(
            0,
            (sum, filter) =>
                sum + classified.where((row) => filter.matches(row.$2)).length,
          );
      expect(total, rows.length, reason: 'no row is counted twice or dropped');
      final chips = agentPropertyChips(classified);
      expect(chips.first.$1, AgentPropertyFilter.all);
      expect(chips.first.$3, rows.length);
      for (final (filter, _, count) in chips.skip(1)) {
        expect(count, greaterThan(0));
        expect(count, classified.where((row) => filter.matches(row.$2)).length);
      }
    });
  });
}
