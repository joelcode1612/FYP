import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';
import 'package:fyp/features/property_management/application/provider_listings_service.dart';

/// UI-ready bundle for the Owner / Agent dashboard — the Riverpod view-model
/// layer the dashboard screens render from.
///
/// Composition (all reads are the caller's OWN authorized scope; nothing here
/// filters or estimates client-side):
///
/// * `ProviderListingsService.load(role)` — the ONLY load. Listings for the
///   signed-in role (owner rows via `owner_user_id`, agent rows via
///   assignment). Its failure fails the dashboard: the MFA gate / retry card
///   must show.
///
/// The dashboard deliberately does NOT depend on the Enquiries or Schedule
/// features: those screens are removed from the mobile Provider workspace, and
/// coupling their fetch into this bundle is what made the Agent Home fail
/// whenever the inbox leg failed while the authorized listings had loaded fine.
/// Every figure here is derived from real listing records; an empty portfolio
/// renders the honest empty state, never an error, and no figure is ever
/// fabricated.
///
/// Refresh is `ref.refresh(providerDashboardProvider.future)` (pull-to-refresh
/// and post-drill-in reloads both use it).
class ProviderDashboardData {
  const ProviderDashboardData({
    required this.isAgent,
    required this.firstName,
    required this.listings,
    required this.tasks,
    this.agentTasks = const [],
  });

  /// Signed-in role lives in the workspace already; kept here so the screens
  /// never re-derive "which dashboard am I".
  final bool isAgent;

  /// First token of the verified profile name ('' when the profile carries
  /// none — the greeting then omits the name rather than inventing one).
  final String firstName;

  final List<ProviderListing> listings;

  /// Owner-only actionable items derived from REAL records (drafts to finish,
  /// rejections to review). Empty for an agent.
  final List<ProviderDashboardTask> tasks;

  /// The agent's assigned listings classified from the verification records.
  /// The Tasks tab renders this same list, so Home can never disagree with it.
  final List<ProviderAgentTask> agentTasks;

  // ── Derived figures (arithmetic over the loaded records) ─────────────────

  int get listingCount => listings.length;

  /// Approved AND actually live.
  int get publishedCount =>
      listings.where((l) => l.isPublished && l.stage == ProviderStage.approved).length;

  int get pendingCount =>
      listings.where((l) => l.stage == ProviderStage.pending).length;

  int get draftCount =>
      listings.where((l) => l.stage == ProviderStage.draft).length;

  int agentTaskCount(ProviderAgentTaskKind kind) =>
      agentTasks.where((task) => task.kind == kind).length;

  int get needsAttentionCount =>
      agentTaskCount(ProviderAgentTaskKind.needsAttention);

  int get awaitingReviewCount =>
      agentTaskCount(ProviderAgentTaskKind.awaitingReview);

  int get approvedCount => agentTaskCount(ProviderAgentTaskKind.completed);

  // ── Agent workflow figures (overview metrics) ────────────────────────────
  //
  // Every count is arithmetic over the enriched rows the backend returned —
  // the same rows the cards below render, so a metric can never disagree
  // with the list. When the backend request fails the whole provider fails
  // and the screen shows its retry card: no figure is ever rendered as a
  // fabricated zero.

  /// Assignments still awaiting this agent's accept / decline response.
  int get newRequestsCount => _countLifecycle(
    (state) => state == AgentLifecycle.request,
  );

  /// Assignments the Agent is actively working: accepted, in progress, or
  /// waiting on a requirement that still belongs to this inspection. A
  /// declined or approved record is never counted, and acceptance alone is
  /// only "in progress" once the lifecycle says so.
  int get inspectionsInProgressCount => _countLifecycle(
    (state) =>
        state == AgentLifecycle.accepted ||
        state == AgentLifecycle.draft ||
        state == AgentLifecycle.inspecting ||
        state == AgentLifecycle.awaitingOwnerProof ||
        state == AgentLifecycle.awaitingOwnerCorrection ||
        state == AgentLifecycle.awaitingEnrichment ||
        state == AgentLifecycle.readyToSubmit ||
        state == AgentLifecycle.corrections,
  );

  /// Submissions an administrator is currently reviewing.
  ///
  /// Approval is checked first by the classifier, so an approved property whose
  /// assignment row still says `submitted` is NOT counted here — it is
  /// completed, and the queue figure must not contradict that.
  int get pendingAdminReviewCount =>
      _countLifecycle((state) => state == AgentLifecycle.pendingReview);

  /// Assignments this agent declined — read-only history, never active work.
  int get declinedCount =>
      _countLifecycle((state) => state == AgentLifecycle.declined);

  /// The three longest-standing items that need the agent to act, for Home.
  List<ProviderAgentTask> get attentionPreview => agentTasks
      .where((task) => task.kind == ProviderAgentTaskKind.needsAttention)
      .take(3)
      .toList();

  int _countLifecycle(bool Function(AgentLifecycle state) test) =>
      listings.where((listing) => test(AgentWorkflow.of(listing).lifecycle)).length;

  /// Cards for the properties strip, newest first.
  List<ProviderListing> get recentListings {
    final sorted = [...listings]..sort((a, b) => b.id.compareTo(a.id));
    return sorted.take(3).toList();
  }
}

/// One owner task row, pointing at an existing route — never at invented
/// data. Built only from records the server actually returned.
class ProviderDashboardTask {
  const ProviderDashboardTask({
    required this.icon,
    required this.title,
    required this.detail,
    required this.route,
    this.arguments,
  });

  final IconData icon;
  final String title;
  final String detail;
  final String route;
  final Object? arguments;
}

/// The four buckets the Agent task screen filters by.
///
/// The first three are live work; the fourth is closed history (a declined
/// assignment or a rejected submission). Declined rows stay reachable so the
/// screen's Declined filter and its count agree, but they are never counted as
/// active workload.
enum ProviderAgentTaskKind {
  needsAttention,
  awaitingReview,
  completed,
  declined,
}

/// One agent task: a real assigned listing plus what the authoritative records
/// say still has to happen to it.
///
/// Every field is either a property of the listing or a value the backend read
/// out of `rental_properties` / `property_verification` / `verification_audit`.
/// There is no due date, appointment, or administrator note anywhere in here
/// because there is no record that would supply one.
class ProviderAgentTask {
  const ProviderAgentTask({
    required this.listing,
    required this.kind,
    required this.category,
    required this.instruction,
    required this.icon,
    required this.route,
    this.actionLabel,
    this.note,
    this.noteAt,
    this.responsibility,
  });

  final ProviderListing listing;
  final ProviderAgentTaskKind kind;

  /// What kind of record this is, in the workspace's own words.
  final String category;

  /// The response the records ask for, or why none is asked for.
  final String instruction;
  final IconData icon;

  /// The existing authorized screen that carries this record forward.
  final String route;

  /// null for a completed property: there is nothing left to do on it.
  final String? actionLabel;

  /// The administrator's recorded feedback, when there is one.
  final String? note;

  /// ISO-8601 date of that feedback, when the audit row carries it.
  final String? noteAt;

  /// Who owns the next step, as the backend derived it:
  /// `agent` | `owner` | `admin` | `system` | `none`. Null on payloads from
  /// before the workflow enrichment. A task owned by the property OWNER is
  /// never worded as agent work, and never offers an agent action button.
  final String? responsibility;

  Object get arguments => listing.id;

  /// The same task as a dashboard row, so Home and Tasks render one
  /// classification rather than two competing ones.
  ProviderDashboardTask get asDashboardTask => ProviderDashboardTask(
    icon: icon,
    title: category,
    detail: '${listing.displayTitle} · $instruction',
    route: route,
    arguments: listing.id,
  );
}

/// Derives the agent's task list from the assigned records.
///
/// ONE classifier drives everything: [AgentWorkflow.of] over the listing, so
/// Assigned Properties, Tasks and Agent Home cannot disagree about a property's
/// state. The backend's `next_action` still supplies the wording of the next
/// step and who owns it — readiness is never re-derived here.
///
/// * a REQUESTED assignment asks the agent to accept or decline it;
/// * an ACCEPTED assignment is not an inspection: until saved evidence exists
///   it asks the agent to arrange access, never to "continue" an inspection;
/// * a DECLINED assignment is closed history. It stays in the list so the
///   Declined filter and its count agree, but it is never active workload;
/// * a SUBMITTED assignment is tracked and locked: a status view, not an edit;
/// * an APPROVED property is completed, whatever its historical assignment
///   status or old correction row says;
/// * administrator corrections are their own actionable bucket.
///
/// Nothing here assigns work, sets a deadline or books a viewing: the only
/// properties considered are the ones the server assigned to this agent.
List<ProviderAgentTask> buildAgentTasks(List<ProviderListing> listings) => [
  for (final listing in listings) ?_agentTaskFor(listing),
];

ProviderAgentTask? _agentTaskFor(ProviderListing listing) {
  final workflow = AgentWorkflow.of(listing);
  switch (workflow.lifecycle) {
    case AgentLifecycle.request:
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.needsAttention,
        category: 'New assignment request',
        instruction:
            'Review the assignment, then accept or decline it before '
            'inspecting.',
        icon: Icons.mark_email_unread_outlined,
        route: workflow.route,
        actionLabel: workflow.action == AgentAction.none
            ? null
            : workflow.action.label,
        responsibility: 'agent',
      );
    case AgentLifecycle.declined:
      final reason = (listing.declineReason ?? '').trim();
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.declined,
        category: 'Declined assignment',
        instruction: reason.isEmpty
            ? 'You declined this assignment. It is read-only history.'
            : 'Declined: $reason',
        icon: Icons.cancel_outlined,
        route: workflow.route,
        actionLabel: workflow.action == AgentAction.none
            ? null
            : workflow.action.label,
        responsibility: 'none',
      );
    case AgentLifecycle.rejected:
      final reason = (listing.rejectionReason ?? '').trim();
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.declined,
        category: 'Rejected submission',
        instruction: reason.isEmpty
            ? 'An administrator rejected this submission.'
            : 'Rejected by an administrator: $reason',
        icon: Icons.report_problem_outlined,
        route: workflow.route,
        actionLabel: workflow.action == AgentAction.none
            ? null
            : workflow.action.label,
        responsibility: 'none',
      );
    case AgentLifecycle.corrections:
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.needsAttention,
        category: 'Corrections requested',
        instruction: _correctionInstruction(listing),
        icon: Icons.error_outline_rounded,
        route: workflow.route,
        // A listing locked for review cannot be edited, whatever the card says.
        actionLabel: listing.canEdit ? workflow.action.label : null,
        note: listing.correctionNote,
        noteAt: listing.correctionAt,
        responsibility: 'agent',
      );
    case AgentLifecycle.pendingReview:
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.awaitingReview,
        category: 'Awaiting administrator review',
        instruction:
            'An administrator is reviewing this submission. It is locked '
            'until a decision is recorded.',
        icon: Icons.hourglass_top_rounded,
        route: workflow.route,
        actionLabel: workflow.action == AgentAction.none
            ? null
            : workflow.action.label,
        noteAt: listing.submissionTimestamp,
        responsibility: 'admin',
      );
    case AgentLifecycle.published:
    case AgentLifecycle.approvedUnpublished:
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.completed,
        category: listing.isPublished
            ? 'Published property'
            : 'Approved property',
        instruction: listing.isPublished
            ? 'Approved and live in the catalogue.'
            : 'Approved by an administrator; not published yet.',
        icon: Icons.task_alt_outlined,
        route: workflow.route,
        actionLabel: workflow.action == AgentAction.none
            ? null
            : workflow.action.label,
        responsibility: listing.isPublished ? 'none' : 'admin',
      );
    case AgentLifecycle.accepted:
    case AgentLifecycle.draft:
    case AgentLifecycle.inspecting:
    case AgentLifecycle.awaitingOwnerProof:
    case AgentLifecycle.awaitingOwnerCorrection:
    case AgentLifecycle.awaitingEnrichment:
    case AgentLifecycle.readyToSubmit:
      return ProviderAgentTask(
        listing: listing,
        kind: ProviderAgentTaskKind.needsAttention,
        category: workflow.displayLabel,
        instruction: _nextStepInstruction(listing, workflow),
        icon: _lifecycleTaskIcon(workflow.lifecycle),
        route: workflow.route,
        actionLabel: workflow.action == AgentAction.none
            ? null
            : workflow.action.label,
        responsibility: listing.nextActionOwner ?? 'agent',
      );
    case AgentLifecycle.unknown:
      // An unrecognised state is not work, and inventing one would be a lie.
      return null;
  }
}

/// The next step, worded from the lifecycle and the backend's own blockers.
String _nextStepInstruction(ProviderListing listing, AgentWorkflow workflow) {
  switch (workflow.lifecycle) {
    case AgentLifecycle.accepted:
      return 'You accepted the assignment. Arrange access with the Owner, then '
          'start the inspection.';
    case AgentLifecycle.awaitingOwnerProof:
      return 'The Owner must upload readable ownership proof. An Agent cannot '
          'supply it.';
    case AgentLifecycle.awaitingOwnerCorrection:
      return 'The Owner is replacing the ownership evidence you queried.';
    case AgentLifecycle.awaitingEnrichment:
      return 'Geospatial processing is still running. Submission stays blocked '
          'until it finishes.';
    case AgentLifecycle.readyToSubmit:
      return 'Every requirement is satisfied. Review the verification and submit '
          'it to the administrator.';
    case AgentLifecycle.draft:
      return 'This property has no verification request behind it yet.';
    default:
      final blockers = listing.submissionBlockers;
      if (blockers.isNotEmpty) return 'Before submitting: ${blockers.join(' ')}';
      return '${listing.inspectionProgressDisplay}. '
          '${workflow.lifecycle.detail}';
  }
}

IconData _lifecycleTaskIcon(AgentLifecycle lifecycle) => switch (lifecycle) {
  AgentLifecycle.accepted => Icons.handshake_outlined,
  AgentLifecycle.draft => Icons.edit_note_outlined,
  AgentLifecycle.inspecting => Icons.fact_check_outlined,
  AgentLifecycle.awaitingOwnerProof ||
  AgentLifecycle.awaitingOwnerCorrection => Icons.verified_user_outlined,
  AgentLifecycle.awaitingEnrichment => Icons.autorenew_outlined,
  AgentLifecycle.readyToSubmit => Icons.send_outlined,
  _ => Icons.fact_check_outlined,
};


/// The response an administrator actually asked for, worded from the recorded
/// action rather than from a template.
String _correctionInstruction(ProviderListing listing) {
  final action = listing.correctionAction;
  if (action == 'listing_information_requested') {
    return 'More information requested by an administrator.';
  }
  if (action == 'listing_rejected') return 'Rejected by an administrator.';
  return 'An administrator asked for corrections to this listing.';
}

/// Derives the owner's task list from the loaded records.
///
/// Rules (each maps to an existing destination):
/// * a DRAFT with no reported photos → "Upload property photos" → resume the
///   Add-Property wizard for that draft;
/// * any other DRAFT → "Complete listing information" → same wizard;
/// * a REJECTED listing → "Review rejection feedback" → the listing's detail.
///
/// Everything is capped so a large portfolio cannot bury the signal, and
/// unknown states produce nothing (an unrecognised status is not a task).
List<ProviderDashboardTask> buildOwnerTasks(List<ProviderListing> listings) {
  final tasks = <ProviderDashboardTask>[];
  var drafts = 0;
  var rejected = 0;
  for (final listing in listings) {
    final stage = listing.stage;
    if (stage == ProviderStage.draft && drafts < 2) {
      drafts++;
      final photosKnown = listing.photoCount != null;
      final needsPhotos = !photosKnown || listing.photoCount! == 0;
      tasks.add(
        ProviderDashboardTask(
          icon: needsPhotos
              ? Icons.photo_camera_outlined
              : Icons.edit_note_outlined,
          title: needsPhotos
              ? 'Upload property photos'
              : 'Complete listing information',
          detail: '${listing.displayTitle} · Draft',
          route: '/provider/add-property',
          arguments: listing.id,
        ),
      );
    } else if (stage == ProviderStage.rejected && rejected < 2) {
      rejected++;
      tasks.add(
        ProviderDashboardTask(
          icon: Icons.error_outline_rounded,
          title: 'Review rejection feedback',
          detail: '${listing.displayTitle} · Rejected',
          route: '/provider/property-detail',
          arguments: listing.id,
        ),
      );
    }
    if (drafts >= 2 && rejected >= 2) break;
  }
  return tasks.take(4).toList();
}

/// The dashboard view-model provider. Kept alive (not autoDispose) so switching
/// tabs does not refetch the workspace.
final providerDashboardProvider =
    FutureProvider<ProviderDashboardData>((ref) async {
  final user = ref.watch(authNotifierProvider.select((s) => s.user));
  if (user == null) {
    throw StateError('No verified session — the dashboard is signed-out view.');
  }

  final workspace = await ProviderListingsService.load(user.role);

  final name = user.name.trim();
  final isAgent = user.role == AppRole.agent;
  return ProviderDashboardData(
    isAgent: isAgent,
    firstName: name.isEmpty ? '' : name.split(RegExp(r'\s+')).first,
    listings: workspace.listings,
    tasks: isAgent ? const [] : buildOwnerTasks(workspace.listings),
    agentTasks: isAgent ? buildAgentTasks(workspace.listings) : const [],
  );
});
