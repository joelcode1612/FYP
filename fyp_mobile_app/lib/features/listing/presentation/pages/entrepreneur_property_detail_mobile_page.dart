// SITEWISE_PROPERTY_DETAIL_REFERENCE_UI_V1
import 'dart:async';
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:fyp/core/di/property_evidence_providers.dart';
import 'package:fyp/core/di/service_locator.dart';
import 'package:fyp/features/recommendations/application/personalised_recommendations_providers.dart';
import 'package:fyp/features/listing/presentation/widgets/entrepreneur_location_tabs.dart';
import 'package:fyp/features/property_management/presentation/widgets/provider_panorama_tour_section.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_evidence_score.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_factor_row.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_location_measurements.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_map_panel.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_secondary_button.dart';
import 'package:fyp/shared/presentation/components/m3_kit.dart';
import 'package:fyp/shared/presentation/components/mobile_property_gallery.dart';
import 'package:fyp/features/assessment/presentation/widgets/mobile_insights_panel.dart';
import 'package:fyp/shared/presentation/components/mobile_section_header.dart';
import 'package:fyp/shared/presentation/components/mobile_skeleton.dart';
import 'package:fyp/shared/presentation/components/mobile_suitability_badge.dart';
import 'package:fyp/core/routing/app_routes.dart';
import 'package:fyp/features/property_management/domain/entities/agent_workflow.dart';
import 'package:fyp/features/property_management/domain/entities/provider_models.dart';
import 'package:fyp/features/property_management/application/provider_listings_service.dart';
import 'package:fyp/features/property_management/presentation/widgets/agent_workflow_ui.dart';

/// Mobile property detail — Option A layout over the existing evaluation flow.
///
/// Imagery → identity → price → key facts (with explicit Unknown/Unverified
/// markers) → property information → location insights → 360° tour → actions.
/// **Assess This Property** is the primary action: it carries this
/// `property.id` into the assessment setup route as arguments, so the user
/// never selects the same property twice. Every other action maps to an
/// existing route/state.

class EntrepreneurPropertyDetailMobilePage extends ConsumerStatefulWidget {
  final String propertyId;
  final String? resultId;

  /// APPLIED recommendation search criteria, serialised by the results page.
  /// Draft form values are never passed. Kept optional so Listing, Home and
  /// Saved Properties callers that pass only an id remain valid.
  final String? appliedFiltersJson;

  /// Business type selected when the entrepreneur opened this property, when
  /// the calling screen knows it. Never guessed from the general score.
  final String? businessType;

  /// Opens the same detail presentation over the authenticated Agent
  /// assignment endpoint. Public Entrepreneur routes keep their published-only
  /// catalogue/explore reads.
  final bool agentView;

  /// Read-only Owner preview of an approved AND published listing. The public
  /// read path is unchanged; only Entrepreneur workspace actions are hidden.
  /// No role guard is bypassed — this is still the published catalogue view.
  final bool ownerPreview;

  const EntrepreneurPropertyDetailMobilePage({
    super.key,
    required this.propertyId,
    this.resultId,
    this.appliedFiltersJson,
    this.businessType,
    this.agentView = false,
    this.ownerPreview = false,
  });

  @override
  ConsumerState<EntrepreneurPropertyDetailMobilePage> createState() =>
      _EntrepreneurPropertyDetailMobilePageState();
}

class _EntrepreneurPropertyDetailMobilePageState
    extends ConsumerState<EntrepreneurPropertyDetailMobilePage> {
  /// Resolved once per route (a FutureBuilder created inside `build` would
  /// refetch on every rebuild).
  late Future<_PropertyRecord?> _propertyFuture = _loadProperty();

  /// Real location insights for this catalogue property: the deployed model's
  /// score and its SHAP decomposition. `null` when the backend cannot score the
  /// listing, in which case the older assessment-derived block is shown instead
  /// — the two scoring systems are never merged into one number.
  late final Future<PropertyInsightsModel?> _insightsFuture =
      ApiPropertyInsightsRepository(
        ServiceLocator.apiClient,
      ).fetch(widget.propertyId);

  /// Published 360° media is NOT read from Location Insights. Insights uses
  /// the legacy subject-link + virtual_tour chain and legitimately reports
  /// "unavailable" for an owner-created listing with no research catalogue
  /// identity. The durable panorama endpoint resolves the same operational
  /// property through fyp.panoramas (approved + published), so the hero and
  /// the 360° fact cell consult it independently.
  late final Future<String?> _publishedPanoramaFuture =
      _loadPublishedPanoramaUrl();

  Future<String?> _loadPublishedPanoramaUrl() async {
    try {
      final response = await ServiceLocator.apiClient.get(
        '/api/v1/360/published/properties/${Uri.encodeComponent(widget.propertyId)}',
      );
      final payload = response['data'] is Map
          ? Map<String, dynamic>.from(response['data'] as Map)
          : response;
      if (payload['available'] == true && payload['status'] == 'ready') {
        final url = payload['viewUrl']?.toString().trim() ?? '';
        if (url.isNotEmpty) return url;
      }
    } on Object {
      // A 404 here means "no published panorama"; keep the photos-only state.
    }
    return null;
  }

  /// One-shot timer that re-reads the analysis while the backend is still
  /// measuring this property.
  ///
  /// A newly added listing is measured by the enrichment worker after the page
  /// has already rendered, so the first response is legitimately "queued" for
  /// most categories. Without this the user had to leave and re-open the page
  /// (or press refresh) to see numbers that had arrived in the meantime. The
  /// poll is bounded — [maxAnalysisRefreshes] attempts, then it stops — so a
  /// genuinely stuck category cannot make the page poll forever.
  Timer? _analysisTimer;
  int _analysisRefreshes = 0;

  /// Attempts before giving up. At [analysisRefreshDelay] each, this covers
  /// roughly three minutes, which is longer than a full eight-category pass
  /// including the routing-heavy network category.
  static const int maxAnalysisRefreshes = 30;
  static const Duration analysisRefreshDelay = Duration(seconds: 6);

  /// Keeps a single refresh scheduled while measurements are still running.
  ///
  /// Called from `build`: the guards make it idempotent, so a rebuild caused by
  /// the refresh itself cannot stack a second timer.
  void _syncAnalysisPolling(LocationAnalysis? analysis) {
    final processing =
        analysis != null &&
        analysis.propertyId == widget.propertyId &&
        analysis.measurementGroups.any(
          (group) => group.status == 'pending' || group.status == 'running',
        );
    if (!processing) {
      _analysisTimer?.cancel();
      _analysisTimer = null;
      return;
    }
    if (_analysisTimer != null || _analysisRefreshes >= maxAnalysisRefreshes) {
      return;
    }
    _analysisTimer = Timer(analysisRefreshDelay, () {
      _analysisTimer = null;
      if (!mounted) return;
      _analysisRefreshes++;
      ref
          .read(entrepreneurNotifierProvider.notifier)
          .loadAnalysis(widget.propertyId);
    });
  }

  @override
  void dispose() {
    _analysisTimer?.cancel();
    _analysisTimer = null;
    if (widget.agentView) {
      ServiceLocator.listingsRevision.removeListener(_reloadAgentWorkflow);
    }
    super.dispose();
  }

  @override
  void initState() {
    super.initState();
    // The Agent detail page now has a white floating header. Match the
    // Android status bar to it: dark icons on white, not the dark-on-dark
    // icons the old black pill required.
    if (widget.agentView) {
      SystemChrome.setSystemUIOverlayStyle(
        const SystemUiOverlayStyle(
          statusBarColor: Colors.white,
          statusBarIconBrightness: Brightness.dark,
          statusBarBrightness: Brightness.light,
          systemNavigationBarColor: Color(0xFFF7F9FC),
          systemNavigationBarIconBrightness: Brightness.dark,
        ),
      );
    }
    // The load publishes synchronously; a kick from initState would modify
    // the provider while the widget tree is building.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      ref
          .read(entrepreneurNotifierProvider.notifier)
          .loadAnalysis(widget.propertyId);
    });
    // An Agent's own workflow row decides what this screen may offer: which
    // footer action applies, and whether the Extra (public analysis) tab is
    // legal yet. It is read from the SAME authorized assignment endpoint the
    // Agent workspace uses, never guessed from the catalogue record.
    if (widget.agentView) {
      _loadAgentWorkflow();
      // Any accepted workflow mutation (accept, save, ownership review, proof
      // sent by the Owner and read back on this device) bumps the shared
      // revision. Re-read the Agent workflow so the banner and the footer's
      // visibility follow the new lifecycle without reopening the screen.
      ServiceLocator.listingsRevision.addListener(_reloadAgentWorkflow);
    }
  }

  void _reloadAgentWorkflow() {
    if (!mounted || !widget.agentView) return;
    _loadAgentWorkflow();
  }

  ProviderListing? _agentListing;

  Future<void> _loadAgentWorkflow() async {
    final id = int.tryParse(widget.propertyId);
    if (id == null) return;
    try {
      final workspace = await ProviderListingsService.load(AppRole.agent);
      if (!mounted) return;
      ProviderListing? found;
      for (final listing in workspace.listings) {
        if (listing.id == id) {
          found = listing;
          break;
        }
      }
      setState(() => _agentListing = found);
    } on Object {
      // The workflow block is presentation guidance. Failing to read it must
      // not blank the property record that already loaded: the footer then
      // shows an honest unavailable state and no action is offered.
      if (mounted) setState(() => _agentListing = null);
    }
  }

  AgentWorkflow? get _agentWorkflow =>
      _agentListing == null ? null : AgentWorkflow.of(_agentListing!);

  /// Public analysis (the Extra tab) is legal only for an approved AND
  /// published listing. An Agent sees Basic information before that.
  bool get _showExtraTab =>
      !widget.agentView || (_agentWorkflow?.showExtra ?? false);

  /// Resolves the listing in whichever id space the entry point carried, and
  /// brings back the whole photo set with it.
  ///
  /// Two id universes reach this route. The ranked recommendations and the AI
  /// workspace carry the canonical research id (`EP-`/`MD-`), which only
  /// `/catalog/properties/{id}` can address; Explore, Spaces and Saved carry
  /// the numeric `fyp.rental_properties` id, which only
  /// `/explore/properties/{id}` can address and which FastAPI refuses outright
  /// on the catalogue route's shape. The catalogue is therefore read first:
  /// a numeric id simply is not a catalogue row, and
  /// `ApiPropertyRepository.getPropertyById` maps that 404 to `null` while a
  /// genuine service failure still throws — so an outage stays a retryable
  /// error instead of degrading into "no longer available".
  ///
  /// Photos ride back with the record rather than a second request:
  /// `/explore/...` returns them as `detail.photos`, the catalogue mapper as
  /// `property.imageUrls`, each already ordered primary-first server-side.
  Future<_PropertyRecord?> _loadProperty() async {
    final id = widget.propertyId;
    if (id.isEmpty) return null;
    if (widget.agentView) {
      final listingId = int.tryParse(id);
      if (listingId == null) return null;
      final detail = await ServiceLocator.agentListings.listingDetail(
        listingId,
      );
      final facts = detail.facts;
      if (facts == null) return null;
      final property = CommercialProperty(
        id: '$listingId',
        title: facts.name,
        address: facts.address ?? '',
        city: facts.city ?? '',
        state: facts.state ?? '',
        postcode: facts.postcode ?? '',
        rentalRm: facts.rentalPrice,
        sizeSqft: facts.sizeSqft,
        latitude: facts.latitude,
        longitude: facts.longitude,
        propertyType: facts.propertyType ?? 'Not provided',
        verification: switch (facts.verificationStatus.toLowerCase()) {
          'approved' => VerificationStatus.verified,
          'pending' || 'under_review' => VerificationStatus.pending,
          'rejected' || 'changes_requested' => VerificationStatus.rejected,
          _ => VerificationStatus.draft,
        },
        suitabilityScore: 0,
        hasSuitabilityScore: false,
        ownerId: facts.ownerUserId ?? '',
        hasTour: false,
        description: facts.description,
        availability: facts.availability,
        leaseDurationMonths: facts.leaseDurationMonths,
        leaseDurationNegotiable: facts.leaseDurationNegotiable,
        availableFrom: facts.availableFrom,
        rentalDepositMyr: facts.rentalDepositMyr,
        titleType: facts.titleType,
        landlordFnbPermission: facts.landlordFnbPermission,
        floorDescription: facts.floorDescription,
        tenure: facts.tenure,
        furnishing: facts.furnishing,
        floorLevel: facts.floorLevel?.toString(),
        bathrooms: facts.bathrooms,
        isFnbSuitable: facts.isFnbSuitable,
        hasParking: facts.hasParking,
        unitPosition: facts.unitPosition,
        facingDirection: facts.facingDirection,
        frontageFt: facts.frontageFt,
        depthFt: facts.depthFt,
        landAreaSqft: facts.landAreaSqft,
        builtUpSqft: facts.builtUpSqft,
        psf: facts.psf,
        imageUrls: [for (final photo in detail.photos) photo.url],
      );
      return _PropertyRecord(
        property: property,
        photos: [for (final photo in detail.photos) photo.url],
      );
    }
    // Read before the first await: the route may pop while the catalogue
    // request is in flight, and `ref` is dead afterwards.
    final explore = ref.read(exploreRepositoryProvider);
    final catalog = await ServiceLocator.properties.detail(id);
    if (catalog != null) {
      return _PropertyRecord(property: catalog, photos: catalog.imageUrls);
    }
    if (explore == null || int.tryParse(id) == null) return null;
    try {
      final detail = await explore.detail(id);
      return _PropertyRecord(
        property: detail.property,
        photos: [for (final photo in detail.photos) photo.url],
      );
    } on NotFoundShape {
      // 404 here means "exists but not approved+published", which is
      // indistinguishable from absent for an entrepreneur by design.
      return null;
    }
  }

  void _reload() {
    setState(() => _propertyFuture = _loadProperty());
    // The location insights are a second, independent request — refreshing the
    // listing alone would leave stale analysis next to fresh facts.
    ref
        .read(entrepreneurNotifierProvider.notifier)
        .loadAnalysis(widget.propertyId);
  }

  /// Saves/unsaves against the server first, so the list the Favourites tab
  /// reads is the authoritative one. The old `toggleSaved` only moved the
  /// in-memory set: the bookmark looked saved, then disappeared on restart.
  Future<void> _toggleSaved(String id, bool wantSaved) async {
    final messenger = ScaffoldMessenger.of(context);
    final failure = await ref
        .read(appNotifierProvider.notifier)
        .persistSaved(id, wantSaved: wantSaved);
    if (!mounted) return;
    messenger.showSnackBar(
      SnackBar(
        content: Text(
          failure ??
              (wantSaved ? 'Added to favourites.' : 'Removed from favourites.'),
        ),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  void _open(String route, {Object? arguments}) =>
      Navigator.of(context).pushNamed(route, arguments: arguments);

  int _referenceDetailTab = 0;

  /// APPLIED criteria carried by the recommendation card. A malformed or
  /// absent payload is an honest no-context state, never a guessed filter.
  RecommendationSearchRequest? get _appliedFilters {
    final raw = widget.appliedFiltersJson;
    if (raw == null || raw.trim().isEmpty) return null;
    try {
      final decoded = jsonDecode(raw);
      return decoded is Map<String, dynamic>
          ? RecommendationSearchRequest.fromJson(decoded)
          : null;
    } on Object {
      return null;
    }
  }

  /// Secondary listing specifications, collapsed by default. Every row is an
  /// existing field on [CommercialProperty]; an absent value stays absent and
  /// an explicitly recorded zero/false is displayed as such.
  Widget _entrepreneurListingDetails(CommercialProperty p) => Theme(
    data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
    child: ExpansionTile(
      minTileHeight: 56,
      initiallyExpanded: false,
      leading: const Icon(
        Icons.format_list_bulleted_outlined,
        size: 20,
        color: SitewiseColors.action,
      ),
      title: const Text(
        'Listing specifications',
        style: TextStyle(
          fontSize: 15,
          fontWeight: FontWeight.w700,
          color: SitewiseM3.ink,
        ),
      ),
      subtitle: const Text(
        'Description, physical details and rental terms',
        style: TextStyle(fontSize: 12, color: SitewiseColors.muted),
      ),
      childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
      children: <Widget>[
        if ((p.description ?? '').trim().isNotEmpty)
          _specLine('Description', p.description!.trim()),
        _specLine(
          'Floor area',
          p.sizeSqft > 0 ? '${p.sizeSqft.round()} sq ft' : 'Not provided',
        ),
        _specLine(
          'Built-up area',
          p.builtUpSqft == null || p.builtUpSqft! <= 0
              ? 'Not provided'
              : '${p.builtUpSqft!.round()} sq ft',
        ),
        _specLine(
          'Land area',
          p.landAreaSqft == null || p.landAreaSqft! <= 0
              ? 'Not provided'
              : '${p.landAreaSqft!.round()} sq ft',
        ),
        _specLine(
          'Floor level',
          (p.floorLevel ?? '').trim().isEmpty
              ? 'Not provided'
              : p.floorLevel!.trim(),
        ),
        _specLine(
          'Frontage',
          p.frontageFt == null || p.frontageFt! <= 0
              ? 'Not provided'
              : '${p.frontageFt!.round()} ft',
        ),
        _specLine(
          'Depth',
          p.depthFt == null || p.depthFt! <= 0
              ? 'Not provided'
              : '${p.depthFt!.round()} ft',
        ),
        _specLine(
          'Unit position',
          (p.unitPosition ?? '').trim().isEmpty
              ? 'Not provided'
              : p.unitPosition!.trim(),
        ),
        _specLine(
          'Facing direction',
          (p.facingDirection ?? '').trim().isEmpty
              ? 'Not provided'
              : p.facingDirection!.trim(),
        ),
        _specLine(
          'Bathrooms',
          p.bathrooms == null ? 'Not provided' : '${p.bathrooms}',
        ),
        _specLine(
          'Furnishing',
          (p.furnishing ?? '').trim().isEmpty
              ? 'Not provided'
              : p.furnishing!.trim(),
        ),
        _specLine(
          'Tenure',
          (p.tenure ?? '').trim().isEmpty ? 'Not provided' : p.tenure!.trim(),
        ),
        _specLine(
          'Title type',
          (p.titleType ?? '').trim().isEmpty
              ? 'Not provided'
              : p.titleType!.trim(),
        ),
        _specLine(
          'Floor description',
          (p.floorDescription ?? '').trim().isEmpty
              ? 'Not provided'
              : p.floorDescription!.trim(),
        ),
        _specLine(
          'F&B suitability declared',
          p.isFnbSuitable == null
              ? 'Not provided'
              : (p.isFnbSuitable! ? 'Yes' : 'No'),
        ),
        _specLine(
          'Landlord F&B permission',
          (p.landlordFnbPermission ?? '').trim().isEmpty
              ? 'Not provided'
              : p.landlordFnbPermission!.trim(),
        ),
        _specLine(
          'Parking',
          p.hasParking == null
              ? 'Not provided'
              : (p.hasParking! ? 'Yes' : 'No'),
        ),
        _specLine(
          'Minimum rental period',
          p.leaseDurationMonths == null
              ? 'Not provided'
              : '${p.leaseDurationMonths} months'
                    '${p.leaseDurationNegotiable == true ? ' (negotiable)' : ''}',
        ),
        _specLine(
          'Available from',
          (p.availableFrom ?? '').trim().isEmpty
              ? 'Not provided'
              : p.availableFrom!.trim(),
        ),
        _specLine(
          'Rental deposit',
          p.rentalDepositMyr == null
              ? 'Not provided'
              : 'RM ${p.rentalDepositMyr!.toStringAsFixed(0)}',
        ),
        _specLine(
          'Availability',
          (p.availability ?? '').trim().isEmpty
              ? 'Not provided'
              : p.availability!.trim(),
        ),
      ],
    ),
  );

  Widget _specLine(String label, String value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(
          width: 132,
          child: Text(
            label,
            style: const TextStyle(fontSize: 13, color: SitewiseColors.muted),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            value,
            style: const TextStyle(
              fontSize: 13,
              height: 1.4,
              color: SitewiseM3.ink,
            ),
          ),
        ),
      ],
    ),
  );

  /// Plain-language limitations, matching the web page's "Before you decide"
  /// notes. Kept separate from the score so no model result is overstated.
  Widget _entrepreneurMethodology() => const Padding(
    padding: EdgeInsets.fromLTRB(4, 8, 4, 4),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          'Before you decide',
          style: TextStyle(
            fontSize: 15,
            fontWeight: FontWeight.w800,
            color: SitewiseM3.ink,
          ),
        ),
        SizedBox(height: 6),
        Text(
          'The location index is an uncalibrated research association, not '
          'a probability of business success. SHAP contributions explain '
          'that index; they are not proof of cause or of customer demand.',
          style: TextStyle(
            fontSize: 13,
            height: 1.45,
            color: SitewiseColors.muted,
          ),
        ),
        SizedBox(height: 6),
        Text(
          'Owner-declared F&B suitability is a listing statement, not '
          'government licensing approval. Circular 500 m and 1 km figures '
          'are straight-line catchments; DOSM district statistics describe '
          'a wider geography.',
          style: TextStyle(
            fontSize: 13,
            height: 1.45,
            color: SitewiseColors.muted,
          ),
        ),
      ],
    ),
  );

  /// Entrepreneur-only location decision guide: map outside the tabs, then
  /// the three web-aligned categories. Each data source keeps its own loading
  /// state, so one failed secondary request cannot blank the property page.
  Widget _entrepreneurLocationGuide(
    CommercialProperty p,
    EntrepreneurState model,
  ) {
    final evidenceAsync = ref.watch(propertyEvidenceProvider(p.id));
    final explanationAsync = widget.resultId == null
        ? null
        : ref.watch(explanationProvider(widget.resultId!));
    final analysis = model.analysisPropertyId == p.id ? model.analysis : null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        const MobileSectionHeader(
          title: 'Surrounding area',
          subtitle: 'The property’s recorded location.',
        ),
        const SizedBox(height: 10),
        // The map component itself rejects invalid/absent coordinates and
        // shows its honest unavailable state; no artificial pin is created.
        SitewiseMapPanel(
          pins: <MapPin>[
            MapPin(
              id: p.id,
              label: p.title,
              latitude: p.latitude,
              longitude: p.longitude,
              highlighted: true,
            ),
          ],
        ),
        const SizedBox(height: 20),
        const MobileSectionHeader(
          title: 'Location decision guide',
          subtitle: 'Match, score and surroundings.',
        ),
        const SizedBox(height: 12),
        if (evidenceAsync.isLoading || (explanationAsync?.isLoading ?? false))
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 20),
            child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
          )
        else
          FutureBuilder<PropertyInsightsModel?>(
            future: _insightsFuture,
            builder: (context, snapshot) {
              return EntrepreneurLocationTabs(
                property: p,
                insights: snapshot.data,
                evidence: evidenceAsync.value,
                analysis: analysis,
                explanation: explanationAsync?.value,
                appliedFilters: _appliedFilters,
                businessType: widget.businessType,
              );
            },
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final appState = ref.watch(appNotifierProvider);
    final model = ref.watch(entrepreneurNotifierProvider);
    // Keeps the measured-surroundings block current while the backend is still
    // working through this property's categories. Idempotent, so it is safe to
    // call from build.
    _syncAnalysisPolling(model.analysis);
    return Scaffold(
      backgroundColor: widget.agentView
          ? const Color(0xFFF7F9FC)
          : SitewiseColors.surface,
      appBar: widget.agentView
          ? _modernAgentHeader()
          : AppBar(
              backgroundColor: SitewiseColors.surface,
              foregroundColor: SitewiseColors.ink,
              surfaceTintColor: Colors.transparent,
              elevation: 0,
              scrolledUnderElevation: 0,
              leading: const BackButton(),
              automaticallyImplyLeading: false,
              centerTitle: false,
              toolbarHeight: 78,
              titleSpacing: 0,
              title: const Padding(
                padding: EdgeInsets.only(right: 16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(
                      'Property details',
                      style: TextStyle(
                        fontFamily: kFontFamily,
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                        color: SitewiseColors.ink,
                      ),
                    ),
                    SizedBox(height: 3),
                    Text(
                      'View property information and location insights.',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 13,
                        color: SitewiseColors.muted,
                      ),
                    ),
                  ],
                ),
              ),
            ),
      body: SafeArea(
        top: false,
        child: FutureBuilder<_PropertyRecord?>(
          future: _propertyFuture,
          builder: (context, snap) {
            if (snap.connectionState != ConnectionState.done) {
              return const MobilePropertyListSkeleton(
                padding: EdgeInsets.all(16),
              );
            }
            if (snap.hasError) {
              return Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        readableFailure(
                          snap.error!,
                          fallback:
                              'We could not load this property. Please try again.',
                        ),
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 15,
                          color: SitewiseColors.muted,
                        ),
                      ),
                      const SizedBox(height: 14),
                      SitewiseSecondaryButton(
                        label: 'Try again',
                        icon: Icons.refresh_rounded,
                        onPressed: _reload,
                      ),
                    ],
                  ),
                ),
              );
            }
            final record = snap.data;
            if (record == null) {
              return const Center(
                child: Text('This property is no longer available.'),
              );
            }
            final p = record.property;
            final saved = appState.saved.contains(p.id);
            return Column(
              children: [
                Expanded(
                  child: RefreshIndicator(
                    color: SitewiseColors.action,
                    onRefresh: () async {
                      _reload();
                    },
                    child: ListView(
                      padding: widget.agentView
                          ? const EdgeInsets.fromLTRB(20, 12, 20, 28)
                          : const EdgeInsets.fromLTRB(16, 8, 16, 24),
                      physics: const AlwaysScrollableScrollPhysics(),
                      children: [
                        _heroWithPanorama(p, record.photos, saved),
                        SizedBox(height: widget.agentView ? 24 : 16),
                        _identity(p),
                        if (widget.agentView) ...[
                          const SizedBox(height: 24),
                          _agentWorkflowBanner(),
                        ],
                        SizedBox(height: widget.agentView ? 24 : 18),
                        _keyFacts(p),
                        SizedBox(height: widget.agentView ? 24 : 16),
                        // Entrepreneur-only web-aligned presentation. Agent
                        // and Owner previews keep their existing Basic/Extra
                        // layout and workflow actions unchanged.
                        if (!widget.agentView && !widget.ownerPreview) ...[
                          _entrepreneurListingDetails(p),
                          const SizedBox(height: 16),
                          _entrepreneurLocationGuide(p, model),
                          const SizedBox(height: 16),
                          _entrepreneurMethodology(),
                        ] else ...[
                          // The Extra tab carries public Location Intelligence.
                          // Before approval AND publication an Agent sees Basic
                          // information only — the control is not rendered at all,
                          // not rendered disabled.
                          if (_showExtraTab) ...[
                            _referenceTabs(),
                            const SizedBox(height: 14),
                          ],
                          if (_referenceDetailTab == 0 || !_showExtraTab)
                            _referenceBasic(p)
                          else ...[
                            const MobileSectionHeader(
                              title: 'Location insights',
                              subtitle: 'What surrounds this property.',
                            ),
                            const SizedBox(height: 12),
                            _insights(p, model),
                            if (widget.agentView) ...[
                              // An assigned Agent may VIEW existing authorized
                              // panorama evidence even on a read-only property.
                              // The provider viewer re-checks authorization;
                              // no capture callback is supplied, so viewing
                              // cannot become recapture or editing.
                              if (_agentListing?.hasViewablePanoramaEvidence ??
                                  false) ...[
                                const SizedBox(height: 16),
                                ProviderPanoramaTourSection(
                                  propertyId: int.tryParse(p.id) ?? 0,
                                  readOnly: true,
                                  onStartCapture: null,
                                  beforeSync: null,
                                  onSynced: null,
                                ),
                              ],
                            ] else if (p.hasTour) ...[
                              const SizedBox(height: 16),
                              SitewiseSecondaryButton(
                                label: 'View 360° tour',
                                icon: Icons.threesixty_rounded,
                                onPressed: () => _open(
                                  '/entrepreneur/tour',
                                  arguments: p.id,
                                ),
                              ),
                            ],
                            if (!widget.agentView && !widget.ownerPreview) ...[
                              const SizedBox(height: 16),
                              const M3Banner(
                                text:
                                    'Evaluate this property for your own business. '
                                    'Survey and location analysis are linked separately when available.',
                              ),
                              const SizedBox(height: 16),
                              _actions(p, saved),
                            ],
                          ],
                        ],
                      ],
                    ),
                  ),
                ),
                if (widget.agentView) ...[
                  if (_agentFooterVisible) _agentFooter(p),
                ] else if (!widget.ownerPreview)
                  _referenceFooter(p, saved),
              ],
            );
          },
        ),
      ),
    );
  }

  // SITEWISE_AGENT_DETAIL_MODERN_V1
  // WHITE floating header: the previous #111318 pill was the black header
  // visible on Property Details. Only its colour changed; geometry and safe
  // area stay the same so no layout shift is introduced.
  static const _agentNav = Color(0xFFFFFFFF);
  static const _agentBlue = Color(0xFF1D4ED8);
  static const _agentLine = Color(0xFFF1F5F9);

  PreferredSizeWidget _modernAgentHeader() => PreferredSize(
    preferredSize: const Size.fromHeight(76),
    child: SafeArea(
      bottom: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 8, 20, 8),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: Material(
              color: _agentNav,
              // Material asserts that `shape` and `borderRadius` are not both
              // supplied: they are two ways of describing the same clip, and
              // accepting both left the effective border ambiguous. Keep the
              // ShapeBorder — it carries the identical pill radius AND the
              // border side — so the white header, its outline and geometry
              // stay exactly as designed.
              shape: const RoundedRectangleBorder(
                borderRadius: BorderRadius.all(Radius.circular(9999)),
                side: BorderSide(color: Color(0xFFE2E8F0)),
              ),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
                child: Row(
                  children: [
                    const BackButton(color: SitewiseColors.action),
                    const SizedBox(width: 4),
                    Expanded(
                      child: Text(
                        'Property Details',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontFamily: kFontFamily,
                          fontSize: 18,
                          fontWeight: FontWeight.w700,
                          color: SitewiseM3.ink,
                        ),
                      ),
                    ),
                    const Padding(
                      padding: EdgeInsets.only(right: 12),
                      child: Icon(
                        Icons.home_work_outlined,
                        color: SitewiseColors.action,
                        size: 21,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );

  BoxDecoration _modernAgentCard() => BoxDecoration(
    color: Colors.white,
    borderRadius: BorderRadius.circular(14),
    border: Border.all(color: _agentLine),
    boxShadow: const [
      BoxShadow(color: Color(0x080F172A), blurRadius: 10, offset: Offset(0, 2)),
    ],
  );

  bool get _agentFooterVisible {
    final workflow = _agentWorkflow;
    if (workflow == null) return false;
    // Do not navigate back to this same details route via a status button.
    // Preserve distinct inspection evidence / feedback actions.
    return workflow.route == '/provider/inspection' &&
        (!workflow.lifecycle.awaitingAnotherRole ||
            workflow.lifecycle == AgentLifecycle.pendingReview) &&
        workflow.lifecycle != AgentLifecycle.declined &&
        !workflow.lifecycle.isApproved &&
        workflow.action != AgentAction.none;
  }

  Widget _referenceTabs() => Container(
    padding: const EdgeInsets.all(3),
    decoration: BoxDecoration(
      color: widget.agentView ? _agentNav : null,
      border: Border.all(
        color: widget.agentView ? _agentNav : SitewiseColors.border,
      ),
      borderRadius: BorderRadius.circular(widget.agentView ? 9999 : 26),
    ),
    child: Row(
      children: [
        for (var index = 0; index < 2; index++)
          Expanded(
            child: Semantics(
              button: true,
              selected: _referenceDetailTab == index,
              child: Material(
                color: _referenceDetailTab == index
                    ? (widget.agentView
                          ? const Color(0xFF334155)
                          : SitewiseColors.action)
                    : Colors.transparent,
                borderRadius: BorderRadius.circular(24),
                child: InkWell(
                  borderRadius: BorderRadius.circular(24),
                  onTap: () => setState(() => _referenceDetailTab = index),
                  child: SizedBox(
                    height: 48,
                    child: Center(
                      child: Text(
                        index == 0 ? 'Basic' : 'Extra',
                        style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w700,
                          color: _referenceDetailTab == index
                              ? Colors.white
                              : (widget.agentView
                                    ? const Color(0xFFCBD5E1)
                                    : SitewiseColors.ink),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
      ],
    ),
  );

  Widget _referenceBasic(CommercialProperty p) => Container(
    padding: const EdgeInsets.all(16),
    decoration: widget.agentView
        ? _modernAgentCard()
        : BoxDecoration(
            border: Border.all(color: SitewiseColors.border),
            borderRadius: BorderRadius.circular(16),
            color: SitewiseColors.surface,
          ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Row(
          children: [
            Icon(Icons.info_outline, color: SitewiseColors.action, size: 22),
            SizedBox(width: 10),
            Expanded(
              child: Text(
                'Basic details',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w800,
                  color: SitewiseColors.ink,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        _referenceDetailRow(
          'Monthly rental',
          p.rentalRm > 0 ? _referenceRent(p) : 'Not listed',
        ),
        _referenceDetailRow(
          'Floor area',
          p.sizeSqft > 0
              ? '${_referenceNumber(p.sizeSqft)} sq ft'
              : 'Not listed',
        ),
        _referenceDetailRow(
          'Rental efficiency',
          p.rentalRm > 0 && p.sizeSqft > 0
              ? 'RM${p.rentalPerSqft.toStringAsFixed(2)} / sq ft'
              : 'Not computable',
        ),
        _referenceDetailRow('Property type', p.propertyType),
        if (widget.agentView &&
            (p.description?.trim().isNotEmpty ?? false)) ...[
          const SizedBox(height: 16),
          const Text(
            'Description',
            style: TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: SitewiseColors.ink,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            p.description!.trim(),
            style: const TextStyle(
              fontSize: 14,
              height: 1.5,
              color: SitewiseColors.muted,
            ),
          ),
        ],
      ],
    ),
  );

  Widget _referenceDetailRow(String label, String value) => Column(
    children: [
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: Text(
                label,
                style: const TextStyle(
                  fontSize: 14,
                  color: SitewiseColors.muted,
                ),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Text(
                value,
                textAlign: TextAlign.end,
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w600,
                  color: SitewiseColors.ink,
                ),
              ),
            ),
          ],
        ),
      ),
      const Divider(height: 1, color: SitewiseColors.border),
    ],
  );

  Widget _referenceFooter(CommercialProperty p, bool saved) => Container(
    padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
    decoration: const BoxDecoration(
      color: SitewiseColors.surface,
      border: Border(top: BorderSide(color: SitewiseColors.border)),
    ),
    child: Row(
      children: [
        Expanded(
          flex: 2,
          child: OutlinedButton.icon(
            style: OutlinedButton.styleFrom(
              minimumSize: const Size(0, 52),
              foregroundColor: SitewiseColors.action,
              side: const BorderSide(color: SitewiseColors.action),
              shape: const StadiumBorder(),
              padding: const EdgeInsets.symmetric(horizontal: 8),
            ),
            onPressed: () => _toggleSaved(p.id, !saved),
            icon: Icon(
              saved ? Icons.bookmark_rounded : Icons.bookmark_border_rounded,
              size: 21,
            ),
            label: Text(
              saved ? 'Saved' : 'Save',
              style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          flex: 3,
          child: FilledButton.icon(
            style: FilledButton.styleFrom(
              minimumSize: const Size(0, 52),
              backgroundColor: SitewiseColors.action,
              foregroundColor: Colors.white,
              shape: const StadiumBorder(),
              padding: const EdgeInsets.symmetric(horizontal: 8),
            ),
            // Keep the existing assessment route. It owns the questionnaire / draft selection.
            onPressed: () => _open(AppRoutes.assessmentHome),
            icon: const Icon(Icons.bar_chart_rounded, size: 21),
            label: const Text(
              'Assess location',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
            ),
          ),
        ),
      ],
    ),
  );

  /// The Agent's current lifecycle, stated once on the property record.
  ///
  /// Before this existed the page showed a catalogue-style verification chip
  /// and a generic inspection button, so an Agent could not tell an accepted
  /// assignment from a submitted one. The wording and colour come from the
  /// shared classifier, so this banner can never disagree with the card on
  /// Assigned Properties.
  Widget _agentWorkflowBanner() {
    final workflow = _agentWorkflow;
    if (workflow == null) {
      return Container(
        width: double.infinity,
        padding: const EdgeInsets.all(24),
        decoration: _modernAgentCard(),
        child: const Text(
          'Workflow status unavailable for this property.',
          style: TextStyle(fontSize: 13, color: SitewiseColors.muted),
        ),
      );
    }
    final listing = _agentListing!;
    final reason = (listing.correctionNote ?? listing.rejectionReason ?? '')
        .trim();
    // One concise read-only indicator for the state that blocks editing. The
    // lifecycle label and explanation above are the status; this is not a
    // second status badge.
    final readOnly =
        workflow.lifecycle.awaitingOwnerEvidence && listing.isOwnerCreated;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(24),
      decoration: _modernAgentCard(),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: agentLifecycleWash(workflow.lifecycle),
                  shape: BoxShape.circle,
                ),
                child: Icon(
                  agentLifecycleIcon(workflow.lifecycle),
                  size: 20,
                  color: agentLifecycleColor(workflow.lifecycle),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  workflow.displayLabel,
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: agentLifecycleColor(workflow.lifecycle),
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            workflow.lifecycle.detail,
            style: const TextStyle(
              fontSize: 13,
              height: 1.45,
              color: SitewiseColors.muted,
            ),
          ),
          if (readOnly) ...[
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
                decoration: BoxDecoration(
                  color: SitewiseColors.surface,
                  borderRadius: BorderRadius.circular(SitewiseM3.radiusPill),
                  border: Border.all(color: SitewiseColors.border),
                ),
                child: const Text(
                  'Read-only · awaiting Owner evidence',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w700,
                    color: SitewiseColors.muted,
                  ),
                ),
              ),
            ),
          ],
          if (reason.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text(
              reason,
              style: const TextStyle(
                fontSize: 13,
                height: 1.45,
                fontWeight: FontWeight.w600,
                color: SitewiseColors.ink,
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// The Agent footer — one action, chosen by the actual lifecycle.
  ///
  /// The previous implementation always offered "Open property inspection",
  /// which is wrong for a pending request, a submitted inspection, a
  /// correction, a decline and an approved listing. Terminal and protected
  /// records get no active inspection action at all.
  Widget _agentFooter(CommercialProperty p) {
    final workflow = _agentWorkflow;
    // Owner evidence is outstanding on an Owner-created property: remove the
    // ENTIRE bottom action container. Not a disabled button, not a spacer — the
    // read-only property information above already says why. The Agent can
    // still leave normally through the app bar.
    if (workflow != null &&
        workflow.lifecycle.awaitingOwnerEvidence &&
        (_agentListing?.isOwnerCreated ?? false)) {
      return const SizedBox.shrink();
    }
    final action = workflow?.action ?? AgentAction.none;
    final blocked =
        workflow == null ||
        action == AgentAction.none ||
        action == AgentAction.viewProperty ||
        action == AgentAction.viewListing;
    final label = workflow == null
        ? 'Workflow status unavailable'
        : action == AgentAction.viewListing
        ? 'Approved · read-only details'
        : action == AgentAction.viewProgress
        ? 'View Inspection'
        : action.label;
    return Container(
      padding: const EdgeInsets.fromLTRB(20, 10, 20, 16),
      child: SizedBox(
        width: double.infinity,
        child: FilledButton.icon(
          style: FilledButton.styleFrom(
            minimumSize: const Size(0, 56),
            backgroundColor: _agentBlue,
            elevation: 1,
            foregroundColor: Colors.white,
            shape: const StadiumBorder(),
          ),
          onPressed: blocked
              ? null
              : () => _open(workflow.route, arguments: p.id),
          icon: Icon(
            workflow == null
                ? Icons.help_outline_rounded
                : agentLifecycleIcon(workflow.lifecycle),
          ),
          label: Text(
            label,
            maxLines: 2,
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700),
          ),
        ),
      ),
    );
  }

  /// Media block over the house gallery: every photograph the record returned,
  /// primary first, with the fullscreen viewer behind the counter and the
  /// saved toggle on top.
  ///
  /// [panoramaUrl] only ever arrives as the backend's `ready` panorama, so the
  /// chip is the single 360° entry and it always routes to the spherical
  /// viewer — the gallery never paints an equirectangular frame as a flat
  /// photo. A listing with no panorama gets no chip rather than a dead
  /// control, and the owner-captured device tour keeps its own button below,
  /// because that is a different record read from device storage.
  Widget _hero(
    CommercialProperty p,
    List<String> photos,
    bool saved,
    String? panoramaUrl,
  ) => MobilePropertyGallery(
    property: p,
    urls: photos,
    borderRadius: BorderRadius.circular(14),
    aspectRatio: 1.9,
    detailControls: true,
    tourAction: panoramaUrl == null
        ? null
        : _PanoramaChip(
            label: p.title,
            onTap: () => _open(
              '/entrepreneur/panorama',
              arguments: {'url': panoramaUrl, 'title': p.title},
            ),
          ),
  );

  /// The hero waits only on the dedicated published-panorama read. Location
  /// Insights remains a separate request for the score card; using the legacy
  /// insights panorama here hid valid published tours for numeric listings.
  Widget _heroWithPanorama(
    CommercialProperty p,
    List<String> photos,
    bool saved,
  ) => FutureBuilder<String?>(
    future: _publishedPanoramaFuture,
    builder: (context, snap) => _hero(
      p,
      photos,
      saved,
      snap.connectionState == ConnectionState.done ? snap.data : null,
    ),
  );

  String _referenceNumber(num value) {
    final raw = value.toStringAsFixed(value == value.roundToDouble() ? 0 : 2);
    final parts = raw.split('.');
    final whole = parts.first.replaceAllMapped(
      RegExp(r'\B(?=(\d{3})+(?!\d))'),
      (_) => ',',
    );
    return parts.length == 1 ? whole : '$whole.${parts.last}';
  }

  /// F&B permission as the recorded data supports it — never as a guess.
  ///
  /// `landlordFnbPermission` is the owner-declared contractual answer and wins
  /// whenever the operational listing records it. Otherwise the listing's own
  /// suitability flag answers the question. Only when neither is recorded does
  /// this return "Unknown", which is the same tri-state the web detail page
  /// shows, so the two apps cannot disagree about one property.
  String _fnbApproval(CommercialProperty p) {
    final permission = p.landlordFnbPermission?.trim() ?? '';
    if (permission.isNotEmpty) return permission;
    final suitable = p.isFnbSuitable;
    if (suitable == null) return 'Unknown';
    return suitable ? 'Permitted' : 'Not permitted';
  }

  String _referenceRent(CommercialProperty p) {
    final low = 'RM ${_referenceNumber(p.rentalRm)}';
    if (!p.hasRentalRange) return low;
    return '$low – RM ${_referenceNumber(p.rentalMaxRm)}';
  }

  String _referenceAddress(CommercialProperty p) {
    final parts = <String>[];
    final seen = <String>{};
    for (final raw in [p.address, p.postcode, p.city, p.state]) {
      for (final item in raw.split(',')) {
        final value = item.trim();
        if (value.isEmpty || !seen.add(value.toLowerCase())) continue;
        parts.add(value);
      }
    }
    return parts.isEmpty ? 'Address not provided' : parts.join(', ');
  }

  Widget _identity(CommercialProperty p) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Text(
        p.title,
        style: TextStyle(
          fontFamily: kFontFamily,
          fontSize: widget.agentView ? 28 : 24,
          fontWeight: FontWeight.w800,
          color: SitewiseColors.ink,
          height: 1.18,
          letterSpacing: -.4,
        ),
      ),
      const SizedBox(height: 8),
      Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(
            Icons.place_outlined,
            size: 20,
            color: SitewiseColors.action,
          ),
          const SizedBox(width: 7),
          Expanded(
            child: Text(
              _referenceAddress(p),
              style: const TextStyle(
                fontSize: 15,
                height: 1.4,
                color: SitewiseColors.muted,
              ),
            ),
          ),
        ],
      ),
      const SizedBox(height: 16),
      LayoutBuilder(
        builder: (context, constraints) {
          final price = Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                p.rentalRm > 0 ? _referenceRent(p) : 'Rent on request',
                style: const TextStyle(
                  fontSize: 25,
                  fontWeight: FontWeight.w800,
                  color: SitewiseColors.action,
                  height: 1.1,
                ),
              ),
              if (p.rentalRm > 0)
                const Text(
                  '/ month',
                  style: TextStyle(fontSize: 14, color: SitewiseColors.muted),
                ),
            ],
          );
          if (widget.agentView && !_showExtraTab) return price;
          final score = _referenceScore(p);
          if (constraints.maxWidth < 340 ||
              MediaQuery.textScalerOf(context).scale(14) > 18) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [price, const SizedBox(height: 12), score],
            );
          }
          return Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(child: price),
              Container(
                width: 1,
                height: 48,
                color: SitewiseColors.border,
                margin: const EdgeInsets.symmetric(horizontal: 12),
              ),
              Expanded(flex: 1, child: score),
            ],
          );
        },
      ),
    ],
  );

  Widget _referenceScore(CommercialProperty p) {
    if (!p.hasSuitabilityScore) {
      return const Text(
        'Suitability not scored yet',
        style: TextStyle(fontSize: 14, color: SitewiseColors.muted),
      );
    }
    final score = p.suitabilityScore;
    final color = suitabilityColor(score);
    return Row(
      children: [
        Semantics(
          label: 'Suitability ${score.toStringAsFixed(0)} out of 100',
          child: SizedBox(
            width: 46,
            height: 46,
            child: Stack(
              alignment: Alignment.center,
              children: [
                SizedBox.expand(
                  child: CircularProgressIndicator(
                    value: (score / 100).clamp(0.0, 1.0).toDouble(),
                    strokeWidth: 4,
                    backgroundColor: SitewiseColors.border,
                    valueColor: AlwaysStoppedAnimation<Color>(color),
                  ),
                ),
                Text(
                  score.toStringAsFixed(0),
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: color,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(width: 9),
        const Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Suitability',
                style: TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w800,
                  color: SitewiseColors.ink,
                ),
              ),
              Text(
                'Location suitability for your business.',
                style: TextStyle(
                  fontSize: 12,
                  height: 1.25,
                  color: SitewiseColors.muted,
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _modernAgentFacts(CommercialProperty p) => LayoutBuilder(
    builder: (context, constraints) {
      final twoColumns =
          constraints.maxWidth >= 220 &&
          MediaQuery.textScalerOf(context).scale(15) <= 19;
      final width = twoColumns
          ? (constraints.maxWidth - 20) / 2
          : constraints.maxWidth;
      final facts = <Widget>[
        _Fact(
          label: 'Floor area',
          value: p.sizeSqft > 0
              ? '${_referenceNumber(p.sizeSqft)} sq ft'
              : 'Not listed',
        ),
        _Fact(label: 'Unit type', value: p.propertyType),
        _Fact(label: 'F&B approval', value: _fnbApproval(p)),
        _Fact(
          label: 'Rental efficiency',
          value: p.rentalRm > 0 && p.sizeSqft > 0
              ? 'RM${p.rentalPerSqft.toStringAsFixed(2)} / sq ft'
              : 'Not computable',
        ),
        _tourFact(p),
      ];
      return Wrap(
        spacing: 20,
        runSpacing: 24,
        children: [
          for (final fact in facts) SizedBox(width: width, child: fact),
        ],
      );
    },
  );

  Widget _keyFacts(CommercialProperty p) => Container(
    padding: EdgeInsets.all(widget.agentView ? 24 : 16),
    decoration: widget.agentView
        ? _modernAgentCard()
        : BoxDecoration(
            color: SitewiseColors.surface,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: SitewiseColors.border),
          ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Row(
          children: [
            Icon(
              Icons.apartment_outlined,
              color: SitewiseColors.action,
              size: 22,
            ),
            SizedBox(width: 10),
            Expanded(
              child: Text(
                'Property information',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w800,
                  color: SitewiseColors.ink,
                ),
              ),
            ),
          ],
        ),
        if (widget.agentView) ...[
          const SizedBox(height: 20),
          _modernAgentFacts(p),
        ] else ...[
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(
                child: _Fact(
                  label: 'Floor area',
                  value: p.sizeSqft > 0
                      ? '${_referenceNumber(p.sizeSqft)} sq ft'
                      : 'Not listed',
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _Fact(label: 'Unit type', value: p.propertyType),
              ),
              const SizedBox(width: 12),
              // The owner-declared contractual answer wins when the listing
              // records it; otherwise the listing's own suitability flag is
              // used. Only when NEITHER is recorded is "Unknown" the honest
              // answer. This previously printed a hardcoded "Unknown" for every
              // property, so a recorded permission could never appear.
              Expanded(
                child: _Fact(label: 'F&B approval', value: _fnbApproval(p)),
              ),
            ],
          ),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(
                child: _Fact(
                  label: 'Rental efficiency',
                  // Dividing a placeholder 0 rent or 0 size would print
                  // "RM 0.00 / sq ft" — the honest marker is "Not computable".
                  value: p.rentalRm > 0 && p.sizeSqft > 0
                      ? 'RM${p.rentalPerSqft.toStringAsFixed(2)} / sq ft'
                      : 'Not computable',
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _Fact(
                  label: 'Verification',
                  // The lifecycle the backend recorded, not a boolean. Printing
                  // "Unverified" for every non-approved state collapsed draft,
                  // pending review and rejected into one word and contradicted
                  // the listing's actual status.
                  value: p.verification.label,
                ),
              ),
              const SizedBox(width: 12),
              // The same promise as the 360° chip on the media above, so the
              // same evidence: a stitched research panorama and a
              // device-captured tour are two sources of one 360° view, and
              // reading `hasTour` alone printed "Not yet" while the chip
              // below it opened a working viewer.
              Expanded(child: _tourFact(p)),
            ],
          ),
        ],
        if (p.requirements.isNotEmpty) ...[
          const Divider(height: 26),
          const Text(
            'Meets your requirements',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              color: SitewiseColors.muted,
            ),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [for (final r in p.requirements) _Tag(r, positive: true)],
          ),
        ],
        if (p.customerTags.isNotEmpty) ...[
          const SizedBox(height: 12),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [for (final t in p.customerTags) _Tag(t)],
          ),
        ],
        const SizedBox(height: 12),
        Text(
          AppConfig.usesDemoData
              ? 'Floor area and price are sample data in this build and '
                    'require verification.'
              : 'Floor area and price are provided per listing and require '
                    'verification.',
          style: const TextStyle(
            fontFamily: kFontFamily,
            fontSize: 10.5,
            height: 1.5,
            color: SitewiseColors.muted,
          ),
        ),
      ],
    ),
  );

  Widget _insights(CommercialProperty p, EntrepreneurState model) {
    // The state owner keeps the last analysis it loaded. If the user opened a
    // different property, that analysis belongs to the OTHER listing — showing
    // it here would attribute one unit's research figures to another.
    final a = model.analysisPropertyId == p.id ? model.analysis : null;
    final error = model.analysisPropertyId == p.id ? model.analysisError : null;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: SitewiseColors.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: SitewiseColors.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (p.hasCoordinates)
            SitewiseMapPanel(
              height: 190,
              pins: [
                MapPin(
                  id: p.id,
                  label: p.title,
                  latitude: p.latitude,
                  longitude: p.longitude,
                  highlighted: true,
                ),
              ],
            )
          else
            const Text(
              'A confirmed map location is not available.',
              style: TextStyle(fontSize: 13, color: SitewiseColors.muted),
            ),
          const SizedBox(height: 16),
          FutureBuilder<PropertyInsightsModel?>(
            future: _insightsFuture,
            builder: (context, snapshot) {
              if (snapshot.connectionState != ConnectionState.done) {
                return const Padding(
                  padding: EdgeInsets.symmetric(vertical: 12),
                  child: MobileSkeletonBox(height: 14, width: 180),
                );
              }
              final insights = snapshot.data;
              // A scored property always uses the model's own explanation. The
              // assessment block below is a DIFFERENT scoring system, so it is
              // only shown when Location Fit itself is unavailable — the two
              // are never blended into one number.
              if (insights != null) {
                return MobileInsightsPanel(insights: insights);
              }
              return _assessmentBlock(p, model, a, error);
            },
          ),
          // Measured surroundings, rendered once for BOTH paths.
          //
          // These are calculations, not model output: they stay visible when
          // the model scores the property and when it declines to, which is
          // why the block is not nested inside either branch. It is the same
          // exhaustive 64-row list the web property page renders, so the two
          // clients never disagree about what was measured.
          if (a != null && a.hasMeasurementReport) ...[
            const SizedBox(height: 18),
            SitewiseLocationMeasurements(analysis: a),
          ],
        ],
      ),
    );
  }

  /// 360° fact cell. It reads the dedicated published-panorama endpoint, not
  /// Location Insights: insights uses the legacy subject-link/virtual_tour
  /// chain and must remain independent of media availability.
  Widget _tourFact(CommercialProperty p) => FutureBuilder<String?>(
    future: _publishedPanoramaFuture,
    builder: (context, snap) =>
        _Fact(label: '360° view', value: _tourState(p, snap)),
  );

  String _tourState(CommercialProperty p, AsyncSnapshot<String?> snap) {
    if (snap.connectionState != ConnectionState.done) return 'Checking…';
    if (p.hasTour || snap.data != null) return 'Available';
    return 'Not yet';
  }

  /// Fallback when the insights endpoint returns nothing.
  ///
  /// This is the assessment-derived block that predates the Location Fit
  /// index. It is kept so a listing without a verified model link still shows
  /// what the system knows, but it is never mixed with the model's score.
  Widget _assessmentBlock(
    CommercialProperty p,
    EntrepreneurState model,
    LocationAnalysis? a,
    String? error,
  ) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (model.analysisLoading && a == null)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 12),
            child: MobileSkeletonBox(height: 14, width: 180),
          )
        else if (a != null) ...[
          if (a.hasMeasuredScore)
            SitewiseEvidenceScore(score: a.measuredScore!)
          else
            const Text(
              'Location score not measured — no value is inferred.',
              style: TextStyle(fontSize: 12.5, color: SitewiseColors.muted),
            ),
          const Divider(height: 26),
          Text(
            a.demandSummary,
            style: const TextStyle(
              fontSize: 12.5,
              height: 1.5,
              color: SitewiseColors.muted,
            ),
          ),
          const Divider(height: 26),
          const Text(
            'Why this location scores this way',
            style: TextStyle(
              fontSize: 12.5,
              fontWeight: FontWeight.w800,
              color: SitewiseColors.ink,
            ),
          ),
          const SizedBox(height: 4),
          for (final f in a.factors) SitewiseFactorRow(factor: f),
        ] else if (error != null)
          // A failed analysis read is a failure, not "no analysis exists":
          // say so and offer the real retry.
          Row(
            children: [
              Expanded(
                child: Text(
                  error,
                  style: const TextStyle(
                    fontSize: 12,
                    height: 1.4,
                    color: SitewiseColors.danger,
                  ),
                ),
              ),
              TextButton(
                onPressed: () => ref
                    .read(entrepreneurNotifierProvider.notifier)
                    .loadAnalysis(p.id),
                child: const Text('Retry', style: TextStyle(fontSize: 12)),
              ),
            ],
          )
        else
          const Text(
            'Location analysis is unavailable for this property.',
            style: TextStyle(fontSize: 12.5, color: SitewiseColors.muted),
          ),
      ],
    );
  }

  /// Compare entry point from Property Details.
  ///
  /// * already selected → Compare opens and the property stays selected;
  /// * not selected with room → it is added first, then Compare opens;
  /// * shortlist full → an understandable message, nothing changes.
  void _compareAction(String id) {
    final app = ref.read(appNotifierProvider.notifier);
    if (app.compared.contains(id)) {
      _open('/entrepreneur/compare');
      return;
    }
    if (!app.addCompared(id)) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'You can compare up to three properties. Remove one from the '
            'comparison first.',
          ),
        ),
      );
      return;
    }
    _open('/entrepreneur/compare');
  }

  Widget _actions(CommercialProperty p, bool saved) {
    // Watched (not read once): adding/removing here repaints this button too.
    final compared = ref
        .watch(appNotifierProvider.select((app) => app.compared))
        .contains(p.id);
    return Column(
      children: [
        // Opening Compare NEVER removes the selection. Already selected →
        // open directly; not selected → add then open; a full shortlist is
        // explained instead of silently doing nothing.
        SitewiseSecondaryButton(
          label: compared ? 'Open comparison ✓' : 'Add to compare',
          icon: Icons.compare_arrows,
          onPressed: () => _compareAction(p.id),
        ),
      ],
    );
  }
}

/// The 360° overlay on the media block, matching the chip the ranked cards
/// supply to the same gallery.
///
/// Private to this page for the same reason `_IconToggle` and `_RankBadge` are
/// private to theirs: it is four lines of chrome whose meaning is fixed by the
/// backend's `ready` panorama state, not a component with independent
/// callers. Only the verified URL gets one; a pending or failed stitching job
/// must not offer a view that cannot paint.
class _PanoramaChip extends StatelessWidget {
  final VoidCallback onTap;
  final String label;

  const _PanoramaChip({required this.onTap, required this.label});

  @override
  Widget build(BuildContext context) {
    return Semantics(
      button: true,
      label: 'Open 360° panorama view of $label',
      child: Material(
        color: SitewiseColors.ink.withValues(alpha: 0.82),
        borderRadius: BorderRadius.circular(999),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(999),
          child: const SizedBox(
            height: 44,
            child: Padding(
              padding: EdgeInsets.symmetric(horizontal: 14),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(Icons.threesixty_rounded, size: 19, color: Colors.white),
                  SizedBox(width: 6),
                  Text(
                    '360° View',
                    style: TextStyle(
                      color: Colors.white,
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      height: 1.1,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// One resolved listing plus the photographs the backend sent with it.
///
/// The photo set arrives differently per source — `ExplorePropertyDetail
/// .photos` for a numeric listing, `CommercialProperty.imageUrls` for a
/// catalogue row — and only the record that answered knows which. Carrying it
/// beside the entity keeps the gallery from guessing.
class _PropertyRecord {
  final CommercialProperty property;
  final List<String> photos;

  const _PropertyRecord({required this.property, required this.photos});
}

class _Fact extends StatelessWidget {
  final String label;
  final String value;
  const _Fact({required this.label, required this.value});

  IconData get _icon => switch (label) {
    'Floor area' => Icons.square_foot_rounded,
    'Unit type' => Icons.storefront_outlined,
    'F&B approval' => Icons.assignment_outlined,
    'Rental efficiency' => Icons.payments_outlined,
    'Verification' => Icons.verified_user_outlined,
    '360° view' => Icons.threesixty_rounded,
    _ => Icons.info_outline,
  };

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Icon(_icon, size: 20, color: SitewiseColors.action),
      const SizedBox(height: 6),
      Text(
        label,
        style: const TextStyle(fontSize: 13, color: SitewiseColors.muted),
      ),
      const SizedBox(height: 4),
      Text(
        value,
        style: const TextStyle(
          fontSize: 15,
          fontWeight: FontWeight.w700,
          color: SitewiseColors.ink,
          height: 1.3,
        ),
      ),
    ],
  );
}

class _Tag extends StatelessWidget {
  final String label;
  final bool positive;

  const _Tag(this.label, {this.positive = false});

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
    decoration: BoxDecoration(
      color: positive ? const Color(0xFFD3F8DF) : SitewiseColors.geoWash,
      borderRadius: BorderRadius.circular(999),
    ),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        if (positive) ...[
          const Icon(
            Icons.check_rounded,
            size: 12,
            color: SitewiseColors.success,
          ),
          const SizedBox(width: 4),
        ],
        Flexible(
          child: Text(
            label,
            softWrap: true,
            style: TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: positive ? SitewiseColors.success : SitewiseColors.accent,
            ),
          ),
        ),
      ],
    ),
  );
}
