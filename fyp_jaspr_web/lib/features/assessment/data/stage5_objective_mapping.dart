import 'fixed_objectives.dart';
import 'stage5_composed_questionnaire.dart';

/// Presentation of recorded mappings, never a scientific coverage evaluator.
String canonicalMappingId(String id) {
  final value = id.trim();
  if (RegExp(r'^O[1-6]$').hasMatch(value)) {
    return 'O0${value.substring(1)}';
  }
  if (RegExp(r'^AO[1-7]$').hasMatch(value)) {
    return 'AO0${value.substring(2)}';
  }
  return value;
}

/// The research-objective category of one composed item.
///
/// This is a *view* classification. It never changes questionnaire membership,
/// display order, or the publication payload. `section` is a document-structure
/// label and is deliberately not consulted: a question bound to O01–O06 stays
/// permanent even when a legacy composer placed it in SECTION_ADDITIONAL.
enum Stage5ObjectiveCategory { permanent, additional, unverified, unmapped }

final class Stage5ObjectiveClassification {
  const Stage5ObjectiveClassification(this.category, this.objectiveId);

  final Stage5ObjectiveCategory category;
  final String objectiveId;
}

bool _isPermanentObjectiveId(String id) =>
    RegExp(r'^O0?[1-6]$').hasMatch(id);

bool _isAdditionalRegistryId(String id) =>
    RegExp(r'^AO0?[1-7]$').hasMatch(id);

bool _isAdditionalIdentity(String id) =>
    _isAdditionalRegistryId(id) || id.startsWith('proposal:');

Set<String> _approvedAdditionalIds(List<Map<String, dynamic>> scope) => {
  for (final row in scope)
    if (row['approved'] == true)
      canonicalMappingId('${row['objective_id'] ?? ''}'),
};

/// Classify one item from its canonical objective binding and the admitted,
/// approved objective scope.
///
/// * O01–O06 are permanent by registry identity. No section or scope row can
///   turn them into additional objectives.
/// * An additional objective is only counted when its canonical identity is in
///   the approved scope. A rejected, unapproved or unknown identity is
///   [Stage5ObjectiveCategory.unmapped], never silently approved.
/// * When the scope read failed, additional-looking identities are
///   [Stage5ObjectiveCategory.unverified] rather than a misleading zero.
Stage5ObjectiveClassification classifyStage5Objective(
  ComposedItem item,
  List<Map<String, dynamic>> scope, {
  bool scopeVerified = true,
}) {
  final id = canonicalMappingId(item.objectiveId ?? '');
  if (_isPermanentObjectiveId(id)) {
    return Stage5ObjectiveClassification(
      Stage5ObjectiveCategory.permanent,
      id,
    );
  }
  if (id.isEmpty || !_isAdditionalIdentity(id)) {
    return Stage5ObjectiveClassification(Stage5ObjectiveCategory.unmapped, id);
  }
  if (!scopeVerified) {
    return Stage5ObjectiveClassification(
      Stage5ObjectiveCategory.unverified,
      id,
    );
  }
  return Stage5ObjectiveClassification(
    _approvedAdditionalIds(scope).contains(id)
        ? Stage5ObjectiveCategory.additional
        : Stage5ObjectiveCategory.unmapped,
    id,
  );
}

/// Counts distinct *objectives*, not questions.
///
/// The three metric cards and the filters read this one summary so they cannot
/// disagree about what "permanent" or "additional" means.
final class Stage5ObjectiveSummary {
  const Stage5ObjectiveSummary({
    required this.permanentObjectiveCount,
    required this.additionalObjectiveCount,
    required this.permanentItemCount,
    required this.additionalItemCount,
    required this.unmappedItemCount,
    required this.unverifiedItemCount,
    required this.unmappedObjectiveIds,
    required this.unverifiedObjectiveIds,
    required this.scopeVerified,
  });

  final int permanentObjectiveCount;
  final int additionalObjectiveCount;
  final int permanentItemCount;
  final int additionalItemCount;
  final int unmappedItemCount;
  final int unverifiedItemCount;
  final List<String> unmappedObjectiveIds;
  final List<String> unverifiedObjectiveIds;
  final bool scopeVerified;

  bool get hasUnresolvedItems =>
      unmappedItemCount > 0 || unverifiedItemCount > 0 || !scopeVerified;
}

Stage5ObjectiveSummary summarizeStage5Objectives(
  List<ComposedItem> items,
  List<Map<String, dynamic>> scope, {
  bool scopeVerified = true,
}) {
  final permanent = <String>{};
  final additional = <String>{};
  final unmapped = <String>{};
  final unverified = <String>{};
  var permanentItems = 0;
  var additionalItems = 0;
  var unmappedItems = 0;
  var unverifiedItems = 0;

  for (final item in items) {
    final classification =
        classifyStage5Objective(item, scope, scopeVerified: scopeVerified);
    switch (classification.category) {
      case Stage5ObjectiveCategory.permanent:
        permanent.add(classification.objectiveId);
        permanentItems++;
      case Stage5ObjectiveCategory.additional:
        additional.add(classification.objectiveId);
        additionalItems++;
      case Stage5ObjectiveCategory.unmapped:
        if (classification.objectiveId.isNotEmpty) {
          unmapped.add(classification.objectiveId);
        }
        unmappedItems++;
      case Stage5ObjectiveCategory.unverified:
        unverified.add(classification.objectiveId);
        unverifiedItems++;
    }
  }

  return Stage5ObjectiveSummary(
    permanentObjectiveCount: permanent.length,
    additionalObjectiveCount: additional.length,
    permanentItemCount: permanentItems,
    additionalItemCount: additionalItems,
    unmappedItemCount: unmappedItems,
    unverifiedItemCount: unverifiedItems,
    unmappedObjectiveIds: unmapped.toList(),
    unverifiedObjectiveIds: unverified.toList(),
    scopeVerified: scopeVerified,
  );
}

final class Stage5ObjectiveMappingRow {
  Stage5ObjectiveMappingRow(this.id, this.name, this.items);
  final String id, name;
  final List<ComposedItem> items;
}

final class Stage5ObjectiveMapping {
  Stage5ObjectiveMapping(
    this._items,
    this._scope, {
    this._scopeVerified = true,
  }) {
    final names = <String, String>{
      for (final objective in fixedResearchObjectives)
        canonicalMappingId(objective.id): objective.label,
    };
    for (final objective in _scope) {
      final id = canonicalMappingId('${objective['objective_id'] ?? ''}');
      // Canonical readback already enforces current admission/applicability.
      // Generation readiness is separate and must not remove approved scope.
      if (_scopeVerified && _isAdditionalIdentity(id) &&
          objective['approved'] == true) {
        final name = objective['name'];
        names[id] = name is String && name.trim().isNotEmpty ? name : id;
      }
    }
    rows = [
      for (final entry in names.entries)
        Stage5ObjectiveMappingRow(
          entry.key,
          entry.value,
          _items
              .where(
                (i) => canonicalMappingId(i.objectiveId ?? '') == entry.key,
              )
              .toList(),
        ),
    ];
    unscopedItems = _items
        .where(
          (i) => !names.containsKey(canonicalMappingId(i.objectiveId ?? '')),
        )
        .toList();
    summary = summarizeStage5Objectives(
      _items,
      _scope,
      scopeVerified: _scopeVerified,
    );
  }

  final List<ComposedItem> _items;
  final List<Map<String, dynamic>> _scope;
  final bool _scopeVerified;

  late final List<Stage5ObjectiveMappingRow> rows;
  late final List<ComposedItem> unscopedItems;
  late final Stage5ObjectiveSummary summary;

  int get mappedCount => rows.where((row) => row.items.isNotEmpty).length;
}
