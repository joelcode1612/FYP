/// Platform-independent vocabulary for the Entrepreneur recommendation
/// filters — the one definition the Flutter app and the Jaspr web app both
/// render.
///
/// The web Recommendations page used descriptive preset choices ("Easy —
/// within 500 m walk", "Plenty — 5+ nearby facilities") while the mobile
/// filter sheet generated numeric labels straight from the backend facet
/// ranges ("Up to 500 m", "At least 3 facilities"). The two surfaces therefore
/// offered different words for the same request fields, and neither warned the
/// entrepreneur that the underlying values were identical.
///
/// This module holds the shared answer:
///
///  * [RecommendationFilterVocabulary.presetChoices] — the descriptive preset
///    options for the three bound-based advanced filters, each carrying the
///    exact numeric boundaries sent to `POST /api/v1/recommendations/search`;
///  * [RecommendationFilterVocabulary.friendlyPopulationRanges] — relative
///    resident labels ("Low", "Moderate", …) derived from the actual backend
///    facet ranges, never from invented thresholds;
///  * [RecommendationFilterVocabulary.savedChoiceLabel] — how a saved numeric
///    selection the current facets no longer generate is described, so a
///    custom criterion is shown accurately instead of being replaced;
///  * [RecommendationFilterVocabulary.caption] and the chip label helpers —
///    the form captions and applied-filter wording both platforms use.
///
/// Everything here is presentation support only: it names and labels choices,
/// it does not rank, filter, or talk to the network. The request fields and
/// their wire names are owned by `RecommendationSearchRequest` and are
/// unchanged by this vocabulary.
///
/// Framework rules: no Flutter import and no Jaspr import. Both apps consume
/// this file through the `shared_logic` barrel.
library;

import '../../domain/entities/recommendation_search.dart' show FacetRangeOption;

/// One preset filter choice: the display label both platforms show, and the
/// exact numeric boundaries the search request carries for it.
///
/// A null bound is an open side: `transitMaxM` presets leave `min` null, and
/// `nearbyParkingMin` presets leave `max` null — exactly the sides the backend
/// field reads.
class RecommendationFilterChoice {
  /// Inclusive lower boundary sent to the backend, or null for "no floor".
  final double? min;

  /// Inclusive upper boundary sent to the backend, or null for "no ceiling".
  final double? max;

  /// The descriptive option text, identical on Flutter and Jaspr.
  final String label;

  const RecommendationFilterChoice(this.min, this.max, this.label);

  /// The `"min|max"` dropdown value both platforms submit. Empty when both
  /// bounds are open, which is how every dropdown spells "no preference".
  String get key => recommendationRangeKey(min, max);
}

/// The `"min|max"` identity used by every range dropdown on both platforms
/// (monthly rental, floor space and the advanced range fields).
///
/// An empty key means "no preference": both request boundaries are cleared.
/// The format matches [FacetRangeOption.key], so a preset choice, a backend
/// facet option and a saved selection are comparable as plain strings.
String recommendationRangeKey(double? min, double? max) =>
    (min == null && max == null) ? '' : '${min ?? ''}|${max ?? ''}';

/// The shared recommendation filter vocabulary.
///
/// Static and const on purpose: the definitions are data, both apps read them
/// without construction, and a shared instance could not make two platform
/// renderers agree any better than the constants do.
abstract final class RecommendationFilterVocabulary {
  /// Backend advanced-filter field keys, exactly as the facets payload and
  /// `RecommendationSearchRequest` spell them.
  static const floorLevel = 'floor_level';
  static const transitWalkM = 'transit_walk_m';
  static const nearbyParking500m = 'nearby_parking_500m';
  static const fnbCompetition500m = 'fnb_competition_500m';
  static const demandGenerator = 'demand_generator';
  static const surroundingPopulation1000m = 'surrounding_population_1000m';

  /// The advanced fields both platforms render in the same order, so the two
  /// forms present the same controls in the same sequence.
  static const advancedKeys = <String>[
    transitWalkM,
    nearbyParking500m,
    fnbCompetition500m,
    demandGenerator,
    surroundingPopulation1000m,
  ];

  /// Public transport access — walk distance to the nearest stop.
  ///
  /// `min` is open on purpose: the backend field is `transit_max_m`.
  static const transitWalkChoices = <RecommendationFilterChoice>[
    RecommendationFilterChoice(null, 500, 'Easy — within 500 m walk'),
    RecommendationFilterChoice(null, 1000, 'Nearby — within 1 km walk'),
  ];

  /// Nearby public parking within 500 m — how many facilities count as enough.
  ///
  /// `max` is open on purpose: the backend field is `nearby_parking_min`.
  static const nearbyParkingChoices = <RecommendationFilterChoice>[
    RecommendationFilterChoice(1, null, 'Preferred — 1+ nearby facility'),
    RecommendationFilterChoice(3, null, 'More options — 3+ nearby facilities'),
    RecommendationFilterChoice(5, null, 'Plenty — 5+ nearby facilities'),
  ];

  /// Competition tolerance within 500 m — how many F&B outlets are acceptable.
  ///
  /// `min` is open on purpose: the backend field is `fnb_competition_max`.
  static const fnbCompetitionChoices = <RecommendationFilterChoice>[
    RecommendationFilterChoice(null, 5, 'Low — up to 5 F&B outlets'),
    RecommendationFilterChoice(null, 10, 'Moderate — up to 10 F&B outlets'),
    RecommendationFilterChoice(null, 20, 'Higher — up to 20 F&B outlets'),
  ];

  /// The descriptive preset choices for [key], or null when the field has no
  /// preset and renders from the backend facets instead.
  ///
  /// `demand_generator` is a backend-defined choice list and
  /// `surrounding_population_1000m` is labelled from live facet ranges, so
  /// neither appears here.
  static List<RecommendationFilterChoice>? presetChoices(String key) =>
      switch (key) {
        transitWalkM => transitWalkChoices,
        nearbyParking500m => nearbyParkingChoices,
        fnbCompetition500m => fnbCompetitionChoices,
        _ => null,
      };

  /// Relative resident labels for the population facet, derived from the
  /// ranges the backend actually generated for the current filter context.
  ///
  /// Each returned option keeps the backend range's own bounds, count and
  /// `generated` flag — only the display label is replaced — so a choice still
  /// sends exactly the minimum and maximum population values the backend
  /// offered. No threshold is invented here: the level names describe where a
  /// range sits among the ranges this context produced, not a fixed number of
  /// residents.
  ///
  /// The level vocabulary follows the option count:
  ///
  ///  * one range — "Only available range";
  ///  * two — Low, High;
  ///  * three — Low, Moderate, High;
  ///  * four — Low, Moderate, High, Very high;
  ///  * five — Very low, Low, Moderate, High, Very high;
  ///  * more — "Population level N of M", so no range is left unnamed.
  static List<FacetRangeOption> friendlyPopulationRanges(
    List<FacetRangeOption> ranges,
  ) {
    if (ranges.isEmpty) return const [];
    final ordered = [...ranges]
      ..sort((left, right) => left.min.compareTo(right.min));
    final levels = switch (ordered.length) {
      1 => const ['Only available range'],
      2 => const ['Low', 'High'],
      3 => const ['Low', 'Moderate', 'High'],
      4 => const ['Low', 'Moderate', 'High', 'Very high'],
      5 => const ['Very low', 'Low', 'Moderate', 'High', 'Very high'],
      _ => List<String>.generate(
        ordered.length,
        (index) => 'Population level ${index + 1} of ${ordered.length}',
      ),
    };
    return [
      for (var i = 0; i < ordered.length; i++)
        FacetRangeOption(
          min: ordered[i].min,
          max: ordered[i].max,
          label: levels[i],
          total: ordered[i].total,
          generated: ordered[i].generated,
        ),
    ];
  }

  /// How a saved numeric selection the current facets no longer generate is
  /// described in the dropdown, on both platforms.
  ///
  /// A stored preference may carry a custom bound that is not one of the
  /// preset choices or the ranges this context produced. The honest wording
  /// keeps the criterion visible with its real meaning until the entrepreneur
  /// changes or clears it — the value is never silently rounded or replaced.
  ///
  /// [selected] is the raw dropdown value — a `"min|max"` pair for the range
  /// fields, or the backend value id for `floor_level` and `demand_generator`.
  /// A value this vocabulary does not name is described as itself rather than
  /// dropped, so a saved choice can never silently turn into another one.
  static String savedChoiceLabel(String key, String selected) {
    final bounds = FacetRangeOption.boundsFromKey(selected);
    final min = bounds.min;
    final max = bounds.max;
    String amount(double value) => value == value.roundToDouble()
        ? value.toStringAsFixed(0)
        : value.toString();
    if (key == transitWalkM && max != null) {
      return 'Saved choice — within ${amount(max)} m walk';
    }
    if (key == nearbyParking500m && min != null) {
      return 'Saved choice — ${amount(min)}+ parking facilities';
    }
    if (key == fnbCompetition500m && max != null) {
      return 'Saved choice — up to ${amount(max)} F&B outlets';
    }
    if (key == surroundingPopulation1000m) {
      if (min != null && max != null) {
        return 'Saved choice — ${amount(min)}–${amount(max)} residents';
      }
      if (min != null) {
        return 'Saved choice — at least ${amount(min)} residents';
      }
      if (max != null) {
        return 'Saved choice — up to ${amount(max)} residents';
      }
    }
    return 'Saved choice — $selected';
  }

  /// The form caption for an advanced field. Four fields use a caption that
  /// names the measurement radius, which the backend label alone does not;
  /// every other field keeps the backend's own label.
  static String caption(String key, String backendLabel) => switch (key) {
    nearbyParking500m => 'Nearby public parking (500 m)',
    fnbCompetition500m => 'Competition tolerance (500 m)',
    demandGenerator => 'Nearby places that attract visitors',
    surroundingPopulation1000m => 'Residents nearby (1 km)',
    _ => backendLabel,
  };

  /// Applied-filter chip for the public-transport walk bound. Empty when the
  /// filter is not applied, so callers can filter the chip out with `if`.
  static String transitChipLabel(double? transitMaxM) => transitMaxM == null
      ? ''
      : 'Transit within ${_amount(transitMaxM)} m';

  /// Applied-filter chip for the nearby-parking minimum. Empty when unapplied.
  static String nearbyParkingChipLabel(double? nearbyParkingMin) =>
      nearbyParkingMin == null
          ? ''
          : 'Parking from ${_amount(nearbyParkingMin)}';

  /// Applied-filter chip for the F&B competition ceiling. Empty when
  /// unapplied.
  static String fnbCompetitionChipLabel(double? fnbCompetitionMax) =>
      fnbCompetitionMax == null
          ? ''
          : 'F&B outlets up to ${_amount(fnbCompetitionMax)}';

  /// Applied-filter chip for a demand generator. The backend value is echoed
  /// verbatim for a key this vocabulary does not name — an unknown generator
  /// is still a real applied filter and must stay removable.
  static String demandGeneratorChipLabel(String value) => switch (value) {
    'malls_1000m' => 'Malls within 1 km',
    'offices_500m' => 'Offices within 500 m',
    'universities_500m' => 'Universities within 500 m',
    _ => value,
  };

  /// Applied-filter chip for the residents-nearby bounds.
  ///
  /// Both boundaries are stated when both are applied, and a bounded maximum
  /// is never rendered as an open-ended value — "up to 4,500" says the ceiling
  /// the request actually carries, where an open-ended phrasing would hide it.
  static String populationChipLabel(double? min, double? max) {
    if (min != null && max != null) {
      return 'Population ${_amount(min)}–${_amount(max)}';
    }
    if (min != null) return 'Population ${_amount(min)}+';
    if (max != null) return 'Population up to ${_amount(max)}';
    return '';
  }

  /// Applied-filter chip for the floor level. The backend value is the label
  /// both platforms show.
  static String floorLevelChipLabel(String floorLevel) => floorLevel;

  static String _amount(double value) => value == value.roundToDouble()
      ? value.toStringAsFixed(0)
      : value.toString();
}
