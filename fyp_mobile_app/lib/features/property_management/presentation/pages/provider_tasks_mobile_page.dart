import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/dashboard/application/provider_dashboard_controller.dart';
import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';
import 'package:fyp/features/property_management/data/provider_workspace_service.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart'
    show ProviderListing, isMfaRequired;
import 'package:fyp/features/property_management/presentation/widgets/inspection_request_ui.dart';
import 'package:fyp/shared/presentation/components/m3_kit.dart';
import 'package:fyp/shared/presentation/components/provider_card_actions.dart';
import 'package:fyp/shared/presentation/components/provider_ui.dart';
import 'package:fyp/shared/presentation/components/sitewise_network_image.dart';
import 'package:fyp/shared/presentation/layouts/provider_tab_scope.dart';

/// The Agent **Verification** queue — `/provider/tasks`.
///
/// Scope is the outstanding verification workflow only. A property is listed
/// while [AgentLifecycle.isOutstanding] holds: a request, inspection work,
/// Owner evidence, corrections, readiness to submit, or an administrator's
/// review. Approved, declined and finally rejected properties are closed and
/// remain reachable through Listings; they are never counted here.
///
/// This screen holds no data of its own. It renders [providerDashboardProvider]
/// and reuses [AgentWorkflow] and [ProviderAgentTask], so Verification,
/// Assigned Properties and Agent Home cannot disagree about a property's state.
/// Eligibility is derived from the lifecycle classification — never from the
/// displayed label text.
class ProviderTasksMobilePage extends ConsumerStatefulWidget {
  const ProviderTasksMobilePage({super.key});

  @override
  ConsumerState<ProviderTasksMobilePage> createState() =>
      _ProviderTasksMobilePageState();
}

/// Presentation-only buckets over [AgentLifecycle]. Every outstanding
/// lifecycle maps to exactly one bucket, so the counts add up to the total.
enum _VerificationFilter {
  all('All pending'),
  requests('Requests'),
  inspection('Inspection'),
  owner('Owner evidence'),
  review('Admin review');

  const _VerificationFilter(this.label);
  final String label;

  bool matches(AgentLifecycle lifecycle) => switch (this) {
    _VerificationFilter.all => lifecycle.isOutstanding,
    _VerificationFilter.requests => lifecycle == AgentLifecycle.request,
    _VerificationFilter.inspection => _isInspectionPhase(lifecycle),
    _VerificationFilter.owner => lifecycle.awaitingOwnerEvidence,
    _VerificationFilter.review => lifecycle == AgentLifecycle.pendingReview,
  };
}

/// Inspection-phase lifecycles: accepted work, on-site progress, processing
/// that still blocks submission, readiness, and administrator corrections.
/// Corrections live here because they return the property to the Agent.
bool _isInspectionPhase(AgentLifecycle lifecycle) => switch (lifecycle) {
  AgentLifecycle.accepted ||
  AgentLifecycle.draft ||
  AgentLifecycle.inspecting ||
  AgentLifecycle.awaitingEnrichment ||
  AgentLifecycle.readyToSubmit ||
  AgentLifecycle.corrections => true,
  _ => false,
};

/// The bucket an outstanding lifecycle belongs to, or null when the property
/// is outside the Verification scope.
_VerificationFilter? _bucketOf(AgentLifecycle lifecycle) {
  for (final filter in _VerificationFilter.values) {
    if (filter != _VerificationFilter.all && filter.matches(lifecycle)) {
      return filter;
    }
  }
  return null;
}

/// One row: the task, its authoritative classification, and its bucket.
class _VerificationRow {
  const _VerificationRow({
    required this.task,
    required this.lifecycle,
    required this.bucket,
  });

  final ProviderAgentTask task;
  final AgentLifecycle lifecycle;
  final _VerificationFilter bucket;

  ProviderListing get listing => task.listing;
}

class _ProviderTasksMobilePageState
    extends ConsumerState<ProviderTasksMobilePage> {
  _VerificationFilter _filter = _VerificationFilter.all;

  @override
  void initState() {
    super.initState();
    // Mutations anywhere in the provider workspace (accept / decline, proof
    // upload, inspection save, panorama sync, submit, admin decisions) bump
    // the shared revision; this queue must re-read it even when Home was
    // never mounted in this session.
    ServiceLocator.listingsRevision.addListener(_reload);
  }

  @override
  void dispose() {
    ServiceLocator.listingsRevision.removeListener(_reload);
    super.dispose();
  }

  void _reload() => ref.invalidate(providerDashboardProvider);

  /// Tab routes stay inside the shell; anything else is a drill-in.
  void _open(String route, {Object? arguments}) {
    final scope = ProviderTabScope.maybeOf(context);
    if (scope != null && scope.handlesRoute(route)) {
      scope.go(route, arguments: arguments);
      return;
    }
    Navigator.of(context).pushNamed(route, arguments: arguments);
  }

  @override
  Widget build(BuildContext context) {
    final dashboard = ref.watch(providerDashboardProvider);
    return RefreshIndicator(
      color: SitewiseColors.action,
      onRefresh: () async =>
          settleRefresh(ref.refresh(providerDashboardProvider.future)),
      child: dashboard.when(
        skipLoadingOnRefresh: true,
        // A compact indicator keeps the shell and the refresh gesture intact
        // without replacing the whole surface with a skeleton.
        loading: () => _CompactLoading(),
        error: (error, _) => providerContent(
          children: [
            if (isMfaRequired(error))
              ProviderMfaGate(onReload: _reload)
            else
              ProviderMessage(
                title: 'Property verification could not be loaded',
                body:
                    '${readableFailure(error, fallback: 'Unable to load assigned tasks.')} Your assigned properties are unchanged; this is a '
                    'read failure, not a missing submission.',
                onRetry: _reload,
              ),
          ],
        ),
        data: (data) => _VerificationBody(
          data: data,
          filter: _filter,
          onFilterChanged: (filter) => setState(() => _filter = filter),
          onOpen: _open,
        ),
      ),
    );
  }
}

/// A compact loader that still permits the pull-to-refresh gesture.
class _CompactLoading extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      children: const [
        SizedBox(
          height: 160,
          child: Center(
            child: SizedBox(
              width: 26,
              height: 26,
              child: CircularProgressIndicator(
                strokeWidth: 2.4,
                color: SitewiseColors.action,
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _VerificationBody extends StatelessWidget {
  const _VerificationBody({
    required this.data,
    required this.filter,
    required this.onFilterChanged,
    required this.onOpen,
  });

  final ProviderDashboardData data;
  final _VerificationFilter filter;
  final ValueChanged<_VerificationFilter> onFilterChanged;
  final void Function(String route, {Object? arguments}) onOpen;

  /// Every eligible property exactly once, keyed by the operational id.
  ///
  /// [buildAgentTasks] already emits one task per listing; the map is a
  /// defensive guard against a duplicated payload producing two cards.
  List<_VerificationRow> _rows() {
    final byId = <int, _VerificationRow>{};
    for (final task in data.agentTasks) {
      final lifecycle = AgentWorkflow.of(task.listing).lifecycle;
      final bucket = _bucketOf(lifecycle);
      if (bucket == null) continue;
      byId.putIfAbsent(
        task.listing.id,
        () =>
            _VerificationRow(task: task, lifecycle: lifecycle, bucket: bucket),
      );
    }
    return byId.values.toList()
      ..sort((a, b) => a.listing.id.compareTo(b.listing.id));
  }

  @override
  Widget build(BuildContext context) {
    final rows = _rows();
    final visible = filter == _VerificationFilter.all
        ? rows
        : rows.where((row) => row.bucket == filter).toList();

    final total = rows.length;
    final ownerCount = rows
        .where((row) => row.bucket == _VerificationFilter.owner)
        .length;
    final reviewCount = rows
        .where((row) => row.bucket == _VerificationFilter.review)
        .length;
    // Additive by construction: every outstanding property is in exactly one
    // bucket, so the three working indicators sum to the total.
    final pendingCount = total - ownerCount - reviewCount;

    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(
        providerGutter,
        16,
        providerGutter,
        providerDockClearance,
      ),
      children: [
        const Text(
          'Verification',
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 26,
            height: 1.2,
            fontWeight: FontWeight.w800,
            color: SitewiseM3.ink,
          ),
        ),
        const SizedBox(height: 6),
        const Text(
          'Review evidence and track property approvals.',
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 16,
            height: 1.4,
            color: SitewiseM3.muted,
          ),
        ),
        const SizedBox(height: 16),
        LayoutBuilder(
          builder: (context, constraints) {
            final columns = constraints.maxWidth >= 720
                ? 4
                : constraints.maxWidth >= 300 &&
                      MediaQuery.textScalerOf(context).scale(14) <= 20
                ? 2
                : 1;
            final width = (constraints.maxWidth - (columns - 1) * 8) / columns;
            return Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _SummaryTile(
                  width: width,
                  value: pendingCount,
                  label: 'Pending verification',
                  icon: Icons.fact_check_outlined,
                  wash: SitewiseM3.quiet,
                  tone: SitewiseColors.action,
                ),
                _SummaryTile(
                  width: width,
                  value: ownerCount,
                  label: 'Owner evidence',
                  icon: Icons.verified_user_outlined,
                  wash: SitewiseM3.amberWash,
                  tone: SitewiseM3.amber,
                ),
                _SummaryTile(
                  width: width,
                  value: reviewCount,
                  label: 'Admin review',
                  icon: Icons.hourglass_top_rounded,
                  wash: SitewiseM3.amberWash,
                  tone: SitewiseM3.amber,
                ),
                _SummaryTile(
                  width: width,
                  value: total,
                  label: 'Total outstanding',
                  icon: Icons.inventory_2_outlined,
                  wash: SitewiseM3.greenWash,
                  tone: SitewiseM3.green,
                ),
              ],
            );
          },
        ),
        const SizedBox(height: 16),
        const Text(
          'Filter by status',
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 14,
            fontWeight: FontWeight.w600,
            color: SitewiseM3.ink,
          ),
        ),
        const SizedBox(height: 6),
        Semantics(
          label: 'Verification filters',
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 14),
            constraints: const BoxConstraints(minHeight: 48),
            decoration: BoxDecoration(
              color: SitewiseM3.surface,
              border: Border.all(color: SitewiseM3.line),
              borderRadius: BorderRadius.circular(12),
            ),
            child: Row(
              children: [
                const Icon(
                  Icons.filter_list_rounded,
                  size: 20,
                  color: SitewiseColors.action,
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: DropdownButtonHideUnderline(
                    child: DropdownButton<_VerificationFilter>(
                      value: filter,
                      isExpanded: true,
                      itemHeight: null,
                      icon: const Icon(
                        Icons.keyboard_arrow_down_rounded,
                        color: SitewiseM3.ink,
                      ),
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 16,
                        fontWeight: FontWeight.w500,
                        color: SitewiseM3.ink,
                      ),
                      items: [
                        for (final value in _VerificationFilter.values)
                          DropdownMenuItem<_VerificationFilter>(
                            value: value,
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(minHeight: 48),
                              child: Align(
                                alignment: Alignment.centerLeft,
                                child: Text(
                                  '${value.label} (${_count(rows, value)})',
                                ),
                              ),
                            ),
                          ),
                      ],
                      onChanged: (value) {
                        if (value != null) onFilterChanged(value);
                      },
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 20),
        const Text(
          'Properties to Verify',
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 20,
            fontWeight: FontWeight.w800,
            color: SitewiseM3.ink,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          total == 1
              ? '1 property outstanding'
              : '$total properties outstanding',
          style: const TextStyle(
            fontFamily: kFontFamily,
            fontSize: 15,
            height: 1.4,
            color: SitewiseM3.muted,
          ),
        ),
        const SizedBox(height: 12),
        if (total == 0)
          const ProviderMessage(
            icon: Icons.task_alt_rounded,
            title: "You're all caught up",
            body: 'No assigned properties currently require verification.',
          )
        else if (visible.isEmpty)
          ProviderMessage(
            icon: Icons.filter_list_off_rounded,
            title: 'No properties in this filter',
            body:
                'Choose ${_VerificationFilter.all.label} to see all '
                '$total outstanding ${total == 1 ? 'property' : 'properties'}.',
          )
        else
          for (final row in visible)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: _VerificationCard(row: row, onOpen: onOpen),
            ),
      ],
    );
  }

  int _count(List<_VerificationRow> rows, _VerificationFilter value) =>
      value == _VerificationFilter.all
      ? rows.length
      : rows.where((row) => row.bucket == value).length;
}

// SITEWISE_VERIFICATION_OVERVIEW_COMPACT_V1
class _SummaryTile extends StatelessWidget {
  const _SummaryTile({
    required this.width,
    required this.value,
    required this.label,
    required this.icon,
    required this.wash,
    required this.tone,
  });
  final double width;
  final int value;
  final String label;
  final IconData icon;
  final Color wash;
  final Color tone;

  @override
  Widget build(BuildContext context) => Container(
    width: width,
    padding: const EdgeInsets.all(10),
    constraints: const BoxConstraints(minHeight: 76),
    decoration: BoxDecoration(
      color: SitewiseM3.surface,
      borderRadius: BorderRadius.circular(14),
      border: Border.all(color: SitewiseM3.line),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        Container(
          width: 32,
          height: 32,
          decoration: BoxDecoration(
            color: wash,
            borderRadius: BorderRadius.circular(9),
          ),
          child: Icon(icon, size: 19, color: tone),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '$value',
                style: const TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 22,
                  height: 1.1,
                  fontWeight: FontWeight.w700,
                  color: SitewiseM3.ink,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                label,
                style: const TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 14,
                  height: 1.25,
                  color: SitewiseM3.ink,
                  fontWeight: FontWeight.w500,
                ),
              ),
            ],
          ),
        ),
      ],
    ),
  );
}

/// One verification card: full-width photograph, status badge, identity,
/// the three evidence rows, the workflow action, and an expandable details
/// section for inspection progress, administrator feedback and instructions.
class _VerificationCard extends StatefulWidget {
  const _VerificationCard({required this.row, required this.onOpen});

  final _VerificationRow row;
  final void Function(String route, {Object? arguments}) onOpen;

  @override
  State<_VerificationCard> createState() => _VerificationCardState();
}

class _VerificationCardState extends State<_VerificationCard> {
  bool _expanded = false;
  bool _busy = false;

  /// The authorized response operations already bump the shared listings
  /// revision, so the page's existing listener invalidates this queue. This
  /// guard only prevents a second request while one is in flight.
  Future<void> _respondToRequest({required bool accept}) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final decision = accept
          ? await AgentAssignmentDialogs.accept(context)
          : await AgentAssignmentDialogs.decline(context);
      if (!mounted || decision == null || !decision.confirmed) return;
      final note = decision.note?.trim() ?? '';
      if (!accept && note.length < 2) return;
      await ProviderWorkspaceService.inspectionCommand(
        widget.row.listing.id,
        accept ? 'accept' : 'decline',
        accept ? const <String, dynamic>{} : {'reason': note},
      );
      if (!mounted) return;
      if (accept) {
        // Only a confirmed backend acceptance may open the verification
        // screen; a failed POST never gets here and never navigates.
        widget.onOpen(agentVerificationRoute, arguments: widget.row.listing.id);
      }
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            readableFailure(
              error,
              fallback: accept
                  ? 'The assignment could not be accepted.'
                  : 'The assignment could not be declined.',
            ),
          ),
        ),
      );
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _cardActions(ProviderListing listing, AgentWorkflow workflow) {
    final actions = agentVerificationCardActions(workflow);
    if (actions.isEmpty) {
      return const Text(
        'Read-only · Editing is closed for this verification state.',
        style: TextStyle(
          fontFamily: kFontFamily,
          fontSize: 14,
          height: 1.4,
          color: SitewiseM3.muted,
        ),
      );
    }
    return ProviderCardActions(
      actions: [
        for (final action in actions)
          ProviderCardAction(
            label: action.label,
            icon: switch (action) {
              AgentVerificationCardAction.reject => Icons.close_rounded,
              AgentVerificationCardAction.accept => Icons.check_rounded,
              AgentVerificationCardAction.continueVerification =>
                Icons.arrow_forward_rounded,
            },
            emphasis: switch (action) {
              AgentVerificationCardAction.accept ||
              AgentVerificationCardAction.continueVerification =>
                ProviderCardActionEmphasis.primary,
              AgentVerificationCardAction.reject =>
                ProviderCardActionEmphasis.secondary,
            },
            onPressed: _busy
                ? null
                : switch (action) {
                    AgentVerificationCardAction.reject => () => unawaited(
                      _respondToRequest(accept: false),
                    ),
                    AgentVerificationCardAction.accept => () => unawaited(
                      _respondToRequest(accept: true),
                    ),
                    AgentVerificationCardAction.continueVerification =>
                      () => widget.onOpen(
                        agentVerificationRoute,
                        arguments: listing.id,
                      ),
                  },
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final row = widget.row;
    final task = row.task;
    final listing = row.listing;
    final lifecycle = row.lifecycle;
    final address = listing.address.trim();
    final photoStatus = listing.photoCount == 0
        ? false
        : (listing.photoCount != null && listing.photoCount! > 0) ||
              (listing.imageUrl ?? '').trim().isNotEmpty
        ? true
        : null;
    final progress = listing.inspectionProgress;
    final note = task.note?.trim();
    final date = _formatDay(task.noteAt ?? listing.submissionTimestamp);
    final hasDetails =
        task.instruction.trim().isNotEmpty ||
        progress != null ||
        (note != null && note.isNotEmpty);

    return M3Card(
      padding: EdgeInsets.zero,
      child: ClipRRect(
        borderRadius: BorderRadius.circular(SitewiseM3.radiusCard),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _PhotoHeader(listing: listing, lifecycle: lifecycle),
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 14, 14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    listing.displayTitle,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 18,
                      height: 1.25,
                      fontWeight: FontWeight.w800,
                      color: SitewiseM3.ink,
                    ),
                  ),
                  const SizedBox(height: 5),
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Icon(
                        Icons.location_on_outlined,
                        size: 18,
                        color: SitewiseM3.muted,
                      ),
                      const SizedBox(width: 4),
                      Expanded(
                        child: Text(
                          address.isEmpty ? 'Address not recorded' : address,
                          style: const TextStyle(
                            fontFamily: kFontFamily,
                            fontSize: 15,
                            height: 1.35,
                            color: SitewiseM3.muted,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: providerSoft,
                      borderRadius: BorderRadius.circular(10),
                      border: Border.all(color: SitewiseM3.line),
                    ),
                    child: Column(
                      children: [
                        _EvidenceLine(
                          icon: Icons.description_outlined,
                          label: 'Ownership proof',
                          state: listing.ownershipProofUploaded,
                          yes: 'Uploaded',
                          no: 'Required',
                          text: listing.ownershipEvidenceLabel,
                        ),
                        const Divider(height: 16),
                        _EvidenceLine(
                          icon: Icons.photo_outlined,
                          label: 'Property photographs',
                          state: photoStatus,
                          yes: 'Available',
                          no: 'Not uploaded',
                          text: listing.photoEvidenceLabel,
                        ),
                        const Divider(height: 16),
                        _EvidenceLine(
                          icon: Icons.threesixty_outlined,
                          label: '360° panorama',
                          state: listing.hasViewablePanoramaEvidence,
                          yes: 'Confirmed',
                          no: 'Not captured',
                          text: listing.panoramaEvidenceLabel,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 12),
                  _cardActions(listing, AgentWorkflow.of(listing)),
                  if (hasDetails) ...[
                    const SizedBox(height: 4),
                    TextButton.icon(
                      onPressed: () => setState(() => _expanded = !_expanded),
                      icon: Icon(
                        _expanded
                            ? Icons.expand_less_rounded
                            : Icons.expand_more_rounded,
                        size: 20,
                      ),
                      label: Text(_expanded ? 'Hide details' : 'Details'),
                      style: TextButton.styleFrom(
                        foregroundColor: SitewiseColors.action,
                        padding: const EdgeInsets.symmetric(
                          horizontal: 4,
                          vertical: 6,
                        ),
                        minimumSize: const Size(0, 44),
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                    ),
                    AnimatedSize(
                      duration: const Duration(milliseconds: 180),
                      curve: Curves.easeOut,
                      alignment: Alignment.topCenter,
                      child: _expanded
                          ? _Details(
                              instruction: task.instruction,
                              progress: progress,
                              progressLabel: listing.inspectionProgressDisplay,
                              note: note,
                              date: date,
                              isReview:
                                  row.bucket == _VerificationFilter.review,
                            )
                          : const SizedBox(width: double.infinity),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// The photograph and the current verification status badge.
class _PhotoHeader extends StatelessWidget {
  const _PhotoHeader({required this.listing, required this.lifecycle});

  final ProviderListing listing;
  final AgentLifecycle lifecycle;

  @override
  Widget build(BuildContext context) {
    final (tone, wash) = _statusTone(lifecycle);
    return Stack(
      children: [
        AspectRatio(
          aspectRatio: 16 / 9,
          child: SitewiseNetworkImage(
            url: listing.imageUrl,
            fit: BoxFit.cover,
            semanticLabel: 'Photograph of ${listing.displayTitle}',
            fallback: Container(
              color: providerWash,
              alignment: Alignment.center,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    Icons.storefront_outlined,
                    size: 34,
                    color: SitewiseColors.action.withValues(alpha: 0.7),
                  ),
                  const SizedBox(height: 6),
                  const Text(
                    'No photograph available',
                    style: TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 13,
                      color: SitewiseM3.muted,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
        Positioned(
          left: 10,
          top: 10,
          right: 10,
          child: Align(
            alignment: Alignment.centerLeft,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
              decoration: BoxDecoration(
                color: wash,
                borderRadius: BorderRadius.circular(20),
                border: Border.all(color: tone.withValues(alpha: 0.35)),
              ),
              child: Text(
                _statusLabel(listing),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: tone,
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// The badge wording reuses the existing classification. A panorama-gated
/// state already carries its sharper override in [AgentWorkflow.displayLabel].
String _statusLabel(ProviderListing listing) =>
    AgentWorkflow.of(listing).displayLabel;

(Color, Color) _statusTone(AgentLifecycle lifecycle) => switch (lifecycle) {
  AgentLifecycle.readyToSubmit => (SitewiseM3.green, SitewiseM3.greenWash),
  AgentLifecycle.corrections => (SitewiseColors.warning, SitewiseM3.amberWash),
  AgentLifecycle.awaitingOwnerProof ||
  AgentLifecycle.awaitingOwnerCorrection ||
  AgentLifecycle.awaitingEnrichment ||
  AgentLifecycle.pendingReview => (SitewiseM3.amber, SitewiseM3.amberWash),
  _ => (SitewiseColors.action, SitewiseM3.quiet),
};

class _Details extends StatelessWidget {
  const _Details({
    required this.instruction,
    required this.progress,
    required this.progressLabel,
    required this.note,
    required this.date,
    required this.isReview,
  });

  final String instruction;
  final double? progress;
  final String progressLabel;
  final String? note;
  final String? date;
  final bool isReview;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: providerWash,
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: SitewiseM3.line),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (instruction.trim().isNotEmpty)
            Text(
              instruction,
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 14,
                height: 1.45,
                color: SitewiseM3.ink,
              ),
            ),
          if (progress != null) ...[
            const SizedBox(height: 10),
            Text(
              progressLabel,
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 13,
                fontWeight: FontWeight.w600,
                color: SitewiseM3.ink,
              ),
            ),
            const SizedBox(height: 6),
            ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: progress,
                minHeight: 5,
                backgroundColor: SitewiseM3.quiet,
                color: SitewiseColors.action,
              ),
            ),
          ],
          if (note != null && note!.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              'Administrator feedback${date == null ? '' : ' · $date'}',
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 13,
                fontWeight: FontWeight.w700,
                color: SitewiseM3.ink,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              note!,
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 14,
                height: 1.45,
                color: SitewiseM3.ink,
              ),
            ),
          ] else if (isReview && date != null) ...[
            const SizedBox(height: 10),
            Text(
              'Submitted $date',
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 13,
                color: SitewiseM3.muted,
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _EvidenceLine extends StatelessWidget {
  const _EvidenceLine({
    required this.icon,
    required this.label,
    required this.state,
    required this.yes,
    required this.no,
    this.text,
  });
  final IconData icon;
  final String label;
  final bool? state;
  final String yes;
  final String no;

  /// Shared, backend-derived wording. Overrides [yes]/[no] when a state has
  /// more than two honest values (photographs, panorama).
  final String? text;

  @override
  Widget build(BuildContext context) {
    final tone = state == true
        ? SitewiseM3.green
        : state == false
        ? SitewiseM3.amber
        : SitewiseM3.muted;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 19, color: SitewiseM3.muted),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            label,
            style: const TextStyle(
              fontFamily: kFontFamily,
              fontSize: 14,
              height: 1.3,
              color: SitewiseM3.ink,
            ),
          ),
        ),
        const SizedBox(width: 8),
        Flexible(
          child: Text(
            text ??
                (state == true
                    ? yes
                    : state == false
                    ? no
                    : 'Not reported'),
            textAlign: TextAlign.end,
            style: TextStyle(
              fontFamily: kFontFamily,
              fontSize: 14,
              fontWeight: FontWeight.w700,
              color: tone,
            ),
          ),
        ),
      ],
    );
  }
}

const List<String> _monthNames = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

/// A recorded date in the workspace's words, or null when no record carries
/// one — a card then drops the line instead of showing a placeholder.
String? _formatDay(String? iso) {
  final parsed = iso == null ? null : DateTime.tryParse(iso);
  if (parsed == null) return null;
  return '${parsed.day} ${_monthNames[parsed.month - 1]} ${parsed.year}';
}
