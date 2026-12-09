import 'package:test/test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_objective_mapping.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage5_composed_questionnaire.dart';
import 'fixtures/stage5_composed_fixtures.dart';

void main() {
  List<ComposedItem> items(String objective) {
    return [
      ComposedItem.fromJson({
        ...stage5AdditionalItem(),
        'objective_id': objective,
      }),
    ];
  }

  test('admission without a mapped question never counts as coverage', () {
    final mapping = Stage5ObjectiveMapping([], [
      {
        'objective_id': 'AO03',
        'approved': true,
        'name': 'Accessibility barriers',
      },
    ]);
    expect(mapping.rows.length, 7);
    expect(mapping.mappedCount, 0);
  });
  test('zero additional objectives and canonical permanent aliases', () {
    final mapping = Stage5ObjectiveMapping([
      ...items('O1'),
      ...items('O01'),
    ], []);
    expect(mapping.rows.length, 6);
    expect(mapping.mappedCount, 1);
    expect(mapping.rows.first.items.length, 2);
  });
  test('approved but generation-held additional objective stays in scope', () {
    final mapping = Stage5ObjectiveMapping(items('AO03'), [
      {'objective_id': 'AO03', 'approved': true, 'eligible': false},
      {'objective_id': 'AO04', 'approved': false},
    ]);
    expect(mapping.rows.length, 7);
    expect(mapping.mappedCount, 1);
    expect(mapping.rows.last.id, 'AO03');
  });
  test('unapproved and unidentified mappings are not counted', () {
    final mapping = Stage5ObjectiveMapping([
      ...items('AO04'),
      ...items(''),
      ...items('proposal:unknown'),
    ], []);
    expect(mapping.mappedCount, 0);
    expect(mapping.unscopedItems.length, 3);
  });

  test('composition section never overrides a permanent objective binding', () {
    // The fixture item is stored in B_ADDITIONAL. A canonical O03 binding must
    // still classify it as permanent; the section only describes the document.
    final item = items('O03').single;
    expect(item.isAdditional, isTrue);
    final classification = classifyStage5Objective(item, const []);
    expect(classification.category, Stage5ObjectiveCategory.permanent);

    final summary = summarizeStage5Objectives([...items('O03'), ...items('O3')], []);
    expect(summary.permanentObjectiveCount, 1);
    expect(summary.permanentItemCount, 2);
    expect(summary.additionalItemCount, 0);
    expect(summary.unmappedItemCount, 0);
  });

  test('additional requires an approved admitted objective', () {
    final approved = [
      {'objective_id': 'AO03', 'approved': true, 'name': 'Access'},
      {'objective_id': 'AO04', 'approved': false, 'name': 'Prepayment'},
    ];
    expect(
      classifyStage5Objective(items('AO03').single, approved).category,
      Stage5ObjectiveCategory.additional,
    );
    expect(
      classifyStage5Objective(items('AO04').single, approved).category,
      Stage5ObjectiveCategory.unmapped,
    );
    expect(
      classifyStage5Objective(items('proposal:unknown').single, approved).category,
      Stage5ObjectiveCategory.unmapped,
    );
  });

  test('scope failure is not reported as zero approved additional objectives', () {
    final summary = summarizeStage5Objectives(
      [...items('O01'), ...items('AO03')],
      const [],
      scopeVerified: false,
    );
    expect(summary.scopeVerified, isFalse);
    expect(summary.permanentObjectiveCount, 1);
    expect(summary.additionalObjectiveCount, 0);
    expect(summary.unverifiedItemCount, 1);
    expect(summary.hasUnresolvedItems, isTrue);
  });

  test('verified empty scope is distinct from an unavailable scope', () {
    final verified = summarizeStage5Objectives(items('O01'), const []);
    expect(verified.scopeVerified, isTrue);
    expect(verified.additionalObjectiveCount, 0);
    expect(verified.unverifiedItemCount, 0);
    expect(verified.hasUnresolvedItems, isFalse);
  });
}
