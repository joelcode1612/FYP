import 'package:flutter_test/flutter_test.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/presentation/widgets/owner_workflow_ui.dart';

/// Pure classification tests for the nine Owner lifecycle scenarios.
///
/// They exercise the same [OwnerWorkflow.of] the cards and Manage Property
/// call. No network, no database and no production record is involved.
ProviderListing listing({
  required String status,
  bool published = false,
  String? assignment,
  bool canEdit = true,
  bool backendEditable = true,
  String? correctionNote,
  String? correctionAction,
  String? taskState,
  String? rejectionReason,
  int? photoCount,
  bool proof = false,
}) {
  return ProviderListing(
    id: 1,
    title: 'Test listing',
    address: 'Kuala Lumpur',
    status: status,
    isPublished: published,
    photoCount: photoCount,
    assignmentStatus: assignment,
    backendEditable: backendEditable,
    correctionNote: correctionNote,
    correctionAction: correctionAction,
    taskState: taskState,
    rejectionReason: rejectionReason,
    ownershipProofUploaded: proof,
    // The classifier's `canEdit` comes from the record's own lock policy; the
    // test controls it through the same inputs rather than a special switch.
    agentInspectionActive: false,
  );
}

void main() {
  test('A — draft without a request keeps Edit and hides Extra', () {
    final w = OwnerWorkflow.of(listing(status: 'draft'));
    expect(w.lifecycle, OwnerLifecycle.draft);
    expect(w.action, OwnerAction.edit);
    expect(w.showExtra, isFalse);
  });

  test('A — draft with photo and proof offers Request Agent', () {
    final w = OwnerWorkflow.of(
      listing(status: 'draft', photoCount: 1, proof: true),
    );
    expect(w.lifecycle, OwnerLifecycle.readyToRequest);
    expect(w.action, OwnerAction.requestAgent);
    expect(w.showExtra, isFalse);
  });

  test('B — requested assignment is Awaiting Agent, never a draft', () {
    final w = OwnerWorkflow.of(
      listing(status: 'draft', assignment: 'requested'),
    );
    expect(w.lifecycle, OwnerLifecycle.awaitingAgent);
    expect(w.action, OwnerAction.viewRequest);
    expect(w.lockReason, 'Agent request active · Editing locked');
    expect(w.showExtra, isFalse);
  });

  test('C — declined assignment offers a new request, not success', () {
    final w = OwnerWorkflow.of(
      listing(status: 'draft', assignment: 'declined', photoCount: 1, proof: true),
    );
    expect(w.lifecycle, OwnerLifecycle.declined);
    expect(w.action, OwnerAction.requestAgent);
    expect(w.showExtra, isFalse);
  });

  test('D — accepted assignment is an inspection, not a completed request', () {
    final w = OwnerWorkflow.of(
      listing(status: 'draft', assignment: 'accepted'),
    );
    expect(w.lifecycle, OwnerLifecycle.inspecting);
    expect(w.action, OwnerAction.viewProgress);
    expect(w.lockReason, 'Inspection in progress · Editing locked');
  });

  test('E — pending review is read-only with View Progress', () {
    final w = OwnerWorkflow.of(
      listing(status: 'pending', assignment: 'submitted'),
    );
    expect(w.lifecycle, OwnerLifecycle.pendingReview);
    expect(w.action, OwnerAction.viewProgress);
    expect(w.lockReason, 'Pending Administrator review · Read-only');
    expect(w.showExtra, isFalse);
  });

  test('F — corrections are distinct from rejection', () {
    final w = OwnerWorkflow.of(
      listing(status: 'rejected', taskState: 'corrections'),
    );
    expect(w.lifecycle, OwnerLifecycle.corrections);
    expect(w.action, OwnerAction.viewFeedback);
    expect(w.showExtra, isFalse);
  });

  test('G — a rejected decision exposes View Reason only', () {
    final w = OwnerWorkflow.of(
      listing(
        status: 'rejected',
        rejectionReason: 'Insufficient detail',
        backendEditable: false,
      ),
    );
    expect(w.lifecycle, OwnerLifecycle.rejected);
    expect(w.action, OwnerAction.viewReason);
    expect(w.showExtra, isFalse);
  });

  test('H — approved but unpublished is never Published', () {
    final w = OwnerWorkflow.of(listing(status: 'approved', published: false));
    expect(w.lifecycle, OwnerLifecycle.approvedUnpublished);
    expect(w.action, OwnerAction.none);
    expect(w.showExtra, isFalse);
    expect(w.lockReason, 'Approved listing · Read-only');
  });

  test('I — approved and published shows Extra and View Listing', () {
    final w = OwnerWorkflow.of(listing(status: 'approved', published: true));
    expect(w.lifecycle, OwnerLifecycle.published);
    expect(w.action, OwnerAction.viewListing);
    expect(w.showExtra, isTrue);
  });

  test('unknown statuses fail closed', () {
    final w = OwnerWorkflow.of(listing(status: 'something_new'));
    expect(w.lifecycle, OwnerLifecycle.unknown);
    expect(w.action, OwnerAction.none);
    expect(w.showExtra, isFalse);
  });

  test('submitted assignment outranks an approved-but-unpublished row', () {
    final w = OwnerWorkflow.of(
      listing(status: 'approved', published: false, assignment: 'submitted'),
    );
    expect(w.lifecycle, OwnerLifecycle.pendingReview);
    expect(w.showExtra, isFalse);
  });
}
