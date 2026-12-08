// SITEWISE_AGENT_LIFECYCLE_V1
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';

/// The Agent workspace's single lifecycle classification.
///
/// Owner and Agent share one operational property, so they must agree on what
/// state it is actually in. [AgentWorkflow.of] is the Agent-side counterpart of
/// `OwnerWorkflow.of`: the same authoritative dimensions (verification status,
/// assignment workflow status, the backend's `next_action`, inspection evidence
/// and the publication flag) are read once here, and Assigned Properties, Tasks,
/// Agent Home and the Property Details footer all render this result.
///
/// Precedence, in order — this is the correction the previous build lacked:
///
/// 1. **An administrator's current decision wins.** An approved property is
///    Published or Approved·not published. A historical `submitted` assignment
///    or an old correction row can never pull it back into "pending review".
/// 2. **A decline is terminal** for that assignment.
/// 3. **Corrections outrank a generic rejection**, because the wire status
///    `rejected` also carries "information requested" — which is not terminal.
/// 4. **Submission is with the administrator**, not the Agent.
/// 5. **A request is a request**, never an inspection.
/// 6. **Acceptance is not inspection.** `assignmentStatus == 'accepted'` alone
///    yields [AgentLifecycle.accepted] until a saved checklist, a saved
///    timestamp or a server-confirmed panorama proves on-site activity.
///
/// The available *actions* are Agent-specific by construction: this class never
/// returns an Owner action, so an Agent can never be routed into the Owner's
/// Request Agent form.
enum AgentLifecycle {
  request,
  accepted,
  draft,
  inspecting,
  awaitingOwnerProof,
  awaitingOwnerCorrection,
  awaitingEnrichment,
  readyToSubmit,
  pendingReview,
  corrections,
  declined,
  rejected,
  approvedUnpublished,
  published,
  unknown;

  /// Shown on the card, the task row and the detail footer. It describes the
  /// lifecycle; it is not a new database status.
  String get label => switch (this) {
    request => 'New verification request',
    accepted => 'Assignment accepted',
    draft => 'Draft · not submitted',
    inspecting => 'Verification in progress',
    awaitingOwnerProof => 'Awaiting Owner evidence',
    awaitingOwnerCorrection => 'Awaiting Owner correction',
    awaitingEnrichment => 'Geospatial processing',
    readyToSubmit => 'Ready to submit',
    pendingReview => 'Pending Administrator review',
    corrections => 'Corrections required',
    declined => 'Agent declined',
    rejected => 'Rejected by Administrator',
    approvedUnpublished => 'Approved · not published',
    published => 'Published',
    unknown => 'Status unavailable',
  };

  /// The honest one-line explanation used where a badge alone would be vague.
  String get detail => switch (this) {
    request =>
      'An administrator assigned this property to you. Review the request '
          'before inspecting.',
    accepted =>
      'You accepted the assignment. Arrange access with the Owner, then start '
          'the inspection.',
    draft => 'This property has no verification request behind it yet.',
    inspecting =>
      'On-site evidence is recorded; the inspection is not complete.',
    awaitingOwnerProof =>
      'The Owner must upload readable ownership proof. You cannot supply it.',
    awaitingOwnerCorrection =>
      'You asked the Owner to correct the ownership evidence. Await the '
          'replacement document.',
    awaitingEnrichment =>
      'Geospatial processing is still running. Submission stays blocked until '
          'it finishes.',
    readyToSubmit => 'Every requirement is satisfied. Review and submit.',
    pendingReview =>
      'Submitted. An administrator is reviewing it; it is locked.',
    corrections => 'An administrator requires corrections before approval.',
    declined => 'You declined this assignment. It is read-only history.',
    rejected => 'An administrator rejected this submission.',
    approvedUnpublished =>
      'Approved by an administrator but not published in the catalogue.',
    published => 'Approved and live in the public catalogue.',
    unknown => 'The records did not report a recognisable state.',
  };

  bool get isTerminal =>
      this == declined || this == rejected || this == published;

  /// Approved by an administrator, whether or not it is live. This — never
  /// "pending review" — is what the Completed count reports.
  bool get isApproved => this == published || this == approvedUnpublished;

  /// Work the Agent may still act on.
  bool get isActiveWork => switch (this) {
    request ||
    accepted ||
    draft ||
    inspecting ||
    awaitingOwnerProof ||
    awaitingOwnerCorrection ||
    awaitingEnrichment ||
    readyToSubmit ||
    corrections => true,
    _ => false,
  };

  /// Still inside the verification workflow, from either side.
  ///
  /// This is the single eligibility predicate for the Verification navigation:
  /// active Agent work plus a submission the administrator currently holds.
  /// Approved, declined and finally rejected properties are closed and are
  /// reachable through Listings instead; [unknown] is excluded because an
  /// unclassifiable record must not be presented as outstanding work.
  bool get isOutstanding => isActiveWork || this == pendingReview;

  /// Whether the inspection workspace may offer editing controls.
  bool get allowsInspectionEditing =>
      this == accepted || this == inspecting || this == corrections;

  bool get awaitingAnotherRole =>
      this == awaitingOwnerProof ||
      this == awaitingOwnerCorrection ||
      this == awaitingEnrichment ||
      this == pendingReview;

  /// Waiting on the Owner's ownership evidence — the state in which the Agent
  /// may not modify the property. The card already states the status and the
  /// reason, so these two states offer no contextual action at all.
  bool get awaitingOwnerEvidence =>
      this == awaitingOwnerProof || this == awaitingOwnerCorrection;
}

/// The one route that renders property verification for an Agent.
///
/// The shell constructs `ProviderPropertyDetailMobilePage(inspectionFirst:
/// true)`, which mounts `ProviderAgentInspectionPanel`. This is distinct from
/// both the general property-detail route and account-level verification.
const agentVerificationRoute = '/provider/inspection';

/// The actions an outstanding verification card may offer.
///
/// This is deliberately separate from [AgentAction]: the latter classifies the
/// lifecycle for the dashboard and the detail footer, while a card must show
/// the two authorized request responses or a single entry into verification.
enum AgentVerificationCardAction {
  reject,
  accept,
  continueVerification;

  String get label => switch (this) {
    reject => 'Reject',
    accept => 'Accept',
    continueVerification => 'Continue',
  };
}

/// The card actions for [workflow], derived from the authoritative lifecycle.
///
/// A request offers BOTH responses. Every other outstanding state offers one
/// Continue action so the Agent can reach the read-only or editable verification
/// screen the backend has authorized. Closed and unclassifiable records offer
/// nothing: they remain reachable through Listings.
List<AgentVerificationCardAction> agentVerificationCardActions(
  AgentWorkflow workflow,
) {
  if (workflow.lifecycle == AgentLifecycle.request) {
    return const [
      AgentVerificationCardAction.reject,
      AgentVerificationCardAction.accept,
    ];
  }
  if (workflow.lifecycle.isOutstanding) {
    return const [AgentVerificationCardAction.continueVerification];
  }
  return const [];
}

/// The Agent's contextual action. Every value resolves to an existing
/// Agent-authorized destination — see [AgentWorkflow.route].
enum AgentAction {
  viewProperty,
  reviewRequest,
  arrangeAccess,
  viewStatus,
  startInspection,
  continueInspection,
  reviewCorrection,
  viewProcessingStatus,
  reviewInspection,
  viewProgress,
  viewFeedback,
  viewReason,
  viewRequest,
  viewListing,
  none;

  String get label => switch (this) {
    viewProperty => 'View Property',
    reviewRequest => 'Review Request',
    arrangeAccess => 'Arrange Access',
    viewStatus => 'View Status',
    startInspection => 'Start Inspection',
    continueInspection => 'Continue Verification',
    reviewCorrection => 'Review Correction',
    viewProcessingStatus => 'View Processing Status',
    reviewInspection => 'Review Inspection',
    viewProgress => 'View Progress',
    viewFeedback => 'View Feedback',
    viewReason => 'View Reason',
    viewRequest => 'View Request',
    viewListing => 'View Listing',
    none => '',
  };
}

/// Lifecycle filter categories for Assigned Properties and Tasks.
///
/// These are UI groups over [AgentWorkflow.lifecycle] — never new backend
/// enums. Counts and cards are computed from the same collection and the same
/// predicate, so a chip can never disagree with the rows beneath it.
enum AgentPropertyFilter {
  all,
  requests,
  inspection,
  review,
  corrections,
  completed,
  declined,
  rejected;

  String get label => switch (this) {
    all => 'All',
    requests => 'Requests',
    inspection => 'Inspection',
    review => 'In review',
    corrections => 'Corrections',
    completed => 'Completed',
    declined => 'Declined',
    rejected => 'Rejected',
  };

  bool matches(AgentWorkflow workflow) => switch (this) {
    all => true,
    requests => workflow.lifecycle == AgentLifecycle.request,
    inspection => switch (workflow.lifecycle) {
      AgentLifecycle.accepted ||
      AgentLifecycle.draft ||
      AgentLifecycle.inspecting ||
      AgentLifecycle.awaitingOwnerProof ||
      AgentLifecycle.awaitingOwnerCorrection ||
      AgentLifecycle.awaitingEnrichment ||
      AgentLifecycle.readyToSubmit => true,
      _ => false,
    },
    review => workflow.lifecycle == AgentLifecycle.pendingReview,
    corrections => workflow.lifecycle == AgentLifecycle.corrections,
    completed => workflow.lifecycle.isApproved,
    declined => workflow.lifecycle == AgentLifecycle.declined,
    rejected => workflow.lifecycle == AgentLifecycle.rejected,
  };
}

class AgentWorkflow {
  const AgentWorkflow._({
    required this.lifecycle,
    required this.action,
    this.statusOverride,
  });

  final AgentLifecycle lifecycle;

  /// The single contextual action beside the permanent View Property action.
  final AgentAction action;

  /// Set only where the lifecycle needs a sharper wording than its default
  /// (for example a panorama that is required before submission).
  final String? statusOverride;

  String get displayLabel => statusOverride ?? lifecycle.label;

  /// Basic and Extra tabs (public Location Intelligence) are legal only for an
  /// approved AND actually published listing. Before that the Agent sees Basic
  /// information only.
  bool get showExtra => lifecycle == AgentLifecycle.published;

  /// The one existing route this action opens.
  ///
  /// Every outstanding lifecycle reaches property verification, including the
  /// states whose contextual action is only a status view or none. Closed and
  /// completed records keep the general property-detail destination.
  String get route => lifecycle.isOutstanding
      ? agentVerificationRoute
      : switch (action) {
          AgentAction.reviewRequest ||
          AgentAction.arrangeAccess ||
          AgentAction.startInspection ||
          AgentAction.continueInspection ||
          AgentAction.reviewCorrection ||
          AgentAction.viewProcessingStatus ||
          AgentAction.reviewInspection ||
          AgentAction.viewProgress ||
          AgentAction.viewFeedback ||
          AgentAction.viewRequest => agentVerificationRoute,
          _ => '/provider/property-detail',
        };

  /// Classifies one assigned listing from its authoritative fields only.
  factory AgentWorkflow.of(ProviderListing listing) {
    final stage = listing.stage;
    final assignment = listing.assignmentStatus;

    // 1. The administrator's current decision is authoritative. It outranks a
    //    historical `submitted` assignment and any old correction row: a live
    //    property must never be re-classified as awaiting review.
    if (stage == ProviderStage.approved) {
      return AgentWorkflow._(
        lifecycle: listing.isPublished
            ? AgentLifecycle.published
            : AgentLifecycle.approvedUnpublished,
        action: listing.isPublished
            ? AgentAction.viewListing
            : AgentAction.viewStatus,
      );
    }

    // 2. A decline closes the assignment.
    if (listing.isDeclined) {
      return const AgentWorkflow._(
        lifecycle: AgentLifecycle.declined,
        action: AgentAction.viewRequest,
      );
    }

    // 3. Corrections before a bare rejection: `rejected` also carries
    //    "information requested", which is not terminal.
    if (listing.hasCorrections) {
      return const AgentWorkflow._(
        lifecycle: AgentLifecycle.corrections,
        action: AgentAction.viewFeedback,
      );
    }
    if (stage == ProviderStage.rejected) {
      return const AgentWorkflow._(
        lifecycle: AgentLifecycle.rejected,
        action: AgentAction.viewReason,
      );
    }

    // 4. With an administrator.
    if (assignment == 'submitted' || stage == ProviderStage.pending) {
      return const AgentWorkflow._(
        lifecycle: AgentLifecycle.pendingReview,
        action: AgentAction.viewProgress,
      );
    }

    // 5. A request is a request, not an inspection.
    if (listing.isRequestPending) {
      return const AgentWorkflow._(
        lifecycle: AgentLifecycle.request,
        action: AgentAction.reviewRequest,
      );
    }

    // 6. An accepted assignment is classified by the backend's own next step,
    //    and by real evidence of on-site work — never by acceptance alone.
    if (listing.isInspectionActive) {
      final started = _hasInspectionEvidence(listing);
      switch (listing.nextAction) {
        case 'await_owner_proof':
          // No contextual action: the card and the details banner already say
          // why the Agent is waiting, and repeating it as a button that only
          // re-opens the same screen is noise. Editing is refused by the
          // backend in this state, so no edit action is offered either.
          return AgentWorkflow._(
            lifecycle: listing.ownershipCorrectionRequested != null
                ? AgentLifecycle.awaitingOwnerCorrection
                : AgentLifecycle.awaitingOwnerProof,
            // The Owner-evidence editing restriction applies to Owner-created
            // listings only. A property the Agent created directly has no Owner
            // to supply the document, so it keeps its previous status action.
            action: listing.isOwnerCreated
                ? AgentAction.none
                : AgentAction.viewStatus,
          );
        case 'wait_enrichment':
          return const AgentWorkflow._(
            lifecycle: AgentLifecycle.awaitingEnrichment,
            action: AgentAction.viewProcessingStatus,
          );
        case 'submit_for_review':
          return const AgentWorkflow._(
            lifecycle: AgentLifecycle.readyToSubmit,
            action: AgentAction.reviewInspection,
          );
        case 'capture_panorama':
          return AgentWorkflow._(
            lifecycle: started
                ? AgentLifecycle.inspecting
                : AgentLifecycle.accepted,
            action: started
                ? AgentAction.continueInspection
                : AgentAction.startInspection,
            statusOverride: '360° tour required',
          );
        case 'complete_details':
        case 'continue_inspection':
          return AgentWorkflow._(
            lifecycle: started
                ? AgentLifecycle.inspecting
                : AgentLifecycle.accepted,
            action: started
                ? AgentAction.continueInspection
                : AgentAction.startInspection,
          );
        case null:
          // No readiness was reported (payload predates the enrichment). The
          // evidence is the only honest discriminator left.
          return AgentWorkflow._(
            lifecycle: started
                ? AgentLifecycle.inspecting
                : AgentLifecycle.accepted,
            action: started
                ? AgentAction.continueInspection
                : AgentAction.arrangeAccess,
          );
        default:
          // An unrecognised step is reported, never reinterpreted.
          return AgentWorkflow._(
            lifecycle: started
                ? AgentLifecycle.inspecting
                : AgentLifecycle.accepted,
            action: AgentAction.viewStatus,
            statusOverride: listing.nextActionDisplay,
          );
      }
    }

    // 7. A property the Agent created directly carries no assignment row. Its
    //    own verification stage is the only state there is.
    if (assignment == null && stage == ProviderStage.draft) {
      return const AgentWorkflow._(
        lifecycle: AgentLifecycle.draft,
        action: AgentAction.viewProperty,
      );
    }

    // 8. Nothing recognisable: fail closed with a read-only action.
    return const AgentWorkflow._(
      lifecycle: AgentLifecycle.unknown,
      action: AgentAction.viewProperty,
    );
  }

  /// Real evidence that the Agent has been working on site. A saved checklist
  /// timestamp, at least one saved check, or a server-confirmed panorama. An
  /// accepted assignment on its own proves none of these.
  static bool _hasInspectionEvidence(ProviderListing listing) =>
      (listing.inspectionUpdatedAt ?? '').trim().isNotEmpty ||
      (listing.inspectionChecksCompleted ?? 0) > 0 ||
      listing.panoramaConfirmed == true;
}

/// The chips to show for [listings] after [query] is applied.
///
/// Every count is computed over the SAME searched set the list will render, and
/// a category with no rows is not offered as a chip — an empty "Declined (0)"
/// would advertise a state the assignment set does not have. `All` is always
/// present, so the strip is never empty.
List<(AgentPropertyFilter, String, int)> agentPropertyChips(
  List<(ProviderListing, AgentWorkflow)> searched,
) {
  int count(AgentPropertyFilter filter) =>
      searched.where((row) => filter.matches(row.$2)).length;

  final chips = <(AgentPropertyFilter, String, int)>[
    (AgentPropertyFilter.all, AgentPropertyFilter.all.label, searched.length),
  ];
  for (final filter in AgentPropertyFilter.values) {
    if (filter == AgentPropertyFilter.all) continue;
    final total = count(filter);
    if (total > 0) chips.add((filter, filter.label, total));
  }
  return chips;
}

/// The rows shown for one filter + search combination.
List<(ProviderListing, AgentWorkflow)> agentVisibleListings(
  List<ProviderListing> listings,
  AgentPropertyFilter filter,
  String query,
) {
  final rows = <(ProviderListing, AgentWorkflow)>[];
  for (final listing in listings) {
    if (!ProviderListingFilterQuery.matches(listing, query)) continue;
    final workflow = AgentWorkflow.of(listing);
    if (filter.matches(workflow)) rows.add((listing, workflow));
  }
  return rows;
}

/// Search predicate shared by the Owner and Agent strips: title, address and
/// property type, exactly the fields the search field advertises.
abstract final class ProviderListingFilterQuery {
  static bool matches(ProviderListing listing, String query) {
    final needle = query.trim().toLowerCase();
    if (needle.isEmpty) return true;
    return listing.searchBlob.contains(needle);
  }
}
