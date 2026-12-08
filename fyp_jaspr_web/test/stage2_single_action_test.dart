import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

import 'm2_autosave_verification_test.dart' as fixture;

const confirmedId = '00000000-0000-4000-8000-0000000000d1';
const contextId = '00000000-0000-4000-8000-0000000000d2';

/// One Stage 2 action, three states.
///
/// The label is derived from server state, so these tests drive the panel with
/// the three states the backend can actually report and assert both the label
/// and what pressing it does — in particular that "Continue" writes nothing.
class Stage2StateClient extends fixture.SaveClient {
  /// `null` = never confirmed, `0` = confirmed at an earlier revision,
  /// `1` = confirmed at the saved revision.
  int? confirmedAt;

  /// Restored V3 adds a persisted-context verification read. Tests that only
  /// exercise the Continue branch can turn it off so no BCB fixture is needed.
  bool restoredV3 = true;

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/confirmation-current')) {
      calls.add('GET $path');
      if (confirmedAt == null) {
        throw const NotFoundFailure.response('none', statusCode: 404);
      }
      return {
        'id': confirmedId,
        'assessment_id': fixture.mid,
        'assessment_revision': confirmedAt,
        'is_current': confirmedAt == revision,
      };
    }
    if (path.contains('/business-context-status')) {
      calls.add('GET $path');
      return {
        'confirmation_id': confirmedId,
        'assessment_id': fixture.mid,
        'owner_user_id': confirmedId,
        'assessment_revision': revision,
        'status': 'PERSISTED',
        'last_code': null,
        'context_id': contextId,
        'attempt_count': 1,
        'created_at': null,
        'updated_at': '2026-12-02T00:00:00Z',
        'source_is_current': true,
        'builder_version': 'BCB-RESTORED-V3/1',
        'context_compatible': true,
        'context_incompatible_reason': null,
      };
    }
    if (path.contains('/business-contexts/')) {
      // Not reached by these cases; a read is never expected here.
      calls.add('GET $path');
      throw const NotFoundFailure.response('no packet', statusCode: 404);
    }
    final body = await super.get(path, query: query);
    if (path.endsWith('/${fixture.mid}')) {
      if (restoredV3) {
        (body['instrument'] as Map)['version_tag'] =
            'M2V3-RESTORED-06c074e10dc6';
      }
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
          key: Map<String, dynamic>.from(
            (body['answers'] as Map)['TEST-01'] as Map,
          ),
      };
      (body['assessment'] as Map)['confirmed_revision'] =
          confirmedAt == revision ? revision : null;
    }
    return body;
  }

  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('POST $path');
    throw StateError('no write expected in this case');
  }
}

void main() {
  late ApiM2Repository original;
  late Stage2StateClient client;
  setUp(() {
    original = AppLocator.m2;
    client = Stage2StateClient();
    AppLocator.m2 = ApiM2Repository(client);
  });
  tearDown(() => AppLocator.m2 = original);

  Component panel(Future<bool> Function() onContinue) => M2WorkflowPanel(
    assessmentId: fixture.mid,
    requireExplicitId: true,
    embedded: true,
    marketplaceAssessmentId: fixture.iid,
    onSubmittedToStage3: onContinue,
  );

  testComponents('never confirmed offers Submit & Continue to Stage 3', (
    tester,
  ) async {
    client.confirmedAt = null;
    tester.pumpComponent(panel(() async => false));
    await tester.pump();
    await tester.pump();
    expect(find.text('Submit & Continue to Stage 3'), findsOneComponent);
    expect(find.text('Reconfirm & Continue to Stage 3'), findsNothing);
    expect(find.text('Continue to Stage 3'), findsNothing);
  });

  testComponents(
    'a confirmation from an earlier revision offers Reconfirm & Continue to Stage 3',
    (tester) async {
      client.confirmedAt = 0;
      tester.pumpComponent(panel(() async => false));
      await tester.pump();
      await tester.pump();
      expect(find.text('Reconfirm & Continue to Stage 3'), findsOneComponent);
      expect(find.text('Submit & Continue to Stage 3'), findsNothing);
      expect(find.text('Continue to Stage 3'), findsNothing);
    },
  );

  testComponents(
    'a current confirmation offers Continue, opens Stage 3 and writes nothing',
    (tester) async {
      client.confirmedAt = 1;
      client.restoredV3 = false;
      var continued = false;
      tester.pumpComponent(panel(() async => continued = true));
      await tester.pump();
      await tester.pump();
      expect(find.text('Continue to Stage 3'), findsOneComponent);
      final before = client.calls.length;
      await tester.click(
        find.ancestor(
          of: find.text('Continue to Stage 3'),
          matching: find.tag('button'),
        ),
      );
      await tester.pump();
      await tester.pump();
      // No review, no confirm, no context build: a second press can never
      // produce a second snapshot.
      expect(
        client.calls
            .skip(before)
            .where((call) => call.startsWith('POST ') || call.contains('PUT ')),
        isEmpty,
      );
      expect(continued, isTrue);
    },
  );

  testComponents(
    'an edited answer turns a current confirmation into Reconfirm',
    (tester) async {
      client.confirmedAt = 1;
      tester.pumpComponent(panel(() async => false));
      await tester.pump();
      await tester.pump();
      expect(find.text('Continue to Stage 3'), findsOneComponent);
      (find.byType(textarea).evaluate().first.component as textarea).onInput!(
        'B',
      );
      await tester.pump();
      expect(find.text('Reconfirm & Continue to Stage 3'), findsOneComponent);
      expect(find.text('Continue to Stage 3'), findsNothing);
    },
  );
}
