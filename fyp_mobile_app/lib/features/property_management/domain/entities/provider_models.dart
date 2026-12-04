import 'package:shared_logic/shared_logic.dart';

/// One listing as the Owner / Agent workspace needs it.
///
/// Owners and agents reach the SAME operational record (`fyp.rental_properties`)
/// through different authorized endpoints: an owner through
/// `GET /api/v1/properties/listings/mine`, an assigned agent through
/// `GET /api/v1/staff/me/listings`. This model is the single presentation shape
/// for both, so no screen has to know which endpoint answered.
class ProviderListing {
  final int id;
  final String title;
  final String address;
  final double? rent;
  final double? sizeSqft;
  final String? propertyType;

  /// Wire value from `verification_status`: draft | pending | approved | rejected.
  final String status;
  final bool isPublished;
  final String? imageUrl;

  /// Who manages this listing, as the backend derives it from ownership or
  /// assignment. Null when the list payload predates the management block —
  /// the card then reports management as unavailable instead of guessing.
  final ProviderManagement? management;

  /// The assigned Agent is inspecting this property, so Owner editing is
  /// temporarily unavailable.
  final bool agentInspectionActive;

  /// How many photographs the record carries, when the endpoint reports them
  /// (an owner listing does; an agent assignment row carries no photo list).
  /// Null means unknown — a screen must treat that as "not reported", never
  /// as zero.
  final int? photoCount;

  // ── Agent task facts (assigned listings only) ────────────────────────────
  //
  // Every one of these is READ from the authoritative records by
  // `AgentAssignmentRepository` — the listing's own verification status, the
  // `property_verification` row, and the newest note-bearing listing-dimension
  // audit entry. A null here means the database holds no such record, so a
  // card omits the line rather than inventing a deadline, a note or a date.

  /// Server-derived task state: draft | corrections | awaiting_review |
  /// approved. Null on payloads from before the projection, and on owner rows.
  final String? taskState;

  /// Required fields the record still lacks, as the submission gate words them.
  final List<String> missingRequiredFields;

  /// The administrator's recorded feedback while the listing dimension is
  /// rejected or awaiting more information.
  final String? correctionNote;

  /// Which staff action recorded that feedback (`listing_rejected` /
  /// `listing_information_requested`), i.e. the response actually asked for.
  final String? correctionAction;

  /// When the feedback was recorded (ISO-8601), when a decision row exists.
  final String? correctionAt;

  /// When the listing was submitted for review (ISO-8601), from the
  /// verification row.
  final String? submittedAt;

  /// The backend's own lock policy for this record (`can_resubmit` over the
  /// verification dimensions). Null means the payload did not report it.
  final bool? backendEditable;

  // ── Agent assignment workflow (enriched `me/listings` payload only) ──────
  //
  // Read from the same authoritative records the backend joins: the
  // `agent_listing_assignment` row, the single readiness classifier, and the
  // canonical panorama. Null means the record does not exist or the payload
  // predates the enrichment — never mapped to a default.

  /// `agent_listing_assignment.workflow_status`:
  /// requested | accepted | needs_correction | submitted | declined.
  final String? assignmentStatus;

  /// When the assignment was requested / answered, from the assignment row.
  final String? requestedAt;
  final String? respondedAt;

  /// When the agent actually submitted the inspection (assignment row) —
  /// the submission timestamp, not a derived placeholder.
  final String? agentSubmittedAt;

  /// Why the assignment was declined, when it was.
  final String? declineReason;

  /// Last time the on-site inspection checklist was saved.
  final String? inspectionUpdatedAt;

  /// On-site verification checks saved (of [inspectionChecksTotal]).
  final int? inspectionChecksCompleted;
  final int? inspectionChecksTotal;

  /// Ownership proof state, from the backend's readiness classifier.
  final bool? ownershipProofUploaded;

  /// Document registered (active row + storage key), independently of whether
  /// the private object could actually be opened.
  final bool? ownershipProofRegistered;
  final String? ownershipSubmissionStatus;

  /// Whether a canonical, server-confirmed panorama exists for this agent.
  final bool? panoramaConfirmed;

  /// Backend-classified evidence state: not_captured, capture_in_progress,
  /// processing, awaiting_confirmation, confirmed, preview_unavailable,
  /// unknown (lookup failed), or null (not reported). Null is never rendered
  /// as "Not captured" by the UI.
  final String? panoramaEvidenceState;

  /// The backend's own submission gate verdict.
  final bool? submissionReady;
  final List<String> submissionBlockers;

  /// The single next step the records support (`review_request`,
  /// `await_owner_proof`, `complete_details`, `continue_inspection`,
  /// `capture_panorama`, `wait_enrichment`, `submit_for_review`,
  /// `await_admin_review`, `review_corrections`, `view_published`).
  final String? nextAction;

  /// Who owns that step: agent | owner | admin | system | none.
  final String? nextActionOwner;

  // ── Owner workflow facts (batched /listings/mine) ────────────────────────
  // The same assignment record is readable by both roles, so these fields are
  // filled from either endpoint. Null always means "not reported".

  /// Server-resolved name of the assigned Agent, when one exists.
  final String? agentName;

  /// The administrator's actual rejection decision, distinct from an Agent
  /// decline or a request for more information.
  final String? rejectionReason;

  /// Ownership document status and the Agent's ownership correction request.
  final String? ownershipProofStatus;
  final String? ownershipCorrectionRequested;

  /// The Owner account the property belongs to, from
  /// `fyp.rental_properties.owner_user_id` (joined by the assignment endpoint).
  ///
  /// This — not the signed-in role — is what says whether a property was
  /// created by an Owner or directly by an Agent: an Owner-created listing has
  /// an owner account that must supply the ownership proof, an Agent-created
  /// listing has none, so the Owner-evidence editing restriction cannot apply
  /// to it.
  final String? ownerUserId;

  const ProviderListing({
    required this.id,
    required this.title,
    required this.address,
    required this.status,
    required this.isPublished,
    this.rent,
    this.sizeSqft,
    this.propertyType,
    this.imageUrl,
    this.management,
    this.agentInspectionActive = false,
    this.photoCount,
    this.taskState,
    this.missingRequiredFields = const [],
    this.correctionNote,
    this.correctionAction,
    this.correctionAt,
    this.submittedAt,
    this.backendEditable,
    this.assignmentStatus,
    this.requestedAt,
    this.respondedAt,
    this.agentSubmittedAt,
    this.declineReason,
    this.inspectionUpdatedAt,
    this.inspectionChecksCompleted,
    this.inspectionChecksTotal,
    this.ownershipProofUploaded,
    this.ownershipProofRegistered,
    this.ownershipSubmissionStatus,
    this.panoramaConfirmed,
    this.panoramaEvidenceState,
    this.submissionReady,
    this.submissionBlockers = const [],
    this.nextAction,
    this.nextActionOwner,
    this.agentName,
    this.rejectionReason,
    this.ownershipProofStatus,
    this.ownershipCorrectionRequested,
    this.ownerUserId,
  });

  ProviderStage get stage => ProviderStage.fromWire(status);

  /// One interpretation of photograph evidence, shared by task cards and
  /// detail screens. Zero is a recorded fact; a null count is "not reported".
  String get photoEvidenceLabel {
    final count = photoCount;
    if (count == 0) return 'Not uploaded';
    if (count != null && count > 0) return 'Available · $count photos';
    if ((imageUrl ?? '').trim().isNotEmpty) return 'Available';
    return 'Not reported';
  }

  /// Document registered, available, submitted or unavailable — one shared
  /// label so cards and verification cannot disagree.
  String get ownershipEvidenceLabel {
    if (ownershipProofUploaded == true) {
      return switch (ownershipSubmissionStatus) {
        'pending' || 'under_review' || 'verified' => 'Submitted',
        _ => 'Uploaded',
      };
    }
    if (ownershipProofUploaded == false && ownershipProofRegistered == true) {
      return 'Document unavailable';
    }
    if (ownershipProofUploaded == false) return 'Not uploaded';
    return 'Not reported';
  }

  /// One interpretation of the backend's panorama evidence state.
  String get panoramaEvidenceLabel => switch (panoramaEvidenceState) {
    'not_captured' => 'Not captured',
    'capture_in_progress' => 'Capture in progress',
    'processing' => 'Processing',
    'awaiting_confirmation' => 'Awaiting confirmation',
    'confirmed' => 'Confirmed',
    'preview_unavailable' => 'Preview unavailable',
    'unknown' => 'Unable to verify',
    _ =>
      (panoramaConfirmed == true)
          ? 'Confirmed'
          : panoramaConfirmed == false
          ? 'Not captured'
          : 'Not reported',
  };

  /// Whether an authorized viewer may be offered. Viewing is separate from
  /// capture, recapture and submission rights.
  bool get hasViewablePanoramaEvidence =>
      panoramaEvidenceState == 'confirmed' || panoramaConfirmed == true;

  /// "Active" for the workspace: approved by an administrator AND actually
  /// live. An approved-but-unpublished row is not shown as active.
  bool get isActive => stage == ProviderStage.approved && isPublished;

  /// Statuses that lock an operational property for both Owner and Agent.
  /// Approved is read-only even before publication; pending/under review are
  /// locked while the administrator decides. `needs_correction` is carried as
  /// `rejected`/`changes_requested` on the wire and remains editable.
  bool get lockedForEditing =>
      agentInspectionActive ||
      isPublished ||
      status.toLowerCase() == 'approved' ||
      status.toLowerCase() == 'pending' ||
      status.toLowerCase() == 'under_review' ||
      status.toLowerCase() == 'verified' ||
      taskState?.toLowerCase() == 'awaiting_review' ||
      taskState?.toLowerCase() == 'approved';

  /// Editing is a backend policy (records under review are locked); this
  /// mirrors it for honest UI hints only — the backend decides.
  bool get locallyEditable =>
      !lockedForEditing &&
      (stage == ProviderStage.draft ||
          stage == ProviderStage.rejected ||
          status.toLowerCase() == 'changes_requested' ||
          taskState?.toLowerCase() == 'corrections');

  /// Single gate used by every screen, route and callback. A stale or
  /// permissive `editable=true` can never override the terminal states above.
  /// The server's denial also wins when it is explicitly returned.
  bool get canEdit =>
      !lockedForEditing && (backendEditable ?? true) && locallyEditable;

  String get displayTitle =>
      title.trim().isNotEmpty ? title.trim() : 'Listing L-$id';

  String get rentDisplay =>
      rent == null ? 'Rent not set' : 'RM ${rent!.round()} / month';

  String get sizeDisplay =>
      sizeSqft == null ? 'Area not set' : '${sizeSqft!.round()} sq ft';

  /// Rental per square foot, computed only when both values exist.
  String get psfDisplay {
    final r = rent;
    final s = sizeSqft;
    if (r == null || s == null || s <= 0) return '';
    return 'RM ${(r / s).toStringAsFixed(2)} psf';
  }

  /// The searchable text: title, address (which already joins street, city
  /// and state) and property type — the fields the search field advertises.
  String get searchBlob =>
      [displayTitle, address, propertyType ?? ''].join(' ').toLowerCase();

  // ── Agent workflow derivations (from the fields above, nothing invented) ─

  /// True when the assignment workflow itself says the agent declined.
  /// Approved by an administrator but deliberately not yet live. This is the
  /// state that must never be presented as Published.
  bool get isApprovedUnpublished =>
      stage == ProviderStage.approved && !isPublished;

  /// Corrections are distinguished from a terminal rejection by the actual
  /// recorded action/state, never by the mere presence of a `rejected` wire
  /// status (which also carries information requests).
  bool get hasCorrections =>
      taskState?.toLowerCase() == 'corrections' ||
      assignmentStatus == 'needs_correction' ||
      (correctionNote != null &&
          (correctionAction == 'listing_information_requested' ||
              correctionAction == 'ownership_correction_requested_by_agent' ||
              stage != ProviderStage.rejected));

  bool get isDeclined => assignmentStatus == 'declined';

  /// True when an Owner account owns this property, so the ownership proof the
  /// inspection depends on has an Owner to produce it. False for a listing an
  /// Agent created directly: there is no owner, and the Owner-evidence editing
  /// restriction must not be applied to it.
  bool get isOwnerCreated => (ownerUserId ?? '').trim().isNotEmpty;

  /// True when the assignment is still waiting for the agent to accept.
  bool get isRequestPending => assignmentStatus == 'requested';

  /// True when the assignment is an active inspection: accepted (or under
  /// correction) and not yet submitted. Never true for a declined assignment
  /// and never inferred from a draft status alone — the workflow status must
  /// actually say so.
  bool get isInspectionActive =>
      assignmentStatus == 'accepted' || assignmentStatus == 'needs_correction';

  /// True when this listing is with an administrator: the assignment workflow
  /// says submitted, or the verification dimension is pending / under review.
  bool get isSubmittedForReview =>
      assignmentStatus == 'submitted' ||
      status.toLowerCase() == 'pending' ||
      status.toLowerCase() == 'under_review';

  /// Fraction of the four on-site checks saved, computed only from the
  /// counters the backend reports — never a hardcoded percentage.
  double? get inspectionProgress {
    final done = inspectionChecksCompleted;
    final total = inspectionChecksTotal;
    if (done == null || total == null || total <= 0) return null;
    return (done.clamp(0, total)) / total;
  }

  String get inspectionProgressDisplay {
    final done = inspectionChecksCompleted;
    final total = inspectionChecksTotal;
    if (done == null || total == null) return 'Inspection not reported';
    return '$done of $total on-site checks saved';
  }

  /// The actual submission timestamp, preferring the assignment row's own
  /// `submitted_at` over the verification row's creation time.
  String? get submissionTimestamp => agentSubmittedAt ?? submittedAt;

  /// The workflow's next step, worded for display. Unknown values render as
  /// themselves rather than folding into a label the backend did not send.
  String? get nextActionDisplay => switch (nextAction) {
    'review_request' => 'Review the assignment request',
    'await_owner_proof' => 'Waiting for the owner\'s ownership proof',
    'complete_details' => 'Complete property details',
    'continue_inspection' => 'Continue the physical inspection',
    'capture_panorama' => 'Capture the 360° tour',
    'wait_enrichment' => 'Geospatial processing is running',
    'submit_for_review' => 'Ready to submit for review',
    'await_admin_review' => 'Awaiting administrator review',
    'review_corrections' => 'Review administrator corrections',
    'view_published' => 'View the published listing',
    null => null,
    _ => nextAction,
  };

  static double? _num(dynamic value) {
    if (value is num) return value.toDouble();
    if (value is String) return double.tryParse(value.trim());
    return null;
  }

  /// An owner submission (`OwnerListing`).
  factory ProviderListing.fromOwner(OwnerListing row) => ProviderListing(
    id: int.tryParse(row.id) ?? 0,
    title: row.name,
    address: [
      row.address,
      row.city,
      row.state,
    ].whereType<String>().where((p) => p.trim().isNotEmpty).join(', '),
    rent: row.rentalPrice,
    sizeSqft: row.sizeSqft,
    propertyType: row.propertyType,
    status: row.verificationStatus,
    isPublished: row.isPublished,
    imageUrl: row.photos.isEmpty ? null : row.photos.first.url,
    photoCount: row.photos.length,
    management: row.management == null
        ? null
        : ProviderManagement.fromJson({
            'type': row.management!.type,
            'label': row.management!.label,
            'name': row.management!.name,
          }),
    agentInspectionActive: row.agentInspectionActive,
    assignmentStatus: row.assignmentStatus,
    requestedAt: row.requestedAt,
    respondedAt: row.respondedAt,
    agentSubmittedAt: row.agentSubmittedAt,
    declineReason: row.declineReason,
    inspectionChecksCompleted: row.inspectionChecksCompleted,
    inspectionChecksTotal: row.inspectionChecksTotal,
    // A document record exists (the server re-checks readability at request
    // time). "missing_file" is the one status that explicitly says it does not.
    ownershipProofUploaded:
        row.ownershipProofStatus != null &&
        row.ownershipProofStatus != 'missing_file',
    ownershipSubmissionStatus: row.ownershipReviewStatus,
    correctionNote: row.correctionReason,
    correctionAction: row.correctionAction,
    correctionAt: row.correctionAt,
    submittedAt: row.agentSubmittedAt,
    backendEditable: row.backendEditable,
    taskState: row.taskState,
    missingRequiredFields: row.missingRequiredFields,
    agentName: row.agentName,
    rejectionReason: row.rejectionReason,
    ownershipProofStatus: row.ownershipProofStatus,
    ownershipCorrectionRequested: row.ownershipCorrectionRequested,
  );

  /// An assigned agent listing (`AgentAssignment.raw`, joined server-side with
  /// the operational property row).
  factory ProviderListing.fromAssignment(AgentAssignment row) {
    final raw = row.raw;
    final address = [
      raw['address'],
      raw['city'],
      raw['state'],
    ].whereType<String>().where((p) => p.trim().isNotEmpty).join(', ');
    return ProviderListing(
      id: row.listingId,
      title: row.displayTitle,
      address: address,
      rent: _num(raw['rental_price']),
      sizeSqft: _num(raw['size_sqft']),
      propertyType: raw['property_type']?.toString(),
      status: '${raw['verification_status'] ?? ''}',
      isPublished: raw['is_published'] == true,
      imageUrl: raw['image_url']?.toString(),
      management: raw['management'] is Map<String, dynamic>
          ? ProviderManagement.fromJson(
              raw['management'] as Map<String, dynamic>,
            )
          : null,
      taskState: raw['task_state']?.toString(),
      missingRequiredFields: _strings(raw['missing_required_fields']),
      correctionNote: _text(raw['correction_reason']),
      correctionAction: _text(raw['correction_action']),
      correctionAt: _text(raw['correction_at']),
      submittedAt: _text(raw['verification_submitted_at']),
      backendEditable: raw['editable'] is bool ? raw['editable'] as bool : null,
      assignmentStatus: row.assignmentStatus,
      requestedAt: row.requestedAt,
      respondedAt: row.respondedAt,
      agentSubmittedAt: row.submittedAt,
      declineReason: row.declineReason,
      inspectionUpdatedAt: row.inspectionUpdatedAt,
      inspectionChecksCompleted: row.inspectionChecksCompleted,
      inspectionChecksTotal: row.inspectionChecksTotal,
      ownershipProofUploaded: row.ownershipProofUploaded,
      ownershipProofRegistered: row.ownershipProofRegistered,
      ownershipSubmissionStatus: row.ownershipSubmissionStatus,
      panoramaConfirmed: row.panoramaConfirmed,
      panoramaEvidenceState: row.panoramaEvidenceState,
      photoCount: raw['photo_count'] is num
          ? (raw['photo_count'] as num).toInt()
          : null,
      submissionReady: row.submissionReady,
      submissionBlockers: row.submissionBlockers,
      nextAction: row.nextAction,
      nextActionOwner: row.nextActionOwner,
      ownerUserId: _text(raw['owner_user_id']),
    );
  }

  static String? _text(dynamic value) {
    final text = value?.toString().trim();
    return text == null || text.isEmpty ? null : text;
  }

  static List<String> _strings(dynamic value) {
    if (value is! List) return const [];
    final labels = <String>[];
    for (final item in value) {
      final label = '${item ?? ''}'.trim();
      if (label.isNotEmpty) labels.add(label);
    }
    return labels;
  }
}

/// The five states the workspace filters by. [unknown] is honest about a wire
/// value this build does not recognise rather than folding it into "draft".
enum ProviderStage {
  draft,
  pending,
  approved,
  rejected,
  unknown;

  static ProviderStage fromWire(String value) => switch (value.trim()) {
    'draft' => ProviderStage.draft,
    'pending' => ProviderStage.pending,
    'approved' => ProviderStage.approved,
    'rejected' => ProviderStage.rejected,
    _ => ProviderStage.unknown,
  };

  String get label => switch (this) {
    ProviderStage.draft => 'Draft',
    ProviderStage.pending => 'Pending verification',
    ProviderStage.approved => 'Published',
    ProviderStage.rejected => 'Rejected',
    ProviderStage.unknown => 'Status unavailable',
  };

  /// The filter chip caption. "All" is handled by the screen, not a stage.
  String get filterLabel => switch (this) {
    ProviderStage.draft => 'Draft',
    ProviderStage.pending => 'Pending',
    ProviderStage.approved => 'Published',
    ProviderStage.rejected => 'Rejected',
    ProviderStage.unknown => 'Unknown',
  };
}

/// Everything one provider screen needs, loaded from the authorized endpoint
/// for the signed-in role.
class ProviderWorkspace {
  final bool isAgent;
  final String? agentName;
  final List<ProviderListing> listings;

  const ProviderWorkspace({
    required this.isAgent,
    required this.listings,
    this.agentName,
  });

  int count(ProviderStage stage) =>
      listings.where((l) => l.stage == stage).length;

  /// "Published" means approved AND actually live — an approved-but-unpublished
  /// row is not a published listing. This is also the workspace's "Active"
  /// figure: the Active stat card and the Active filter chip report it.
  int get publishedCount => listings
      .where((l) => l.isPublished && l.stage == ProviderStage.approved)
      .length;

  List<ProviderListing> get recent {
    final sorted = [...listings]..sort((a, b) => b.id.compareTo(a.id));
    return sorted.take(4).toList();
  }

  String get providerLabel => isAgent ? 'Agent' : 'Owner';
}

/// The status filter chips on My Listings. Every value maps onto a real
/// backend state — [assigned] is the derived management relation
/// (`agent_listing_assignment`), never an invented listing status.
enum ProviderListingsFilter {
  all,
  active,
  pending,
  draft,
  rejected,
  unknown,
  assigned;

  String get label => switch (this) {
    all => 'All',
    active => 'Active',
    pending => 'Pending',
    draft => 'Draft',
    rejected => 'Rejected',
    unknown => 'Unknown',
    assigned => 'Assigned',
  };

  /// Whether [listing] belongs under this filter. `active` follows the same
  /// published-approved rule as the stat card, so chip counts and cards always
  /// agree.
  bool matches(ProviderListing listing) => switch (this) {
    all => true,
    active => listing.isActive,
    pending => listing.stage == ProviderStage.pending,
    draft => listing.stage == ProviderStage.draft,
    rejected => listing.stage == ProviderStage.rejected,
    unknown => listing.stage == ProviderStage.unknown,
    assigned => listing.management?.isAgent ?? false,
  };

  bool matchesQuery(ProviderListing listing, String query) {
    final needle = query.trim().toLowerCase();
    if (needle.isEmpty) return true;
    return listing.searchBlob.contains(needle);
  }
}

/// The chips to show for [scope] after [query] is applied.
///
/// Honesty rules encoded here:
/// * a state that matches nothing is not offered as a chip — an empty
///   "Rejected (0)" would advertise a state the portfolio does not have;
/// * `assigned` appears only when at least one visible listing is actually
///   agent-managed, so a Property Owner without any agent assignment never
///   sees an irrelevant chip;
/// * every count is computed over the SAME searched set the list will show,
///   so a chip count can never disagree with its result.
List<(ProviderListingsFilter, String, int)> providerListingsChips(
  ProviderWorkspace scope,
  String query,
) {
  final searched = [
    for (final listing in scope.listings)
      if (ProviderListingsFilter.all.matchesQuery(listing, query)) listing,
  ];
  int count(ProviderListingsFilter filter) =>
      searched.where(filter.matches).length;

  final chips = <(ProviderListingsFilter, String, int)>[
    (ProviderListingsFilter.all, 'All', searched.length),
    (
      ProviderListingsFilter.active,
      'Active',
      count(ProviderListingsFilter.active),
    ),
    (
      ProviderListingsFilter.pending,
      'Pending',
      count(ProviderListingsFilter.pending),
    ),
    (
      ProviderListingsFilter.draft,
      'Draft',
      count(ProviderListingsFilter.draft),
    ),
  ];
  final rejected = count(ProviderListingsFilter.rejected);
  if (rejected > 0) {
    chips.add((ProviderListingsFilter.rejected, 'Rejected', rejected));
  }
  final unknown = count(ProviderListingsFilter.unknown);
  if (unknown > 0) {
    chips.add((ProviderListingsFilter.unknown, 'Unknown', unknown));
  }
  final assigned = count(ProviderListingsFilter.assigned);
  if (assigned > 0) {
    chips.add((ProviderListingsFilter.assigned, 'Assigned', assigned));
  }
  return chips;
}

/// The listings shown for one filter + search combination.
List<ProviderListing> providerVisibleListings(
  ProviderWorkspace scope,
  ProviderListingsFilter filter,
  String query,
) => [
  for (final listing in scope.listings)
    if (filter.matchesQuery(listing, query) && filter.matches(listing)) listing,
];

/// True when the failure is the backend's structured MFA gate.
///
/// `require_agent_mfa` answers 403 with `detail.code == 'staff_mfa_required'`.
/// The transport collapses that into a message, so both the code and the
/// human sentence are matched — never a bare 403, which would also catch a
/// genuinely forbidden account.
bool isMfaRequired(Object error) {
  final text = error.toString().toLowerCase();
  return text.contains('staff_mfa_required') ||
      text.contains('multi-factor') ||
      text.contains('aal2');
}

// ---------------------------------------------------------------------------
// Performance
// ---------------------------------------------------------------------------

/// One engagement metric SiteWise does NOT record, reported with its reason so
/// the screen can say "not tracked" instead of showing a fabricated zero.
class ProviderUntrackedMetric {
  const ProviderUntrackedMetric({required this.label, required this.reason});

  final String label;
  final String reason;

  factory ProviderUntrackedMetric.fromJson(Map<String, dynamic> json) =>
      ProviderUntrackedMetric(
        label: '${json['label'] ?? ''}',
        reason: '${json['reason'] ?? ''}',
      );
}

/// Everything the Performance screen shows, straight from the server.
///
/// The enquiry figures the backend still returns are deliberately NOT parsed:
/// the Enquiries feature is removed from the mobile Provider workspace, so no
/// screen consumes them. The server payload is untouched.
class ProviderPerformance {
  const ProviderPerformance({
    required this.isAgent,
    required this.managedProperties,
    required this.total,
    required this.published,
    required this.byState,
    this.byInspection = const {},
    required this.otherState,
    required this.engagementTracked,
    required this.engagementReason,
    required this.untrackedMetrics,
    this.medianRent,
    this.averageSizeSqft,
  });

  final bool isAgent;
  final int managedProperties;
  final int total;
  final int published;
  final Map<String, int> byState;
  final Map<String, int> byInspection;
  final int otherState;

  /// Always `false` for this build: the events do not exist.
  final bool engagementTracked;
  final String engagementReason;
  final List<ProviderUntrackedMetric> untrackedMetrics;

  final double? medianRent;
  final double? averageSizeSqft;

  int stateCount(String wire) => byState[wire] ?? 0;

  String get medianRentDisplay =>
      medianRent == null ? 'Not recorded' : 'RM ${medianRent!.round()}';

  String get averageSizeDisplay => averageSizeSqft == null
      ? 'Not recorded'
      : '${averageSizeSqft!.round()} sq ft';

  factory ProviderPerformance.fromJson(Map<String, dynamic> json) {
    final scope = json['scope'] as Map? ?? const {};
    final listings = json['listings'] as Map? ?? const {};
    final byState = listings['by_state'] as Map? ?? const {};
    final byInspection = listings['by_inspection'] as Map? ?? const {};
    final portfolio = json['portfolio'] as Map? ?? const {};
    final engagement = json['engagement'] as Map? ?? const {};
    return ProviderPerformance(
      isAgent: scope['is_agent'] == true,
      managedProperties: _int(scope['managed_properties']),
      total: _int(listings['total']),
      published: _int(listings['published']),
      byState: {
        for (final entry in byState.entries) '${entry.key}': _int(entry.value),
      },
      byInspection: {
        for (final entry in byInspection.entries)
          '${entry.key}': _int(entry.value),
      },
      otherState: _int(listings['other_state']),
      engagementTracked: engagement['tracked'] == true,
      engagementReason: '${engagement['reason'] ?? ''}',
      untrackedMetrics: [
        for (final row
            in (engagement['metrics'] as List? ?? const [])
                .whereType<Map<String, dynamic>>())
          ProviderUntrackedMetric.fromJson(row),
      ],
      medianRent: _double(portfolio['median_rent']),
      averageSizeSqft: _double(portfolio['average_size_sqft']),
    );
  }

  static int _int(Object? value) {
    if (value is int) return value;
    if (value is num) return value.toInt();
    return int.tryParse('$value') ?? 0;
  }

  static double? _double(Object? value) {
    if (value is num) return value.toDouble();
    if (value is String) return double.tryParse(value);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Provider (account) verification
// ---------------------------------------------------------------------------

/// One piece of information the verification submission asks for. Served by
/// the backend so the screen and the server explain the same requirements.
class ProviderVerificationRequirement {
  const ProviderVerificationRequirement({
    required this.key,
    required this.label,
    required this.required,
    required this.help,
  });

  final String key;
  final String label;
  final bool required;
  final String help;

  factory ProviderVerificationRequirement.fromJson(Map<String, dynamic> json) =>
      ProviderVerificationRequirement(
        key: '${json['key'] ?? ''}',
        label: '${json['label'] ?? ''}',
        required: json['required'] == true,
        help: '${json['help'] ?? ''}',
      );
}

/// The account-level verification state — distinct from the per-listing
/// verification of an individual property.
class ProviderVerification {
  const ProviderVerification({
    required this.status,
    required this.providerRole,
    required this.businessName,
    required this.contactPhone,
    required this.registrationNo,
    required this.submissionNote,
    required this.requirements,
    this.decisionNote,
    this.submittedAt,
    this.reviewedAt,
  });

  final String status;
  final String providerRole;
  final String businessName;
  final String contactPhone;
  final String registrationNo;
  final String submissionNote;
  final List<ProviderVerificationRequirement> requirements;
  final String? decisionNote;
  final String? submittedAt;
  final String? reviewedAt;

  bool get isUnsubmitted => status == 'unsubmitted';
  bool get isPending => status == 'pending';
  bool get isApproved => status == 'approved';
  bool get isRejected => status == 'rejected';

  /// Only an unsubmitted or rejected account may (re)submit: a pending one is
  /// already with a reviewer, and an approved one has nothing left to verify.
  bool get canSubmit => isUnsubmitted || isRejected;

  String get statusLabel => switch (status) {
    'unsubmitted' => 'Not submitted',
    'pending' => 'Awaiting review',
    'approved' => 'Verified',
    'rejected' => 'Needs correction',
    _ => 'Status unavailable',
  };

  factory ProviderVerification.fromJson(Map<String, dynamic> json) {
    final details = json['details'] as Map? ?? const {};
    return ProviderVerification(
      status: '${json['status'] ?? 'unsubmitted'}',
      providerRole: '${json['provider_role'] ?? 'owner'}',
      businessName: '${details['business_name'] ?? ''}',
      contactPhone: '${details['contact_phone'] ?? ''}',
      registrationNo: '${details['registration_no'] ?? ''}',
      submissionNote: '${details['submission_note'] ?? ''}',
      decisionNote: json['decision_note']?.toString(),
      submittedAt: json['submitted_at']?.toString(),
      reviewedAt: json['reviewed_at']?.toString(),
      requirements: [
        for (final row
            in (json['requirements'] as List? ?? const [])
                .whereType<Map<String, dynamic>>())
          ProviderVerificationRequirement.fromJson(row),
      ],
    );
  }
}

// ---------------------------------------------------------------------------
// Management attribution
// ---------------------------------------------------------------------------

/// Who manages a listing, as the backend derives it.
///
/// The distinction is not cosmetic: an **owner** reaches a record through
/// `owner_user_id`, an **agent** through `agent_listing_assignment`. The
/// workspace must say which one applies, and whose name to show, instead of
/// assuming "I am the manager" because the row appeared in the list.
///
/// `type` is the server's own vocabulary (`owner`, `agent`, `platform`,
/// `unresolved`, `unavailable`); anything else is reported as itself rather
/// than folded into a type the server did not send.
class ProviderManagement {
  const ProviderManagement({
    required this.type,
    required this.label,
    required this.name,
    required this.reason,
  });

  final String type;
  final String label;
  final String? name;

  /// Why a manager is not named, when the server supplies a reason.
  final String? reason;

  bool get isOwner => type == 'owner';
  bool get isAgent => type == 'agent';

  /// "Owner-managed · Daniel Wong" — the wording the workspace shows.
  ///
  /// A missing name is never filled in with an email or a guess: the label
  /// stands alone and the row is marked as unnamed.
  String get display {
    final who = (name ?? '').trim();
    if (who.isEmpty) return label;
    return '$label · $who';
  }

  static const ProviderManagement unknown = ProviderManagement(
    type: 'unavailable',
    label: 'Management unavailable',
    name: null,
    reason: null,
  );

  factory ProviderManagement.fromJson(Map<String, dynamic> json) {
    final type = '${json['type'] ?? 'unavailable'}';
    final name = json['name']?.toString().trim();
    return ProviderManagement(
      type: type,
      label: (json['label']?.toString().trim().isNotEmpty ?? false)
          ? json['label'].toString().trim()
          : switch (type) {
              'owner' => 'Owner-managed',
              'agent' => 'Agent-managed',
              'platform' => 'SiteWise-managed',
              'unresolved' => 'Manager unresolved',
              _ => 'Management unavailable',
            },
      name: (name == null || name.isEmpty) ? null : name,
      reason: json['reason']?.toString(),
    );
  }
}
