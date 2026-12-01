import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/shared/presentation/components/m3_kit.dart';
import 'package:fyp/shared/presentation/components/provider_card_actions.dart';
import 'package:fyp/shared/presentation/components/sitewise_network_image.dart';
import 'package:fyp/shared/presentation/layouts/provider_tab_scope.dart';
import 'package:fyp/features/dashboard/application/provider_dashboard_controller.dart';
import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';
import 'package:fyp/features/property_management/presentation/widgets/agent_workflow_ui.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/shared/presentation/components/provider_ui.dart';
import 'package:fyp/features/property_management/presentation/widgets/owner_workflow_ui.dart';

/// Owner / Agent dashboard, rebuilt to the Agent / Property Owner reference
/// layouts.
///
/// Every figure on this screen is real: listings come from the role's
/// authorized endpoint (`GET /api/v1/properties/listings/mine` for an owner,
/// `GET /api/v1/staff/me/listings` for an agent), and the status counts are
/// arithmetic over those server rows. Metrics SiteWise does not record
/// (viewings, closed deals) are simply not shown — never a fabricated zero
/// or percentage in their place.
///
/// The dashboard no longer depends on the Enquiries or Schedule features:
/// those screens are removed from the mobile Provider workspace, and their
/// fetch used to fail the WHOLE bundle. An empty portfolio renders the honest
/// empty state, and a backend failure renders the Retry card.
///
/// Structure per role (top to bottom):
/// * **Agent** — greeting → Agent overview → quick actions → Assigned
///   properties.
/// * **Owner** — greeting → Portfolio overview → quick actions → Your
///   properties → Tasks to do (derived from real drafts / rejections).
class ProviderDashboardMobilePage extends ConsumerStatefulWidget {
  const ProviderDashboardMobilePage({super.key});

  @override
  ConsumerState<ProviderDashboardMobilePage> createState() =>
      _ProviderDashboardMobilePageState();
}

class _ProviderDashboardMobilePageState
    extends ConsumerState<ProviderDashboardMobilePage> {
  /// Invalidates the workspace when the app comes back to the foreground:
  /// an administrator decision or an owner action may have changed the
  /// records while the process was suspended. Tab switches still do NOT
  /// refetch — only real lifecycle resumes do.
  AppLifecycleListener? _lifecycle;

  @override
  void initState() {
    super.initState();
    // The Add Property form and detail pages mutate listings through the
    // shared repository. Refresh only when that revision actually changes;
    // simply switching back to Home must not refetch the dashboard.
    ServiceLocator.listingsRevision.addListener(_reload);
    _lifecycle = AppLifecycleListener(onResume: _reload);
  }

  @override
  void dispose() {
    _lifecycle?.dispose();
    ServiceLocator.listingsRevision.removeListener(_reload);
    super.dispose();
  }

  void _reload() => ref.invalidate(providerDashboardProvider);

  void _open(String route, {Object? arguments}) {
    final scope = ProviderTabScope.maybeOf(context);
    if (scope != null && scope.handlesRoute(route)) {
      scope.go(route, arguments: arguments);
      return;
    }
    // A drill-in does not refetch on return by default. Mutations bump
    // `listingsRevision`, which is the only signal that can change these
    // figures; a plain view-and-back therefore stays instant.
    Navigator.of(context).pushNamed(route, arguments: arguments);
  }

  @override
  Widget build(BuildContext context) {
    final dashboard = ref.watch(providerDashboardProvider);
    return RefreshIndicator(
      color: SitewiseColors.action,
      onRefresh: () async {
        // Keep the spinner until the bundle settles; a failure is rendered
        // by the builder below, never rethrown into the gesture.
        await settleRefresh(ref.refresh(providerDashboardProvider.future));
      },
      child: dashboard.when(
        // A pull-to-refresh keeps the loaded sections on screen instead of
        // flashing back to the spinner.
        skipLoadingOnRefresh: true,
        loading: providerLoadingView,
        error: (error, _) => providerContent(
          children: [
            if (isMfaRequired(error))
              ProviderMfaGate(onReload: _reload)
            else
              ProviderMessage(
                title: 'Your dashboard could not be loaded',
                body: readableFailure(error, fallback: 'Unable to load your dashboard.'),
                onRetry: _reload,
              ),
          ],
        ),
        data: (data) => providerContent(
          children: [
            _Greeting(data: data),
            const SizedBox(height: 4),
            if (data.isAgent)
              _OverviewCard(data: data, onOpen: _open)
            else
              _OwnerPortfolioOverview(data: data),
            const SizedBox(height: 16),
            _QuickActionRow(data: data, onOpen: _open),
            SizedBox(height: data.isAgent ? 18 : 10),
            M3SectionRow(
              title: data.isAgent
                  ? 'Assigned properties (${data.listingCount})'
                  : 'Your properties',
              actionLabel: 'View all',
              onAction: () => _open('/provider/listings'),
            ),
            if (data.listings.isEmpty)
              ProviderMessage(
                icon: Icons.storefront_outlined,
                title: data.isAgent
                    ? 'No assigned properties yet'
                    : 'No properties yet',
                body: data.isAgent
                    ? 'No property is assigned to this agent account. An '
                          'administrator assigns listings; once one is '
                          'assigned it appears here.'
                    : 'Create a draft to start the verification workflow. '
                          'Nothing is published until an administrator '
                          'approves the submission.',
              )
            else
              for (final listing in data.recentListings)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: data.isAgent
                      ? _PropertyCard(
                          listing: listing,
                          isAgent: true,
                          manageLabel: 'Open',
                          onOpen: () => _open('/provider/property-detail', arguments: listing.id),
                        )
                      : _OwnerRecentPropertyRow(
                          listing: listing,
                          onOpen: () => _open('/provider/property-detail', arguments: listing.id),
                        ),
                ),
            if (!data.isAgent) ...[
              const M3SectionRow(title: 'Tasks to do'),
              if (data.tasks.isEmpty)
                const ProviderMessage(
                  icon: Icons.task_alt_outlined,
                  title: 'Nothing to do',
                  body:
                      'No draft is waiting to be finished and no submission '
                      'was rejected. New tasks appear here as your portfolio '
                      'changes.',
                )
              else
                for (final task in data.tasks)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: _TaskRow(task: task, onOpen: _open),
                  ),
            ],
            if (data.isAgent) ...[
              // The same classified records the Tasks tab renders — one
              // classifier, one payload, so Home and Tasks cannot disagree. The
              // count is the real outstanding count, the preview is at most
              // three actionable properties, and nothing here comes from
              // enquiries or appointments.
              M3SectionRow(
                title: 'Tasks requiring attention (${data.needsAttentionCount})',
                actionLabel: 'View all tasks',
                onAction: () => _open('/provider/tasks'),
              ),
              if (data.attentionPreview.isEmpty)
                const ProviderMessage(
                  icon: Icons.task_alt_outlined,
                  title: "You're all caught up",
                  body: 'No assigned properties need action right now.',
                )
              else
                for (final task in data.attentionPreview)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: _TaskRow(task: task.asDashboardTask, onOpen: _open),
                  ),
            ],
            M3Banner(
              text:
                  'Viewed as ${data.isAgent ? 'Agent' : 'Property Owner'}. '
                  'Ownership and assignment are decided by the server, never '
                  'inferred from the sign-in screen.',
            ),
          ],
        ),
      ),
    );
  }
}

// ── Greeting ─────────────────────────────────────────────────────────────────

class _Greeting extends StatelessWidget {
  const _Greeting({required this.data});

  final ProviderDashboardData data;

  @override
  Widget build(BuildContext context) {
    final name = data.firstName;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Semantics(
          header: true,
          child: Text(
            name.isEmpty ? 'Welcome back' : 'Welcome back, $name',
            style: SitewiseM3Type.h1,
          ),
        ),
        const SizedBox(height: 8),
        Text(
          data.isAgent
              ? 'Manage your assigned properties and their verification '
                    'statuses.'
              : 'Manage your F&B properties, listings, and verification in '
                    'one place.',
          style: SitewiseM3Type.lead,
        ),
      ],
    );
  }
}

// ── Overview card ────────────────────────────────────────────────────────────

/// One metric slot of the overview card.
class _Metric {
  const _Metric(this.icon, this.value, this.label, [this.caption, this.route]);

  final IconData icon;

  /// A real server figure, or the honest '—' for an untracked metric.
  final String value;
  final String label;

  /// Present only on untracked metrics, saying WHY there is no number.
  final String? caption;

  /// An existing screen this metric drills into, when the metric is
  /// navigable. Only routes the app already registers — never a new
  /// destination invented for the card.
  final String? route;

  bool get unavailable => value == '—';
}

class _OverviewCard extends StatelessWidget {
  const _OverviewCard({required this.data, required this.onOpen});

  final ProviderDashboardData data;
  final void Function(String route) onOpen;

  List<_Metric> get _metrics {
    if (data.isAgent) {
      // Workflow metrics from the backend's own records. Viewings are not
      // tracked by SiteWise and are no longer shown at all: the four slots
      // report the states the agent workflow actually has.
      return [
        _Metric(
          Icons.mark_email_unread_outlined,
          '${data.newRequestsCount}',
          'New Requests',
          null,
          '/provider/tasks',
        ),
        _Metric(
          Icons.fact_check_outlined,
          '${data.inspectionsInProgressCount}',
          'Inspections in Progress',
          null,
          '/provider/tasks',
        ),
        _Metric(
          Icons.schedule_outlined,
          '${data.pendingAdminReviewCount}',
          'Pending Admin Review',
          null,
          '/provider/tasks',
        ),
        _Metric(
          Icons.task_alt_outlined,
          '${data.approvedCount}',
          'Completed',
          null,
          '/provider/listings',
        ),
      ];
    }
    return [
      _Metric(
        Icons.apartment_outlined,
        '${data.listingCount}',
        'Total Properties',
      ),
      _Metric(
        Icons.layers_outlined,
        '${data.publishedCount}',
        'Published Listings',
      ),
      _Metric(
        Icons.schedule_outlined,
        '${data.pendingCount}',
        'Pending Review',
      ),
      _Metric(Icons.edit_note_outlined, '${data.draftCount}', 'Drafts'),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final metrics = _metrics;
    return Container(
      margin: const EdgeInsets.only(top: 16),
      decoration: BoxDecoration(
        color: SitewiseM3.surface,
        borderRadius: BorderRadius.circular(SitewiseM3.radiusFeature),
        border: Border.all(color: SitewiseM3.featureBorder),
        boxShadow: const [
          BoxShadow(
            color: Color(0x13305DAE),
            blurRadius: 24,
            offset: Offset(0, 7),
          ),
        ],
      ),
      clipBehavior: Clip.antiAlias,
      child: Stack(
        children: [
          // Subtle building watermark, the card's only decoration.
          Positioned(
            right: -10,
            top: -14,
            child: Opacity(
              opacity: 0.08,
              child: Transform.rotate(
                angle: -0.21,
                child: Icon(
                  Icons.domain_outlined,
                  size: 108,
                  color: SitewiseM3.primary,
                ),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(18, 18, 18, 16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  data.isAgent ? 'Agent overview' : 'Portfolio overview',
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 17,
                    fontWeight: FontWeight.w800,
                    color: SitewiseM3.ink,
                  ),
                ),
                const SizedBox(height: 4),
                Text(
                  data.isAgent
                      ? 'Your agency activity at a glance.'
                      : 'Your property portfolio at a glance.',
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 12,
                    color: SitewiseM3.muted,
                  ),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    for (var i = 0; i < metrics.length; i++) ...[
                      if (i > 0) ...[
                        const SizedBox(width: 6),
                        Container(width: 1, height: 42, color: SitewiseM3.line),
                        const SizedBox(width: 6),
                      ],
                      Expanded(
                        child: metrics[i].route == null
                            ? _MetricSlot(metric: metrics[i])
                            : Semantics(
                                button: true,
                                label:
                                    '${metrics[i].label}: ${metrics[i].value}',
                                child: GestureDetector(
                                  behavior: HitTestBehavior.opaque,
                                  onTap: () => onOpen(metrics[i].route!),
                                  child: _MetricSlot(metric: metrics[i]),
                                ),
                              ),
                      ),
                    ],
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _MetricSlot extends StatelessWidget {
  const _MetricSlot({required this.metric});

  final _Metric metric;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Container(
              width: 26,
              height: 26,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: providerWash,
                borderRadius: BorderRadius.circular(9),
              ),
              child: Icon(metric.icon, size: 16, color: SitewiseColors.action),
            ),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                metric.value,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontFamily: kFontFamily,
                  fontSize: 16,
                  fontWeight: FontWeight.w800,
                  letterSpacing: -0.5,
                  color: metric.unavailable ? SitewiseM3.muted : SitewiseM3.ink,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 5),
        Text(
          metric.label,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            fontFamily: kFontFamily,
            fontSize: 9.5,
            height: 1.25,
            fontWeight: FontWeight.w600,
            color: SitewiseM3.muted,
          ),
        ),
        if (metric.caption != null) ...[
          const SizedBox(height: 2),
          Text(
            metric.caption!,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontFamily: kFontFamily,
              fontSize: 9,
              color: Color(0xFF8B98AB),
            ),
          ),
        ],
      ],
    );
  }
}

// ── Quick actions ────────────────────────────────────────────────────────────

class _QuickAction {
  const _QuickAction(this.icon, this.label, this.route);

  final IconData icon;
  final String label;
  final String route;
}

class _QuickActionRow extends StatelessWidget {
  const _QuickActionRow({required this.data, required this.onOpen});

  final ProviderDashboardData data;
  final void Function(String route) onOpen;

  List<_QuickAction> get _actions => data.isAgent
      ? [
          const _QuickAction(
            Icons.apartment_outlined,
            'Open Assignments',
            '/provider/listings',
          ),
          const _QuickAction(
            Icons.fact_check_outlined,
            'Inspection Tasks',
            '/provider/tasks',
          ),
          const _QuickAction(
            Icons.bar_chart_rounded,
            'Performance',
            '/provider/performance',
          ),
        ]
      : [
          const _QuickAction(
            Icons.add_circle_outline,
            'Add Property',
            '/provider/add-property',
          ),
          const _QuickAction(
            Icons.apartment_outlined,
            'My Properties',
            '/provider/listings',
          ),
          const _QuickAction(
            Icons.bar_chart_rounded,
            'Performance',
            '/provider/performance',
          ),
        ];

  @override
  Widget build(BuildContext context) {
    final actions = _actions;
    return Row(
      children: [
        for (var i = 0; i < actions.length; i++) ...[
          if (i > 0) const SizedBox(width: 10),
          Expanded(
            child: _QuickActionTile(
              action: actions[i],
              onTap: () => onOpen(actions[i].route),
            ),
          ),
        ],
      ],
    );
  }
}

class _QuickActionTile extends StatelessWidget {
  const _QuickActionTile({required this.action, required this.onTap});

  final _QuickAction action;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: action.label,
      child: Material(
        color: SitewiseM3.surface,
        borderRadius: BorderRadius.circular(SitewiseM3.radiusRow),
        child: InkWell(
          borderRadius: BorderRadius.circular(SitewiseM3.radiusRow),
          onTap: onTap,
          child: Container(
            constraints: const BoxConstraints(minHeight: 86),
            padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 12),
            decoration: BoxDecoration(
              color: SitewiseM3.surface,
              borderRadius: BorderRadius.circular(SitewiseM3.radiusRow),
              border: Border.all(color: SitewiseM3.rowBorder),
              boxShadow: const [
                BoxShadow(
                  color: Color(0x08264D82),
                  blurRadius: 13,
                  offset: Offset(0, 3),
                ),
              ],
            ),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(action.icon, size: 26, color: SitewiseColors.action),
                const SizedBox(height: 8),
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 2),
                  child: Text(
                    action.label,
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 10,
                      height: 1.25,
                      fontWeight: FontWeight.w700,
                      color: SitewiseM3.ink,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

// ── Property card ────────────────────────────────────────────────────────────

// SITEWISE_OWNER_POLISH_V3: owner-only overview, same lifecycle as My Properties.
class _OwnerPortfolioOverview extends StatelessWidget {
  const _OwnerPortfolioOverview({required this.data});
  final ProviderDashboardData data;

  @override
  Widget build(BuildContext context) {
    final states = data.listings.map((listing) => OwnerWorkflow.of(listing).lifecycle).toList();
    final published = states.where((state) => state == OwnerLifecycle.published).length;
    final inspection = states.where((state) =>
      state == OwnerLifecycle.awaitingAgent || state == OwnerLifecycle.inspecting).length;
    final drafts = states.where((state) =>
      state == OwnerLifecycle.draft || state == OwnerLifecycle.readyToRequest).length;
    final metrics = <(IconData, int, String, Color, Color)>[
      (Icons.apartment_outlined, data.listingCount, 'Total properties', SitewiseColors.action, const Color(0xFFEDF3FF)),
      (Icons.verified_outlined, published, 'Published', const Color(0xFF166534), const Color(0xFFEFF8F2)),
      (Icons.fact_check_outlined, inspection, 'Inspection', SitewiseColors.action, const Color(0xFFEDF3FF)),
      (Icons.edit_note_outlined, drafts, 'Drafts', const Color(0xFF475569), const Color(0xFFF2F4F7)),
    ];
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: SitewiseM3.surface,
        border: Border.all(color: SitewiseM3.line),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('Portfolio overview', style: TextStyle(fontFamily: kFontFamily,
          fontSize: 18, fontWeight: FontWeight.w800, color: SitewiseM3.ink)),
        const SizedBox(height: 12),
        LayoutBuilder(builder: (context, constraints) {
          final twoColumns = constraints.maxWidth >= 240 && MediaQuery.textScalerOf(context).scale(16) <= 23;
          final width = twoColumns ? (constraints.maxWidth - 8) / 2 : constraints.maxWidth;
          return Wrap(spacing: 8, runSpacing: 8, children: [
            for (final m in metrics)
              SizedBox(width: width, child: Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(color: m.$5, borderRadius: BorderRadius.circular(10)),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [Icon(m.$1, color: m.$4, size: 20), const SizedBox(width: 7),
                    Expanded(child: Text('${m.$2}', style: const TextStyle(fontFamily: kFontFamily,
                      fontSize: 23, fontWeight: FontWeight.w800, color: SitewiseM3.ink))) ]),
                  const SizedBox(height: 4),
                  Text(m.$3, style: const TextStyle(fontFamily: kFontFamily, fontSize: 14,
                    height: 1.2, color: SitewiseM3.muted, fontWeight: FontWeight.w600)),
                ]),
              )),
          ]);
        }),
      ]),
    );
  }
}

class _OwnerRecentPropertyRow extends StatelessWidget {
  const _OwnerRecentPropertyRow({required this.listing, required this.onOpen});
  final ProviderListing listing;
  final VoidCallback onOpen;

  @override
  Widget build(BuildContext context) {
    final workflow = OwnerWorkflow.of(listing);
    final state = workflow.lifecycle;
    return Semantics(
      button: true,
      label: 'View property ${listing.displayTitle}, ${workflow.displayLabel}, ${listing.rentDisplay}',
      child: M3Card(
        onTap: onOpen,
        padding: const EdgeInsets.all(12),
        child: Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
          ClipRRect(borderRadius: BorderRadius.circular(10), child: SitewiseNetworkImage(
            url: listing.imageUrl, width: 74, height: 80, fit: BoxFit.cover,
            semanticLabel: 'Photo of ${listing.displayTitle}',
            fallback: Container(width: 74, height: 80, color: providerWash,
              alignment: Alignment.center,
              child: const Icon(Icons.image_outlined, color: SitewiseColors.muted, size: 24)),
          )),
          const SizedBox(width: 12),
          Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(listing.displayTitle, maxLines: 2, overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontFamily: kFontFamily, fontSize: 17,
                fontWeight: FontWeight.w800, color: SitewiseM3.ink)),
            const SizedBox(height: 3),
            Text(listing.address.isEmpty ? 'Address not set' : listing.address,
              maxLines: 2, overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontFamily: kFontFamily, fontSize: 14,
                height: 1.3, color: SitewiseM3.muted)),
            const SizedBox(height: 4),
            Text(listing.rentDisplay, style: const TextStyle(fontFamily: kFontFamily,
              fontSize: 15, fontWeight: FontWeight.w700, color: SitewiseColors.action)),
            const SizedBox(height: 6),
            Container(padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(color: state.wash, borderRadius: BorderRadius.circular(7)),
              child: Text(workflow.displayLabel, style: TextStyle(fontFamily: kFontFamily,
                fontSize: 13, height: 1.25, fontWeight: FontWeight.w700, color: state.color))),
          ])),
          const SizedBox(width: 5),
          const Icon(Icons.chevron_right_rounded, color: SitewiseM3.muted, size: 22),
        ]),
      ),
    );
  }
}

class _PropertyCard extends StatelessWidget {
  const _PropertyCard({
    required this.listing,
    required this.manageLabel,
    required this.onOpen,
    this.isAgent = false,
  });

  final ProviderListing listing;
  final String manageLabel;
  final VoidCallback onOpen;

  /// An Agent row is classified by the assignment lifecycle. The raw
  /// verification stage is the OWNER's dimension: showing it here is how an
  /// accepted assignment used to read "Draft" on Home while the same property
  /// read "Inspection in progress" on Assigned Properties.
  final bool isAgent;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: '$manageLabel ${listing.displayTitle}',
      child: M3Card(
        onTap: onOpen,
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(14),
                  child: SitewiseNetworkImage(
                    url: listing.imageUrl,
                    width: 84,
                    height: 66,
                    fit: BoxFit.cover,
                    semanticLabel: 'Photo of ${listing.displayTitle}',
                    fallback: Container(
                      width: 84,
                      height: 66,
                      color: providerWash,
                      alignment: Alignment.center,
                      child: const Icon(
                        Icons.image_outlined,
                        size: 24,
                        color: SitewiseColors.muted,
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
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontFamily: kFontFamily,
                          fontSize: 14,
                          fontWeight: FontWeight.w800,
                          color: SitewiseM3.ink,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Row(
                        children: [
                          const Icon(
                            Icons.location_on_outlined,
                            size: 14,
                            color: SitewiseM3.muted,
                          ),
                          const SizedBox(width: 4),
                          Expanded(
                            child: Text(
                              listing.address.isEmpty
                                  ? 'Address not set'
                                  : listing.address,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontFamily: kFontFamily,
                                fontSize: 12,
                                color: SitewiseM3.muted,
                              ),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        listing.rentDisplay,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontFamily: kFontFamily,
                          fontSize: 13,
                          fontWeight: FontWeight.w800,
                          color: SitewiseColors.action,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: isAgent
                  ? AgentLifecycleBadge(
                      workflow: AgentWorkflow.of(listing),
                      compact: true,
                    )
                  : ProviderStatusPill(stage: listing.stage, compact: true),
            ),
            const SizedBox(height: 12),
            ProviderCardActions(
              actions: [
                ProviderCardAction(
                  label: manageLabel,
                  icon: Icons.arrow_forward_rounded,
                  onPressed: onOpen,
                  emphasis: ProviderCardActionEmphasis.primary,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

// ── Task row (owner) ─────────────────────────────────────────────────────────

class _TaskRow extends StatelessWidget {
  const _TaskRow({required this.task, required this.onOpen});

  final ProviderDashboardTask task;
  final void Function(String route, {Object? arguments}) onOpen;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: task.title,
      child: M3Card(
        onTap: () => onOpen(task.route, arguments: task.arguments),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        child: Row(
          children: [
            Container(
              width: 40,
              height: 40,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: providerWash,
                borderRadius: BorderRadius.circular(13),
              ),
              child: Icon(task.icon, size: 21, color: SitewiseColors.action),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    task.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 13,
                      fontWeight: FontWeight.w800,
                      color: SitewiseM3.ink,
                    ),
                  ),
                  const SizedBox(height: 3),
                  Text(
                    task.detail,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 11,
                      color: SitewiseM3.muted,
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            const Icon(
              Icons.arrow_forward_ios_rounded,
              size: 14,
              color: Color(0xFF4E6E9E),
            ),
          ],
        ),
      ),
    );
  }
}
