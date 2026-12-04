import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/listing/data/property_insights_api.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// The backend's own additivity tolerance (`_ADDITIVITY_TOLERANCE = 1e-6` on
/// the 0-1 association scale) rescaled to score points. Reused verbatim so
/// the client never invents a conflicting numerical policy.
const double _additivityTolerancePoints = 1e-4;

/// Presentation-only negligible-measurement rule: a contribution whose
/// absolute size falls below one display unit (0.05 points would print as
/// "0.0 pts") is never shown as an individual row. Display only — the model
/// and SHAP computation still use every feature, and the category's
/// remainder row keeps the totals reconciled.
const double _negligiblePoints = 0.05;

/// How many individual measurements a category panel may list.
const int _maxVisibleMeasurements = 3;

/// An opposing (sign-flipped) measurement is surfaced alongside the top
/// contributors when it is materially large: at least 1 point, and at least
/// a fifth of the category's largest displayed contribution. This stops a
/// mixed group from reading as uniformly positive or negative.
const double _opposingMinPoints = 1.0;
const double _opposingShareOfDominant = 0.2;

/// The backend's category keys → the entrepreneur-facing name, one-line
/// description and Material Symbol. The keys and the grouping itself are the
/// backend's (`group_contributions()`); only the display wording is local.
/// A key the backend adds but this table does not know falls back to the
/// backend's own label, so it still renders rather than disappearing.
const Map<String, (String, String, String)> _categoryDisplay = {
  'population': (
    'Potential customers',
    'Population, age groups and population measurements',
    'groups',
  ),
  'demand_generators': (
    'Nearby business activity',
    'Shopping malls, offices, schools and other destinations',
    'storefront',
  ),
  'accessibility': (
    'Accessibility and transport',
    'Road networks, walking access and public transport',
    'directions_bus',
  ),
  'residential': (
    'Residential environment',
    'Residential buildings and surrounding land coverage',
    'home',
  ),
  'parking': (
    'Parking availability',
    'Number and proximity of parking facilities',
    'local_parking',
  ),
  'competitors': (
    'Surrounding competition',
    'Existing F&B businesses in the surrounding area',
    'restaurant',
  ),
  'other': (
    'Other location factors',
    'Remaining model measurements',
    'category',
  ),
};

/// One business consideration per category and direction (positive first).
/// Deterministic — no generated text — and hedged: possibilities and checks,
/// never guarantees. Keyed by the backend's category keys; the previous
/// presentation matched a `housing` key the backend has never sent, so
/// residential explanations never fired. Fixed by construction here.
const Map<String, (String, String)> _categoryConsideration = {
  'population': (
    'More people living nearby may mean a larger base of potential customers.',
    'Fewer people living nearby may mean a smaller local customer base.',
  ),
  'demand_generators': (
    'Nearby destinations can bring regular foot traffic and potential '
        'customers to the area.',
    'Fewer nearby destinations may mean less passing foot traffic.',
  ),
  'accessibility': (
    'Road and transport links can make the site easier for customers to '
        'reach.',
    'Weaker transport links can make the site harder for customers to reach.',
  ),
  'residential': (
    'Nearby homes can support regular repeat visits from local residents.',
    'Check during your site visit whether the surrounding residents form a '
        'suitable customer base for your concept.',
  ),
  'parking': (
    'Nearby parking can make visits easier for customers who drive.',
    'Check actual parking capacity, availability and convenience during your '
        'site visit.',
  ),
  'competitors': (
    'Existing F&B businesses can indicate proven demand in this area.',
    'Competing outlets may take a share of the same customers.',
  ),
  'other': (
    'These remaining measurements still shape the score alongside the main '
        'groups.',
    'These remaining measurements still shape the score alongside the main '
        'groups.',
  ),
};

/// Measurement-row icons by feature-name prefix, most specific first.
/// Presentation only: a technical name the table does not recognise keeps
/// the category icon. Prefixes mirror the backend's feature catalogue
/// (`malls_count_*`, `road_length_density_*`, `fnb_competitors_*`, …).
const List<(String, String)> _measurementIconRules = [
  ('malls', 'storefront'),
  ('supermarket', 'shopping_cart'),
  ('retail', 'storefront'),
  ('office', 'apartment'),
  ('school', 'school'),
  ('universit', 'school'),
  ('hospital', 'local_hospital'),
  ('transit', 'directions_bus'),
  ('weekday', 'directions_bus'),
  ('walk_reachable', 'directions_walk'),
  ('walkway', 'directions_walk'),
  ('isochrone', 'route'),
  ('road', 'add_road'),
  ('parking', 'local_parking'),
  ('fnb', 'restaurant'),
  ('cafe', 'local_cafe'),
  ('restaurant', 'restaurant'),
  ('fast_food', 'lunch_dining'),
  ('bakery', 'bakery_dining'),
  ('residential', 'home'),
  ('landscan', 'groups'),
  ('worldpop', 'groups'),
  ('pop', 'groups'),
];

String _measurementIcon(String technical) {
  for (final (prefix, icon) in _measurementIconRules) {
    if (technical.startsWith(prefix)) return icon;
  }
  return 'category';
}

/// Points rescale: the API carries raw SHAP units; the UI speaks in score
/// points, matching how the dial itself is produced (raw × 100).
double _pointsOf(double raw) => raw * 100;

String _oneDecimal(double value) => value.toStringAsFixed(1);

String _signedOneDecimal(double value) {
  if (value > 0) return '+${value.toStringAsFixed(1)}';
  if (value < 0) return '-${value.abs().toStringAsFixed(1)}';
  return value.toStringAsFixed(1);
}

/// Full-precision form for `title` attributes, so the printed one-decimal
/// values never hide what the calculation actually used.
String _full(double value) => value.toStringAsFixed(4);

/// Spoken form for aria-labels: "plus 20.0" / "minus 3.0" / "no change".
String _spoken(double value) {
  if (value > 0) return 'plus ${value.abs().toStringAsFixed(1)}';
  if (value < 0) return 'minus ${value.abs().toStringAsFixed(1)}';
  return 'no change';
}

String _tone(double value) {
  if (value > _negligiblePoints) return 'is-up';
  if (value < -_negligiblePoints) return 'is-down';
  return 'is-flat';
}

/// The interactive grouped explanation of the location score: how the
/// backend's own SHAP decomposition, aggregated into the backend's own
/// feature categories, combined into the final number.
///
/// Presentation-only redesign. Every number on screen comes from the
/// insights payload — the reference score from [InsightExplanation.baseValue],
/// each category's points from [InsightCategory.contribution], the final
/// score from [InsightExplanation.output] and the dial value from
/// [LocationScore.value]. Nothing is recomputed, re-grouped or invented
/// client-side; `_pointsOf` is the single ×100 rescale.
///
/// Mathematical contract, validated before the breakdown is shown
/// (see [_Breakdown.tryBuild]):
///
///     reference (baseValue × 100) + Σ category points = output × 100
///
/// Unavailable categories are omitted entirely — never rendered as zero —
/// and a pending or failed SHAP payload shows the backend's own message
/// instead of a fabricated breakdown.
///
/// Selection state: the largest category is selected on load; switching
/// selection is pure client state — no request, no recomputation — and the
/// selection resets when the displayed property changes.
class GroupedLocationExplanation extends StatefulComponent {
  final PropertyInsights insights;

  const GroupedLocationExplanation({super.key, required this.insights});

  @override
  State<GroupedLocationExplanation> createState() =>
      _GroupedLocationExplanationState();
}

class _GroupedLocationExplanationState
    extends State<GroupedLocationExplanation> {
  /// The selected category key, or `null` for the default (largest).
  String? _selectedKey;

  /// The property the current selection was made for. A stale selection must
  /// never survive a property switch, so [build] resets when this drifts.
  String? _selectionPropertyId;

  @override
  void didUpdateComponent(GroupedLocationExplanation oldComponent) {
    super.didUpdateComponent(oldComponent);
    if (oldComponent.insights.propertyId != component.insights.propertyId) {
      _selectedKey = null;
      _selectionPropertyId = null;
    }
  }

  void _select(String key) {
    setState(() {
      _selectedKey = key;
      _selectionPropertyId = component.insights.propertyId;
    });
  }

  @override
  Component build(BuildContext context) {
    final insights = component.insights;
    if (_selectionPropertyId != null &&
        _selectionPropertyId != insights.propertyId) {
      // Belt-and-braces guard: didUpdateComponent covers component swaps,
      // this covers any rebuild path without it. A new property must never
      // inherit the previous property's selected category.
      _selectedKey = null;
      _selectionPropertyId = null;
    }

    final breakdown = _Breakdown.tryBuild(insights, insights.explanation);

    return section(
      classes: 'sw-why',
      attributes: const {'aria-label': 'Why this area received its score'},
      [
        if (breakdown == null)
          _emptyState(insights)
        else ...[
          div(classes: 'sw-why__grid', [
            _leftPanel(breakdown, insights),
            _rightPanel(_selectView(breakdown)),
          ]),
        ],
        _researchNote(),
      ],
    );
  }

  /// The category the right panel shows: the entrepreneur's selection when
  /// still valid, otherwise the largest category (already the breakdown's
  /// default).
  _CategoryView _selectView(_Breakdown breakdown) {
    final key = _selectedKey;
    if (key != null) {
      for (final view in breakdown.categories) {
        if (view.key == key) return view;
      }
    }
    return breakdown.defaultView;
  }

  // ------------------------------------------------------------------ panels

  Component _leftPanel(_Breakdown breakdown, PropertyInsights insights) {
    final selected = _selectView(breakdown);
    final score = insights.score;
    final heading = score == null
        ? 'How this location received its score'
        : 'How this location received ${score.value}/100';

    return article(classes: 'sw-why__left', [
      h2(classes: 'sw-why__title', attributes: const {'id': 'sw-why-title'}, [
        Component.text(heading),
      ]),
      p(classes: 'sw-why__lede', [
        Component.text(
          'The model combines geographical measurements into location '
          'factors. Each factor can increase or decrease the location '
          'similarity score.',
        ),
      ]),
      div(classes: 'sw-why__ref-row', [
        span(
          attributes: {
            'title': 'SHAP base value ${_full(breakdown.baseValueRaw)} × 100 '
                '= ${_full(breakdown.reference)} points',
          },
          [Component.text('Model reference score (average area)')],
        ),
        strong([Component.text('${_oneDecimal(breakdown.reference)} points')]),
      ]),
      div(classes: 'sw-why__cats', attributes: const {'role': 'list'}, [
        for (final view in breakdown.categories)
          _categoryRow(view, view.key == selected.key),
      ]),
      div(classes: 'sw-why__final', [
        span(classes: 'sw-why__final-label', [
          // 'calculate' rather than 'calculator': the Google-served static
          // font instance this site pins does not carry the newer ligature.
          const Icon('calculate', size: 'sm'),
          Component.text('Final location score'),
        ]),
        span(
          classes: 'sw-why__final-equation',
          attributes: {
            'title': 'SHAP output ${_full(breakdown.outputRaw)} × 100 = '
                '${_full(breakdown.finalScore)} points; shown to one decimal '
                'place',
          },
          [Component.text(breakdown.equation)],
        ),
        strong(classes: 'sw-why__final-score', [
          Component.text(
            score == null
                ? '${_oneDecimal(breakdown.finalScore)} / 100'
                : '${score.value} / ${score.scale}',
          ),
        ]),
      ]),
    ]);
  }

  Component _categoryRow(_CategoryView view, bool selected) {
    return button(
      classes:
          'sw-why__cat ${view.tone}${selected ? ' is-selected' : ''}',
      attributes: {
        'type': 'button',
        'role': 'listitem',
        'aria-pressed': '$selected',
        'title': '${view.name}: ${_signedOneDecimal(view.points)} points '
            '(${view.category.featureCount} measurements)',
      },
      events: events(onClick: () => _select(view.key)),
      [
        span(
          classes: 'sw-why__cat-icon',
          attributes: const {'aria-hidden': 'true'},
          [Icon(view.icon)],
        ),
        span(classes: 'sw-why__cat-text', [
          strong([Component.text(view.name)]),
          small([Component.text(view.description)]),
        ]),
        span(
          classes: 'sw-why__cat-track',
          attributes: const {'aria-hidden': 'true'},
          [
            span(
              classes: 'sw-why__cat-bar',
              attributes: {
                'style': '--w:${view.barShare.toStringAsFixed(2)}%',
              },
              const [],
            ),
          ],
        ),
        strong(
          classes: 'sw-why__cat-points',
          attributes: {
            'aria-label': 'Contribution ${_spoken(view.points)} points',
          },
          [Component.text('${_signedOneDecimal(view.points)} pts')],
        ),
        span(
          classes: 'sw-why__cat-chevron',
          attributes: const {'aria-hidden': 'true'},
          [const Icon('chevron_right', size: 'sm')],
        ),
      ],
    );
  }

  Component _rightPanel(_CategoryView view) {
    final visible = _visibleMeasurements(view);
    final remainingCount = view.category.featureCount - visible.length;
    final displayedPoints =
        visible.fold<double>(0, (sum, m) => sum + m.points);
    final remainingPoints = view.points - displayedPoints;

    return aside(classes: 'sw-why__right', [
      header(classes: 'sw-why__detail-head', [
        span(
          classes: 'sw-why__detail-icon',
          attributes: const {'aria-hidden': 'true'},
          [Icon(view.icon)],
        ),
        h3(classes: 'sw-why__detail-name', [Component.text(view.name)]),
      ]),
      div(classes: 'sw-why__detail-badges', [
        span(classes: 'sw-why__pill ${view.tone}', [
          Component.text('${_signedOneDecimal(view.points)} points'),
        ]),
        span(classes: 'sw-why__pill sw-why__pill--meta', [
          Component.text('${view.category.featureCount} measurements'),
        ]),
      ]),
      p(classes: 'sw-why__detail-lede', [
        Component.text(_netInfluenceLede(view.points)),
      ]),
      h4(classes: 'sw-why__sub', [Component.text('Key measurements in this group')]),
      if (visible.isEmpty)
        p(classes: 'sw-why__none', [
          Component.text(
            'No single measurement in this group stands out at the displayed '
            'precision; their combined effect is what you see in the '
            'contribution list.',
          ),
        ])
      else
        div(classes: 'sw-why__measurements', attributes: const {'role': 'list'}, [
          for (final measurement in visible) _measurementRow(measurement),
        ]),
      if (remainingCount > 0)
        div(
          classes: 'sw-why__remainder',
          attributes: {
            'title': 'Combined contribution of the $remainingCount '
                'measurements not shown individually',
          },
          [
            span([
              Component.text(
                'Other measurements in this group ($remainingCount):',
              ),
            ]),
            strong([Component.text('${_signedOneDecimal(remainingPoints)} pts')]),
          ],
        ),
      aside(classes: 'sw-why__interpret', [
        span(
          classes: 'sw-why__interpret-icon',
          attributes: const {'aria-hidden': 'true'},
          [const Icon('info', size: 'sm')],
        ),
        div(classes: 'sw-why__interpret-body', [
          h4([Component.text('Interpretation')]),
          p([Component.text(_interpretation(view, visible))]),
        ]),
      ]),
    ]);
  }

  Component _measurementRow(_MeasurementView measurement) {
    final factor = measurement.factor;
    final measured = factor.valueDisplay.trim();
    final hasMeasured = measured.isNotEmpty && measured != 'not measured';

    return div(
      classes: 'sw-why__measurement',
      attributes: {
        'role': 'listitem',
        'aria-label': '${factor.label}, '
            '${hasMeasured ? 'measured $measured' : 'not measured'}. '
            'Contribution ${_spoken(measurement.points)} points.',
      },
      [
        span(
          classes: 'sw-why__m-icon',
          attributes: const {'aria-hidden': 'true'},
          [Icon(_measurementIcon(factor.technical), size: 'sm')],
        ),
        span(classes: 'sw-why__m-text', [
          strong([Component.text(factor.label)]),
          small([
            Component.text(
              hasMeasured ? 'Measured: $measured' : 'Not measured',
            ),
          ]),
        ]),
        strong(classes: 'sw-why__m-points ${_tone(measurement.points)}', [
          Component.text('${_signedOneDecimal(measurement.points)} pts'),
        ]),
      ],
    );
  }

  Component _emptyState(PropertyInsights insights) {
    return div(classes: 'sw-why__empty', [
      span(
        classes: 'sw-why__empty-icon',
        attributes: const {'aria-hidden': 'true'},
        [const Icon('info', size: 'sm')],
      ),
      p([Component.text(_unavailableMessage(insights))]),
    ]);
  }

  Component _researchNote() {
    return p(classes: 'sw-why__note', [
      span(
        classes: 'sw-why__note-icon',
        attributes: const {'aria-hidden': 'true'},
        [const Icon('info', size: 'sm')],
      ),
      span([
        Component.text(
          'Note: These explanations describe how the model made its '
          'prediction. They provide useful considerations for your decision, '
          'but do not guarantee sales, customer numbers or business success.',
        ),
      ]),
    ]);
  }

  // ------------------------------------------------ presentation helpers

  String _netInfluenceLede(double points) {
    if (points.abs() < _negligiblePoints) {
      return 'This group had limited net influence on the score: its '
          'measurements largely balanced out. Limited influence is not the '
          'same as irrelevant.';
    }
    return points > 0
        ? 'This group increased the location similarity score.'
        : 'This group lowered the location similarity score.';
  }

  /// The rows shown in the category panel: up to three meaningful
  /// contributors, plus one material opposing influence when present (see
  /// [_opposingMinPoints]). Presentation-only filtering — the model and SHAP
  /// still use every feature, and the remainder row reconciles the total.
  List<_MeasurementView> _visibleMeasurements(_CategoryView view) {
    final sorted = [...view.category.factors]
      ..sort((x, y) => y.contribution.abs().compareTo(x.contribution.abs()));
    final meaningful = [
      for (final factor in sorted)
        if (_pointsOf(factor.contribution).abs() >= _negligiblePoints)
          _MeasurementView(factor, _pointsOf(factor.contribution)),
    ];
    final visible = meaningful.take(_maxVisibleMeasurements).toList();
    if (visible.isEmpty) return const [];

    final dominantSign =
        visible.first.points > 0 ? 1 : (visible.first.points < 0 ? -1 : 0);
    if (dominantSign == 0) return visible;
    final largest =
        visible.map((m) => m.points.abs()).fold<double>(0, (m, v) => v > m ? v : m);
    final threshold = largest * _opposingShareOfDominant;
    for (final candidate in meaningful.skip(_maxVisibleMeasurements)) {
      // Opposite sign to the dominant direction, and materially large.
      if (candidate.points * dominantSign >= 0) continue;
      if (candidate.points.abs() < _opposingMinPoints) continue;
      if (candidate.points.abs() < threshold) continue;
      return [...visible, candidate]
        ..sort((x, y) => y.points.abs().compareTo(x.points.abs()));
    }
    return visible;
  }

  /// Deterministic, feature-aware interpretation: net influence, the
  /// category's business consideration, and the single measurement that
  /// contributed most. No generated text, no causal claims, and unmeasured
  /// values are never presented as observed — the research note under the
  /// panels carries the limitation statement.
  String _interpretation(_CategoryView view, List<_MeasurementView> visible) {
    final consideration = _categoryConsideration[view.key];
    final businessLine = view.points < -_negligiblePoints
        ? (consideration?.$2 ?? '')
        : (consideration?.$1 ?? '');

    if (visible.isEmpty) {
      return [
        _netInfluenceLede(view.points),
        if (businessLine.isNotEmpty) businessLine,
        'None of the individual measurements reaches the display precision; '
            'their combined effect is shown in the contribution list.',
      ].where((part) => part.isNotEmpty).join(' ');
    }

    final strongest = visible.first;
    final measured = strongest.factor.valueDisplay.trim();
    final measuredPhrase =
        (measured.isNotEmpty && measured != 'not measured')
            ? ' ($measured)'
            : '';
    final direction = strongest.points > 0 ? 'added' : 'removed';

    return [
      _netInfluenceLede(view.points),
      if (businessLine.isNotEmpty) businessLine,
      'The largest influence in this group was '
          '${strongest.factor.label}$measuredPhrase, which $direction about '
          '${strongest.points.abs().toStringAsFixed(1)} points.',
    ].join(' ');
  }

  String _unavailableMessage(PropertyInsights insights) {
    return insights.reason?.message ??
        'An explanation is not available for this property. The score above '
            'remains the model\'s own output.';
  }
}

// ---------------------------------------------------------------- view models

/// One selectable category row. [order] preserves the backend's category
/// order as the tie-break, so equal magnitudes never shuffle between loads.
class _CategoryView {
  final InsightCategory category;
  final String key;
  final String name;
  final String description;
  final String icon;
  final double points;
  final int order;
  final double barShare;

  const _CategoryView({
    required this.category,
    required this.key,
    required this.name,
    required this.description,
    required this.icon,
    required this.points,
    required this.order,
    required this.barShare,
  });

  String get tone => _tone(points);
}

/// One individually displayed measurement.
class _MeasurementView {
  final InsightFactor factor;
  final double points;

  const _MeasurementView(this.factor, this.points);
}

/// The validated breakdown for one property, or `null` when it must be
/// withheld. Building this is pure: same payload in, same view out.
class _Breakdown {
  /// Raw (un-rescaled) SHAP values, kept for the full-precision titles.
  final double baseValueRaw;
  final double outputRaw;

  /// Points-scale derived values (×100).
  final double reference;
  final double finalScore;
  final List<_CategoryView> categories;

  const _Breakdown({
    required this.baseValueRaw,
    required this.outputRaw,
    required this.reference,
    required this.finalScore,
    required this.categories,
  });

  /// The panel opens on the category that moved the score the most — the
  /// list is already sorted by absolute contribution.
  _CategoryView get defaultView => categories.first;

  /// Builds the view when the payload is complete and consistent:
  ///
  /// * the score and explanation are both available, and the explanation
  ///   passed the backend's additivity check (`additivity_ok` — the backend
  ///   also verifies its output matches the displayed score, so no second
  ///   numerical policy is invented here);
  /// * reference + Σ category points reproduces `output × 100` within the
  ///   backend's own tolerance (rescaled to points);
  /// * at least one category has factors.
  ///
  /// Returns `null` otherwise — the UI then shows the honest empty state
  /// instead of a breakdown that does not reconcile.
  static _Breakdown? tryBuild(
    PropertyInsights insights,
    InsightExplanation? explanation,
  ) {
    if (insights.score == null || explanation == null) return null;
    if (!explanation.additivityOk) return null;
    if (explanation.factors.isEmpty) return null;

    final reference = explanation.baseValue * 100;
    final target = explanation.output * 100;

    final available = <(int, InsightCategory)>[
      for (final (index, category) in insights.categories.indexed)
        if (category.available) (index, category),
    ];
    if (available.isEmpty) return null;

    final sumPoints = available
            .fold<double>(0, (sum, pair) => sum + pair.$2.contribution) *
        100;
    final reconstructed = reference + sumPoints;
    if ((reconstructed - target).abs() > _additivityTolerancePoints) {
      return null;
    }

    final largest = available
        .map((pair) => (pair.$2.contribution * 100).abs())
        .fold<double>(0, (m, v) => v > m ? v : m);

    final views = <_CategoryView>[
      for (final (order, category) in available) _buildView(category, order, largest),
    ]..sort((x, y) {
        final byMagnitude = y.points.abs().compareTo(x.points.abs());
        if (byMagnitude != 0) return byMagnitude;
        return x.order.compareTo(y.order);
      });

    return _Breakdown(
      baseValueRaw: explanation.baseValue,
      outputRaw: explanation.output,
      reference: reference,
      finalScore: target,
      categories: views,
    );
  }

  static _CategoryView _buildView(
    InsightCategory category,
    int order,
    double largestPoints,
  ) {
    final spec = _categoryDisplay[category.key];
    final points = category.contribution * 100;
    final share = largestPoints <= 0
        ? 0.0
        : ((points.abs() / largestPoints) * 100).clamp(2.0, 100.0);
    return _CategoryView(
      category: category,
      key: category.key,
      name: spec?.$1 ?? category.label,
      description: spec?.$2 ?? '',
      icon: spec?.$3 ?? 'category',
      points: points,
      order: order,
      barShare: share,
    );
  }

  /// `65.0 + 36.0 - 7.0 = 94.0`, built from the unrounded totals. Signs are
  /// real: positive categories add, negative categories subtract, and no
  /// value is nudged to make the printed numbers reconcile.
  String get equation {
    final positive = categories
        .where((c) => c.points > 0)
        .fold<double>(0, (sum, c) => sum + c.points);
    final negative = categories
        .where((c) => c.points < 0)
        .fold<double>(0, (sum, c) => sum + c.points);

    final parts = <String>[_oneDecimal(reference)];
    if (positive > 0) parts.add('+ ${_oneDecimal(positive)}');
    if (negative < 0) parts.add('- ${_oneDecimal(negative.abs())}');
    if (positive == 0 && negative == 0) parts.add('+ 0.0');
    return '${parts.join(' ')} = ${_oneDecimal(finalScore)}';
  }
}
