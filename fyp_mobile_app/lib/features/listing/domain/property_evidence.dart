import 'dart:async';

/// Read-only location evidence contracts shared by listing UI and data layer.
/// Unavailable is not zero; district statistics describe a wider geography.
/// One DOSM age band. [persons] and [share] are backend values; a missing
/// share is never recomputed from an incomplete set of bands.
class PropertyEvidenceAgeGroup {
  final String key;
  final String label;
  final int? persons;
  final double? share;

  const PropertyEvidenceAgeGroup({
    required this.key,
    required this.label,
    this.persons,
    this.share,
  });
}

class PropertyEvidenceSnapshot {
  final List<PropertyEvidenceMetric> measurements;
  final bool districtAvailable;
  final String? districtReason;
  final String? districtName;
  final String? districtState;
  final int? districtPopulation;
  final String? populationAsOf;
  final int? malePopulation;
  final int? femalePopulation;
  final String? populationNote;
  final List<PropertyEvidenceAgeGroup> ageGroups;
  final String? ageYear;
  final String? ageNote;
  final num? householdMedian;
  final String? incomeAsOf;
  final String? incomeNote;
  final String? source;

  const PropertyEvidenceSnapshot({
    required this.measurements,
    required this.districtAvailable,
    this.districtReason,
    this.districtName,
    this.districtState,
    this.districtPopulation,
    this.populationAsOf,
    this.malePopulation,
    this.femalePopulation,
    this.populationNote,
    this.ageGroups = const [],
    this.ageYear,
    this.ageNote,
    this.householdMedian,
    this.incomeAsOf,
    this.incomeNote,
    this.source,
  });

  PropertyEvidenceMetric? metric(String key) {
    for (final m in measurements) {
      if (m.key == key) return m;
    }
    return null;
  }
}

class PropertyEvidenceMetric {
  final String key;
  final String label;
  final num? value;
  final String unit;
  final bool available;
  final String status;
  final String? note;

  const PropertyEvidenceMetric({
    required this.key,
    required this.value,
    required this.unit,
    required this.available,
    this.label = '',
    this.status = '',
    this.note,
  });

  String get displayLabel => label.isEmpty ? key : label;

  String get display {
    if (!available || value == null) return 'Not measured';
    final n = value!.toDouble();
    final formatted = n == n.roundToDouble()
        ? n.toStringAsFixed(0)
        : n.toStringAsFixed(2);
    if (unit == 'ratio') return '${(n * 100).toStringAsFixed(1)}%';
    if (unit.isEmpty || unit == 'count') return formatted;
    return '$formatted $unit';
  }
}

abstract class PropertyEvidenceReader {
  Future<PropertyEvidenceSnapshot> load(String propertyId);
}
