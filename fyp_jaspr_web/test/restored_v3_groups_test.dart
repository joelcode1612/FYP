import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/m2_presentation_groups.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

import 'm2_autosave_verification_test.dart' as fixture;

class RestoredV3Client extends fixture.SaveClient {
  bool leaveOneUnanswered = false;

  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('POST $path');
    return {};
  }

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/ai-processing-disclosure')) {
      return {
        'contract_version': 'test-disclosure/1',
        'provider': 'local-test',
        'purpose': 'component qualification',
        'endpoint': 'https://example.invalid/model',
        'model': 'no-model-called',
        'data_shared': const [],
        'max_attempts': 0,
        'note': '',
      };
    }
    final body = await super.get(path, query: query);
    if (path.endsWith('/${fixture.mid}')) {
      (body['instrument'] as Map)['version_tag'] =
          'M2V3-RESTORED-06c074e10dc6';
      final source = Map<String, dynamic>.from(
        (body['items'] as List).single as Map,
      );
      body['items'] = [
        for (final key in const ['F1', 'F2', 'F3', 'F4', 'F5'])
          {
            ...source,
            'item_key': key,
            'question_text': 'Synthetic fixed question $key',
          },
      ];
      body['answers'] = <String, dynamic>{
        for (final key in const ['F1', 'F2', 'F3', 'F4', 'F5'])
          key: () {
            final answer = Map<String, dynamic>.from(
              (body['answers'] as Map)['TEST-01'] as Map,
            );
            if (leaveOneUnanswered && key == 'F5') {
              answer['answer_state'] = 'NOT_PROVIDED';
            }
            return answer;
          }(),
      };
    }
    return body;
  }
}

void main() {
  test('V3 navigation uses exact returned fixed/adaptive/diagnostic keys', () {
    final groups = m2PresentationGroups('M2V3-RESTORED-06c074e10dc6',
      ['F1','F2','F3','F4','F5','A3','A5','D1']);
    expect(groups.expand((g)=>g.itemKeys),
      ['F1','F2','F3','F4','F5','A3','A5','D1']);
    expect(groups.any((g)=>g.itemKeys.contains('M2V2-01')),isFalse);
  });

  late ApiM2Repository original;
  late RestoredV3Client client;
  setUp(() {
    original = AppLocator.m2;
    client = RestoredV3Client();
    AppLocator.m2 = ApiM2Repository(client);
  });
  tearDown(() {
    AppLocator.m2 = original;
    if (!client.receipt.isCompleted) client.receipt.complete();
  });

  testComponents('Restored V3 mounts one context-aware Stage 2 action and no removed panels', (tester) async {
    tester.pumpComponent(const M2WorkflowPanel(
      assessmentId: fixture.mid,
      requireExplicitId: true,
      embedded: true,
      marketplaceAssessmentId: fixture.iid,
    ));
    await tester.pump();
    await tester.pump();
    // The single Stage 2 action is offered on the final answer review, so the
    // questionnaire has to be walked to its end before it can be seen. The
    // answers in this fixture are complete, so every step is available.
    for (var i = 0; i < 4; i++) {
      await tester.click(buttonText('Continue'));
      await tester.pump();
    }
    await tester.click(buttonText('Review answers'));
    await tester.pump();
    // Nothing is confirmed yet, so the single action offers confirmation.
    expect(find.text('Submit & Continue to Stage 3'), findsOneComponent);
    expect(find.text('Reconfirm & Continue to Stage 3'), findsNothing);
    expect(find.text('Continue to Stage 3'), findsNothing);
    expect(find.text('Review business declaration'), findsNothing);
    expect(find.text('Confirm business declaration'), findsNothing);
    expect(find.text('Draft concept preview'), findsNothing);
    expect(find.text('Refresh preview'), findsNothing);
    expect(find.text('Business declaration review'), findsNothing);
    expect(find.textContaining('Saved M2 revision'), findsNothing);
    expect(find.textContaining('Business context '), findsNothing);
    expect(find.textContaining('is persisted and current'), findsNothing);
    expect(find.textContaining('This business declaration is confirmed'), findsNothing);
    expect(find.text('Business description and candidate BDJ'), findsNothing);
    expect(find.text('No evaluation has been read for this revision'), findsNothing);
    // The technical instrument banner is gone; the questionnaire itself is not.
    expect(find.textContaining('12 question definitions'), findsNothing);
    expect(find.textContaining('conditional D1'), findsNothing);
    expect(find.text('Your progress'), findsOneComponent);
    expect(client.calls.where((call) => call.contains('concept-preview')), isEmpty);
  });

  testComponents('an incomplete Restored V3 answer blocks submission', (tester) async {
    client.leaveOneUnanswered = true;
    var navigated = false;
    tester.pumpComponent(M2WorkflowPanel(
      assessmentId: fixture.mid,
      requireExplicitId: true,
      embedded: true,
      marketplaceAssessmentId: fixture.iid,
      onSubmittedToStage3: () async => navigated = true,
    ));
    await tester.pump();
    await tester.pump();
    // F5 is recorded as NOT_PROVIDED, so the last step refuses to open the
    // review — and the submission action is never mounted at all.
    for (var i = 0; i < 4; i++) {
      await tester.click(buttonText('Continue'));
      await tester.pump();
    }
    expect(find.text('Question 5 of 5').evaluate(), isNotEmpty);
    expect(find.text('Submit & Continue to Stage 3'), findsNothing);
    await tester.click(buttonText('Review answers'));
    await tester.pump();
    expect(find.text('Review your business description'), findsNothing);
    expect(client.calls.where((call) => call.startsWith('POST ')), isEmpty);
    expect(navigated, isFalse);
  });
}

Finder buttonText(String text) =>
    find.ancestor(of: find.text(text), matching: find.tag('button'));
