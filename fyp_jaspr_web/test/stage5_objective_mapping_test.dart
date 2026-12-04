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
}
