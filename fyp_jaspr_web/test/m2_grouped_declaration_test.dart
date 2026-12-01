import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/m2_presentation_groups.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

import 'm2_autosave_verification_test.dart' as fixture;

// Synthetic transport for component qualification only, not live acceptance.
class GroupedClient extends fixture.SaveClient {
  @override
  Future<Map<String, dynamic>> get(String path, {Map<String, String>? query}) async {
    final body = await super.get(path, query: query);
    if (path.endsWith('/${fixture.mid}')) {
      (body['instrument'] as Map)['version_tag'] = 'M2V2-20261122-1';
      final source = Map<String, dynamic>.from((body['items'] as List).single as Map);
      body['items'] = [
        for (var i = 1; i <= 19; i++) {
          ...source,
          'item_key': 'M2V2-${i.toString().padLeft(2, '0')}',
          'question_text': 'Synthetic declaration $i',
          'effective_required': i == 1,
        },
      ];
      body['answers'] = <String, dynamic>{
        'M2V2-01': Map<String, dynamic>.from((body['answers'] as Map)['TEST-01'] as Map),
      };
    }
    return body;
  }
}

Finder cssClass(String name) => find.byElementPredicate((element) =>
  element is DomElement && (element.component.classes ?? '').split(' ').contains(name));
Finder buttonText(String text) => find.ancestor(of: find.text(text), matching: find.tag('button'));

void main() {
  test('ten groups cover every current item exactly once and retain extras', () {
    final keys = [for (var i = 1; i <= 19; i++) 'M2V2-${i.toString().padLeft(2, '0')}'];
    final groups = m2PresentationGroups('M2V2-20261122-1', keys);
    expect(groups, hasLength(10));
    expect(groups.expand((g) => g.itemKeys), unorderedEquals(keys));
    expect(groups.expand((g) => g.itemKeys).toSet(), hasLength(19));
    expect(m2PresentationGroups('M2V2-20261122-1', [...keys, 'UNEXPECTED']).last.itemKeys, ['UNEXPECTED']);
    expect(m2PresentationGroups('M2V3-UNAPPROVED', keys), isEmpty);
  });

  late ApiM2Repository original;
  late GroupedClient client;
  setUp(() {
    original = AppLocator.m2;
    client = GroupedClient();
    AppLocator.m2 = ApiM2Repository(client);
  });
  tearDown(() {
    AppLocator.m2 = original;
    if (!client.receipt.isCompleted) client.receipt.complete();
  });
  Component panel() => const M2WorkflowPanel(presentationV3: false, assessmentId: fixture.mid,
    requireExplicitId: true, embedded: true, marketplaceAssessmentId: fixture.iid);

  testComponents('grouped view preserves all controls, one rail and no navigation writes', (tester) async {
    tester.pumpComponent(panel());
    await tester.pump();
    expect(cssClass('m2-declaration__group'), findsNComponents(10));
    expect(cssClass('m2-declaration__rail'), findsOneComponent);
    expect(cssClass('asw-qnav'), findsNothing);
    expect(find.byType(textarea), findsNComponents(19));
    expect(find.text('Questionnaire M2V2-20261122-1 · saved revision 1'), findsOneComponent);
    await tester.click(buttonText('Expand all groups'));
    await tester.pump();
    expect(client.calls.where((c) => !c.startsWith('GET ')), isEmpty);
    await tester.click(buttonText('Collapse all groups'));
    await tester.pump();
    expect(find.byType(textarea), findsNComponents(19));
    expect(client.calls.where((c) => !c.startsWith('GET ')), isEmpty);
  });

  testComponents('group navigation retains edits; saving preserves ownership and revision', (tester) async {
    tester.pumpComponent(panel());
    await tester.pump();
    (find.byType(textarea).evaluate().first.component as textarea).onInput!('B');
    await tester.pump();
    await tester.click(buttonText('Collapse all groups'));
    await tester.click(buttonText('Expand all groups'));
    await tester.pump();
    expect(find.text('Business declaration review'), findsNothing);
    await Future<void>.delayed(const Duration(milliseconds: 1000));
    await tester.pump();
    expect(client.lastPutBody?['marketplace_assessment_id'], fixture.iid);
    expect(client.lastPutBody?['expected_revision'], 1);
    expect(client.lastPutBody?['value'], 'B');
    client.receipt.complete();
    await tester.pump();
    await tester.pump();
    expect(client.stored, 'B');
    expect(client.revision, 2);
    expect(client.calls.where((c) => c.startsWith('PUT ')), hasLength(1));
  });
}
