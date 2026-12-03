// SITEWISE_ENTREPRENEUR_LOCATION_TABS_V1
//
// Mobile equivalent of the web Property Details "Location decision guide".
// Every value comes from an existing backend payload: the property insights
// model, the authorised evidence reader, the location analysis state or a
// persisted personalised recommendation explanation. Nothing is computed here.
//
// Entrepreneur-only. This widget is never mounted for agentView/ownerPreview.
import 'package:flutter/material.dart';
import 'package:shared_logic/shared_logic.dart';

import 'package:fyp/core/theme/sitewise_m3.dart';
import 'package:fyp/core/theme/sitewise_theme.dart';
import 'package:fyp/features/assessment/presentation/widgets/mobile_insights_panel.dart';
import 'package:fyp/features/listing/domain/property_evidence.dart';
import 'package:fyp/shared/presentation/widgets/sitewise_location_measurements.dart';

/// One honest comparison row, with the same three statuses the web uses.
enum _MatchStatus { matched, review, notEnough }

class _MatchRow {
  final String name;
  final String yourValue;
  final String propertyValue;
  final _MatchStatus status;
  final String? note;

  const _MatchRow({
    required this.name,
    required this.yourValue,
    required this.propertyValue,
    required this.status,
    this.note,
  });
}

class EntrepreneurLocationTabs extends StatefulWidget {
  final CommercialProperty property;
  final PropertyInsightsModel? insights;
  final PropertyEvidenceSnapshot? evidence;
  final LocationAnalysis? analysis;
  final PersonalisedExplanation? explanation;
  final RecommendationSearchRequest? appliedFilters;
  final String? businessType;

  const EntrepreneurLocationTabs({
    super.key,
    required this.property,
    this.insights,
    this.evidence,
    this.analysis,
    this.explanation,
    this.appliedFilters,
    this.businessType,
  });

  @override
  State<EntrepreneurLocationTabs> createState() =>
      _EntrepreneurLocationTabsState();
}

class _EntrepreneurLocationTabsState extends State<EntrepreneurLocationTabs> {
  int _tab = 0;

  static const _tabs = <({String label, String semantic, IconData icon})>[
    (
      label: 'Business match',
      semantic: 'Your business match',
      icon: Icons.fact_check_outlined,
    ),
    (
      label: 'Area score',
      semantic: 'Why this area score?',
      icon: Icons.insights_outlined,
    ),
    (label: 'Nearby', semantic: "What's nearby", icon: Icons.place_outlined),
  ];

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: <Widget>[
        SizedBox(
          height: 52,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 2),
            itemCount: _tabs.length,
            separatorBuilder: (_, _) => const SizedBox(width: 4),
            itemBuilder: (context, index) {
              final tab = _tabs[index];
              final selected = index == _tab;
              return Semantics(
                selected: selected,
                label: tab.semantic,
                child: SizedBox(
                  height: 52,
                  child: TextButton.icon(
                    onPressed: () => setState(() => _tab = index),
                    icon: Icon(tab.icon, size: 18),
                    label: Text(tab.label),
                    style:
                        TextButton.styleFrom(
                          foregroundColor: selected
                              ? SitewiseColors.action
                              : SitewiseColors.muted,
                          padding: const EdgeInsets.symmetric(horizontal: 12),
                          minimumSize: const Size(48, 48),
                        ).copyWith(
                          overlayColor: WidgetStateProperty.all(
                            SitewiseColors.action.withValues(alpha: .08),
                          ),
                        ),
                  ),
                ),
              );
            },
          ),
        ),
        Container(
          height: 2,
          margin: const EdgeInsets.symmetric(horizontal: 2),
          child: Row(
            children: <Widget>[
              for (var i = 0; i < _tabs.length; i++)
                Expanded(
                  child: Container(
                    color: i == _tab
                        ? SitewiseColors.action
                        : SitewiseColors.border,
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 16),
        switch (_tab) {
          0 => _businessMatch(),
          1 => _areaScore(),
          _ => _nearby(),
        },
      ],
    );
  }

  // -- Tab 1: business match -------------------------------------------------

  Widget _businessMatch() {
    final explanation = widget.explanation;
    if (explanation != null && explanation.propertyId == widget.property.id) {
      return _recordedExplanation(explanation);
    }
    final filters = widget.appliedFilters;
    if (filters == null) return _noContext();
    final rows = _filterRows(filters, widget.property);
    final evaluated = rows
        .where((r) => r.status != _MatchStatus.notEnough)
        .length;
    final matched = rows.where((r) => r.status == _MatchStatus.matched).length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const _GuideHeading(
          title: 'Your business match',
          body:
              'The filters you applied when you opened this property, '
              'compared with the listing’s own details. This is not a model score.',
        ),
        if (rows.isEmpty)
          const Text(
            'No applied filter can be checked against this listing.',
            style: TextStyle(fontSize: 14, color: SitewiseColors.muted),
          )
        else ...[
          Text(
            evaluated == 0
                ? 'None of your search filters can be checked against this listing’s details.'
                : '$matched of $evaluated checkable filters match this listing.',
            style: const TextStyle(fontSize: 14, color: SitewiseColors.ink),
          ),
          const SizedBox(height: 12),
          for (final row in rows) _matchTile(row),
        ],
        const SizedBox(height: 12),
        const _GuideNote(
          'Business type changes result order; target market cannot be '
          'checked from the property record.',
        ),
      ],
    );
  }

  Widget _recordedExplanation(PersonalisedExplanation explanation) {
    final components = explanation.components.values.toList();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        _GuideHeading(
          title: 'Your business match',
          body: explanation.selectedBusinessCategory == null
              ? 'Recorded result for this property. No saved business type was echoed by the recommendation.'
              : 'Recorded result for ${explanation.selectedBusinessCategory}.',
        ),
        if (explanation.preferenceMatchScore != null)
          _FactLine(
            label: 'Preference match',
            value:
                '${(explanation.preferenceMatchScore! * 100).toStringAsFixed(0)} / 100',
          ),
        if (explanation.rank != null)
          _FactLine(label: 'Your rank', value: '#${explanation.rank}'),
        const SizedBox(height: 8),
        for (final component in components)
          _matchTile(
            _MatchRow(
              name: component.name.isEmpty ? 'Preference' : component.name,
              yourValue: component.value == null
                  ? 'Not stated'
                  : '${(component.value! * 100).toStringAsFixed(0)} / 100',
              propertyValue: component.reason.isEmpty
                  ? 'See recorded result'
                  : component.reason,
              status: component.status == 'scored'
                  ? _MatchStatus.matched
                  : _MatchStatus.notEnough,
              note: component.caution,
            ),
          ),
        for (final caution in explanation.cautions)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: _GuideNote(caution),
          ),
        const SizedBox(height: 12),
        const _GuideNote(
          'Rows come from the saved recommendation’s rule engine. A preference '
          'that was not saved, or could not be scored, is shown as "Not enough '
          'data" — never as zero.',
        ),
      ],
    );
  }

  Widget _noContext() => const Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: <Widget>[
      _GuideHeading(
        title: 'Your business match',
        body:
            'Open this property from a personalised recommendation to '
            'compare it with your saved preferences.',
      ),
      _GuideNote(
        'Without a recommendation result or applied search filters there '
        'is no honest preference comparison to show.',
      ),
    ],
  );

  List<_MatchRow> _filterRows(
    RecommendationSearchRequest r,
    CommercialProperty p,
  ) {
    final rows = <_MatchRow>[];
    final state = (r.preferredState ?? '').trim();
    if (state.isNotEmpty) {
      final actual = p.state.trim();
      rows.add(
        _MatchRow(
          name: 'Preferred state',
          yourValue: state,
          propertyValue: actual.isEmpty ? 'Not provided' : actual,
          status: actual.toLowerCase() == state.toLowerCase()
              ? _MatchStatus.matched
              : _MatchStatus.review,
        ),
      );
    }
    final type = (r.propertyType ?? '').trim();
    if (type.isNotEmpty) {
      final actual = p.propertyType.trim();
      rows.add(
        _MatchRow(
          name: 'Property type',
          yourValue: type,
          propertyValue: actual.isEmpty ? 'Not provided' : actual,
          status: actual.toLowerCase() == type.toLowerCase()
              ? _MatchStatus.matched
              : _MatchStatus.review,
        ),
      );
    }
    if (r.minRentalRm != null || r.maxRentalRm != null) {
      final low = r.minRentalRm ?? 0;
      final high = r.maxRentalRm ?? double.infinity;
      final inRange = p.rentalMaxRm >= low && p.rentalRm <= high;
      rows.add(
        _MatchRow(
          name: 'Monthly rental',
          yourValue: r.minRentalRm == null
              ? 'Up to ${_money(high)}'
              : '${_money(low)}${r.maxRentalRm == null ? '+' : ' – ${_money(high)}'}',
          propertyValue: _money(p.rentalRm),
          status: inRange ? _MatchStatus.matched : _MatchStatus.review,
        ),
      );
    }
    if (r.minSizeSqft != null || r.maxSizeSqft != null) {
      final inRange =
          p.sizeSqft >= (r.minSizeSqft ?? 0) &&
          p.sizeSqft <= (r.maxSizeSqft ?? double.infinity);
      rows.add(
        _MatchRow(
          name: 'Property size',
          yourValue: r.minSizeSqft == null
              ? 'Up to ${_n(r.maxSizeSqft!)} sq ft'
              : r.maxSizeSqft == null
              ? '${_n(r.minSizeSqft)}+ sq ft'
              : '${_n(r.minSizeSqft)}–${_n(r.maxSizeSqft)} sq ft',
          propertyValue: '${_n(p.sizeSqft)} sq ft',
          status: inRange ? _MatchStatus.matched : _MatchStatus.review,
        ),
      );
    }
    if (r.layoutPreferences.isNotEmpty) {
      rows.add(
        _MatchRow(
          name: 'Target market',
          yourValue: r.layoutPreferences.join(', '),
          propertyValue: 'Not recorded for this listing',
          status: _MatchStatus.notEnough,
          note: 'The property record has no customer-mix information.',
        ),
      );
    }
    final business = (widget.businessType ?? '').trim();
    if (business.isNotEmpty) {
      rows.add(
        _MatchRow(
          name: 'Business type',
          yourValue: business,
          propertyValue: 'Shown in your business concept assessment',
          status: _MatchStatus.review,
          note:
              'Business type orders the results; it does not remove properties.',
        ),
      );
    }
    return rows;
  }

  Widget _matchTile(_MatchRow row) {
    final (IconData icon, Color colour, String label) = switch (row.status) {
      _MatchStatus.matched => (
        Icons.check_circle_rounded,
        SitewiseColors.success,
        'Matched',
      ),
      _MatchStatus.review => (
        Icons.warning_amber_rounded,
        SitewiseColors.warning,
        'Needs review',
      ),
      _MatchStatus.notEnough => (
        Icons.info_outline_rounded,
        SitewiseColors.muted,
        'Not enough data',
      ),
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: SitewiseM3.surface,
          border: Border.all(color: SitewiseM3.line),
          borderRadius: BorderRadius.circular(10),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Row(
              children: <Widget>[
                Icon(icon, size: 18, color: colour),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    row.name,
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: SitewiseM3.ink,
                    ),
                  ),
                ),
                Text(label, style: TextStyle(fontSize: 12, color: colour)),
              ],
            ),
            const SizedBox(height: 8),
            _FactLine(label: 'Your selection', value: row.yourValue),
            _FactLine(label: 'This property', value: row.propertyValue),
            if (row.note != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  row.note!,
                  style: const TextStyle(
                    fontSize: 12,
                    color: SitewiseColors.muted,
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }

  // -- Tab 2: area score -----------------------------------------------------

  Widget _areaScore() {
    final insights = widget.insights;
    if (insights == null) {
      return const Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          _GuideHeading(
            title: 'Why this area score?',
            body:
                'Location suitability has not been returned for this property.',
          ),
          _GuideNote(
            'An unavailable score is never shown as zero, and assessment '
            'measurements are not substituted for the model result.',
          ),
        ],
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const _GuideHeading(
          title: 'Why this area score?',
          body:
              'The deployed location model and its genuine explanation for this property.',
        ),
        MobileInsightsPanel(insights: insights),
        if (insights.strongestSupporting.isNotEmpty ||
            insights.strongestLowering.isNotEmpty) ...[
          const SizedBox(height: 14),
          const Text(
            'Strongest factors',
            style: TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: SitewiseM3.ink,
            ),
          ),
          for (final label in insights.strongestSupporting)
            _FactLine(label: 'Supporting', value: label),
          for (final label in insights.strongestLowering)
            _FactLine(label: 'Lowering', value: label),
        ],
        if (insights.explanationText != null)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: _GuideNote(insights.explanationText!),
          ),
        const SizedBox(height: 12),
        _FactLine(label: 'Model', value: insights.modelName),
        if (insights.modelVersion != null)
          _FactLine(label: 'Version', value: insights.modelVersion!),
        if (insights.scoreSourceLabel != null)
          _FactLine(label: 'Score source', value: insights.scoreSourceLabel!),
        const _GuideNote(
          'This is an uncalibrated association with the research sample, not '
          'a probability of business success.',
        ),
      ],
    );
  }

  // -- Tab 3: nearby ---------------------------------------------------------

  Widget _nearby() {
    final evidence = widget.evidence;
    final analysis = widget.analysis;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const _GuideHeading(
          title: "What's nearby",
          body:
              'Measured surroundings within 500 metres and 1 kilometre, '
              'plus official district statistics.',
        ),
        if (evidence != null) ...[
          _radiusComparisons(evidence),
          const SizedBox(height: 16),
          _districtDemographics(evidence),
        ] else
          const _GuideNote(
            'Nearby measurements are not available for this property.',
          ),
        if (analysis != null && analysis.hasMeasurementReport) ...[
          const SizedBox(height: 16),
          SitewiseLocationMeasurements(
            analysis: analysis,
            initiallyExpanded: const {'population'},
          ),
        ],
        const SizedBox(height: 12),
        const _GuideNote(
          'Circular catchments are straight-line distances, not walking '
          'routes. Mapped F&B outlets are not confirmed direct competitors; '
          'parking facility counts are not available parking spaces; '
          'population estimates are not verified footfall. DOSM district '
          'statistics describe a wider geography and do not represent the '
          'property’s customers.',
        ),
      ],
    );
  }

  Widget _radiusComparisons(PropertyEvidenceSnapshot evidence) {
    const pairs = <(String, String, String)>[
      ('pop_500m', 'pop_1000m', 'Estimated residents'),
      ('competitor_count_500m', 'competitor_count_1000m', 'Mapped F&B outlets'),
      (
        'parking_facilities_500m',
        'parking_facilities_1km',
        'Parking facilities',
      ),
      ('retail_pois_500m', 'retail_pois_1000m', 'Retail businesses'),
      ('office_pois_500m', 'office_pois_1000m', 'Offices'),
    ];
    final rows = <Widget>[];
    for (final pair in pairs) {
      final near = evidence.metric(pair.$1);
      final wide = evidence.metric(pair.$2);
      if (near == null && wide == null) continue;
      rows.add(
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                pair.$3,
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                  color: SitewiseM3.ink,
                ),
              ),
              const SizedBox(height: 5),
              Row(
                children: <Widget>[
                  Expanded(child: _measure('500 m', near)),
                  const SizedBox(width: 10),
                  Expanded(child: _measure('1 km', wide)),
                ],
              ),
            ],
          ),
        ),
      );
    }
    if (rows.isEmpty) {
      return const _GuideNote('No 500 m / 1 km measurements were recorded.');
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: rows,
    );
  }

  Widget _measure(String radius, PropertyEvidenceMetric? metric) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
    decoration: BoxDecoration(
      color: SitewiseM3.surface,
      border: Border.all(color: SitewiseM3.line),
      borderRadius: BorderRadius.circular(8),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          radius,
          style: const TextStyle(fontSize: 12, color: SitewiseColors.muted),
        ),
        const SizedBox(height: 2),
        Text(
          metric == null ? 'Not measured' : metric.display,
          style: const TextStyle(
            fontSize: 16,
            fontWeight: FontWeight.w800,
            color: SitewiseM3.ink,
          ),
        ),
      ],
    ),
  );

  Widget _districtDemographics(PropertyEvidenceSnapshot evidence) {
    if (!evidence.districtAvailable) {
      return _GuideNote(
        evidence.districtReason ??
            'Official district statistics are not available for this property.',
      );
    }
    final name = evidence.districtName ?? 'District';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          '$name${evidence.districtState == null ? '' : ', ${evidence.districtState}'}',
          style: const TextStyle(
            fontSize: 15,
            fontWeight: FontWeight.w800,
            color: SitewiseM3.ink,
          ),
        ),
        const SizedBox(height: 6),
        const Text(
          'DOSM district-wide statistics',
          style: TextStyle(fontSize: 12, color: SitewiseColors.muted),
        ),
        const SizedBox(height: 8),
        if (evidence.districtPopulation != null)
          _FactLine(
            label: 'District population',
            value:
                '${_n(evidence.districtPopulation)}'
                '${evidence.populationAsOf == null ? '' : ' (${evidence.populationAsOf})'}',
          ),
        if (evidence.malePopulation != null)
          _FactLine(label: 'Male', value: _n(evidence.malePopulation)),
        if (evidence.femalePopulation != null)
          _FactLine(label: 'Female', value: _n(evidence.femalePopulation)),
        if (evidence.populationNote != null)
          _GuideNote(evidence.populationNote!),
        if (evidence.ageGroups.isNotEmpty) ...[
          const SizedBox(height: 10),
          Text(
            'Age distribution${evidence.ageYear == null ? '' : ' (${evidence.ageYear})'}',
            style: const TextStyle(
              fontSize: 14,
              fontWeight: FontWeight.w700,
              color: SitewiseM3.ink,
            ),
          ),
          const SizedBox(height: 6),
          for (final group in evidence.ageGroups)
            _FactLine(
              label: group.label.isEmpty ? group.key : group.label,
              value: group.persons == null
                  ? 'Not published'
                  : '${_n(group.persons)}'
                        '${group.share == null ? '' : ' · ${(group.share! * 100).toStringAsFixed(1)}%'}',
            ),
          if (evidence.ageNote != null) _GuideNote(evidence.ageNote!),
        ],
        if (evidence.householdMedian != null) ...[
          const SizedBox(height: 10),
          _FactLine(
            label: 'Median household income',
            value:
                'RM ${_n(evidence.householdMedian)}'
                '${evidence.incomeAsOf == null ? '' : ' (${evidence.incomeAsOf})'}',
          ),
          if (evidence.incomeNote != null) _GuideNote(evidence.incomeNote!),
        ],
        if (evidence.source != null) _GuideNote('Source: ${evidence.source}'),
      ],
    );
  }

  static String _n(num? value) {
    if (value == null) return 'Not available';
    final digits = value.toStringAsFixed(0);
    final buffer = StringBuffer();
    for (var i = 0; i < digits.length; i++) {
      if (i > 0 && (digits.length - i) % 3 == 0) buffer.write(',');
      buffer.write(digits[i]);
    }
    return buffer.toString();
  }

  static String _money(double value) =>
      value.isFinite ? 'RM ${_n(value)}' : 'any';
}

class _GuideHeading extends StatelessWidget {
  final String title;
  final String body;

  const _GuideHeading({required this.title, required this.body});

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 12),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        Text(
          title,
          style: const TextStyle(
            fontSize: 17,
            fontWeight: FontWeight.w800,
            color: SitewiseM3.ink,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          body,
          style: const TextStyle(
            fontSize: 14,
            height: 1.45,
            color: SitewiseColors.muted,
          ),
        ),
      ],
    ),
  );
}

class _GuideNote extends StatelessWidget {
  final String text;

  const _GuideNote(this.text);

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 6),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        const Icon(Icons.info_outline, size: 15, color: SitewiseColors.muted),
        const SizedBox(width: 6),
        Expanded(
          child: Text(
            text,
            style: const TextStyle(
              fontSize: 12,
              height: 1.45,
              color: SitewiseColors.muted,
            ),
          ),
        ),
      ],
    ),
  );
}

class _FactLine extends StatelessWidget {
  final String label;
  final String value;

  const _FactLine({required this.label, required this.value});

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 4),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: <Widget>[
        SizedBox(
          width: 108,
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
}
