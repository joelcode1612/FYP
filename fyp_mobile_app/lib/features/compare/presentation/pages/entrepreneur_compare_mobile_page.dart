import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/shared/presentation/layouts/entrepreneur_tab_scope.dart';
import 'package:fyp/shared/presentation/layouts/mobile_app_shell.dart';
import 'package:fyp/shared/presentation/components/mobile_property_image.dart';
import 'package:fyp/shared/presentation/components/mobile_section_header.dart';
import 'package:fyp/shared/presentation/components/mobile_skeleton.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_empty_state.dart';

/// Mobile Compare: direct differences between up to three selected properties.
///
/// The data comes from the SAME batch comparison endpoint as the web page.
/// This screen owns no filtering, ranking or scoring logic; missing values are
/// rendered as "Data not available" exactly as the backend reports them.
/// CP-06: plain-language captions for the measurement keys this screen shows.
/// The server caption is used when a key is not listed, so a new measurement is
/// never hidden — it just keeps the backend wording until it is reviewed.
const Map<String, String> _plainCaptions = {
  'monthly_rent_rm': 'Monthly rent',
  'size_sqft': 'Floor area (sq ft)',
  'rent_per_sqft': 'Rent per sq ft',
  'floor_level_text': 'Floor level',
  'has_parking': 'Parking available',
  'nearest_transit_walk_m': 'Walk to public transport (m)',
  'bus_stops_500m_walk': 'Bus stops within 500 m',
  'walk_isochrone_area_10min_km2': 'Area reachable in a 10-minute walk (km²)',
  'parking_facilities_500m': 'Parking facilities within 500 m',
  'office_pois_500m': 'Offices within 500 m',
  'universities_count_500m': 'Universities within 500 m',
  'malls_count_500m': 'Shopping malls within 500 m',
  'population_500m': 'Residents within 500 m',
  'population_1000m': 'Residents within 1 km',
  'fnb_competitors_500m': 'F&B outlets within 500 m',
  'fnb_competitors_1000m': 'F&B outlets within 1 km',
  'cafe_count_500m': 'Cafés within 500 m',
  'restaurant_count_500m': 'Restaurants within 500 m',
  'nearest_competitor_distance_m': 'Distance to nearest competitor (m)',
};

String compareCaption(String key, String fallback) =>
    _plainCaptions[key] ?? fallback;

/// CP-06: entrepreneur-facing labels. Missing measurements are named, never
/// rendered as a zero, and the rent is always "RM n / month".
String _ringgit(num value) {
  final whole = value.round().toString();
  final buffer = StringBuffer();
  for (var i = 0; i < whole.length; i++) {
    if (i > 0 && (whole.length - i) % 3 == 0) buffer.write(',');
    buffer.write(whole[i]);
  }
  return 'RM ${buffer.toString()}';
}

String compareRentLabel(CompareProperty property) {
  final metric = property.metric('monthly_rent_rm');
  final value = metric.value?.toDouble();
  if (!metric.available || value == null) return 'Rent not available';
  return '${_ringgit(value)} / month';
}

String compareMetricLabel(String key, CompareMetric metric) {
  if (!metric.available) return 'Not available';
  if (key == 'monthly_rent_rm') {
    final value = metric.value?.toDouble();
    if (value != null) return '${_ringgit(value)} / month';
  }
  return metric.display;
}

class EntrepreneurCompareMobilePage extends ConsumerStatefulWidget {
  const EntrepreneurCompareMobilePage({super.key});

  @override
  ConsumerState<EntrepreneurCompareMobilePage> createState() =>
      _EntrepreneurCompareMobilePageState();
}

class _EntrepreneurCompareMobilePageState
    extends ConsumerState<EntrepreneurCompareMobilePage> {
  /// Signature of the selection we last sent, so an ordinary rebuild never
  /// queues a duplicate request.
  String _requestedIds = '';

  List<String> _ids() =>
      ref.read(appNotifierProvider).compared.toList();

  /// Loads the comparison for [ids] unless that exact selection was already
  /// sent. The provider's own sequence guard drops stale responses, so a slow
  /// reply for an older selection can never overwrite a newer one.
  void _requestLoad(List<String> ids) {
    final signature = ids.join('|');
    if (signature == _requestedIds) return;
    _requestedIds = signature;
    ref.read(propertyCompareProvider.notifier).load(ids);
  }

  @override
  void initState() {
    super.initState();
    // Initial load AFTER the first frame: a provider mutation inside build
    // (or initState, during widget mounting) throws "modified while building".
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _requestLoad(_ids());
    });
  }

  @override
  Widget build(BuildContext context) {
    final compared = ref.watch(
      appNotifierProvider.select((app) => app.compared),
    );
    final result = ref.watch(propertyCompareProvider);
    // Selection changes are observed, not polled in build: ref.listen fires
    // AFTER the current build completes, so mutating propertyCompareProvider
    // here can never re-enter the build phase. The signature check keeps the
    // request at most one per distinct selection.
    ref.listen(
      appNotifierProvider.select((app) => app.compared),
      (_, Set<String> next) => _requestLoad(next.toList()),
    );

    return MobileAppShell(
      // CP-01: this screen names itself in the top bar instead of showing the
      // SiteWise wordmark. Back button, notifications and the bottom dock are
      // the shell's own behaviour and are untouched.
      title: 'Compare Properties',
      brandTitle: false,
      currentRoute: '/entrepreneur/compare',
      body: RefreshIndicator(
        color: SitewiseColors.action,
        onRefresh: () async {
          await ref
              .read(propertyCompareProvider.notifier)
              .load(compared.toList(), refresh: true);
        },
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 28),
          children: [
            // CP-02: one heading only. The old section header repeated the
            // page title and pushed the cards below the fold.
            Text(
              compared.isEmpty
                  ? 'No properties selected'
                  : 'Comparing ${compared.length} properties',
              style: const TextStyle(
                fontSize: 20,
                fontWeight: FontWeight.w800,
                color: SitewiseColors.ink,
              ),
            ),
            const SizedBox(height: 4),
            const Text(
              'Swipe sideways to see every selected property. Numbers identify '
              'your selection, not a ranking.',
              style: TextStyle(
                fontSize: 13,
                height: 1.4,
                color: SitewiseColors.muted,
              ),
            ),
            const SizedBox(height: 12),
            if (compared.isEmpty)
              SitewiseEmptyState(
                icon: Icons.compare_arrows,
                title: 'Nothing to compare',
                message: 'Add two or three properties from Recommendations.',
                actionLabel: 'Browse recommendations',
                onAction: () => EntrepreneurTabScope.open(
                  context,
                  '/entrepreneur/recommendations',
                ),
              )
            else if (compared.length < 2)
              const _Notice(
                text: 'Add one more property for a side-by-side comparison.',
              )
            else if (result.error != null)
              _Notice(
                text: result.error!,
                retry: () => ref
                    .read(propertyCompareProvider.notifier)
                    .load(compared.toList(), refresh: true),
              )
            else if (result.loading && result.data == null)
              const MobilePropertyListSkeleton()
            else if (result.data case final data?)
                  _body(context, data),
          ],
        ),
      ),
    );
  }

  Widget _body(BuildContext context, PropertyCompareResult data) {
    final properties = data.properties;
    if (properties.isEmpty) {
      return _Notice(
        text: [
          'None of your selected properties could be loaded.',
          for (final id in data.unresolvedIds)
            data.reasonFor(id) ?? '$id could not be resolved.',
        ].join(' '),
        retry: () => ref.read(propertyCompareProvider.notifier).load(
              ref.read(appNotifierProvider).compared.toList(),
              refresh: true,
            ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (data.unresolvedIds.isNotEmpty) ...[
          _Notice(
            text: [
              for (final id in data.unresolvedIds)
                data.reasonFor(id) ??
                    'A selected property could not be loaded and was left out.',
            ].join(' '),
          ),
          const SizedBox(height: 12),
        ],
        _selector(context, properties),
        const SizedBox(height: 22),
        _CompareHighlights(properties: properties),
        const SizedBox(height: 22),
        _CompareAtAGlance(properties: properties),
        const SizedBox(height: 12),
        const Padding(
          padding: EdgeInsets.symmetric(horizontal: 4),
          child: Text(
            'Highlighted numbers show measurable differences, not an '
            'overall ranking or a prediction of business success. '
            'Only equally available measurements are highlighted.',
            style: TextStyle(
              color: SitewiseColors.muted,
              fontSize: 13,
              height: 1.45,
            ),
          ),
        ),
        const SizedBox(height: 20),
        const SizedBox(height: 16),
        // CP-05: each category expands on its own. There is no single
        // "View full details" switch and no repeated heading for a section
        // whose content already states it.
        _ExpandableSection(
          title: 'Rental & Property Size',
          initiallyExpanded: true,
          child: _Category(
            title: 'Rental & Property Size',
            showHeader: false,
            properties: properties,
            keys: const [
              'monthly_rent_rm', 'size_sqft', 'rent_per_sqft',
              'floor_level_text', 'has_parking',
            ],
          ),
        ),
        _ExpandableSection(
          title: 'Location & Accessibility',
          child: _Category(
            title: 'Location & Accessibility',
            showHeader: false,
            properties: properties,
            keys: const [
              'nearest_transit_walk_m', 'bus_stops_500m_walk',
              'walk_isochrone_area_10min_km2', 'parking_facilities_500m',
              'office_pois_500m', 'universities_count_500m',
              'malls_count_500m',
            ],
          ),
        ),
        _ExpandableSection(
          title: 'Nearby Population',
          child: _Category(
            title: 'Nearby Population',
            showHeader: false,
            properties: properties,
            keys: const ['population_500m', 'population_1000m'],
          ),
        ),
        _ExpandableSection(
          title: 'Nearby F&B Competition',
          child: _Category(
            title: 'Nearby F&B Competition',
            showHeader: false,
            properties: properties,
            keys: const [
              'fnb_competitors_500m', 'fnb_competitors_1000m',
              'cafe_count_500m', 'restaurant_count_500m',
              'nearest_competitor_distance_m',
            ],
            hint: 'Counts are recorded F&B outlets. Fewer competitors is not '
                'evidence of stronger demand or better suitability.',
          ),
        ),
        _ExpandableSection(
          title: 'Your Business Requirements',
          child: _PreferenceFit(data: data, showHeader: false),
        ),
        _ExpandableSection(
          title: 'What to Consider',
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _Tradeoffs(tradeoffs: data.tradeoffs, showHeader: false),
              const SizedBox(height: 8),
              _KeyDifferences(data: data, showHeader: false),
            ],
          ),
        ),
        _ExpandableSection(
          title: 'Location Evaluation Details',
          child: _ResearchContext(properties: properties, showHeader: false),
        ),
        const SizedBox(height: 12),
        Center(
          child: TextButton.icon(
            onPressed: () {
              ref.read(appNotifierProvider.notifier).clearCompared();
              ref.read(propertyCompareProvider.notifier).reset();
            },
            icon: const Icon(Icons.close_rounded, size: 18),
            label: const Text('Clear comparison'),
          ),
        ),
      ],
    );
  }

  /// Keep the existing property-detail navigation, source images, and selected
  /// property order. Numeric chips identify cards, NOT recommendation ranks.
  Widget _selector(BuildContext context, List<CompareProperty> properties) =>
      SizedBox(
        height: 198,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          itemCount: properties.length,
          separatorBuilder: (_, _) => const SizedBox(width: 10),
          itemBuilder: (context, index) {
            final property = properties[index];
            return SizedBox(
              width: 184,
              child: Material(
                color: SitewiseColors.surface,
                shape: RoundedRectangleBorder(
                  side: const BorderSide(color: SitewiseColors.border),
                  borderRadius: BorderRadius.circular(16),
                ),
                clipBehavior: Clip.antiAlias,
                child: InkWell(
                  onTap: () => Navigator.of(context).pushNamed(
                    '/entrepreneur/property-detail',
                    arguments: property.id,
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Stack(
                        children: [
                          MobilePropertyImage(
                            property: CommercialProperty(
                              id: property.id,
                              title: property.title,
                              address: property.address,
                              city: property.city,
                              state: property.state,
                              postcode: property.postcode,
                              rentalRm: property.metric('monthly_rent_rm').value
                                      ?.toDouble() ?? 0,
                              sizeSqft: property.metric('size_sqft').value
                                      ?.toDouble() ?? 0,
                              latitude: 0,
                              longitude: 0,
                              propertyType: property.propertyType,
                              verification: VerificationStatus.pending,
                              suitabilityScore: 0,
                              hasSuitabilityScore: false,
                              hasTour: property.panoramaAvailable,
                              ownerId: '',
                              imageUrl: property.imageUrl,
                            ),
                            height: 92,
                            width: double.infinity,
                            borderRadius: BorderRadius.zero,
                          ),
                          Positioned(
                            top: 8,
                            left: 8,
                            child: CircleAvatar(
                              radius: 17,
                              backgroundColor: SitewiseColors.action,
                              child: Text('${index + 1}',
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontWeight: FontWeight.w700,
                                    fontSize: 15,
                                  )),
                            ),
                          ),
                        ],
                      ),
                      Padding(
                        padding: const EdgeInsets.fromLTRB(12, 8, 10, 6),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(property.title,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  color: SitewiseColors.ink,
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                )),
                            const SizedBox(height: 6),
                            _CompareCardMetric(
                              icon: Icons.payments_outlined,
                              text: compareRentLabel(properties[index]),
                              emphasized: true,
                            ),
                            const SizedBox(height: 4),
                            _CompareCardMetric(
                              icon: Icons.square_foot_outlined,
                              text: property.metric('size_sqft').display,
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            );
          },
        ),
      );
}

/// Numeric comparisons are drawn only from measurements returned by the API.
/// An extreme is highlighted only when ALL displayed properties have the
/// measurement and exactly one property has that value (ties are not winners).
class _CompareFacts {
  static const specs = <(String, String, String, bool)>[
    ('monthly_rent_rm', 'Monthly rent', 'Lowest monthly rent', true),
    ('size_sqft', 'Floor area', 'Largest floor area', false),
    ('rent_per_sqft', 'Rent per sq ft', 'Lowest rent per sq ft', true),
    ('fnb_competitors_500m', 'Competitors (500 m)',
        'Fewest recorded competitors', true),
    ('nearest_transit_walk_m', 'Public transport distance',
        'Closest recorded public transport', true),
    ('population_1000m', 'Population (1 km)',
        'Largest recorded nearby population', false),
  ];

  static int? uniqueExtreme(List<CompareProperty> properties,
      String key, bool lowest) {
    if (properties.length < 2) return null;
    final values = <double>[];
    for (final property in properties) {
      final metric = property.metric(key);
      final n = metric.value?.toDouble();
      if (!metric.available || n == null || !n.isFinite) return null;
      values.add(n);
    }
    var extreme = values.first;
    for (final v in values.skip(1)) {
      if (lowest ? v < extreme : v > extreme) extreme = v;
    }
    final indices = <int>[];
    for (var i = 0; i < values.length; i++) {
      if (values[i] == extreme) indices.add(i);
    }
    return indices.length == 1 ? indices.single : null;
  }
}

class _CompareCardMetric extends StatelessWidget {
  final IconData icon;
  final String text;
  final bool emphasized;
  const _CompareCardMetric({
    required this.icon,
    required this.text,
    this.emphasized = false,
  });

  @override
  Widget build(BuildContext context) => Row(
        children: [
          Icon(icon, size: 16,
              color: emphasized ? SitewiseColors.action : SitewiseColors.muted),
          const SizedBox(width: 5),
          Expanded(
            child: Text(text,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: emphasized ? SitewiseColors.action : SitewiseColors.text,
                  fontSize: 13,
                  fontWeight: emphasized ? FontWeight.w700 : FontWeight.w500,
                )),
          ),
        ],
      );
}

class _CompareHighlights extends StatelessWidget {
  final List<CompareProperty> properties;
  const _CompareHighlights({required this.properties});

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    for (final spec in _CompareFacts.specs) {
      final index = _CompareFacts.uniqueExtreme(properties, spec.$1, spec.$4);
      if (index == null) continue;
      final property = properties[index];
      final metric = property.metric(spec.$1);
      rows.add(Padding(
        padding: const EdgeInsets.symmetric(vertical: 9),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              flex: 4,
              child: Text(
                spec.$2,
                style: const TextStyle(
                  fontSize: 13.5,
                  height: 1.35,
                  color: SitewiseColors.text,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            Expanded(
              flex: 5,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${index + 1}. ${property.title}',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 13.5,
                      height: 1.3,
                      fontWeight: FontWeight.w700,
                      color: SitewiseColors.ink,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    compareMetricLabel(spec.$1, metric),
                    style: const TextStyle(
                      fontSize: 13,
                      color: SitewiseColors.muted,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ));
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const MobileSectionHeader(
          title: 'Key Differences',
          subtitle: 'Only where one property has a clearly distinct measured '
              'value. This is not a ranking.',
        ),
        const SizedBox(height: 4),
        if (rows.isEmpty)
          const Text(
            'No single property stands out on the main measurements.',
            style: TextStyle(fontSize: 13, color: SitewiseColors.muted),
          )
        else
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
            decoration: BoxDecoration(
              color: SitewiseColors.surface,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: SitewiseColors.border),
            ),
            child: Column(
              children: [
                for (var i = 0; i < rows.length; i++) ...[
                  if (i > 0)
                    const Divider(height: 1, color: SitewiseColors.border),
                  rows[i],
                ],
              ],
            ),
          ),
      ],
    );
  }
}

class _CompareAtAGlance extends StatelessWidget {
  final List<CompareProperty> properties;
  const _CompareAtAGlance({required this.properties});

  static const double _rowHeight = 54;

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const MobileSectionHeader(
            title: 'Comparison Summary',
            subtitle: 'Criteria stay visible while the property columns scroll.',
          ),
          const SizedBox(height: 8),
          Container(
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              color: SitewiseColors.surface,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: SitewiseColors.border),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Sticky criteria column.
                SizedBox(
                  width: 128,
                  child: Column(
                    children: [
                      _cell(
                        const Text('Comparison criteria',
                            style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w700,
                                color: SitewiseColors.muted)),
                        height: 46,
                        wash: true,
                      ),
                      for (final spec in _CompareFacts.specs)
                        _cell(
                          Text(spec.$2,
                              style: const TextStyle(
                                  fontSize: 12.5,
                                  height: 1.3,
                                  fontWeight: FontWeight.w600,
                                  color: SitewiseColors.text)),
                        ),
                    ],
                  ),
                ),
                const VerticalDivider(width: 1, color: SitewiseColors.border),
                Expanded(
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Column(
                      children: [
                        Row(
                          children: [
                            for (var i = 0; i < properties.length; i++)
                              _cell(
                                Row(children: [
                                  CircleAvatar(
                                    radius: 11,
                                    backgroundColor: SitewiseColors.action,
                                    child: Text('${i + 1}',
                                        style: const TextStyle(
                                            fontSize: 11,
                                            color: Colors.white,
                                            fontWeight: FontWeight.w700)),
                                  ),
                                  const SizedBox(width: 5),
                                  Expanded(
                                    child: Text(properties[i].title,
                                        maxLines: 2,
                                        overflow: TextOverflow.ellipsis,
                                        style: const TextStyle(
                                            fontSize: 12,
                                            fontWeight: FontWeight.w700,
                                            color: SitewiseColors.ink)),
                                  ),
                                ]),
                                width: 148,
                                height: 46,
                                wash: true,
                              ),
                          ],
                        ),
                        for (final spec in _CompareFacts.specs)
                          Row(
                            children: [
                              for (var i = 0; i < properties.length; i++)
                                _cell(
                                  Text(
                                    compareMetricLabel(
                                        spec.$1, properties[i].metric(spec.$1)),
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: TextStyle(
                                      fontSize: 13,
                                      fontWeight:
                                          _CompareFacts.uniqueExtreme(
                                                      properties, spec.$1,
                                                      spec.$4) ==
                                                  i
                                              ? FontWeight.w700
                                              : FontWeight.w500,
                                      color: SitewiseColors.text,
                                    ),
                                  ),
                                  width: 148,
                                ),
                            ],
                          ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 6),
          const Text(
            '“Not available” means the measurement was not reported — it is not '
            'a zero.',
            style: TextStyle(color: SitewiseColors.muted, fontSize: 12),
          ),
        ],
      );

  Widget _cell(Widget child,
          {double? width, double height = _rowHeight, bool wash = false}) =>
      Container(
        width: width,
        height: height,
        alignment: Alignment.centerLeft,
        padding: const EdgeInsets.symmetric(horizontal: 10),
        color: wash ? SitewiseColors.infoWash.withValues(alpha: 0.45) : null,
        child: child,
      );
}

/// CP-05: one independently expandable category. Collapsed by default except
/// the first, so the page is scannable without a single giant toggle.
class _ExpandableSection extends StatefulWidget {
  final String title;
  final Widget child;
  final bool initiallyExpanded;
  const _ExpandableSection({
    required this.title,
    required this.child,
    this.initiallyExpanded = false,
  });

  @override
  State<_ExpandableSection> createState() => _ExpandableSectionState();
}

class _ExpandableSectionState extends State<_ExpandableSection> {
  late bool _open = widget.initiallyExpanded;

  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.only(bottom: 10),
        decoration: BoxDecoration(
          color: SitewiseColors.surface,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: SitewiseColors.border),
        ),
        child: Theme(
          data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
          child: ExpansionTile(
            initiallyExpanded: _open,
            onExpansionChanged: (value) => setState(() => _open = value),
            tilePadding: const EdgeInsets.symmetric(horizontal: 14),
            childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 12),
            title: Text(
              widget.title,
              style: const TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: SitewiseColors.ink,
              ),
            ),
            children: [widget.child],
          ),
        ),
      );
}

class _Notice extends StatelessWidget {
  final String text;
  final VoidCallback? retry;

  const _Notice({required this.text, this.retry});

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.all(12),
    decoration: BoxDecoration(
      color: SitewiseColors.surface,
      borderRadius: BorderRadius.circular(12),
      border: Border.all(color: SitewiseColors.border),
    ),
    child: Row(
      children: [
        Expanded(
          child: Text(
            text,
            style: const TextStyle(
              fontSize: 13,
              height: 1.45,
              color: SitewiseColors.text,
            ),
          ),
        ),
        if (retry != null)
          TextButton(
            onPressed: retry,
            child: const Text('Retry'),
          ),
      ],
    ),
  );
}

/// Fit between each property's recorded values and the requirements this
/// entrepreneur saved. Every row is one statement about two recorded values:
/// no score, no weighting, and kept visibly separate from the research index.
class _PreferenceFit extends StatelessWidget {
  final PropertyCompareResult data;
  final bool showHeader;

  const _PreferenceFit({required this.data, this.showHeader = true});

  static IconData _icon(CompareFitRow row) => switch (row.status) {
    'meets' => Icons.check_circle_outline_rounded,
    'outside' || 'differs' => Icons.warning_amber_rounded,
    _ => Icons.help_outline_rounded,
  };

  static Color _color(CompareFitRow row) => switch (row.status) {
    'meets' => SitewiseColors.success,
    'outside' || 'differs' => SitewiseColors.warning,
    _ => SitewiseColors.muted,
  };

  @override
  Widget build(BuildContext context) {
    final basis = data.fitBasis;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const MobileSectionHeader(
          title: 'Fit against your saved requirements',
        ),
        Text(
          basis.statement,
          style: const TextStyle(
            fontSize: 12,
            height: 1.45,
            color: SitewiseColors.muted,
          ),
        ),
        if (basis.saved)
          for (final property in data.properties)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.only(top: 8),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: SitewiseColors.surface,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: SitewiseColors.border),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    property.title,
                    style: const TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w800,
                      color: SitewiseColors.ink,
                    ),
                  ),
                  if (property.preferenceFit.isEmpty)
                    const Padding(
                      padding: EdgeInsets.only(top: 4),
                      child: Text(
                        'No requirement you saved can be checked against this '
                        'property.',
                        style: TextStyle(
                          fontSize: 12.5,
                          height: 1.4,
                          color: SitewiseColors.muted,
                        ),
                      ),
                    )
                  else
                    for (final row in property.preferenceFit)
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Row(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Icon(
                              _icon(row),
                              size: 15,
                              color: _color(row),
                            ),
                            const SizedBox(width: 6),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    row.label,
                                    style: const TextStyle(
                                      fontSize: 12.5,
                                      fontWeight: FontWeight.w800,
                                      color: SitewiseColors.ink,
                                    ),
                                  ),
                                  Text(
                                    '${row.statusLabel}. ${row.detail}',
                                    style: const TextStyle(
                                      fontSize: 12.5,
                                      height: 1.4,
                                      color: SitewiseColors.text,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                ],
              ),
            ),
        for (final gap in basis.notCompared)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              gap,
              style: const TextStyle(
                fontSize: 12,
                height: 1.45,
                color: SitewiseColors.muted,
              ),
            ),
          ),
      ],
    );
  }
}

class _KeyDifferences extends StatelessWidget {
  final PropertyCompareResult data;
  final bool showHeader;

  const _KeyDifferences({required this.data, this.showHeader = true});

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      if (showHeader)
        const MobileSectionHeader(title: 'What the evidence shows'),
      const SizedBox(height: 8),
      if (data.insights.isEmpty)
        const Text(
          'Not enough comparable evidence for a summary.',
          style: TextStyle(fontSize: 13, color: SitewiseColors.muted),
        )
      else
        for (final insight in data.insights)
          Container(
            width: double.infinity,
            margin: const EdgeInsets.only(bottom: 8),
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(
              color: SitewiseColors.surface,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: SitewiseColors.border),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  insight.title,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w800,
                    color: SitewiseColors.ink,
                  ),
                ),
                for (final point in insight.points)
                  Padding(
                    padding: const EdgeInsets.only(top: 3),
                    child: Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Icon(
                          Icons.check_rounded,
                          size: 15,
                          color: SitewiseColors.action,
                        ),
                        const SizedBox(width: 5),
                        Expanded(
                          child: Text(
                            point,
                            style: const TextStyle(
                              fontSize: 12.5,
                              height: 1.4,
                              color: SitewiseColors.text,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
          ),
      for (final difference in data.differences)
        Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: Text(
            '• ${difference.sentence}',
            style: const TextStyle(
              fontSize: 12.5,
              height: 1.45,
              color: SitewiseColors.text,
            ),
          ),
        ),
    ],
  );
}

class _Category extends StatelessWidget {
  final String title;
  final List<CompareProperty> properties;
  final List<String> keys;
  final String? hint;
  final bool showHeader;

  const _Category({
    required this.title,
    required this.properties,
    required this.keys,
    this.hint,
    this.showHeader = true,
  });

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      if (showHeader) MobileSectionHeader(title: title),
      if (showHeader) const SizedBox(height: 8),
      Container(
        decoration: BoxDecoration(
          color: SitewiseColors.surface,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: SitewiseColors.border),
        ),
        child: Column(
          children: [
            for (final key in keys)
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 9, 12, 9),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      compareCaption(
                          key, properties.first.metric(key).caption),
                      style: const TextStyle(
                        fontSize: 12,
                        color: SitewiseColors.muted,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                    const SizedBox(height: 5),
                    for (final property in properties)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 3),
                        child: Row(
                          children: [
                            Expanded(
                              child: Text(
                                property.title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontSize: 12.5,
                                  color: SitewiseColors.text,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Text(
                              property.metric(key).display,
                              style: const TextStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w800,
                                color: SitewiseColors.ink,
                              ),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
          ],
        ),
      ),
      if (hint != null)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Text(
            hint!,
            style: const TextStyle(
              fontSize: 12,
              height: 1.45,
              color: SitewiseColors.muted,
            ),
          ),
        ),
    ],
  );
}

class _Tradeoffs extends StatelessWidget {
  final List<CompareTradeoff> tradeoffs;
  final bool showHeader;

  const _Tradeoffs({required this.tradeoffs, this.showHeader = true});

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      if (showHeader) const MobileSectionHeader(title: 'Trade-offs'),
      for (final tradeoff in tradeoffs)
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          title: Text(
            tradeoff.text,
            style: const TextStyle(
              fontSize: 13,
              height: 1.45,
              color: SitewiseColors.ink,
            ),
          ),
          children: const [
            Padding(
              padding: EdgeInsets.only(bottom: 8),
              child: Text(
                'Derived only from recorded measurements. No business outcome '
                'is predicted.',
                style: TextStyle(fontSize: 12, color: SitewiseColors.muted),
              ),
            ),
          ],
        ),
    ],
  );
}

class _ResearchContext extends StatelessWidget {
  final List<CompareProperty> properties;
  final bool showHeader;

  const _ResearchContext({required this.properties, this.showHeader = true});

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      if (showHeader)
        const MobileSectionHeader(
          title: 'How these values were measured',
          subtitle: 'Reference indices are not a validated suitability score.',
        ),
      for (final property in properties)
        Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  property.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 12.5,
                    color: SitewiseColors.text,
                  ),
                ),
              ),
              Text(
                property.researchIndexAvailable
                    ? '${property.researchIndex?.toStringAsFixed(0)} / 100'
                    : 'Data not available',
                style: const TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w800,
                  color: SitewiseColors.ink,
                ),
              ),
            ],
          ),
        ),
      const Text(
        'Uncalibrated research index only — not used to order this comparison.',
        style: TextStyle(fontSize: 12, color: SitewiseColors.muted),
      ),
    ],
  );
}
