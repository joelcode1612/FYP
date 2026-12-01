import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/shared/presentation/layouts/provider_tab_scope.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/shared/presentation/components/provider_ui.dart';
import 'package:fyp/shared/presentation/components/provider_card_actions.dart';
import 'package:fyp/features/property_management/application/provider_listings_service.dart';
import 'package:fyp/features/property_management/presentation/widgets/owner_workflow_ui.dart';
import 'package:fyp/features/property_management/presentation/pages/owner_property_workflow_mobile_page.dart';

/// My Listings — every record the signed-in provider may manage.
///
/// One shared screen for Owners and Agents. What differs between them is the
/// data the authorized endpoint returns (ownership vs assignment) and the
/// management block the backend derives per row; the UI never branches on
/// role except where the wording genuinely differs (the header subtitle).
///
/// Filtering and search are client-side over the already-authorized set: the
/// server decides which rows exist, so a filter can never widen access. The
/// filter chips and the Active stat card are computed over the same searched
/// set the list shows, so a count can never disagree with its results.
///
/// Performance honesty: SiteWise does not track views or saves (the backend
/// reports engagement `tracked: false`), so those slots show an explicit
/// unavailable state instead of a fabricated number. The Enquiries metric was
/// removed with the Enquiries feature.
class ProviderListingsMobilePage extends ConsumerStatefulWidget {
  const ProviderListingsMobilePage({
    super.key,
    @visibleForTesting this.loadOverride,
  });

  /// Test seam: replaces [ProviderListingsService.load] so a widget test can
  /// exercise the UI against fixture rows without faking the transport.
  final Future<ProviderWorkspace> Function(AppRole role)? loadOverride;

  @override
  ConsumerState<ProviderListingsMobilePage> createState() =>
      _ProviderListingsMobilePageState();
}

class _ProviderListingsMobilePageState
    extends ConsumerState<ProviderListingsMobilePage>
    with WidgetsBindingObserver {
  Future<ProviderWorkspace>? _future;

  /// The selected status chip. Kept as the enum, not a label, so renaming a
  /// chip cannot change which rows are shown.
  ProviderListingsFilter _filter = ProviderListingsFilter.all;
  final TextEditingController _search = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
    // The Add Property repository bumps this only after a real draft/photo
    // mutation, so returning to an unchanged list never refetches it.
    ServiceLocator.listingsRevision.addListener(_reloadOnMutation);
  }


  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    ServiceLocator.listingsRevision.removeListener(_reloadOnMutation);
    _search.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Refresh listings when returning to the application.
    // An administrator may have approved a property.
    if (state == AppLifecycleState.resumed && mounted) {
      _load();
    }
  }

  void _reloadOnMutation() {
    if (mounted) {
      _load();
    }
  }


  Future<void> _load() async {
    final role = ref.read(authNotifierProvider).user?.role ?? AppRole.owner;
    final request = (widget.loadOverride ?? ProviderListingsService.load)(role);
    if (!mounted) return;
    // Block bodies are required: an arrow-bodied assignment returns the
    // Future itself, and Flutter's setState rejects that with a red screen.
    setState(() {
      _future = request;
    });
    await settleRefresh(request);
  }

  void _open(String route, {Object? arguments}) {
    final scope = ProviderTabScope.maybeOf(context);
    if (scope != null && scope.handlesRoute(route)) {
      scope.go(route, arguments: arguments);
      return;
    }
    // Returning from a detail view must not refetch an unchanged list. A real
    // draft/photo/status mutation bumps `listingsRevision` and reloads via the
    // listener registered in initState.
    final navigation = Navigator.of(context).pushNamed(route, arguments: arguments);
    // A request/correction just taken on the property-specific screen can
    // change this card's lifecycle. Re-read once on return, not on rebuild.
    if (route == '/provider/property-workflow') {
      navigation.then((_) {
        if (mounted) _load();
      });
    }
  }

  void _openDetail(ProviderListing listing) {
    _open('/provider/property-detail', arguments: listing.id);
  }

  void _openEditor(ProviderListing listing) {
    // Direct navigation (deep link, shortcut) obeys the same lock as the UI.
    if (!listing.canEdit) return;
    if (ref.read(authNotifierProvider).user?.role == AppRole.agent) {
      _openDetail(listing);
      return;
    }
    // The owner editing workflow is the existing Add Property form resuming
    // the saved draft; the backend still enforces what may change.
    _open('/provider/add-property', arguments: '${listing.id}');
  }

  /// The one contextual action beside Manage Property. Every destination is
  /// property-specific and re-checks authorization from the server.
  void _openWorkflowAction(ProviderListing listing) {
    final action = OwnerWorkflow.of(listing,
      ownerView: ref.read(authNotifierProvider).user?.role != AppRole.agent,
    ).action;
    switch (action) {
      case OwnerAction.edit:
        _openEditor(listing);
      case OwnerAction.requestAgent:
        _open(
          '/provider/property-workflow',
          arguments: OwnerWorkflowArgs(
            listing.id,
            OwnerWorkflowScreen.request,
          ),
        );
      case OwnerAction.viewRequest:
      case OwnerAction.viewProgress:
        _open(
          '/provider/property-workflow',
          arguments: OwnerWorkflowArgs(
            listing.id,
            OwnerWorkflowScreen.status,
          ),
        );
      case OwnerAction.viewFeedback:
        _open(
          '/provider/property-workflow',
          arguments: OwnerWorkflowArgs(
            listing.id,
            OwnerWorkflowScreen.feedback,
          ),
        );
      case OwnerAction.viewReason:
        _open(
          '/provider/property-workflow',
          arguments: OwnerWorkflowArgs(
            listing.id,
            OwnerWorkflowScreen.reason,
          ),
        );
      case OwnerAction.viewListing:
        _open('/provider/public-preview', arguments: listing.id);
      case OwnerAction.none:
        _openDetail(listing);
    }
  }

  /// Create a new listing. Owners and agents are sent to the SAME Add Property
  /// form (`/provider/add-property`): the backend stamps the creator from the
  /// verified token, recording an owner's row as owned and an agent's row as an
  /// assignment, so the mobile app needs no per-role form.
  void _addProperty() => _open('/provider/add-property');

  @override
  Widget build(BuildContext context) {
    final role = ref.watch(authNotifierProvider.select((s) => s.user?.role));
    return RefreshIndicator(
      color: SitewiseColors.action,
      onRefresh: _load,
      child: FutureBuilder<ProviderWorkspace>(
        future: _future,
        builder: (context, snapshot) {
          // FutureBuilder retains the previous result while a refresh is
          // pending. Keep the list mounted so its scroll position survives.
          if (snapshot.connectionState == ConnectionState.waiting &&
              !snapshot.hasData) {
            return providerLoadingView();
          }
          if (snapshot.hasError) {
            final error = snapshot.error!;
            return providerContent(
              children: [
                if (isMfaRequired(error))
                  ProviderMfaGate(onReload: _load)
                else
                  ProviderMessage(
                    title: 'Your listings could not be loaded',
                    body: readableFailure(error, fallback: 'Unable to load your listings.'),
                    onRetry: _load,
                  ),
              ],
            );
          }
          if (!snapshot.hasData) {
            return providerLoadingView();
          }
          return _PageBody(
            scope: snapshot.data!,
            role: role,
            filter: _filter,
            query: _search.text,
            onFilterChanged: (filter) => setState(() => _filter = filter),
            onSearchChanged: (text) => setState(() {}),
            onRetry: _load,
            onOpenDetail: _openDetail,
            onOpenEditor: _openEditor,
            onWorkflowAction: _openWorkflowAction,
            onAddProperty: _addProperty,
            searchController: _search,
          );
        },
      ),
    );
  }
}

class _PageBody extends StatelessWidget {
  const _PageBody({
    required this.scope,
    required this.role,
    required this.filter,
    required this.query,
    required this.onFilterChanged,
    required this.onSearchChanged,
    required this.onRetry,
    required this.onOpenDetail,
    required this.onOpenEditor,
    required this.onWorkflowAction,
    required this.onAddProperty,
    required this.searchController,
  });

  final ProviderWorkspace scope;
  final AppRole? role;
  final ProviderListingsFilter filter;
  final String query;
  final ValueChanged<ProviderListingsFilter> onFilterChanged;
  final ValueChanged<String> onSearchChanged;
  final VoidCallback onRetry;
  final ValueChanged<ProviderListing> onOpenDetail;
  final ValueChanged<ProviderListing> onOpenEditor;
  final ValueChanged<ProviderListing> onWorkflowAction;
  final VoidCallback onAddProperty;
  final TextEditingController searchController;

  bool get isAgent => role == AppRole.agent || scope.isAgent;

  @override
  Widget build(BuildContext context) {
    if (!isAgent) {
      return _OwnerPropertiesBody(
        scope: scope,
        query: query,
        onSearchChanged: onSearchChanged,
        onRetry: onRetry,
        onOpenDetail: onOpenDetail,
        onOpenEditor: onOpenEditor,
        onWorkflowAction: onWorkflowAction,
        onAddProperty: onAddProperty,
        searchController: searchController,
      );
    }
    final visible = providerVisibleListings(scope, filter, query);
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(0, 0, 0, providerDockClearance),
      children: [
        _HeaderBanner(isAgent: isAgent, onAddProperty: onAddProperty),
        const SizedBox(height: 14),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: providerGutter),
          child: _StatCards(scope: scope),
        ),
        const SizedBox(height: 14),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: providerGutter),
          child: _SearchField(
            controller: searchController,
            onChanged: onSearchChanged,
          ),
        ),
        const SizedBox(height: 10),
        _FilterStrip(
          scope: scope,
          query: query,
          selected: filter,
          onSelect: onFilterChanged,
        ),
        const SizedBox(height: 6),
        if (visible.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: providerGutter),
            child: _EmptyState(filter: filter, query: query, onRetry: onRetry),
          )
        else ...[
          for (final listing in visible)
            Padding(
              padding: const EdgeInsets.fromLTRB(
                providerGutter,
                6,
                providerGutter,
                6,
              ),
              child: ProviderListingCard(
                listing: listing,
                isAgentSession: isAgent,
                onOpen: () => onOpenDetail(listing),
                onEdit: () => onOpenEditor(listing),
                onWorkflowAction: () => onWorkflowAction(listing),
              ),
            ),
        ],
      ],
    );
  }
}


// SITEWISE_OWNER_PROPERTIES_COMPACT_V2
// Owner-only filters: group the same presentation lifecycle shown on cards.
// These are UI groups, never new backend verification/assignment statuses.
enum _OwnerPropertyFilter {
  all, draft, inspection, review, published, corrections, declined,
  rejected, approved, unknown;

  String get label => switch (this) {
    all => 'All',
    draft => 'Draft',
    inspection => 'Inspection',
    review => 'In review',
    published => 'Published',
    corrections => 'Corrections',
    declined => 'Declined',
    rejected => 'Rejected',
    approved => 'Approved',
    unknown => 'Unknown',
  };

  bool matches(OwnerLifecycle state) => switch (this) {
    all => true,
    draft => state == OwnerLifecycle.draft ||
        state == OwnerLifecycle.readyToRequest,
    inspection => state == OwnerLifecycle.awaitingAgent ||
        state == OwnerLifecycle.inspecting,
    review => state == OwnerLifecycle.pendingReview,
    published => state == OwnerLifecycle.published,
    corrections => state == OwnerLifecycle.corrections,
    declined => state == OwnerLifecycle.declined,
    rejected => state == OwnerLifecycle.rejected,
    approved => state == OwnerLifecycle.approvedUnpublished,
    unknown => state == OwnerLifecycle.unknown,
  };
}

class _OwnerPropertiesBody extends StatefulWidget {
  const _OwnerPropertiesBody({
    required this.scope,
    required this.query,
    required this.onSearchChanged,
    required this.onRetry,
    required this.onOpenDetail,
    required this.onOpenEditor,
    required this.onWorkflowAction,
    required this.onAddProperty,
    required this.searchController,
  });

  final ProviderWorkspace scope;
  final String query;
  final ValueChanged<String> onSearchChanged;
  final VoidCallback onRetry;
  final ValueChanged<ProviderListing> onOpenDetail;
  final ValueChanged<ProviderListing> onOpenEditor;
  final ValueChanged<ProviderListing> onWorkflowAction;
  final VoidCallback onAddProperty;
  final TextEditingController searchController;

  @override
  State<_OwnerPropertiesBody> createState() => _OwnerPropertiesBodyState();
}

class _OwnerPropertiesBodyState extends State<_OwnerPropertiesBody> {
  _OwnerPropertyFilter _filter = _OwnerPropertyFilter.all;

  @override
  Widget build(BuildContext context) {
    final searched = <(ProviderListing, OwnerWorkflow)>[
      for (final listing in widget.scope.listings)
        if (ProviderListingsFilter.all.matchesQuery(listing, widget.query))
          (listing, OwnerWorkflow.of(listing)),
    ];
    int count(_OwnerPropertyFilter filter) =>
        searched.where((row) => filter.matches(row.$2.lifecycle)).length;
    final visible = searched
        .where((row) => _filter.matches(row.$2.lifecycle))
        .toList(growable: false);
    // Core chips remain visible at zero; optional chips stay when selected.
    final chips = _OwnerPropertyFilter.values.where((filter) =>
        filter.index <= _OwnerPropertyFilter.published.index ||
        filter == _filter || count(filter) > 0).toList(growable: false);
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(0, 0, 0, providerDockClearance),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(providerGutter, 12, providerGutter, 10),
          child: Row(
            children: [
              const Expanded(
                child: Text('My Properties', style: TextStyle(
                  fontFamily: kFontFamily, fontSize: 22,
                  fontWeight: FontWeight.w800, color: SitewiseM3.ink,
                )),
              ),
              const SizedBox(width: 8),
              _AddPropertyButton(onTap: widget.onAddProperty),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: providerGutter),
          child: _StatCards(scope: widget.scope),
        ),
        const SizedBox(height: 12),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: providerGutter),
          child: _SearchField(
            controller: widget.searchController,
            onChanged: widget.onSearchChanged,
          ),
        ),
        const SizedBox(height: 10),
        Semantics(
          label: 'Property lifecycle filters',
          child: SizedBox(
            height: 48,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: providerGutter),
              itemCount: chips.length,
              separatorBuilder: (_, _) => const SizedBox(width: 8),
              itemBuilder: (context, index) {
                final filter = chips[index];
                return _FilterPill(
                  label: '${filter.label} (${count(filter)})',
                  selected: filter == _filter,
                  onTap: () => setState(() => _filter = filter),
                );
              },
            ),
          ),
        ),
        const SizedBox(height: 6),
        if (visible.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: providerGutter),
            child: ProviderMessage(
              icon: Icons.search_off_rounded,
              title: widget.query.trim().isNotEmpty
                  ? 'No properties match your search'
                  : _filter == _OwnerPropertyFilter.all
                      ? 'No listings yet'
                      : 'No ${_filter.label.toLowerCase()} listings',
              body: 'Try another filter or search term, or refresh your listings.',
              onRetry: widget.onRetry,
              retryLabel: 'Refresh',
            ),
          )
        else
          for (final row in visible)
            Padding(
              padding: const EdgeInsets.fromLTRB(providerGutter, 6, providerGutter, 6),
              child: ProviderListingCard(
                key: ValueKey(row.$1.id),
                listing: row.$1,
                isAgentSession: false,
                onOpen: () => widget.onOpenDetail(row.$1),
                onEdit: () => widget.onOpenEditor(row.$1),
                onWorkflowAction: () => widget.onWorkflowAction(row.$1),
              ),
            ),
      ],
    );
  }
}

class _OwnerPropertyCard extends StatelessWidget {
  const _OwnerPropertyCard({required this.listing, required this.workflow,
    required this.onOpen, required this.onAction});

  final ProviderListing listing;
  final OwnerWorkflow workflow;
  final VoidCallback onOpen;
  final VoidCallback onAction;

  @override
  Widget build(BuildContext context) {
    final state = workflow.lifecycle;
    final name = (listing.agentName ?? '').trim();
    final managedName = listing.management?.isAgent == true
        ? (listing.management?.name ?? '').trim() : '';
    final agent = name.isNotEmpty ? name : managedName;
    final action = workflow.action;
    final hasAction = action != OwnerAction.none;
    final locked = workflow.lockReason != null;
    final actionLabel = action == OwnerAction.edit ? 'Edit Property' : action.label;
    const meta = TextStyle(fontFamily: kFontFamily, fontSize: 14,
        height: 1.35, color: SitewiseM3.muted);
    final buttonText = TextStyle(fontFamily: kFontFamily, fontSize: 15,
        fontWeight: FontWeight.w700, height: 1.2);
    final shape = RoundedRectangleBorder(borderRadius: BorderRadius.circular(12));
    final view = OutlinedButton(
      onPressed: onOpen,
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(48, 48),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
        foregroundColor: SitewiseColors.action,
        side: const BorderSide(color: SitewiseColors.action),
        textStyle: buttonText, shape: shape,
      ),
      child: const Text('View Property', textAlign: TextAlign.center),
    );
    final next = FilledButton(
      onPressed: hasAction ? onAction : null,
      style: FilledButton.styleFrom(
        minimumSize: const Size(48, 48),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
        backgroundColor: SitewiseColors.action, foregroundColor: Colors.white,
        textStyle: buttonText, shape: shape,
      ),
      child: Text(actionLabel, textAlign: TextAlign.center),
    );
    return Container(
      decoration: BoxDecoration(
        color: SitewiseM3.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: SitewiseM3.line),
        boxShadow: [BoxShadow(color: SitewiseM3.ink.withValues(alpha: 0.035),
          blurRadius: 10, offset: const Offset(0, 3))],
      ),
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            label: '${listing.displayTitle}, ${workflow.displayLabel}, ${listing.rentDisplay}',
            button: true,
            child: InkWell(
              onTap: onOpen,
              borderRadius: BorderRadius.circular(10),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _Thumbnail(imageUrl: listing.imageUrl),
                  const SizedBox(width: 12),
                  Expanded(child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(listing.displayTitle, style: const TextStyle(
                        fontFamily: kFontFamily, fontSize: 18, height: 1.2,
                        fontWeight: FontWeight.w800, color: SitewiseM3.ink)),
                      const SizedBox(height: 4),
                      Text(listing.address.isEmpty ? 'Address not set' : listing.address,
                        maxLines: 2, overflow: TextOverflow.ellipsis, style: meta),
                      const SizedBox(height: 5),
                      Text(listing.rentDisplay, style: const TextStyle(
                        fontFamily: kFontFamily, fontSize: 16,
                        fontWeight: FontWeight.w800, color: SitewiseColors.action)),
                      const SizedBox(height: 2),
                      Text([if ((listing.propertyType ?? '').trim().isNotEmpty)
                        listing.propertyType!.trim(), if (listing.sizeSqft != null)
                        listing.sizeDisplay].join(' · '), style: meta),
                    ],
                  )),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(color: state.wash,
              borderRadius: BorderRadius.circular(10)),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Icon(Icons.fact_check_outlined, color: state.color, size: 20),
                  const SizedBox(width: 7),
                  Expanded(child: Text(workflow.displayLabel, style: TextStyle(
                    fontFamily: kFontFamily, fontSize: 16, height: 1.25,
                    fontWeight: FontWeight.w800, color: state.color))),
                ]),
                if (agent.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  Text('${state == OwnerLifecycle.declined ? 'Previous Agent' : 'Assigned Agent'}: $agent', style: meta),
                ],
                if (listing.nextActionDisplay != null) ...[
                  const SizedBox(height: 5),
                  Text('Next: ${listing.nextActionDisplay}', style: meta),
                ],
                const SizedBox(height: 8),
                Wrap(spacing: 14, runSpacing: 5, crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    if (state != OwnerLifecycle.published)
                    Row(mainAxisSize: MainAxisSize.min, children: [
                      const Icon(Icons.public_outlined, size: 15, color: SitewiseM3.muted),
                      const SizedBox(width: 5),
                      Text(listing.isActive ? 'Published' : 'Not published', style: meta),
                    ]),
                    if (locked)
                      Tooltip(message: workflow.lockReason!, child: Row(
                        mainAxisSize: MainAxisSize.min, children: [
                          const Icon(Icons.lock_outline, size: 15, color: SitewiseM3.muted),
                          const SizedBox(width: 5),
                          const Text('Editing locked', style: meta),
                        ],
                      )),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          LayoutBuilder(builder: (context, constraints) {
            if (!hasAction) return view;
            if (constraints.maxWidth >= 264 &&
                MediaQuery.textScalerOf(context).scale(15) <= 18) {
              return Row(children: [Expanded(child: view), const SizedBox(width: 8),
                Expanded(child: next)]);
            }
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [view, const SizedBox(height: 8), next]);
          }),
        ],
      ),
    );
  }
}

/// The gradient banner behind "My Listings".
///
/// Very light blue → white, with two soft decorative circles kept inside a
/// clipped stack so they can never cause horizontal overflow.
///
/// The Add Property action lives here too, so the ONE listing screen both roles
/// share is self-sufficient whichever tab it was opened from. It renders
/// identically for an owner and an agent: both push the same existing
/// `/provider/add-property` form, so no role gets its own create screen.
class _HeaderBanner extends StatelessWidget {
  const _HeaderBanner({required this.isAgent, required this.onAddProperty});

  final bool isAgent;
  final VoidCallback onAddProperty;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      header: true,
      child: Container(
        decoration: const BoxDecoration(
          gradient: LinearGradient(
            begin: Alignment.topCenter,
            end: Alignment.bottomCenter,
            colors: [Color(0xFFE3EDFD), SitewiseM3.paper],
          ),
        ),
        child: ClipRect(
          child: Stack(
            children: [
              Positioned(
                right: -46,
                top: -30,
                child: Container(
                  width: 150,
                  height: 150,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: Colors.white.withValues(alpha: 0.55),
                  ),
                ),
              ),
              Positioned(
                right: 64,
                bottom: -60,
                child: Container(
                  width: 110,
                  height: 110,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: SitewiseM3.quiet.withValues(alpha: 0.5),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(
                  providerGutter,
                  18,
                  providerGutter,
                  14,
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(
                            isAgent ? 'Assigned Properties' : 'My Properties',
                            style: TextStyle(
                              fontFamily: kFontFamily,
                              fontSize: 26,
                              height: 1.15,
                              fontWeight: FontWeight.w800,
                              letterSpacing: -0.6,
                              color: SitewiseM3.ink,
                            ),
                          ),
                        ),
                        const SizedBox(width: 8),
                        if (!isAgent) _AddPropertyButton(onTap: onAddProperty),
                      ],
                    ),
                    const SizedBox(height: 5),
                    Text(
                      isAgent
                          ? 'Manage properties assigned to you'
                          : 'Manage your owned and assigned properties',
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 13,
                        height: 1.4,
                        fontWeight: FontWeight.w500,
                        color: SitewiseM3.muted,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The create-listing action shown in the shared listing header.
///
/// Deliberately not role-aware: it pushes `/provider/add-property`, which is the
/// one Add Property form the whole Provider workspace shares.
class _AddPropertyButton extends StatelessWidget {
  const _AddPropertyButton({required this.onTap});

  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: 'Add property',
      child: FilledButton.icon(
        onPressed: onTap,
        icon: const Icon(Icons.add_rounded, size: 18),
        label: const Text(
          'Add Property',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontFamily: kFontFamily,
            fontSize: 14,
            fontWeight: FontWeight.w800,
          ),
        ),
        style: FilledButton.styleFrom(
          backgroundColor: SitewiseColors.action,
          foregroundColor: SitewiseM3.surface,
          minimumSize: const Size(0, 52),
          padding: const EdgeInsets.symmetric(horizontal: 16),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
          ),
        ),
      ),
    );
  }
}

/// The two workspace statistics: Total and Active.
///
/// Both are computed from the loaded workspace — the Active figure IS the
/// Active chip's count, so the summary can never disagree with the filters.
class _StatCards extends StatelessWidget {
  const _StatCards({required this.scope});

  final ProviderWorkspace scope;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: _StatCard(
            icon: Icons.layers_rounded,
            value: scope.listings.length,
            label: scope.isAgent ? 'Total Properties' : 'Total Listings',
            iconBackground: SitewiseM3.quiet,
            iconColor: SitewiseColors.action,
            cardBackground: const Color(0xFFE9F1FD),
            semantics: 'Total listings: ${scope.listings.length}',
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: _StatCard(
            icon: Icons.check_circle_rounded,
            value: scope.publishedCount,
            label: scope.isAgent ? 'Published Listings' : 'Published',
            iconBackground: const Color(0xFFDCF3E4),
            iconColor: const Color(0xFF16A34A),
            cardBackground: const Color(0xFFEAF7EF),
            semantics: 'Published listings: ${scope.publishedCount}',
          ),
        ),
      ],
    );
  }
}

class _StatCard extends StatelessWidget {
  const _StatCard({
    required this.icon,
    required this.value,
    required this.label,
    required this.iconBackground,
    required this.iconColor,
    required this.cardBackground,
    required this.semantics,
  });

  final IconData icon;
  final int value;
  final String label;
  final Color iconBackground;
  final Color iconColor;
  final Color cardBackground;
  final String semantics;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: semantics,
      child: Container(
        padding: const EdgeInsets.fromLTRB(14, 14, 14, 14),
        decoration: BoxDecoration(
          color: cardBackground,
          borderRadius: BorderRadius.circular(18),
        ),
        child: Row(
          children: [
            Container(
              width: 40,
              height: 40,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: iconBackground,
                borderRadius: BorderRadius.circular(13),
              ),
              child: Icon(icon, size: 21, color: iconColor),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    '$value',
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 22,
                      height: 1.05,
                      fontWeight: FontWeight.w800,
                      letterSpacing: -0.8,
                      color: SitewiseM3.ink,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontFamily: kFontFamily,
                      fontSize: 11.5,
                      height: 1.25,
                      fontWeight: FontWeight.w600,
                      color: SitewiseM3.muted,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SearchField extends StatelessWidget {
  const _SearchField({required this.controller, required this.onChanged});

  final TextEditingController controller;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      onChanged: onChanged,
      textInputAction: TextInputAction.search,
      keyboardType: TextInputType.text,
      autocorrect: false,
      enableSuggestions: true,
      style: const TextStyle(
        fontFamily: kFontFamily,
        fontSize: 13.5,
        color: SitewiseM3.ink,
      ),
      cursorColor: SitewiseColors.action,
      decoration: InputDecoration(
        hintText: 'Search by property name, location, or type',
        hintStyle: const TextStyle(
          fontFamily: kFontFamily,
          fontSize: 13,
          fontWeight: FontWeight.w500,
          color: SitewiseM3.muted,
        ),
        prefixIcon: const Icon(
          Icons.search_rounded,
          size: 21,
          color: SitewiseM3.muted,
        ),
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(vertical: 14),
        filled: true,
        fillColor: providerSoft,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: SitewiseM3.line),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(color: SitewiseM3.line),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: const BorderSide(
            color: SitewiseColors.action,
            width: 1.4,
          ),
        ),
        suffixIcon: ValueListenableBuilder<TextEditingValue>(
          valueListenable: controller,
          builder: (context, value, _) => value.text.isEmpty
              ? const SizedBox.shrink()
              : IconButton(
                  tooltip: 'Clear search',
                  icon: const Icon(Icons.close_rounded, size: 18),
                  color: SitewiseM3.muted,
                  onPressed: () {
                    controller.clear();
                    onChanged('');
                  },
                ),
        ),
      ),
    );
  }
}

class _FilterStrip extends StatelessWidget {
  const _FilterStrip({
    required this.scope,
    required this.query,
    required this.selected,
    required this.onSelect,
  });

  final ProviderWorkspace scope;
  final String query;
  final ProviderListingsFilter selected;
  final ValueChanged<ProviderListingsFilter> onSelect;

  @override
  Widget build(BuildContext context) {
    final chips = providerListingsChips(scope, query);
    return Semantics(
      label: 'Listing status filters',
      child: SizedBox(
        height: 48,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: providerGutter),
          itemCount: chips.length,
          separatorBuilder: (_, _) => const SizedBox(width: 8),
          itemBuilder: (context, index) {
            final (filter, label, count) = chips[index];
            final isOn = filter == selected;
            return _FilterPill(
              label: '$label ($count)',
              selected: isOn,
              onTap: () => onSelect(filter),
            );
          },
        ),
      ),
    );
  }
}

class _FilterPill extends StatelessWidget {
  const _FilterPill({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      selected: selected,
      label: 'Filter $label',
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
        child: Container(
          constraints: const BoxConstraints(minHeight: 44),
          padding: const EdgeInsets.symmetric(horizontal: 16),
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: selected ? SitewiseColors.action : SitewiseM3.surface,
            borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
            border: Border.all(
              color: selected ? SitewiseColors.action : SitewiseM3.line,
            ),
          ),
          child: Text(
            label,
            style: TextStyle(
              fontFamily: kFontFamily,
              fontSize: 12,
              fontWeight: FontWeight.w700,
              color: selected ? SitewiseM3.surface : SitewiseM3.ink,
            ),
          ),
        ),
      ),
    );
  }
}

/// Empty results. The wording distinguishes the three honest reasons a list
/// can be empty: nothing exists yet, the search matched nothing, or the
/// selected state matches nothing.
class _EmptyState extends StatelessWidget {
  const _EmptyState({
    required this.filter,
    required this.query,
    required this.onRetry,
  });

  final ProviderListingsFilter filter;
  final String query;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    final searching = query.trim().isNotEmpty;
    final (String title, String body, IconData icon) = switch ((
      searching,
      filter,
    )) {
      (true, _) => (
        'No properties match your search',
        'Try a different name, location or property type, or clear the search '
            'to see every listing you can manage.',
        Icons.search_off_rounded,
      ),
      (false, ProviderListingsFilter.all) => (
        'No listings yet',
        'Create a property draft to begin. Nothing is published until an '
            'administrator approves the submission.',
        Icons.storefront_outlined,
      ),
      (_, ProviderListingsFilter.assigned) => (
        'Nothing assigned right now',
        'No property in your portfolio is currently managed by an agent.',
        Icons.assignment_outlined,
      ),
      (_, _) => (
        'No ${filter.label.toLowerCase()} listings',
        'No listing currently sits in this state. Switch back to All to see '
            'the full set.',
        Icons.filter_list_rounded,
      ),
    };
    return ProviderMessage(
      icon: icon,
      title: title,
      body: body,
      onRetry: onRetry,
      retryLabel: 'Refresh',
    );
  }
}

/// One property card, shared by Owner and Agent sessions.
class ProviderListingCard extends StatelessWidget {
  const ProviderListingCard({
    super.key,
    required this.listing,
    required this.isAgentSession,
    required this.onOpen,
    required this.onEdit,
    required this.onWorkflowAction,
  });

  final ProviderListing listing;
  final bool isAgentSession;
  final VoidCallback onOpen;
  final VoidCallback onEdit;
  final VoidCallback onWorkflowAction;

  @override
  Widget build(BuildContext context) {
    // One classification for the whole app: the record's real lifecycle, not
    // the role, decides what an Owner may do.
    final workflow = OwnerWorkflow.of(listing, ownerView: !isAgentSession);
    if (!isAgentSession) {
      return _OwnerPropertyCard(
        listing: listing, workflow: workflow,
        onOpen: onOpen, onAction: onWorkflowAction,
      );
    }
    return Semantics(
      label: '${listing.displayTitle}, $_statusText, ${listing.rentDisplay}',
      button: true,
      child: Container(
        decoration: BoxDecoration(
          color: SitewiseM3.surface,
          borderRadius: BorderRadius.circular(SitewiseM3.radiusCard),
          border: Border.all(color: SitewiseM3.line),
          boxShadow: [
            BoxShadow(
              color: SitewiseM3.ink.withValues(alpha: 0.05),
              blurRadius: 16,
              offset: const Offset(0, 5),
            ),
          ],
        ),
        child: Material(
          color: Colors.transparent,
          borderRadius: BorderRadius.circular(SitewiseM3.radiusCard),
          child: InkWell(
            borderRadius: BorderRadius.circular(SitewiseM3.radiusCard),
            onTap: onOpen,
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  _TopSection(listing: listing),
                  const SizedBox(height: 12),
                  _WorkflowRow(listing: listing, workflow: workflow),
                  const SizedBox(height: 12),
                  _ActionsRow(
                    isAgentSession: isAgentSession,
                    workflow: workflow,
                    onOpen: onOpen,
                    onAction: onWorkflowAction,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  String get _statusText {
    // The assignment workflow says more than the listing stage can: a
    // requested or declined assignment is not a draft, whatever the
    // operational status claims.
    if (listing.isRequestPending) return 'Assignment requested';
    if (listing.isDeclined) return 'Assignment declined';
    if (listing.isActive) return 'Active';
    if (listing.stage == ProviderStage.approved) return 'Approved';
    return listing.stage.label;
  }
}

class _TopSection extends StatelessWidget {
  const _TopSection({required this.listing});

  final ProviderListing listing;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _Thumbnail(imageUrl: listing.imageUrl),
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
                  fontSize: 15.5,
                  height: 1.25,
                  fontWeight: FontWeight.w800,
                  color: SitewiseM3.ink,
                ),
              ),
              const SizedBox(height: 6),
              Align(
                alignment: Alignment.centerLeft,
                child: _StatusBadge(listing: listing),
              ),
              const SizedBox(height: 6),
              Row(
                children: [
                  const Icon(
                    Icons.location_on_outlined,
                    size: 14,
                    color: SitewiseM3.muted,
                  ),
                  const SizedBox(width: 3),
                  Expanded(
                    child: Text(
                      listing.address.isEmpty
                          ? 'Address not set'
                          : listing.address,
                      maxLines: 1,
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
              Row(
                children: [
                  Flexible(
                    child: Text(
                      listing.rent == null
                          ? listing.rentDisplay
                          : 'RM $_rentWhole',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 15,
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.3,
                        color: SitewiseColors.action,
                      ),
                    ),
                  ),
                  if (listing.rent != null) ...[
                    const SizedBox(width: 3),
                    const Text(
                      '/ month',
                      style: TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                        color: SitewiseM3.muted,
                      ),
                    ),
                  ],
                  const SizedBox(width: 10),
                  const SizedBox(
                    height: 14,
                    child: VerticalDivider(width: 1, color: SitewiseM3.line),
                  ),
                  const SizedBox(width: 10),
                  Icon(
                    _typeIcon(listing.propertyType),
                    size: 15,
                    color: SitewiseM3.ink,
                  ),
                  const SizedBox(width: 5),
                  Flexible(
                    child: Text(
                      listing.propertyType?.trim().isNotEmpty ?? false
                          ? listing.propertyType!.trim()
                          : 'Type not set',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: SitewiseM3.ink,
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
      ],
    );
  }

  String get _rentWhole {
    final rent = listing.rent!;
    return rent == rent.roundToDouble()
        ? rent.round().toString()
        : rent.toStringAsFixed(0);
  }
}

IconData _typeIcon(String? type) {
  final value = (type ?? '').trim().toLowerCase();
  if (value.contains('retail') || value.contains('shop')) {
    return Icons.storefront_outlined;
  }
  if (value.contains('office')) return Icons.apartment_outlined;
  if (value.contains('restaurant') ||
      value.contains('cafe') ||
      value.contains('f&b') ||
      value.contains('food')) {
    return Icons.restaurant_outlined;
  }
  if (value.contains('industr') || value.contains('warehouse')) {
    return Icons.warehouse_outlined;
  }
  return Icons.location_city_rounded;
}

class _Thumbnail extends StatelessWidget {
  const _Thumbnail({required this.imageUrl});

  final String? imageUrl;

  @override
  Widget build(BuildContext context) {
    final url = imageUrl?.trim() ?? '';
    return ClipRRect(
      borderRadius: BorderRadius.circular(14),
      child: SizedBox(
        width: 92,
        height: 78,
        child: url.isEmpty
            ? _placeholder(Icons.image_outlined)
            : Image.network(
                url,
                fit: BoxFit.cover,
                errorBuilder: (_, _, _) =>
                    _placeholder(Icons.broken_image_outlined),
                // A thumbnail loads eagerly but small; keep the frame filled
                // while the network answers so the card never jumps.
                frameBuilder: (context, child, frame, wasSync) =>
                    wasSync || (frame ?? 0) > 0 ? child : _placeholder(null),
              ),
      ),
    );
  }

  Widget _placeholder(IconData? icon) => Container(
    color: providerSoft,
    alignment: Alignment.center,
    child: Icon(
      icon ?? Icons.image_outlined,
      size: 22,
      color: SitewiseM3.muted,
    ),
  );
}

/// The listing status badge beside the title: soft tint, coloured dot and a
/// concise label from the backend's own status vocabulary.
class _StatusBadge extends StatelessWidget {
  const _StatusBadge({required this.listing});

  final ProviderListing listing;

  (Color, Color, String) get _style => switch (listing.stage) {
    ProviderStage.pending => (
      SitewiseM3.amberWash,
      SitewiseM3.amber,
      'Pending',
    ),
    ProviderStage.draft => (providerSoft, const Color(0xFF5B6B80), 'Draft'),
    ProviderStage.rejected => (
      SitewiseColors.dangerWash,
      SitewiseColors.danger,
      'Rejected',
    ),
    ProviderStage.unknown => (providerSoft, SitewiseM3.muted, 'Unknown'),
    // Approved: green whether or not it is live yet; the label says which.
    _ => (
      SitewiseM3.greenWash,
      SitewiseM3.green,
      listing.isActive ? 'Active' : 'Approved',
    ),
  };

  @override
  Widget build(BuildContext context) {
    final (background, foreground, label) = _style;
    return Semantics(
      label: 'Listing status: $label',
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
        decoration: BoxDecoration(
          color: background,
          borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 6,
              height: 6,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: foreground,
              ),
            ),
            const SizedBox(width: 5),
            Text(
              label,
              style: TextStyle(
                fontFamily: kFontFamily,
                fontSize: 10.5,
                fontWeight: FontWeight.w800,
                color: foreground,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Views / Saved, plus the management attribution.
///
/// Views and saves are NOT tracked by this backend (`engagement.tracked` is
/// false and no event store exists), so those slots render an explicit
/// unavailable state instead of a fabricated count. The Enquiries slot was
/// removed with the Enquiries feature.
/// Replaces the untracked Views/Saved slots with the facts the backend does
/// record: lifecycle, Agent assignment, next step, management and publication.
class _WorkflowRow extends StatelessWidget {
  const _WorkflowRow({required this.listing, required this.workflow});

  final ProviderListing listing;
  final OwnerWorkflow workflow;

  @override
  Widget build(BuildContext context) {
    final state = workflow.lifecycle;
    final assignee = listing.assignmentStatus == null
        ? 'No Agent request recorded'
        : <String>[
            _assignmentLabel(listing.assignmentStatus),
            if ((listing.agentName ?? '').trim().isNotEmpty)
              listing.agentName!.trim(),
          ].join(' · ');
    final publication = listing.isActive
        ? 'Published'
        : listing.stage == ProviderStage.approved
        ? 'Approved · not published'
        : 'Not published';
    final facts = Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: <Widget>[
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
          decoration: BoxDecoration(
            color: state.wash,
            borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
          ),
          child: Text(
            state.label,
            style: TextStyle(
              fontFamily: kFontFamily,
              color: state.color,
              fontSize: 10,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
        const SizedBox(height: 5),
        Text(
          assignee,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            fontFamily: kFontFamily,
            fontSize: 11,
            color: SitewiseM3.muted,
          ),
        ),
        if (listing.nextActionDisplay != null) ...<Widget>[
          const SizedBox(height: 3),
          Text(
            'Next: ${listing.nextActionDisplay}',
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontFamily: kFontFamily,
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: SitewiseColors.action,
            ),
          ),
        ],
      ],
    );
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 10),
      decoration: const BoxDecoration(
        border: Border(
          top: BorderSide(color: SitewiseM3.line),
          bottom: BorderSide(color: SitewiseM3.line),
        ),
      ),
      child: LayoutBuilder(
        builder: (context, constraints) {
          if (constraints.maxWidth < 320) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: <Widget>[
                facts,
                const SizedBox(height: 10),
                _ManagementBlock(listing: listing),
                const SizedBox(height: 3),
                Text(
                  publication,
                  style: const TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 10.5,
                    color: SitewiseM3.muted,
                  ),
                ),
              ],
            );
          }
          return Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Expanded(child: facts),
              const SizedBox(width: 10),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 148),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: <Widget>[
                    _ManagementBlock(listing: listing),
                    const SizedBox(height: 3),
                    Text(
                      publication,
                      style: const TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 10.5,
                        color: SitewiseM3.muted,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          );
        },
      ),
    );
  }

  String _assignmentLabel(String? status) => switch (status) {
    'requested' => 'Agent requested',
    'accepted' => 'Agent accepted',
    'needs_correction' => 'Agent correction',
    'submitted' => 'Submitted for review',
    'declined' => 'Agent declined',
    null => 'No Agent request recorded',
    _ => 'Assignment: $status',
  };
}

class _ManagementBlock extends StatelessWidget {
  const _ManagementBlock({required this.listing});

  final ProviderListing listing;

  @override
  Widget build(BuildContext context) {
    final management = listing.management ?? ProviderManagement.unknown;
    final (Color pillBackground, Color pillForeground) = management.isAgent
        ? (SitewiseM3.quiet, SitewiseColors.action)
        : (SitewiseM3.quiet, SitewiseColors.action);
    final name = _nameLine(management);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.person_outline_rounded,
              size: 13,
              color: SitewiseColors.action,
            ),
            const SizedBox(width: 4),
            Flexible(
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                decoration: BoxDecoration(
                  color: pillBackground,
                  borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
                ),
                child: Text(
                  management.label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontFamily: kFontFamily,
                    fontSize: 9.5,
                    fontWeight: FontWeight.w800,
                    color: pillForeground,
                  ),
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 3),
        Text(
          name,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(
            fontFamily: kFontFamily,
            fontSize: 10.5,
            fontWeight: FontWeight.w600,
            color: SitewiseM3.muted,
          ),
        ),
      ],
    );
  }

  /// The name line under the pill. An owner reading their own portfolio sees
  /// "You (Property Owner)"; an agent-managed row shows the backend-resolved
  /// agent name. A manager the backend could not name is reported as such
  /// rather than filled with a guess.
  String _nameLine(ProviderManagement management) {
    if (management.isOwner) return 'You (Property Owner)';
    final who = (management.name ?? '').trim();
    if (who.isNotEmpty) return who;
    return management.reason ?? 'Manager not named';
  }
}

class _ActionsRow extends StatelessWidget {
  const _ActionsRow({
    required this.isAgentSession,
    required this.workflow,
    required this.onOpen,
    required this.onAction,
  });

  final bool isAgentSession;
  final OwnerWorkflow workflow;
  final VoidCallback onOpen;
  final VoidCallback onAction;

  @override
  Widget build(BuildContext context) {
    final actions = <ProviderCardAction>[
      ProviderCardAction(
        label: isAgentSession ? 'View details' : 'Manage Property',
        icon: isAgentSession
            ? Icons.arrow_forward_rounded
            : Icons.tune_outlined,
        onPressed: onOpen,
        emphasis: ProviderCardActionEmphasis.primary,
      ),
      if (isAgentSession)
        ProviderCardAction(
          label: 'Manage property',
          icon: Icons.edit_outlined,
          onPressed: onAction,
        )
      else if (workflow.action != OwnerAction.none)
        ProviderCardAction(
          label: workflow.action.label,
          icon: workflow.action.icon,
          onPressed: onAction,
          tooltip: workflow.lockReason,
        ),
    ];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        ProviderCardActions(actions: actions),
        if (workflow.lockReason != null) ...<Widget>[
          const SizedBox(height: 10),
          Row(
            children: <Widget>[
              const Icon(
                Icons.lock_outline,
                size: 14,
                color: SitewiseM3.muted,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  workflow.lockReason!,
                  style: const TextStyle(
                    fontSize: 12,
                    color: SitewiseM3.muted,
                  ),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }
}
