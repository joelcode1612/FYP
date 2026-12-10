import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/readiness_blocker_copy.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_adaptive_routing_notifier.dart';

/// Regression suite for the Stage 4 "consent withdraws itself" defect.
///
/// Two independent faults produced it:
///
/// 1. The backend classified a granted-but-unexecuted consent as a running
///    call, so the preview reported "already in progress" the moment consent was
///    recorded. Fixed server-side; the states below are what the client now
///    receives.
/// 2. The client cleared its authorization id when the disclosure was re-read,
///    and the id was memory-only, so a reload discarded a grant the backend
///    still held.
///
/// These tests pin the vocabulary the interface uses, so "a consent was
/// recorded" can never again render as "a call is running".
void main() {
  group('execution status mapping', () {
    test('every backend state maps to exactly one interface status', () {
      const expected = {
        'CONSENT_REQUIRED': Stage4ExecutionStatus.consentRequired,
        'AUTHORIZED': Stage4ExecutionStatus.consentRecorded,
        'PROCESSING': Stage4ExecutionStatus.processing,
        'COMPLETED': Stage4ExecutionStatus.completed,
        'FAILED': Stage4ExecutionStatus.failed,
        'UNKNOWN_OUTCOME': Stage4ExecutionStatus.reconciliationRequired,
        'EXPIRED': Stage4ExecutionStatus.expired,
        'OUTDATED': Stage4ExecutionStatus.outdated,
      };
      for (final entry in expected.entries) {
        expect(
          stage4ExecutionStatusOf(
            entry.key,
            consentAllowed: false,
            hasAuthorization: false,
          ),
          entry.value,
          reason: '${entry.key} must render as ${entry.value.name}',
        );
      }
    });

    test('a recorded consent is never reported as processing', () {
      final status = stage4ExecutionStatusOf(
        'AUTHORIZED',
        consentAllowed: false,
        hasAuthorization: true,
      );
      expect(status, Stage4ExecutionStatus.consentRecorded);
      expect(status, isNot(Stage4ExecutionStatus.processing));
      expect(status.label, contains('ready to execute'));
    });

    test('an unknown state is only "consent required" when consent is allowed', () {
      expect(
        stage4ExecutionStatusOf(
          'SOMETHING_NEW',
          consentAllowed: true,
          hasAuthorization: false,
        ),
        Stage4ExecutionStatus.consentRequired,
      );
      // Offering a consent the server would refuse is worse than asking the
      // owner to wait, so an unknown state without permission is a hold.
      expect(
        stage4ExecutionStatusOf(
          'SOMETHING_NEW',
          consentAllowed: false,
          hasAuthorization: true,
        ),
        Stage4ExecutionStatus.reconciliationRequired,
      );
    });

    test('every status either blocks a dispatch or accepts a new consent', () {
      for (final status in Stage4ExecutionStatus.values) {
        expect(
          status.blocksDispatch ^ status.acceptsNewConsent,
          isTrue,
          reason:
              '${status.name} must be actionable in exactly one way: '
              'blocksDispatch=${status.blocksDispatch}, '
              'acceptsNewConsent=${status.acceptsNewConsent}',
        );
      }
    });

    test('a recorded consent blocks a second dispatch but accepts no new one', () {
      const status = Stage4ExecutionStatus.consentRecorded;
      expect(status.blocksDispatch, isTrue);
      expect(status.acceptsNewConsent, isFalse);
    });
  });

  group('state derivation', () {
    Stage4AdaptiveRoutingState withPreview(Map<String, dynamic> preview) =>
        Stage4AdaptiveRoutingState(executionPreview: preview);

    test('a recorded grant is exposed with its expiry', () {
      final state = withPreview({
        'consent_state': 'AUTHORIZED',
        'authorization': {
          'authorization_id': 'auth-1',
          'expires_at': '2026-12-10T11:00:00+00:00',
          'seconds_remaining': 3599,
          'executable': true,
        },
      });
      expect(state.executionStatus, Stage4ExecutionStatus.consentRecorded);
      expect(state.recoverableAuthorization?['authorization_id'], 'auth-1');
      expect(state.authorizationSecondsRemaining, 3599);
      expect(state.authorizationExpiresAt, isNotNull);
    });

    test('an expired grant is not offered as executable', () {
      final state = withPreview({
        'consent_state': 'EXPIRED',
        'renewal_required': true,
        'renewal_reason': 'RD_POOL_AUTHORIZATION_EXPIRED',
        'authorization': null,
      });
      expect(state.executionStatus, Stage4ExecutionStatus.expired);
      expect(state.renewalRequired, isTrue);
      expect(state.renewalReason, 'RD_POOL_AUTHORIZATION_EXPIRED');
      expect(state.recoverableAuthorization, isNull);
    });

    test('the recovery payload answers when the preview could not', () {
      final state = Stage4AdaptiveRoutingState(
        authorizationRecovery: {
          'consent_state': 'AUTHORIZED',
          'authorization_id': 'auth-2',
          'executable': true,
        },
      );
      expect(state.executionStatus, Stage4ExecutionStatus.consentRecorded);
    });
  });

  group('execution-scope classification', () {
    test('authorization-state codes are execution scope, not completion', () {
      const codes = [
        'RD_FRESH_EXECUTION_CONSENT_REQUIRED',
        'RD_ADAPTIVE_RESULTS_ALREADY_CURRENT',
        'RD_ADAPTIVE_EXECUTION_IN_PROGRESS',
        'RD_ADAPTIVE_OUTCOME_UNKNOWN',
        'RD_ADAPTIVE_EXECUTION_FAILED',
        'RD_POOL_AUTHORIZATION_EXPIRED',
        'RD_POOL_AUTHORIZATION_OUTDATED',
        'RD_POOL_AUTHORIZATION_SUPERSEDED',
      ];
      for (final code in codes) {
        expect(
          Stage4AdaptiveRoutingState.isExecutionScopeCode(code),
          isTrue,
          reason: '$code gates a dispatch, not completion',
        );
      }
      // A preparation requirement must stay in the preparation list.
      expect(
        Stage4AdaptiveRoutingState.isExecutionScopeCode('RD_CONFIRMED_POOL_EMPTY'),
        isFalse,
      );
    });

    test('every new refusal code has an owner-facing explanation', () {
      const codes = [
        'RD_ADAPTIVE_OUTCOME_UNKNOWN',
        'RD_ADAPTIVE_EXECUTION_FAILED',
        'RD_POOL_AUTHORIZATION_EXPIRED',
        'RD_POOL_AUTHORIZATION_OUTDATED',
        'RD_POOL_AUTHORIZATION_SUPERSEDED',
      ];
      for (final code in codes) {
        final copy = explainReadinessBlocker(code);
        expect(copy.explained, isTrue, reason: '$code must be explained');
        expect(copy.title, isNotEmpty);
        expect(copy.nextStep, isNotEmpty);
      }
    });
  });

  group('single recovery surface', () {
    // The Stage 4 question surface carried two generation cards: the approved
    // dashboard and a legacy card that rendered the same recovery popup and a
    // second retry control. The legacy card had no caller and was kept behind
    // an `// ignore: unused_element`. These assertions keep the consolidation.
    File source(String path) => File(path);

    test('the legacy generation card and its retry are gone', () {
      final text = source(
        'lib/features/assessment/presentation/components/'
        'stage_four_question_development.dart',
      ).readAsStringSync();
      expect(text.contains('_generationPanel'), isFalse);
      expect(text.contains('_shortfallNotice'), isFalse);
      expect(text.contains('_generationPrimaryAction'), isFalse);
    });

    test('exactly one recovery dialog and one retry operation remain', () {
      final text = source(
        'lib/features/assessment/presentation/components/'
        'stage_four_question_development.dart',
      ).readAsStringSync();
      expect(
        RegExp(r'Component _recoveryDialog\(').allMatches(text).length,
        1,
        reason: 'one authoritative dialog',
      );
      expect(
        RegExp(r'Future<void> _retryRecovery\(').allMatches(text).length,
        1,
        reason: 'one shared retry operation',
      );
      expect(
        RegExp(r'_notifier\.retryShortfall\(').allMatches(text).length,
        1,
        reason: 'every retry goes through the same notifier call',
      );
      // The popup is opened from exactly two places: the automatic scheduler
      // (the gate's `offer`) and the dashboard's primary action. A third would
      // be a second surface.
      expect(
        RegExp(r'_recoveryGate\.offer\(').allMatches(text).length,
        1,
        reason: 'one automatic scheduler',
      );
      expect(
        RegExp(r'_recoveryGate\.openByRequest\(').allMatches(text).length,
        1,
        reason: 'one explicit opener',
      );
      expect(
        RegExp(r'_recoveryGate\.isOpen').allMatches(text).length,
        2,
        reason: 'rendered and closed from the same single flag',
      );
    });

    test('no retry is dispatched without an authoritative recovery scope', () {
      final text = source(
        'lib/features/assessment/application/stage4_development_notifier.dart',
      ).readAsStringSync();
      // The removed fallback built a plan with `recoveryOf = null`, which the
      // backend reads as a new, unlinked campaign rather than a recovery.
      expect(
        text.contains('recoveryOf = null'),
        isFalse,
        reason: 'a retry must name the campaign the server says it recovers',
      );
      expect(text.contains('RECOVERY_SCOPE_UNAVAILABLE'), isTrue);
    });
  });
}
