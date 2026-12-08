import 'dart:convert';

import 'package:crypto/crypto.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

import 'm2_autosave_verification_test.dart' as fixture;

const cid = '00000000-0000-4000-8000-0000000000c1';
const ctxId = '00000000-0000-4000-8000-0000000000c2';
const rid = '00000000-0000-4000-8000-0000000000c3';

/// Synthetic transport shaped exactly like the live Restored V3 Stage 2
/// contract: review -> confirm (+ inline BCB receipt) -> context status ->
/// packet readback.
///
/// This is the whole submission, end to end, at component level. It exists
/// because the reported failure was "Stage 3 was not opened" with no usable
/// cause: the shape of the sequence is what has to be pinned, including that a
/// second press cannot write a second confirmation.
class RestoredV3Backend extends fixture.SaveClient {
  bool confirmed = false;
  Map<String, dynamic>? packet;
  String? canonical;
  String? heldCode;
  int confirmPosts = 0;

  Map<String, dynamic> _buildPacket() {
    final body = <String, dynamic>{
      'schema_version': 'sitewise-business-context/1',
      'context_version': 'BCB-RESTORED-V3/1',
      'identity': {
        'assessment_id': fixture.mid,
        'owner_id': cid,
        'tenant_id': 'm2-owner:$cid',
      },
      'confirmation': {
        'id': cid,
        'revision': revision,
        'digest': 'a' * 64,
      },
      'access': {
        'scope': {'purpose': 'EXPLANATION'},
        'authority': 'CONFIRMED_OWNER_DECLARATION_AND_AUTHORIZED_EVIDENCE',
      },
      'permissions': {
        'report_admission': false,
        'report_release': false,
        'qj_execution': false,
        'qg_execution': false,
      },
      'concept': {'version': 'm2-confirmation:$cid'},
      'restored_v3_source_sha256': 'b' * 64,
      'restored_v3_inputs': {'revision': revision},
      'restored_v3': {'schema': 'sitewise-restored-v3-projection/1'},
      'coverage_evaluated': false,
      'qg_execution_authorized': false,
    };
    final bytes = jsonEncode(body);
    canonical = bytes;
    return {
      ...body,
      'packet_hash': sha256.convert(utf8.encode(bytes)).toString(),
    };
  }

  Map<String, dynamic> _snapshot() => <String, dynamic>{
    'snapshot_contract_version': 'm2-confirmation/3',
    'confirmation_scope': 'M2_DECLARATIONS_ONLY',
    'assessment_id': fixture.mid,
    'assessment_revision': revision,
    'review_event_id': rid,
    'qj_handoff_authorized': false,
  };

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/confirmation-current')) {
      calls.add('GET $path');
      if (!confirmed) {
        throw const NotFoundFailure.response('none', statusCode: 404);
      }
      return {
        'id': cid,
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
        'is_current': true,
      };
    }
    if (path.contains('/business-context-status')) {
      calls.add('GET $path');
      return {
        'confirmation_id': cid,
        'assessment_id': fixture.mid,
        'owner_user_id': cid,
        'assessment_revision': revision,
        'status': 'PERSISTED',
        'last_code': null,
        'context_id': ctxId,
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
      calls.add('GET $path');
      packet ??= _buildPacket();
      return {
        'contract_version': 'persisted-business-context/1',
        'context_id': ctxId,
        'assessment_id': fixture.mid,
        'confirmation_id': cid,
        'assessment_revision': revision,
        'lifecycle_status': 'PERSISTED',
        'created_at': null,
        'replayed': false,
        'packet': packet,
        'canonical_packet': canonical,
        'qj_execution_authorized': false,
        'qg_execution_authorized': false,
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
          key: Map<String, dynamic>.from(
            (body['answers'] as Map)['TEST-01'] as Map,
          ),
      };
      (body['assessment'] as Map)['confirmed_revision'] = confirmed
          ? revision
          : null;
    }
    return body;
  }

  @override
  Future<Map<String, dynamic>> post(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('POST $path');
    if (path.endsWith('/review')) {
      return {
        'id': rid,
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
      };
    }
    if (path.endsWith('/confirm')) {
      confirmPosts++;
      final snapshot = _snapshot();
      if (heldCode != null) {
        return {
          'id': cid,
          'assessment_id': fixture.mid,
          'assessment_revision': revision,
          'snapshot_json': snapshot,
          'snapshot_digest': sha256
              .convert(utf8.encode(canonicalConfirmationJson(snapshot)))
              .toString(),
          'business_context': {'status': 'HELD', 'code': heldCode},
        };
      }
      confirmed = true;
      packet ??= _buildPacket();
      return {
        'id': cid,
        'assessment_id': fixture.mid,
        'assessment_revision': revision,
        'snapshot_json': snapshot,
        'snapshot_digest': sha256
            .convert(utf8.encode(canonicalConfirmationJson(snapshot)))
            .toString(),
        'business_context': {
          'status': 'PERSISTED',
          'context_id': ctxId,
          'builder_version': 'BCB-RESTORED-V3/1',
          'replayed': false,
        },
      };
    }
    throw StateError('Unexpected mutation $path');
  }
}

void main() {
  late ApiM2Repository original;
  late RestoredV3Backend backend;
  setUp(() {
    original = AppLocator.m2;
    backend = RestoredV3Backend();
    AppLocator.m2 = ApiM2Repository(backend);
  });
  tearDown(() => AppLocator.m2 = original);

  Finder action(String label) =>
      find.ancestor(of: find.text(label), matching: find.tag('button'));

  testComponents('Restored V3 confirmation completes Stage 2 and opens Stage 3', (
    tester,
  ) async {
    var navigated = 0;
    tester.pumpComponent(
      M2WorkflowPanel(
        assessmentId: fixture.mid,
        requireExplicitId: true,
        embedded: true,
        marketplaceAssessmentId: fixture.iid,
        onSubmittedToStage3: () async {
          navigated++;
          return true;
        },
      ),
    );
    await tester.pump();
    await tester.pump();
    await tester.click(action('Submit & Continue to Stage 3'));
    await tester.pump();
    await tester.pump();
    // Navigation is the last step of the sequence, after the confirmation and
    // the persisted business context have both been verified.
    expect(navigated, 1);
    // The transition is the panel's last act: once the host reports that it
    // opened Stage 3, no second "Continue to Stage 3" control is offered for a
    // stage the owner has already been taken to.
    expect(find.text('Continue to Stage 3'), findsNothing);
    expect(backend.confirmPosts, 1);
    // The order is part of the contract: review, then confirm, then status,
    // then the packet read. Nothing navigates on a receipt.
    expect(backend.calls.where((c) => c.startsWith('POST ')).toList(), [
      'POST /api/v1/m2/assessments/${fixture.mid}/review',
      'POST /api/v1/m2/assessments/${fixture.mid}/confirm',
    ]);
    expect(
      backend.calls.any(
        (c) => c.contains('/confirmations/$cid/business-context-status'),
      ),
      isTrue,
    );
    expect(
      backend.calls.any((c) => c.contains('/business-contexts/$ctxId')),
      isTrue,
    );
    expect(
      find.textContaining('Your business details have been saved successfully.'),
      findsOneComponent,
    );
  });

  testComponents('a second press cannot write a second confirmation', (
    tester,
  ) async {
    tester.pumpComponent(
      M2WorkflowPanel(
        assessmentId: fixture.mid,
        requireExplicitId: true,
        embedded: true,
        marketplaceAssessmentId: fixture.iid,
        onSubmittedToStage3: () async => false,
      ),
    );
    await tester.pump();
    await tester.pump();
    await tester.click(action('Submit & Continue to Stage 3'));
    await tester.pump();
    await tester.pump();
    expect(backend.confirmPosts, 1);
    // Confirmed and current: the action is now a write-free Continue.
    await tester.click(action('Continue to Stage 3'));
    await tester.pump();
    await tester.pump();
    expect(backend.confirmPosts, 1);
  });
}
