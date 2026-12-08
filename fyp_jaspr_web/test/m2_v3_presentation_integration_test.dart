import 'dart:convert';
import 'package:crypto/crypto.dart';
import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

import 'm2_autosave_verification_test.dart' as fixture;
import 'restored_v3_groups_test.dart' show RestoredV3Client;

Finder buttonText(String text) =>
    find.ancestor(of: find.text(text), matching: find.tag('button'));

class ExtraFieldsClient extends RestoredV3Client {
  bool verifiedContext = false;
  bool staleContext = false;
  static const confirmationId = '00000000-0000-4000-8000-000000000004';
  static const contextId = '00000000-0000-4000-8000-000000000006';

  @override
  Future<Map<String, dynamic>> post(String path, Map<String, dynamic> body) async {
    if (verifiedContext && path.endsWith('/review')) {
      calls.add('POST $path');
      expect(body['expected_revision'], revision);
      expect(body['marketplace_assessment_id'], fixture.iid);
      return {'id': fixture.qid, 'assessment_id': fixture.mid,
        'assessment_revision': revision};
    }
    return super.post(path, body);
  }

  @override
  Future<Map<String, dynamic>> get(String path,
      {Map<String, String>? query}) async {
    if (verifiedContext && path.endsWith('/confirmation-current')) {
      calls.add('GET $path');
      return {'id': confirmationId, 'assessment_id': fixture.mid,
        'assessment_revision': revision, 'is_current': true};
    }
    if (verifiedContext && path.endsWith('/business-context-status')) {
      calls.add('GET $path');
      return {'assessment_id': fixture.mid, 'confirmation_id': confirmationId,
        'assessment_revision': revision, 'status': 'PERSISTED',
        'context_id': contextId, 'source_is_current': true, 'attempt_count': 1,
        'builder_version': 'BCB-RESTORED-V3/1',
        'context_incompatible_reason': staleContext ? 'SOURCE_CHANGED' : null};
    }
    if (verifiedContext && path.endsWith('/business-contexts/$contextId')) {
      calls.add('GET $path');
      final packet = <String, dynamic>{
        'schema_version': 'sitewise-business-context/1',
        'context_version': 'BCB-RESTORED-V3/1',
        'restored_v3_source_sha256': 'e' * 64,
        'identity': {'assessment_id': fixture.mid},
        'confirmation': {'id': confirmationId, 'revision': revision,
          'digest': 'd' * 64},
        'restored_v3_inputs': <String, dynamic>{},
        'restored_v3': <String, dynamic>{},
        'permissions': {'qj_execution': false, 'qg_execution': false},
      };
      final canonical = canonicalBusinessContextJson(packet);
      packet['packet_hash'] = sha256.convert(utf8.encode(canonical)).toString();
      return {'contract_version': 'persisted-business-context/1',
        'assessment_id': fixture.mid, 'confirmation_id': confirmationId,
        'assessment_revision': revision, 'lifecycle_status': 'PERSISTED',
        'context_id': contextId, 'replayed': false,
        'qj_execution_authorized': false, 'qg_execution_authorized': false,
        'canonical_packet': canonical, 'packet': packet};
    }
    final result = await super.get(path, query: query);
    if (path.endsWith('/${fixture.mid}')) {
      final items = result['items'] as List;
      items.add({
        ...Map<String, dynamic>.from(items.first as Map),
        'item_key': 'FUTURE_SUPPORT',
        'question_text': 'Server supplied supporting field',
        'effective_required': false,
      });
    }
    return result;
  }
}

void main() {
  late ApiM2Repository original;
  late ExtraFieldsClient client;
  setUp(() {
    original = AppLocator.m2;
    client = ExtraFieldsClient();
    AppLocator.m2 = ApiM2Repository(client);
  });
  tearDown(() {
    AppLocator.m2 = original;
    if (!client.receipt.isCompleted) client.receipt.complete();
  });
  Component panel({Future<bool> Function()? onSubmitted}) => M2WorkflowPanel(
        assessmentId: fixture.mid,
        requireExplicitId: true,
        embedded: true,
        marketplaceAssessmentId: fixture.iid,
        propertyId: 'EP-SYNTHETIC',
        onSubmittedToStage3: onSubmitted,
      );

  testComponents('V3 defaults to incoming presentation and keeps navigation read only',
      (tester) async {
    tester.pumpComponent(panel());
    await tester.pump();
    await tester.pump();
    // The instrument/revision banner is no longer the first line of the form;
    // provenance lives in the collapsed disclosure instead.
    expect(find.textContaining('V3 presentation'), findsNothing);
    expect(find.text('Questionnaire details'), findsOneComponent);
    expect(find.text('EP-SYNTHETIC'), findsOneComponent);
    expect(find.text('Question 1 of 5').evaluate(), isNotEmpty);
    // Supporting fields sit behind the optional-details disclosure, not beside
    // the first question, so the question screen shows one question only.
    expect(find.text('Server supplied supporting field'), findsNothing);
    expect(find.byType(textarea), findsNComponents(1));
    await tester.click(buttonText('Supporting business details'));
    await tester.pump();
    expect(find.text('Server supplied supporting field'), findsOneComponent);
    await tester.click(buttonText('Supporting business details'));
    await tester.pump();
    await tester.click(buttonText('Continue'));
    await tester.pump();
    expect(find.text('Question 2 of 5').evaluate(), isNotEmpty);
    await tester.click(buttonText('Previous'));
    await tester.pump();
    expect(find.text('Server supplied supporting field'), findsNothing);
    for (var i = 0; i < 4; i++) {
      await tester.click(buttonText('Continue'));
      await tester.pump();
    }
    await tester.click(buttonText('Review answers'));
    await tester.pump();
    expect(find.text('Review your business description'), findsOneComponent);
    expect(find.text('Submit & Continue to Stage 3'), findsOneComponent);
    expect(find.textContaining('AI-processing'), findsNothing);
    expect(client.calls.where((c) => !c.startsWith('GET ')), isEmpty);
    expect(client.calls.where((c) => c.contains('ai-processing-disclosure')), isEmpty);
  });

  testComponents('navigation cannot bypass existing required-answer submission checks',
      (tester) async {
    client.leaveOneUnanswered = true;
    var navigated = false;
    tester.pumpComponent(panel(onSubmitted: () async => navigated = true));
    await tester.pump();
    await tester.pump();
    for (var i = 0; i < 4; i++) {
      await tester.click(buttonText('Continue'));
      await tester.pump();
    }
    // The last step is refused while a required answer is unsaved, so neither
    // the review nor its submission action can be reached by navigating.
    expect(find.text('Question 5 of 5').evaluate(), isNotEmpty);
    await tester.click(buttonText('Review answers'));
    await tester.pump();
    expect(find.text('Review your business description'), findsNothing);
    expect(find.text('Submit & Continue to Stage 3'), findsNothing);
    expect(navigated, isFalse);
    expect(client.calls.where((c) => c.startsWith('POST ')), isEmpty);
  });

  testComponents('guided edit uses existing owner and revision guarded autosave',
      (tester) async {
    tester.pumpComponent(panel());
    await tester.pump();
    (find.byType(textarea).evaluate().first.component as textarea).onInput!('B');
    await tester.pump();
    await tester.click(buttonText('Continue'));
    await tester.pump();
    await Future<void>.delayed(const Duration(milliseconds: 1000));
    await tester.pump();
    expect(client.lastPutBody?['marketplace_assessment_id'], fixture.iid);
    expect(client.lastPutBody?['expected_revision'], 1);
    expect(client.lastPutBody?['value'], 'B');
    expect(client.calls.where((c) => c.startsWith('PUT ')), hasLength(1));
    expect(client.calls.where((c) => c.startsWith('POST ')), isEmpty);
    client.receipt.complete();
    await tester.pump();
    await tester.pump();
    expect(client.revision, 2);
  });

  testComponents('Step 2 opens Step 3 only after verified current context readback',
      (tester) async {
    client.verifiedContext = true;
    var navigations = 0;
    tester.pumpComponent(panel(onSubmitted: () async {
      navigations++;
      return true;
    }));
    await tester.pump();
    await tester.pump();
    // The one Stage 2 action lives on the final review screen.
    for (var i = 0; i < 4; i++) {
      await tester.click(buttonText('Continue'));
      await tester.pump();
    }
    await tester.click(buttonText('Review answers'));
    await tester.pump();
    // The client reports a current confirmation, so the single action reads
    // "Continue to Stage 3" (a write-free re-verification) rather than a first
    // submission. Either way it is the only Stage 2 action on the review.
    await tester.click(buttonText('Continue to Stage 3'));
    await tester.pump();
    await tester.pump();
    expect(navigations, 1);
    // The confirmation is already current, so this press is a write-free
    // re-verification: no second review snapshot is posted, and Stage 3 opens
    // only after the persisted context was read back.
    expect(client.calls.where((c) => c.startsWith('POST ')), isEmpty);
    expect(client.calls.any((c) => c.endsWith('/business-contexts/${ExtraFieldsClient.contextId}')), isTrue);
  });

  testComponents('an incompatible persisted context keeps the Step 3 transition held',
      (tester) async {
    client.verifiedContext = true;
    client.staleContext = true;
    var navigated = false;
    tester.pumpComponent(panel(onSubmitted: () async => navigated = true));
    await tester.pump();
    await tester.pump();
    for (var i = 0; i < 4; i++) {
      await tester.click(buttonText('Continue'));
      await tester.pump();
    }
    await tester.click(buttonText('Review answers'));
    await tester.pump();
    await tester.click(buttonText('Continue to Stage 3'));
    await tester.pump();
    await tester.pump();
    expect(navigated, isFalse);
    expect(find.textContaining('SOURCE_CHANGED'), findsOneComponent);
  });
}
