import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/shared/presentation/components/m3_kit.dart';
import 'package:fyp/shared/presentation/layouts/provider_tab_scope.dart';
import 'package:fyp/features/dashboard/application/provider_dashboard_controller.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart'
    show isMfaRequired;
import 'package:fyp/shared/presentation/components/provider_ui.dart';
import 'package:fyp/shared/presentation/components/provider_card_actions.dart';
import 'package:fyp/shared/presentation/components/sitewise_network_image.dart';

/// The Agent task queue — `/provider/tasks`.
///
/// This screen holds no data of its own. It renders
/// [providerDashboardProvider], the same bundle the Agent Home reads, so the
/// "Tasks requiring attention" strip on Home and the list here are two views
/// of one classification — never two rules that can drift apart.
///
/// A task exists only because an assigned property is in a state that asks for
/// something. Nothing is invented: no deadline (SiteWise records none), no
/// viewing appointment, no self-assigned work, and no task created merely
/// because a property was approved. Properties that are locked for review are
/// shown as tracked, with a status view instead of an edit, because the
/// backend refuses edits while an administrator holds the submission.
class ProviderTasksMobilePage extends ConsumerStatefulWidget {
  const ProviderTasksMobilePage({super.key});

  @override
  ConsumerState<ProviderTasksMobilePage> createState() =>
      _ProviderTasksMobilePageState();
}

/// The task screen's filters — the same lifecycle groups Assigned Properties
/// uses, so the two screens cannot disagree about which bucket a property is
/// in, or about how many rows that bucket holds.
// SITEWISE_AGENT_VERIFICATION_UI_V1
// Presentation-only buckets over the existing dashboard classification.
enum _TaskFilter {
  all('All'),
  requests('Requests'),
  inspection('Inspection'),
  owner('Owner evidence'),
  review('Admin review'),
  approved('Approved');

  const _TaskFilter(this.label);
  final String label;
}

_TaskFilter _verificationBucket(ProviderAgentTask task) {
  if (task.kind == ProviderAgentTaskKind.completed) return _TaskFilter.approved;
  if (task.responsibility == 'owner') return _TaskFilter.owner;
  if (task.kind == ProviderAgentTaskKind.awaitingReview)
    return _TaskFilter.review;
  if (task.listing.isRequestPending) return _TaskFilter.requests;
  return _TaskFilter.inspection;
}

class _ProviderTasksMobilePageState
    extends ConsumerState<ProviderTasksMobilePage> {
  _TaskFilter _filter = _TaskFilter.all;

  @override
  void initState() {
    super.initState();
    // Mutations anywhere in the provider workspace (accept / decline, proof
    // upload, inspection save, panorama sync, submit, admin decisions) bump
    // the shared revision; the task queue must re-read it just like Home,
    // even when Home was never mounted in this session.
    ServiceLocator.listingsRevision.addListener(_reload);
  }

  @override
  void dispose() {
    ServiceLocator.listingsRevision.removeListener(_reload);
    super.dispose();
  }

  void _reload() => ref.invalidate(providerDashboardProvider);

  /// Tab routes stay inside the shell; anything else is a drill-in. The task
  /// cards point at the existing listing screen, which is where each role's
  /// authorized action already lives.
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
        loading: providerLoadingView,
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
        data: (data) => _TasksBody(
          data: data,
          filter: _filter,
          onFilterChanged: (filter) => setState(() => _filter = filter),
          onOpen: _open,
        ),
      ),
    );
  }
}

class _TasksBody extends StatelessWidget {
  const _TasksBody({
    required this.data,
    required this.filter,
    required this.onFilterChanged,
    required this.onOpen,
  });

  final ProviderDashboardData data;
  final _TaskFilter filter;
  final ValueChanged<_TaskFilter> onFilterChanged;
  final void Function(String route, {Object? arguments}) onOpen;

  List<ProviderAgentTask> _items(_TaskFilter value) => data.agentTasks
      .where(
        (task) =>
            value == _TaskFilter.all || _verificationBucket(task) == value,
      )
      .toList();

  String _sectionTitle(_TaskFilter value) => switch (value) {
    _TaskFilter.all => 'All properties',
    _TaskFilter.requests => 'New verification requests',
    _TaskFilter.inspection => 'Inspection and processing',
    _TaskFilter.owner => 'Waiting for Owner evidence',
    _TaskFilter.review => 'Awaiting Administrator review',
    _TaskFilter.approved => 'Approved properties',
  };

  @override
  Widget build(BuildContext context) {
    final sections = filter == _TaskFilter.all
        ? _TaskFilter.values.where((value) => value != _TaskFilter.all).toList()
        : [filter];
    final visible = _items(filter);
    final pending =
        _items(_TaskFilter.requests).length +
        _items(_TaskFilter.inspection).length;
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
                  value: pending,
                  label: 'Pending verification',
                  icon: Icons.fact_check_outlined,
                  wash: SitewiseM3.quiet,
                  tone: SitewiseColors.action,
                ),
                _SummaryTile(
                  width: width,
                  value: _items(_TaskFilter.owner).length,
                  label: 'Owner evidence',
                  icon: Icons.verified_user_outlined,
                  wash: SitewiseM3.amberWash,
                  tone: SitewiseM3.amber,
                ),
                _SummaryTile(
                  width: width,
                  value: _items(_TaskFilter.review).length,
                  label: 'Admin review',
                  icon: Icons.hourglass_top_rounded,
                  wash: SitewiseM3.amberWash,
                  tone: SitewiseM3.amber,
                ),
                _SummaryTile(
                  width: width,
                  value: _items(_TaskFilter.approved).length,
                  label: 'Approved',
                  icon: Icons.check_circle_outline_rounded,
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
                const Icon(Icons.filter_list_rounded,
                    size: 20, color: SitewiseColors.action),
                const SizedBox(width: 10),
                Expanded(
                  child: DropdownButtonHideUnderline(
                    child: DropdownButton<_TaskFilter>(
                      value: filter,
                      isExpanded: true,
                      itemHeight: null,
                      icon: const Icon(Icons.keyboard_arrow_down_rounded,
                          color: SitewiseM3.ink),
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 16,
                        fontWeight: FontWeight.w500,
                        color: SitewiseM3.ink,
                      ),
                      items: [
                        for (final value in _TaskFilter.values)
                          DropdownMenuItem<_TaskFilter>(
                            value: value,
                            child: ConstrainedBox(
                              constraints: const BoxConstraints(minHeight: 48),
                              child: Align(
                                alignment: Alignment.centerLeft,
                                child: Text(
                                  '${value == _TaskFilter.all ? 'All properties' : value.label} (${_items(value).length})',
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
        const SizedBox(height: 18),
        if (visible.isEmpty)
          ProviderMessage(
            icon: Icons.fact_check_outlined,
            title: data.listings.isEmpty
                ? 'No assigned properties yet'
                : 'No verification records in this filter',
            body: data.listings.isEmpty
                ? 'Your assigned properties will appear here.'
                : 'Choose All to see the available verification records.',
          ),
        for (final value in sections)
          if (_items(value).isNotEmpty) ...[
            Text(
              _sectionTitle(value),
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 20,
                fontWeight: FontWeight.w800,
                color: SitewiseM3.ink,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              '${_items(value).length} ${_items(value).length == 1 ? 'property' : 'properties'}',
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 16,
                color: SitewiseM3.muted,
              ),
            ),
            const SizedBox(height: 10),
            for (final task in _items(value))
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: _TaskCard(task: task, onOpen: onOpen),
              ),
            const SizedBox(height: 6),
          ],
      ],
    );
  }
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

class _TaskCard extends StatelessWidget {
  const _TaskCard({required this.task, required this.onOpen});
  final ProviderAgentTask task;
  final void Function(String route, {Object? arguments}) onOpen;

  @override
  Widget build(BuildContext context) {
    final listing = task.listing;
    final bucket = _verificationBucket(task);
    final waitingOwner = bucket == _TaskFilter.owner;
    final approved = bucket == _TaskFilter.approved;
    final waiting =
        waitingOwner ||
        bucket == _TaskFilter.review ||
        task.responsibility == 'system';
    final progress = listing.inspectionProgress;
    final note = task.note?.trim();
    final date = _formatDay(task.noteAt ?? listing.submissionTimestamp);
    final photo = listing.imageUrl?.trim() ?? '';
    final photoStatus = photo.isNotEmpty || (listing.photoCount ?? 0) > 0
        ? true
        : listing.photoCount == 0
        ? false
        : null;
    final tone = approved
        ? SitewiseM3.green
        : waiting
        ? SitewiseM3.amber
        : SitewiseColors.action;
    final wash = approved
        ? SitewiseM3.greenWash
        : waiting
        ? SitewiseM3.amberWash
        : SitewiseM3.quiet;
    return M3Card(
      padding: const EdgeInsets.all(12),
      onTap: () => onOpen(task.route, arguments: listing.id),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: SitewiseNetworkImage(
                  url: listing.imageUrl,
                  width: 64,
                  height: 64,
                  fit: BoxFit.cover,
                  semanticLabel: 'Photo of ${listing.displayTitle}',
                  fallback: Container(
                    width: 64,
                    height: 64,
                    color: providerWash,
                    alignment: Alignment.center,
                    child: const Icon(
                      Icons.storefront_outlined,
                      size: 28,
                      color: SitewiseColors.action,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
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
                            listing.address.trim().isEmpty
                                ? 'Address not recorded'
                                : listing.address.trim(),
                            style: const TextStyle(
                              fontFamily: kFontFamily,
                              fontSize: 16,
                              height: 1.35,
                              color: SitewiseM3.muted,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
            decoration: BoxDecoration(
              color: wash,
              borderRadius: BorderRadius.circular(8),
            ),
            child: Row(
              children: [
                Icon(task.icon, color: tone, size: 19),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    task.category,
                    style: TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 15,
                      fontWeight: FontWeight.w700,
                      color: SitewiseM3.ink,
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 10),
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
                  label: 'Property photos',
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
          if (progress != null && !waitingOwner) ...[
            const SizedBox(height: 12),
            Text(
              listing.inspectionProgressDisplay,
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 14,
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
          const SizedBox(height: 10),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: wash,
              borderRadius: BorderRadius.circular(10),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.info_outline, size: 20, color: tone),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    task.instruction,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 16,
                      height: 1.4,
                      color: SitewiseM3.ink,
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (date != null && bucket == _TaskFilter.review) ...[
            const SizedBox(height: 6),
            Text(
              'Recorded date: $date',
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 14,
                color: SitewiseM3.muted,
              ),
            ),
          ],
          if (note != null && note.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text(
              'Administrator feedback${date == null ? '' : ' · $date'}',
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 14,
                fontWeight: FontWeight.w700,
                color: SitewiseM3.ink,
              ),
            ),
            const SizedBox(height: 4),
            Text(
              note,
              style: const TextStyle(
                fontFamily: kFontFamily,
                fontSize: 16,
                height: 1.4,
                color: SitewiseM3.ink,
              ),
            ),
          ],
          if (task.actionLabel != null) ...[
            const SizedBox(height: 12),
            ProviderCardActions(
              actions: [
                ProviderCardAction(
                  label: task.actionLabel!,
                  icon: Icons.arrow_forward_rounded,
                  onPressed: () => onOpen(task.route, arguments: listing.id),
                  emphasis: ProviderCardActionEmphasis.primary,
                ),
              ],
            ),
          ] else if (!approved) ...[
            const SizedBox(height: 10),
            const Text(
              'Read-only · Editing is closed for this verification state.',
              style: TextStyle(
                fontFamily: kFontFamily,
                fontSize: 14,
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
