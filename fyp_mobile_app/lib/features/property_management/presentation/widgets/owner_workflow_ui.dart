// SITEWISE_OWNER_PROPERTIES_COMPACT_V2
import 'package:flutter/material.dart';

import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';

/// Presentation-only classification of the Owner workflow.
///
/// There is exactly one place that maps the backend lifecycle dimensions to
/// Owner labels, actions and lock messages. Cards, Manage Property and the
/// property-specific status screens all read the same result, so a record can
/// never be called "draft" on one screen and "awaiting Agent" on another.
enum OwnerAction {
  edit,
  requestAgent,
  viewRequest,
  viewProgress,
  viewFeedback,
  viewReason,
  viewListing,
  none;

  String get label => switch (this) {
    edit => 'Edit',
    requestAgent => 'Request Agent',
    viewRequest => 'View Request',
    viewProgress => 'View Progress',
    viewFeedback => 'View Feedback',
    viewReason => 'View Reason',
    viewListing => 'View Listing',
    none => '',
  };

  IconData get icon => switch (this) {
    edit => Icons.edit_outlined,
    requestAgent => Icons.person_add_alt_1_outlined,
    viewRequest => Icons.send_outlined,
    viewProgress => Icons.fact_check_outlined,
    viewFeedback => Icons.feedback_outlined,
    viewReason => Icons.report_problem_outlined,
    viewListing => Icons.public_outlined,
    none => Icons.more_horiz,
  };
}

enum OwnerLifecycle {
  draft,
  readyToRequest,
  awaitingAgent,
  declined,
  inspecting,
  pendingReview,
  corrections,
  rejected,
  approvedUnpublished,
  published,
  unknown;

  /// Shown on the card and in Manage Property. It describes the lifecycle, not
  /// a new database status.
  String get label => switch (this) {
    draft => 'Draft',
    readyToRequest => 'Ready to request',
    awaitingAgent => 'Awaiting Agent response',
    declined => 'Agent declined',
    inspecting => 'Inspection in progress',
    pendingReview => 'Pending Administrator review',
    corrections => 'Corrections required',
    rejected => 'Rejected',
    approvedUnpublished => 'Approved · not published',
    published => 'Published',
    unknown => 'Status unavailable',
  };

  Color get color => switch (this) {
    draft => SitewiseM3.muted,
    readyToRequest => SitewiseColors.action,
    awaitingAgent => const Color(0xFF8A5A00),
    declined => const Color(0xFFB42318),
    inspecting => SitewiseColors.action,
    pendingReview => const Color(0xFF8A5A00),
    corrections => const Color(0xFFB42318),
    rejected => const Color(0xFFB42318),
    approvedUnpublished => const Color(0xFF7A5A00),
    published => SitewiseColors.success,
    unknown => SitewiseM3.muted,
  };

  Color get wash => switch (this) {
    draft || unknown => const Color(0xFFF2F4F7),
    readyToRequest || inspecting => SitewiseM3.quiet,
    awaitingAgent || pendingReview || approvedUnpublished =>
      const Color(0xFFFDF5E6),
    declined || corrections || rejected => const Color(0xFFFFF2F0),
    published => SitewiseM3.greenWash,
  };
}

class OwnerWorkflow {
  const OwnerWorkflow._({
    required this.lifecycle,
    required this.action,
    required this.canEdit,
    required this.lockReason,
    this.statusLabel,
  });

  final OwnerLifecycle lifecycle;
  final OwnerAction action;
  final bool canEdit;
  final String? lockReason;
  final String? statusLabel;
  String get displayLabel => statusLabel ?? lifecycle.label;

  /// Public Extra content and public Location Intelligence are legal only for
  /// an approved AND actually published listing.
  bool get showExtra => lifecycle == OwnerLifecycle.published;

  /// The one contextual action beside the permanent Manage Property action.
  OwnerAction get contextualAction => action;

  factory OwnerWorkflow.of(ProviderListing listing, {bool ownerView = true}) {
    final canEdit = listing.canEdit;
    final stage = listing.stage;

    // An unknown lifecycle fails closed: management stays available, but no
    // mutation or public-preview action is offered.
    if (stage == ProviderStage.unknown &&
        listing.assignmentStatus == null &&
        listing.taskState == null) {
      return const OwnerWorkflow._(
        lifecycle: OwnerLifecycle.unknown,
        action: OwnerAction.none,
        canEdit: false,
        lockReason: null,
      );
    }

    OwnerWorkflow? reviewDecision() {
      if (listing.hasCorrections) {
        return OwnerWorkflow._(
          lifecycle: OwnerLifecycle.corrections,
          action: OwnerAction.viewFeedback,
          canEdit: canEdit,
          lockReason: canEdit ? null : _genericLockReason(listing),
        );
      }
      if (stage == ProviderStage.rejected) {
        return OwnerWorkflow._(
          lifecycle: OwnerLifecycle.rejected,
          action: OwnerAction.viewReason,
          canEdit: canEdit,
          lockReason: canEdit ? null : _genericLockReason(listing),
        );
      }
      if (listing.isActive) {
        return const OwnerWorkflow._(
          lifecycle: OwnerLifecycle.published,
          action: OwnerAction.viewListing,
          canEdit: false,
          lockReason: 'Approved listing · Read-only',
        );
      }
      if (stage == ProviderStage.approved) {
        return const OwnerWorkflow._(
          lifecycle: OwnerLifecycle.approvedUnpublished,
          action: OwnerAction.none,
          canEdit: false,
          lockReason: 'Approved listing · Read-only',
        );
      }
      return null;
    }

    if (ownerView) {
      if (listing.isActive) {
        return const OwnerWorkflow._(
          lifecycle: OwnerLifecycle.published,
          action: OwnerAction.viewListing,
          canEdit: false,
          lockReason: 'Approved listing · Read-only',
        );
      }
      if (stage == ProviderStage.approved) {
        return const OwnerWorkflow._(
          lifecycle: OwnerLifecycle.approvedUnpublished,
          action: OwnerAction.none,
          canEdit: false,
          lockReason: 'Approved listing · Read-only',
        );
      }
      if (stage == ProviderStage.rejected &&
          listing.correctionAction == 'listing_rejected') {
        return OwnerWorkflow._(
          lifecycle: OwnerLifecycle.rejected,
          action: OwnerAction.viewReason,
          canEdit: canEdit,
          lockReason: canEdit ? null : _genericLockReason(listing),
        );
      }
      final decision = reviewDecision();
      if (decision != null) return decision;
      if (listing.isSubmittedForReview) {
        return OwnerWorkflow._(
          lifecycle: OwnerLifecycle.pendingReview,
          action: OwnerAction.viewProgress,
          canEdit: false,
          lockReason: 'Pending Administrator review · Read-only',
        );
      }
    }

    // Assignment workflow first: a requested or declined assignment outranks
    // whatever the operational listing status happens to say.
    if (listing.isRequestPending) {
      return OwnerWorkflow._(
        lifecycle: OwnerLifecycle.awaitingAgent,
        action: OwnerAction.viewRequest,
        canEdit: false,
        lockReason: 'Agent request active · Editing locked',
      );
    }
    if (listing.isDeclined) {
      return OwnerWorkflow._(
        lifecycle: OwnerLifecycle.declined,
        action: OwnerAction.requestAgent,
        canEdit: canEdit,
        lockReason: canEdit ? null : _genericLockReason(listing),
      );
    }
    if (listing.isInspectionActive) {
      // Acceptance alone is not evidence that physical inspection has started.
      final started = (listing.inspectionUpdatedAt ?? '').trim().isNotEmpty ||
          (listing.inspectionChecksCompleted ?? 0) > 0 ||
          listing.panoramaConfirmed == true;
      return OwnerWorkflow._(
        lifecycle: OwnerLifecycle.inspecting,
        action: OwnerAction.viewProgress,
        canEdit: false,
        statusLabel: !ownerView || started ? 'Inspection in progress' : 'Agent accepted',
        lockReason: !ownerView || started ? 'Inspection in progress · Editing locked'
            : 'Agent accepted · Editing locked',
      );
    }
    if (listing.isSubmittedForReview) {
      return OwnerWorkflow._(
        lifecycle: OwnerLifecycle.pendingReview,
        action: OwnerAction.viewProgress,
        canEdit: false,
        lockReason: 'Pending Administrator review · Read-only',
      );
    }
    final decision = reviewDecision();
    if (decision != null) return decision;

    if (ownerView && listing.agentInspectionActive) {
      return const OwnerWorkflow._(
        lifecycle: OwnerLifecycle.unknown,
        action: OwnerAction.none,
        canEdit: false,
        statusLabel: 'Agent request active · status unavailable',
        lockReason: 'Agent request active · Editing locked',
      );
    }
    if (ownerView && stage == ProviderStage.unknown) {
      return const OwnerWorkflow._(
        lifecycle: OwnerLifecycle.unknown,
        action: OwnerAction.none,
        canEdit: false,
        lockReason: null,
      );
    }

    final ready = (listing.photoCount ?? 0) > 0 &&
        (listing.ownershipProofUploaded ?? false) &&
        listing.assignmentStatus == null;
    if (ready) {
      return OwnerWorkflow._(
        lifecycle: OwnerLifecycle.readyToRequest,
        action: OwnerAction.requestAgent,
        canEdit: canEdit,
        lockReason: canEdit ? null : _genericLockReason(listing),
      );
    }
    return OwnerWorkflow._(
      lifecycle: OwnerLifecycle.draft,
      action: canEdit ? OwnerAction.edit : OwnerAction.none,
      canEdit: canEdit,
      lockReason: canEdit ? null : _genericLockReason(listing),
    );
  }

  static String? _genericLockReason(ProviderListing listing) {
    if (listing.isActive || listing.status.toLowerCase() == 'approved') {
      return 'Approved listing · Read-only';
    }
    if (listing.isSubmittedForReview) {
      return 'Pending Administrator review · Read-only';
    }
    return 'Editing is locked for this listing · Read-only';
  }
}
