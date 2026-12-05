import 'dart:convert';
import 'dart:io';
import 'package:test/test.dart';
import 'package:shared_logic/shared_logic.dart';

Map<String, dynamic> _invitation({
  required String? sessionId,
  Map<String, dynamic>? summary,
}) =>
    {
      'campaign_id': '43d3898b-7080-4fc2-9fe4-2a18ba6419b0',
      'release_id': '8633a982-ed55-4c22-b94e-e05cabae1877',
      'manifest_hash': 'a' * 64,
      'title': 'Customer questionnaire',
      'session_id': sessionId,
      if (summary != null) 'session_summary': summary,
      'execution_scope': 'PRODUCTION',
      'production_fielding_authorized': true,
    };

CqSession _submittedFixture(String lifecycle, String adaptiveStatus) {
  final s = jsonDecode(
    File('test/fixtures/cq_session_isolated.json').readAsStringSync(),
  ) as Map<String, dynamic>;
  final rows = (s['routing'] as List).cast<Object?>();
  final receipt = <String, dynamic>{
    'contract_version': 'cq-submission-receipt/1',
    'receipt_id': 'b1e9a1b2-8a10-4f0d-a6cb-1ee8a2b1c111',
    'session_id': s['session_id'],
    'campaign_id': s['campaign_id'],
    'manifest_hash': s['manifest_hash'],
    'answer_revision': s['revision'],
    'submitted_revision': (s['revision'] as int) + 1,
    'decision_hash': cqDigest(rows),
    'disposition': 'ELIGIBLE',
    'effective_answers': rows,
    'execution_scope': 'ISOLATED_TEST',
    'production_fielding_authorized': false,
  };
  receipt['receipt_hash'] = cqDigest(receipt);
  s
    ..['status'] = 'SUBMITTED'
    ..['receipt'] = receipt
    ..['lifecycle_status'] = lifecycle
    ..['adaptive_execution'] = {
      'version': 'ar-transition-egd/1',
      'execution_mode': 'EGD_CS_READY_SET/1',
      'status': adaptiveStatus,
      'can_submit': true,
      'next_question_id': null,
    };
  return CqSession.fromJson(s, allowIsolatedTesting: true);
}

void main() {
  test('invitation state comes from session summary, not session id presence', () {
    final paused = CqInvitation.fromJson(
      _invitation(
        sessionId: '26f940d1-6606-552f-b633-a28fcb6e7fd5',
        summary: {
          'status': 'PAUSED',
          'lifecycle_status': 'IN_PROGRESS',
          'saved_answer_count': 4,
          'consented': true,
          'can_submit': false,
        },
      ),
    );
    expect(paused.sessionSummary.state, CqInvitationState.paused);
    expect(paused.sessionSummary.savedAnswerCount, 4);

    final submitted = CqInvitation.fromJson(
      _invitation(
        sessionId: '26f940d1-6606-552f-b633-a28fcb6e7fd5',
        summary: {
          'status': 'SUBMITTED',
          'lifecycle_status': 'COMPLETED',
          'saved_answer_count': 6,
          'consented': true,
          'can_submit': false,
        },
      ),
    );
    expect(submitted.sessionSummary.state, CqInvitationState.submitted);

    final legacy = CqInvitation.fromJson(
      _invitation(sessionId: '26f940d1-6606-552f-b633-a28fcb6e7fd5'),
    );
    expect(legacy.sessionSummary.state, CqInvitationState.unavailable);

    final notStarted = CqInvitation.fromJson(_invitation(sessionId: null));
    expect(notStarted.sessionSummary.state, CqInvitationState.notStarted);
  });

  test('screen-out overrides submitted state in invitation summary', () {
    final invitation = CqInvitation.fromJson(
      _invitation(
        sessionId: '26f940d1-6606-552f-b633-a28fcb6e7fd5',
        summary: {
          'status': 'SUBMITTED',
          'lifecycle_status': 'SCREENED_OUT',
          'saved_answer_count': 1,
          'consented': true,
          'can_submit': false,
        },
      ),
    );
    expect(invitation.sessionSummary.state, CqInvitationState.screenedOut);
  });

  test('evidence-insufficient submission is not a completed outcome', () {
    final session = _submittedFixture('EVIDENCE_INSUFFICIENT', 'EVIDENCE_INSUFFICIENT');
    expect(cqCompletionOutcome(session), CqCompletionOutcome.evidenceInsufficient);
    expect(cqSavedAnswerCount(session), greaterThan(0));
  });

  test('completed submission is distinguished from screen-out and withdrawal', () {
    final completed = _submittedFixture('COMPLETED', 'NORMAL_COMPLETE');
    expect(cqCompletionOutcome(completed), CqCompletionOutcome.completed);
    final screened = _submittedFixture('SCREENED_OUT', 'SCREEN_OUT');
    expect(cqCompletionOutcome(screened), CqCompletionOutcome.screenedOut);
    final withdrawn = _submittedFixture('WITHDRAWN', 'NORMAL_COMPLETE');
    expect(cqCompletionOutcome(withdrawn), CqCompletionOutcome.withdrawn);
  });
}
