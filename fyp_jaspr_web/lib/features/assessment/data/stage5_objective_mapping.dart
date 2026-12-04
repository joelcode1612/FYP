import 'fixed_objectives.dart';
import 'stage5_composed_questionnaire.dart';

/// Presentation of recorded mappings, never a scientific coverage evaluator.
String canonicalMappingId(String id) {
  final value = id.trim();
  return RegExp(r'^O[1-6]$').hasMatch(value)
      ? 'O0${value.substring(1)}'
      : value;
}

final class Stage5ObjectiveMappingRow {
  Stage5ObjectiveMappingRow(this.id, this.name, this.items);
  final String id, name;
  final List<ComposedItem> items;
}

final class Stage5ObjectiveMapping {
  Stage5ObjectiveMapping(
    List<ComposedItem> items,
    List<Map<String, dynamic>> scope,
  ) {
    final names = <String, String>{
      for (final objective in fixedResearchObjectives)
        canonicalMappingId(objective.id): objective.label,
    };
    for (final objective in scope) {
      final id = canonicalMappingId('${objective['objective_id'] ?? ''}');
      // Canonical readback already enforces current admission/applicability.
      // Generation readiness is separate and must not remove approved scope.
      if (RegExp(r'^AO0[1-7]$').hasMatch(id) && objective['approved'] == true) {
        names[id] = '${objective['name'] ?? id}';
      }
    }
    rows = [
      for (final entry in names.entries)
        Stage5ObjectiveMappingRow(
          entry.key,
          entry.value,
          items
              .where(
                (i) => canonicalMappingId(i.objectiveId ?? '') == entry.key,
              )
              .toList(),
        ),
    ];
    unscopedItems = items
        .where(
          (i) => !names.containsKey(canonicalMappingId(i.objectiveId ?? '')),
        )
        .toList();
  }
  late final List<Stage5ObjectiveMappingRow> rows;
  late final List<ComposedItem> unscopedItems;
  int get mappedCount => rows.where((row) => row.items.isNotEmpty).length;
}
