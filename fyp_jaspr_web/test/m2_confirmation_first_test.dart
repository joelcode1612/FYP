import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:jaspr/jaspr.dart' show ValueKey;
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';

import 'm2_autosave_verification_test.dart' as fixture;

const cid = '00000000-0000-4000-8000-000000000004';
const rid = '00000000-0000-4000-8000-000000000005';

/// Synthetic transport for real component/repository tests, not live acceptance.
///
/// Stage 2 exposes one primary action. It performs the review and the
/// confirmation itself, so these tests click that action once and assert the
/// same invariants the old review/confirm pair pinned: the marketplace identity
/// travels with both writes, a 200 the client cannot verify is never reported
/// as success, a verified receipt is never discarded by a lagging read, and no
/// error path leaks diagnostics.
class ConfirmationClient extends fixture.SaveClient {
  bool confirmed = false;
  final postedBodies = <Map<String, dynamic>>[];
  Object? reviewFailure;
  Object? confirmFailure;
  bool invalidDigest = false;

  /// Models the readback race DD-134 fixed: the POST has committed, but the
  /// owner-scoped current-confirmation read keeps answering "none" because it
  /// has not caught up yet. Each read consumes one.
  int staleConfirmationReads = 0;

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/confirmation-current')) {
      calls.add('GET $path');
      if (staleConfirmationReads > 0) {
        staleConfirmationReads--;
        throw const NotFoundFailure.response(
          'No confirmation yet',
          statusCode: 404,
        );
      }
      if (!confirmed) {
        throw const NotFoundFailure.response(
          'No confirmation',
          statusCode: 404,
        );
      }
      return {
        'id': cid,
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
        'is_current': true,
      };
    }
    final result = await super.get(path, query: query);
    if (path.endsWith('/${fixture.mid}')) {
      (result['assessment'] as Map)['confirmed_revision'] = confirmed
          ? revision
          : null;
    }
    return result;
  }

  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('POST $path');
    postedBodies.add(Map.of(body));
    expect(body['expected_revision'], revision);
    if (path.endsWith('/review')) {
      if (reviewFailure != null) throw reviewFailure!;
      return {
        'id': rid,
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
      };
    }
    if (path.endsWith('/confirm')) {
      if (confirmFailure != null) throw confirmFailure!;
      expect(body['acknowledged_issue_ids'], isEmpty);
      final snapshot = <String, dynamic>{
        'snapshot_contract_version': 'm2-confirmation/3',
        'confirmation_scope': 'M2_DECLARATIONS_ONLY',
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
        'review_event_id': rid,
        'qj_handoff_authorized': false,
      };
      final digest = sha256
          .convert(utf8.encode(canonicalSourceJson(snapshot)))
          .toString();
      confirmed = true;
      return {
        'id': cid,
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
        'snapshot_json': snapshot,
        'snapshot_digest': invalidDigest ? 'invalid' : digest,
      };
    }
    throw StateError('Unexpected mutation');
  }
}

void main() {
  test('confirmation revision uses the server integer fingerprint', () {
    final snapshot = <String, dynamic>{
      'assessment_revision': 11,
      'qj_handoff_authorized': false,
    };
    expect(sha256.convert(utf8.encode(canonicalConfirmationJson(snapshot))).toString(),
        '954add7a7d36a8e146d426480cea4c834178b31bdc4f6516639c01ca2a0599b3');
  });
  late ApiM2Repository original;
  late ConfirmationClient client;
  setUp(() {
    original = AppLocator.m2;
    client = ConfirmationClient();
    AppLocator.m2 = ApiM2Repository(client);
  });
  tearDown(() => AppLocator.m2 = original);

  const panel = M2WorkflowPanel(
    assessmentId: fixture.mid,
    requireExplicitId: true,
    embedded: true,
  );

  Finder action(String label) =>
      find.ancestor(of: find.text(label), matching: find.tag('button'));

  testComponents(
    'the single action sends the marketplace identity with both writes',
    (tester) async {
      tester.pumpComponent(const M2WorkflowPanel(
        assessmentId: fixture.mid, requireExplicitId: true, embedded: true,
        marketplaceAssessmentId: fixture.iid,
      ));
      await tester.pump();
      await tester.click(action('Confirm Business Declaration'));
      await tester.pump();
      expect(client.postedBodies.length, 2);
      expect(client.postedBodies.every((body) => body['marketplace_assessment_id'] == fixture.iid), isTrue);
    },
  );

  testComponents(
    'confirming never runs BDJ, and the action becomes Continue on reload',
    (tester) async {
      tester.pumpComponent(panel);
      await tester.pump();
      expect(find.text('Confirm Business Declaration'), findsOneComponent);
      await tester.click(action('Confirm Business Declaration'));
      await tester.pump();
      expect(
        find.textContaining('Business declaration confirmed at revision 1.'),
        findsOneComponent,
      );
      // Confirmed and current: the same control now offers navigation only.
      expect(find.text('Continue to Research Objectives'), findsOneComponent);
      expect(find.text('Confirm Business Declaration'), findsNothing);
      expect(client.calls.where((c) => c.startsWith('POST ')).toList(), [
        'POST /api/v1/m2/assessments/${fixture.mid}/review',
        'POST /api/v1/m2/assessments/${fixture.mid}/confirm',
      ]);
      expect(
        client.calls.any(
          (c) =>
              c.contains('bdj/evaluate') ||
              c.contains('business-understanding'),
        ),
        isFalse,
      );
      tester.pumpComponent(
        const M2WorkflowPanel(
          key: ValueKey('reopen'),
          assessmentId: fixture.mid,
          requireExplicitId: true,
          embedded: true,
        ),
      );
      await tester.pump();
      // A reload restores the confirmed state from the server, so the action is
      // Continue — never a second Confirm.
      expect(find.text('Continue to Research Objectives'), findsOneComponent);
      expect(find.text('Confirm Business Declaration'), findsNothing);
      expect(find.text('Reconfirm Business Declaration'), findsNothing);
    },
  );

  final cases = <(String, Object, String)>[
    (
      'stale',
      const ConflictFailure(
        'private diagnostics',
        backendCode: 'M2_REVISION_STALE',
      ),
      'The server refused the submission because the saved answers',
    ),
    (
      '401',
      const UnauthorizedFailure.response(
        'private diagnostics',
        statusCode: 401,
      ),
      'You are signed out',
    ),
    (
      '403',
      const UnauthorizedFailure.response(
        'private diagnostics',
        statusCode: 403,
      ),
      'This assessment is not available to your account',
    ),
    (
      '422',
      const ValidationFailure.response('private diagnostics', statusCode: 422),
      'The server rejected one of the answers',
    ),
    (
      'service',
      const ServiceFailure.response(
        'private diagnostics',
        statusCode: 503,
        backendCode: 'M2_SOURCE_UNAVAILABLE',
      ),
      'The confirmation service failed on its side',
    ),
    (
      'network',
      const NetworkFailure.transport(
        'private diagnostics',
        outcomeUnknown: true,
      ),
      'The page could not reach the service',
    ),
    (
      'invalid response',
      const ResponseFormatFailure('private diagnostics'),
      'The service answered with something this page could not verify',
    ),
  ];
  for (final (name, failure, message) in cases) {
    testComponents(
      '$name refusal is reported with its cause and never confirms twice',
      (tester) async {
        client.reviewFailure = failure;
        tester.pumpComponent(panel);
        await tester.pump();
        await tester.click(action('Confirm Business Declaration'));
        await tester.pump();
        expect(find.textContaining(message), findsOneComponent);
        expect(find.textContaining('private diagnostics'), findsNothing);
        // The old implementation answered every unclassified throw with
        // "The submission was held. Stage 3 was not opened." — a sentence no
        // server refusal produces. No path may fall back to it now.
        expect(
          find.textContaining('The submission was held. Stage 3 was not opened.'),
          findsNothing,
        );
        expect(
          client.calls.where(
            (c) => c.contains('/confirm') && c.startsWith('POST'),
          ),
          isEmpty,
        );
      },
    );
  }

  testComponents(
    'an unclassified throw is reported as an unexpected shape, not as "held"',
    (tester) async {
      // A transport that throws something the panel cannot classify. Before the
      // correction this produced the cause-less sentence the owner reported.
      client.reviewFailure = ArgumentError('unexpected transport shape');
      tester.pumpComponent(panel);
      await tester.pump();
      await tester.click(action('Confirm Business Declaration'));
      await tester.pump();
      expect(
        find.textContaining('Reference: UNEXPECTED_RESPONSE_SHAPE'),
        findsOneComponent,
      );
      expect(
        find.textContaining('The submission was held. Stage 3 was not opened.'),
        findsNothing,
      );
      expect(find.textContaining('unexpected transport shape'), findsNothing);
    },
  );

  testComponents(
    'post-200 invalid digest never reports success and prompts authoritative reload',
    (tester) async {
      client.invalidDigest = true;
      tester.pumpComponent(panel);
      await tester.pump();
      await tester.click(action('Confirm Business Declaration'));
      await tester.pump();
      expect(
        find.textContaining('The confirmation could not be verified'),
        findsOneComponent,
      );
      expect(
        find.textContaining('Confirmation snapshot fingerprint mismatch.'),
        findsOneComponent,
      );
      expect(
        find.textContaining('Business declaration confirmed at revision'),
        findsNothing,
      );
      // A 200 the client cannot verify must not become a Continue action.
      expect(find.text('Continue to Research Objectives'), findsNothing);
    },
  );

  // DD-134. The opposite failure to the one above, and the one the owner hit:
  // the POST returns a receipt the client CAN verify, but the follow-up read
  // has not caught up. That used to be turned into
  // "The service response could not be verified. Reload saved confirmation
  // before retrying.", so the owner had to reload the browser to see a
  // confirmation the server had already committed.
  testComponents(
    'a verified receipt is not discarded when the readback has not caught up',
    (tester) async {
      tester.pumpComponent(panel);
      await tester.pump();
      // The confirmation commits, but every subsequent read answers "none".
      client.staleConfirmationReads = 999;
      await tester.click(action('Confirm Business Declaration'));
      await tester.pump();
      expect(
        find.textContaining('Business declaration confirmed at revision'),
        findsOneComponent,
      );
      expect(
        find.textContaining('The confirmation could not be verified'),
        findsNothing,
      );
      // The owner is never told to reload, and the confirmation is never
      // reported as missing.
      expect(find.textContaining('Reload saved confirmation'), findsNothing);
      expect(find.textContaining('could not be re-read'), findsNothing);
    },
  );

  // DD-134 follow-up. `M2_ALREADY_CONFIRMED_OR_CHANGED` covers two different
  // situations -- "this revision is already confirmed" and "the revision moved".
  // Only the second needs a reload; telling the owner to reload when their
  // confirmation already succeeded is what made a successful confirm look like
  // a failure and invited the duplicate click that produced this refusal.
  testComponents(
    'a duplicate confirm settles into the confirmed state, not a reload',
    (tester) async {
      tester.pumpComponent(panel);
      await tester.pump();
      // The server refuses because this revision is already confirmed, and the
      // current confirmation it returns agrees.
      client.confirmed = true;
      client.confirmFailure = const ConflictFailure(
        'private diagnostics',
        backendCode: 'M2_ALREADY_CONFIRMED_OR_CHANGED',
      );
      await tester.click(action('Confirm Business Declaration'));
      await tester.pump();
      await tester.pump();
      expect(find.textContaining('private diagnostics'), findsNothing);
      expect(find.textContaining('Reload saved declarations'), findsNothing);
      expect(find.text('Continue to Research Objectives'), findsOneComponent);
    },
  );
}
