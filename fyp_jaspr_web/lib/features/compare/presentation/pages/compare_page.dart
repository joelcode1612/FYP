import 'dart:async';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';
import 'package:sitewise_jaspr_web/shared/presentation/layouts/app_layout.dart';

/// Compare shortlisted properties by observable differences only.
///
/// This page NEVER calls the recommendation search, never computes an overall
/// score and never names a winner. It renders the batch result from
/// `POST /api/v1/compare`, which derives every sentence from verified
/// measurements of the selected properties themselves.
///
/// The presentation is a side-by-side board: one sticky label column and one
/// column per selected property, with light-blue category bands. Only the
/// backend's own metric values, statuses and sentences are displayed.
@client
class ComparePage extends StatefulComponent {
  const ComparePage({super.key});

  @override
  State<ComparePage> createState() => _ComparePageState();
}

class _ComparePageState extends State<ComparePage> {
  /// The selection we last sent, so a rebuild cannot queue duplicate reads.
  String _requestedIds = '';

  /// CP05: the single message shown when the account has no saved preferences.
  static const String _noPreferencesMessage =
      'No business preferences have been saved. This comparison is based on '
      'available property information and location characteristics.';

  /// CP07: one limitation statement for the whole comparison, never one per
  /// property, and never treating an unavailable measurement as zero.
  static const String _limitationMessage =
      'Unavailable measurements are shown as unavailable, never as zero. '
      'Population and F&B competitor counts describe recorded surroundings, '
      'not demand or business success.';

  /// The backend's factual superlative labels, mapped to their metric keys so
  /// each characteristic can show the recorded value behind it. Ties are
  /// already prefixed "Joint " by the backend; missing values are excluded.
  static const Map<String, String> _characteristicKeys = {
    'Lowest monthly rental': 'monthly_rent_rm',
    'Largest floor area': 'size_sqft',
    'Lowest rental per sq ft': 'rent_per_sqft',
    'Closest recorded public transport': 'nearest_transit_walk_m',
    'Highest recorded population within 1 km': 'population_1000m',
    'Fewest recorded F&B competitors within 500 m': 'fnb_competitors_500m',
  };

  /// CP03: the order in which trade-off factors are considered.
  static const List<String> _tradeoffPriority = [
    'monthly_rent_rm',
    'size_sqft',
    'rent_per_sqft',
    'nearest_transit_walk_m',
    'population_1000m',
    'fnb_competitors_500m',
  ];

  /// CP04: a concise, recognizable name for use INSIDE explanations only.
  /// Original titles remain untouched in headings and property records.
  static String _shortName(String title) {
    var text = title.trim();
    text = text.replaceFirst(
      RegExp(r'\s+for\s+(rent|sale)\s*$', caseSensitive: false),
      '',
    );
    final at = text.indexOf('@');
    if (at >= 0 && at + 1 < text.length) {
      final tail = text.substring(at + 1);
      final cut = tail.indexOf(RegExp(r'[,|｜]'));
      text = (cut >= 0 ? tail.substring(0, cut) : tail).trim();
    } else {
      final cut = text.indexOf(RegExp(r'[,|｜]'));
      if (cut > 0) text = text.substring(0, cut).trim();
    }
    if (text.isEmpty) text = title.trim();
    if (text.length > 40) text = '${text.substring(0, 37).trimRight()}…';
    return text;
  }

  /// Guarantees that two short names never collapse into the same label.
  static String _distinguish(String title, String base) {
    for (final part in title
        .split(RegExp(r'[@,|｜]'))
        .map((value) => value.trim())
        .where((value) => value.isNotEmpty)) {
      if (part != base && part.length <= 26) return '$base · $part';
    }
    return title;
  }

  static Map<String, String> _shortNames(List<CompareProperty> properties) {
    final bases = <String, String>{};
    for (final property in properties) {
      bases[property.title] = _shortName(property.title);
    }
    final counts = <String, int>{};
    for (final value in bases.values) {
      counts[value] = (counts[value] ?? 0) + 1;
    }
    return {
      for (final property in properties)
        property.title: (counts[bases[property.title]] ?? 0) > 1
            ? _distinguish(property.title, bases[property.title]!)
            : bases[property.title]!,
    };
  }

  @override
  Component build(BuildContext context) {
    final compared = context.watch(
      appNotifierProvider.select((app) => app.compared),
    );
    final comparison = context.watch(propertyCompareProvider);
    final ids = compared.toList();
    final signature = ids.join('|');
    final matchesSelection = comparison.ids.join('|') == signature;

    if (signature != _requestedIds) {
      _requestedIds = signature;
      Future.microtask(() {
        if (mounted && signature == _requestedIds) {
          context.read(propertyCompareProvider.notifier).load(ids);
        }
      });
    }

    return AppLayout(
      role: AppRole.entrepreneur,
      currentRoute: '/entrepreneur/compare',
      title: 'Compare your shortlisted properties',
      eyebrow: 'Compare',
      subtitle:
          'Objective differences between up to three properties you selected. '
          'No overall score, no winner — the decision stays with you.',
      child: div(classes: 'cmp', [
        _topBar(ids.length),
        if (ids.isEmpty)
          EmptyState(
            title: 'Nothing to compare yet',
            body: 'Add two or three properties from Recommendations, then '
                'return here to see their measured differences.',
            action: const ActionLink(
              'Back to Recommendations',
              href: '/entrepreneur/recommendations',
              variant: 'primary',
            ),
          )
        else if (ids.length < 2)
          div(classes: 'notice notice-warn', [
            Component.text(
              'One property selected. Add another from Recommendations for a '
              'side-by-side comparison.',
            ),
          ]),
        if (matchesSelection && comparison.error != null)
          div(classes: 'notice notice-warn', [
            Component.text(comparison.error!),
            ActionButton(
              'Retry',
              variant: 'secondary',
              onClick: () => context
                  .read(propertyCompareProvider.notifier)
                  .load(ids, refresh: true),
            ),
          ]),
        if (ids.length >= 2 && (!matchesSelection || (comparison.loading && comparison.data == null)))
          div(classes: 'cmp__loading', [
            span(classes: 'spinner', []),
            Component.text('Loading the selected properties…'),
          ]),
        if (ids.length >= 2 && matchesSelection)
          if (comparison.data case final result?)
          _body(context, result, ids.length),
      ]),
    );
  }

  Component _topBar(int count) => div(classes: 'cmp__top', [
    div(classes: 'cmp__count', [
      Component.text('$count of ${AppState.maxCompare} selected'),
    ]),
    const ActionLink(
      'Back to Recommendations',
      href: '/entrepreneur/recommendations',
      variant: 'secondary',
    ),
  ]);

  Component _body(
    BuildContext context,
    PropertyCompareResult result,
    int selectedCount,
  ) {
    final properties = result.properties;
    // Every selected id failed: the backend's per-id reason IS the content of
    // this state. Rendering nothing here made a delisted or unapproved
    // selection look like a blank page with no way out.
    if (properties.isEmpty) return _nothingResolved(context, result);

    return div(classes: 'cmp__stack', [
      if (result.unresolvedIds.isNotEmpty)
        div(classes: 'notice notice-warn', [
          for (final id in result.unresolvedIds)
            p([
              Component.text(
                '$id: ${result.reasonFor(id) ?? 'This selected property could '
                    'not be resolved and was left out.'}',
              ),
            ]),
        ]),
      if (selectedCount > result.resolvedCount)
        div(classes: 'notice notice-warn', [
          Component.text('Add at least two available properties to compare.'),
        ]),
      // One scroll container keeps the property header, every section band
      // and every row aligned at all viewport widths and zoom levels.
      div(
        classes: 'cmp__scroll',
        attributes: const {
          'role': 'region',
          'aria-label': 'Side-by-side property comparison',
          'tabindex': '0',
        },
        [
          div(
            classes: 'cmp__board',
            attributes: {'style': '--cmp-count: ${properties.length}'},
            [
              _propertyHeader(properties),
              _suitability(result, properties),
              _metricGroup(
                'Property and rental details',
                properties,
                const [
                  'monthly_rent_rm',
                  'size_sqft',
                  'rent_per_sqft',
                  'floor_level_text',
                  'has_parking',
                ],
              ),
              _metricGroup(
                'Population and target market',
                properties,
                const [
                  'population_500m',
                  'population_1000m',
                  'office_pois_500m',
                  'universities_count_500m',
                  'malls_count_500m',
                ],
              ),
              _metricGroup(
                'Accessibility and parking',
                properties,
                const [
                  'nearest_transit_walk_m',
                  'bus_stops_500m_walk',
                  'walk_isochrone_area_10min_km2',
                  'parking_facilities_500m',
                ],
              ),
              _metricGroup(
                'Surrounding F&B environment',
                properties,
                const [
                  'fnb_competitors_500m',
                  'fnb_competitors_1000m',
                  'cafe_count_500m',
                  'restaurant_count_500m',
                  'fast_food_count_500m',
                  'nearest_competitor_distance_m',
                ],
              ),
              _propertyActions(context, properties),
            ],
          ),
        ],
      ),
      div(classes: 'cmp__notes', [
        for (final note in result.notes)
          p([Component.text(note)]),
        p(classes: 'cmp__context', [
          Component.text(
            'Research association index is supporting context only: an '
            'uncalibrated 0–100 research measure, not a success probability '
            'and not used to order this comparison.',
          ),
        ]),
      ]),
      div(classes: 'cmp__actions', [
        ActionButton(
          'Clear comparison',
          variant: 'secondary',
          onClick: () {
            context.read(appNotifierProvider.notifier).clearCompared();
            context.read(propertyCompareProvider.notifier).reset();
          },
        ),
        const ActionLink(
          'Back to Recommendations',
          href: '/entrepreneur/recommendations',
          variant: 'secondary',
        ),
      ]),
    ]);
  }

  /// The all-unresolved state: one line per selected id carrying the reason the
  /// backend reported, plus the ways out (retry, clear, leave).
  Component _nothingResolved(
    BuildContext context,
    PropertyCompareResult result,
  ) => div(classes: 'cmp__stack', [
    div(classes: 'notice notice-warn', [
      p([Component.text('None of your selected properties could be loaded.')]),
      ul([
        for (final id in result.unresolvedIds)
          li([
            Component.text(
              '$id — '
              '${result.reasonFor(id) ?? 'This selected property could not be resolved.'}',
            ),
          ]),
      ]),
    ]),
    div(classes: 'cmp__actions', [
      ActionButton(
        'Try again',
        variant: 'secondary',
        onClick: () => context
            .read(propertyCompareProvider.notifier)
            .load(
              context.read(appNotifierProvider).compared.toList(),
              refresh: true,
            ),
      ),
      ActionButton(
        'Clear comparison',
        variant: 'secondary',
        onClick: () {
          context.read(appNotifierProvider.notifier).clearCompared();
          context.read(propertyCompareProvider.notifier).reset();
        },
      ),
      const ActionLink(
        'Back to Recommendations',
        href: '/entrepreneur/recommendations',
        variant: 'secondary',
      ),
    ]),
  ]);

  /// Property identity row. Photo, name, location and monthly rental come
  /// straight from the comparison payload — no score, rank or invented badge.
  Component _propertyHeader(List<CompareProperty> properties) =>
      div(classes: 'cmp__head', [
        div(classes: 'cmp__head-label', [
          span([Component.text('Property')]),
          small([Component.text('Selected shortlist')]),
        ]),
        for (final property in properties)
          div(classes: 'cmp__head-cell', [
            if (property.imageUrl != null && property.imageUrl!.isNotEmpty)
              img(
                src: property.imageUrl!,
                attributes: {
                  'alt': 'Photo of ${property.title}',
                  'loading': 'lazy',
                },
                classes: 'cmp__photo',
              )
            else
              div(classes: 'cmp__photo cmp__photo--missing', [
                Component.text('No property photo available'),
              ]),
            h3([Component.text(property.title)]),
            p(classes: 'cmp__meta', [Component.text(property.propertyType)]),
            p(classes: 'cmp__location', [
              Component.text(
                [
                  property.address,
                  property.city,
                  property.state,
                ].where((part) => part.trim().isNotEmpty).join(', '),
              ),
            ]),
            span(classes: 'cmp__rent-label', [
              Component.text('Monthly rental'),
            ]),
            strong(classes: 'cmp__rent', [
              Component.text(property.metric('monthly_rent_rm').display),
            ]),
            if (property.availabilityConfirmed)
              p(classes: 'cmp__status cmp__status--favour', [
                Component.text('Availability confirmed'),
              ])
            else
              p(classes: 'cmp__status cmp__status--warn', [
                Component.text('Availability not confirmed'),
              ]),
            if (property.panoramaAvailable)
              p(classes: 'cmp__meta', [Component.text('360° tour available')]),
          ]),
      ]);

  /// Section 1 — a short, whole-set summary. The backend remains the only
  /// source of evidence; this method limits the volume of its deterministic
  /// output: at most three distinctive characteristics per property, at most
  /// three trade-offs, one preference message and one limitation statement.
  Component _suitability(
    PropertyCompareResult result,
    List<CompareProperty> properties,
  ) {
    final basis = result.fitBasis;
    final names = _shortNames(properties);
    final keys = <String>[];
    for (final property in properties) {
      for (final row in property.preferenceFit) {
        if (!keys.contains(row.key)) keys.add(row.key);
      }
    }

    // CP02: evaluate all properties together via the backend's superlatives,
    // then show the three strongest supported characteristics per property.
    final covered = <String>{};
    final characteristics = <Component>[];
    for (final insight in result.insights) {
      CompareProperty? property;
      for (final item in properties) {
        if (item.id == insight.propertyId) property = item;
      }
      if (property == null) continue;
      final points = <String>[];
      for (final point in insight.points.take(3)) {
        final plain = point.startsWith('Joint ') ? point.substring(6) : point;
        final metricKey = _characteristicKeys[plain];
        if (metricKey == null) continue;
        final metric = property.metric(metricKey);
        if (!metric.available) continue;
        covered.add(metricKey);
        points.add('$point — ${metric.display}');
      }
      if (points.isEmpty) continue;
      characteristics.add(
        div(classes: 'cmp__insight', [
          strong([Component.text(names[property.title] ?? property.title)]),
          ul([for (final point in points) li([Component.text(point)])]),
        ]),
      );
    }

    // CP03: one difference per factor, in the priority order, capped at three.
    // Factors already explained as a characteristic are not repeated.
    final byKey = <String, CompareDifference>{};
    for (final difference in result.differences) {
      if (covered.contains(difference.metric)) continue;
      byKey.putIfAbsent(difference.metric, () => difference);
    }
    final tradeoffs = <String>[];
    final signatures = <String>{};
    // The backend's two-factor sentences (space vs rent, transport vs rent)
    // state a tension that a single characteristic does not. Keep at most
    // three, with short names, drop the fallback, and collapse repeated
    // templates that differ only by property name.
    for (final tradeoff in result.tradeoffs) {
      if (tradeoffs.length >= 3) break;
      if (tradeoff.text.contains('do not have enough comparable')) continue;
      var text = tradeoff.text;
      for (final entry in names.entries) {
        text = text.replaceAll(entry.key, entry.value);
      }
      var signature = text;
      for (final name in names.values) {
        signature = signature.replaceAll(name, '\u0003');
      }
      if (signatures.contains(signature)) continue;
      signatures.add(signature);
      tradeoffs.add(text);
    }
    for (final key in _tradeoffPriority) {
      if (tradeoffs.length >= 3) break;
      final difference = byKey[key];
      if (difference == null) continue;
      final from = names[difference.fromTitle] ?? difference.fromTitle;
      final to = names[difference.toTitle] ?? difference.toTitle;
      if (from == to) continue;
      var text = difference.sentence
          .replaceAll(difference.fromTitle, '\u0001')
          .replaceAll(difference.toTitle, '\u0002')
          .replaceAll('\u0001', from)
          .replaceAll('\u0002', to);
      // Presentation-only clean-up of two backend templates; the measured
      // values and the factual direction of the comparison are unchanged.
      text = text
          .replaceAll(
            'has the closer to recorded public transport',
            'is closer to recorded public transport',
          )
          .replaceAll(' within 1 km within 1000 m', ' within 1 km')
          .replaceAll(
            'has the higher recorded resident population',
            'has a higher recorded resident population',
          )
          .replaceAll(
            'has the more recorded F&B competitors',
            'has more recorded F&B competitors',
          );
      tradeoffs.add(text);
    }

    return div(classes: 'cmp__section', [
      h2([Component.text('Location suitability')]),
      // CP05: with no saved inputs, this is the ONLY preference message.
      if (!basis.saved)
        p(classes: 'cmp__basis', [Component.text(_noPreferencesMessage)]),
      if (basis.saved)
        p(classes: 'cmp__basis', [Component.text(basis.statement)]),
      if (basis.saved && keys.isNotEmpty)
        div(classes: 'cmp__subsection', [
          h3([Component.text('Your saved requirements')]),
          for (final key in keys)
            _fitRow(
              key,
              properties.firstWhere(
                (property) => property.preferenceFit.any((row) => row.key == key),
              ).preferenceFit.firstWhere((row) => row.key == key).label,
              properties,
            ),
        ]),
      div(classes: 'cmp__subsection', [
        h3([Component.text('Distinctive characteristics')]),
        if (characteristics.isEmpty)
          p([
            Component.text(
              'No distinctive measured difference is available among the '
              'selected properties.',
            ),
          ])
        else
          div(classes: 'cmp__evidence', characteristics),
      ]),
      if (tradeoffs.isNotEmpty)
        div(classes: 'cmp__subsection', [
          h3([Component.text('Key trade-offs')]),
          for (final text in tradeoffs)
            div(classes: 'cmp__tradeoff', [Component.text(text)]),
        ]),
      _researchRow(properties),
      // CP07: one consolidated statement for the whole comparison.
      p(classes: 'cmp__hint', [
        Component.text(
          !basis.saved || basis.notCompared.isEmpty
              ? _limitationMessage
              : '$_limitationMessage ${basis.notCompared.join(' ')}',
        ),
      ]),
    ]);
  }

  Component _fitRow(String key, String label, List<CompareProperty> properties) =>
      div(classes: 'cmp__row', [
        div(classes: 'cmp__row-label', [
          span([Component.text(label)]),
        ]),
        for (final property in properties) _fitCell(key, property),
      ]);

  Component _fitCell(String key, CompareProperty property) {
    CompareFitRow? row;
    for (final candidate in property.preferenceFit) {
      if (candidate.key == key) row = candidate;
    }
    if (row == null) {
      return div(classes: 'cmp__row-cell', [
        span(classes: 'cmp__mobile-title', [Component.text(property.title)]),
        span(classes: 'cmp__value is-unavailable', [
          Component.text('Not recorded for this property'),
        ]),
      ]);
    }
    final tone = _fitTone(row);
    return div(classes: 'cmp__row-cell', [
      span(classes: 'cmp__mobile-title', [Component.text(property.title)]),
      span(classes: 'cmp__status cmp__status--$tone', [
        Component.text(row.statusLabel),
      ]),
      p(classes: 'cmp__cell-note', [Component.text(row.detail)]),
    ]);
  }

  static String _fitTone(CompareFitRow row) => switch (row.status) {
    'meets' => 'favour',
    'outside' || 'differs' => 'warn',
    _ => 'neutral',
  };

  /// Sections 2–5 — one row per recorded measurement, with the backend's own
  /// availability text and the reason for any gap it reported.
  Component _metricGroup(
    String title,
    List<CompareProperty> properties,
    List<String> keys,
  ) {
    return div(classes: 'cmp__section', [
      h2([Component.text(title)]),
      for (final key in keys)
        _metricRow(properties.first.metric(key), key, properties),
      if (title == 'Surrounding F&B environment')
        p(classes: 'cmp__hint', [
          Component.text(
            'Counts use the same source and radius for every property. Fewer '
            'recorded competitors does not mean better demand — it can also '
            'mean a less established area.',
          ),
        ]),
    ]);
  }

  Component _metricRow(
    CompareMetric metric,
    String key,
    List<CompareProperty> properties,
  ) =>
      div(classes: 'cmp__row', [
        div(classes: 'cmp__row-label', [
          span([Component.text(metric.label)]),
          // The backend's display string usually already contains the unit
          // ("1,635 sq ft"); only print it when it adds information.
          if (metric.unit.isNotEmpty &&
              !metric.display.toLowerCase().contains(metric.unit.toLowerCase()))
            span(classes: 'cmp__unit', [Component.text(metric.unit)]),
          if (metric.radiusM != null)
            span(classes: 'cmp__unit', [
              Component.text('${metric.radiusM} m radius'),
            ]),
        ]),
        for (final property in properties) _metricCell(key, property),
      ]);

  Component _metricCell(String key, CompareProperty property) {
    final metric = property.metric(key);
    final gap = _gapReason(property, key);
    final favourable = key == 'has_parking' &&
        metric.display.trim().toLowerCase() == 'yes';
    return div(classes: 'cmp__row-cell', [
      span(classes: 'cmp__mobile-title', [Component.text(property.title)]),
      span(
        classes: favourable
            ? 'cmp__value is-favourable'
            : metric.available
                ? 'cmp__value'
                : 'cmp__value is-unavailable',
        [Component.text(metric.display)],
      ),
      if (favourable)
        p(classes: 'cmp__cell-note is-favourable', [
          Component.text('On-site parking recorded'),
        ])
      else if (!metric.available && gap != null)
        p(classes: 'cmp__cell-note', [Component.text(gap)]),
    ]);
  }

  static String? _gapReason(CompareProperty property, String key) {
    for (final gap in property.dataGaps) {
      if (gap.metric == key) return gap.reason;
    }
    return null;
  }

  /// Research index stays visibly separate from every factual comparison row.
  Component _researchRow(List<CompareProperty> properties) =>
      div(classes: 'cmp__row cmp__row--context', [
        div(classes: 'cmp__row-label', [
          span([Component.text('Research association index')]),
          span(classes: 'cmp__unit', [
            Component.text('Expanded64 · 0–100 · context only'),
          ]),
          p(classes: 'cmp__cell-note', [
            Component.text(
              properties.first.researchIndexMeaning.isEmpty
                  ? 'Uncalibrated P-vs-U research association index; '
                      'not a success probability and not used to rank this '
                      'comparison.'
                  : properties.first.researchIndexMeaning,
            ),
          ]),
        ]),
        for (final property in properties)
          div(classes: 'cmp__row-cell', [
            span(classes: 'cmp__mobile-title', [Component.text(property.title)]),
            span(
              classes: property.researchIndexAvailable
                  ? 'cmp__value'
                  : 'cmp__value is-unavailable',
              [
                Component.text(
                  property.researchIndexAvailable
                      ? '${property.researchIndex?.toStringAsFixed(0)} / 100'
                      : 'Data not available',
                ),
              ],
            ),
          ]),
      ]);

  /// Section 6 — the same two working actions that were on each property card.
  Component _propertyActions(
    BuildContext context,
    List<CompareProperty> properties,
  ) =>
      div(classes: 'cmp__section', [
        h2([Component.text('Property actions')]),
        div(classes: 'cmp__row cmp__row--actions', [
          div(classes: 'cmp__row-label', [
            span([Component.text('Actions')]),
          ]),
          for (final property in properties)
            div(classes: 'cmp__row-cell', [
              span(classes: 'cmp__mobile-title', [
                Component.text(property.title),
              ]),
              div(classes: 'cmp__action-pair', [
                ActionLink(
                  'View details',
                  href: '/entrepreneur/property-detail?id=${Uri.encodeComponent(property.id)}',
                  variant: 'secondary',
                ),
                ActionButton(
                  'Remove',
                  variant: 'ghost',
                  onClick: () => context
                      .read(appNotifierProvider.notifier)
                      .toggleCompared(property.id),
                ),
              ]),
            ]),
        ]),
      ]);
}
