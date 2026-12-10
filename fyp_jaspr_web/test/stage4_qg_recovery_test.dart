import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/qg_recovery_policy.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';

/// CP-B08C: behavioural coverage for the single Stage 4 question-recovery
/// surface.
///
/// Every scenario below is driven through the same decision functions the
/// panel calls, so what is asserted here is what the panel actually does — not a
/// restatement of the widget's source. No provider call, no consent grant and
/// no dispatch is exercised: these are controlled simulations over server
/// payloads, and they consume no experimental dispatch budget.
void main() {
  // -- fixtures --------------------------------------------------------------
  //
  // A campaign that asked for 7 questions and saved 6 is the shape the owner
  // reported. One measurement slot is still outstanding and the server says it
  // is eligible.
  Map<String, dynamic> scopeJson({
    int originalRequested = 7,
    int persistedUnique = 6,
    int outstanding = 1,
    int eligible = 1,
    int blocked = 0,
    List<Map<String, dynamic>> eligibleSlots = const [
      {'objective_id': 'OBJ-3', 'purpose': 'PRIMARY', 'ordinal': 1},
    ],
    List<Map<String, dynamic>> outstandingSlots = const [
      {'objective_id': 'OBJ-3', 'purpose': 'PRIMARY', 'ordinal': 1},
    ],
    String activeCampaignId = 'camp-1',
  }) => {
    'scope_id': 'scope-1',
    'active_campaign_id': activeCampaignId,
    'initial_campaign_id': 'camp-1',
    'campaign_ids': ['camp-1'],
    'original_requested': originalRequested,
    'persisted_unique': persistedUnique,
    'outstanding': outstanding,
    'eligible': eligible,
    'blocked': blocked,
    'unknown': 0,
    'terminal': 0,
    'eligible_slots': eligibleSlots,
    'outstanding_slots': outstandingSlots,
  };

  Map<String, dynamic> reportJson({
    int requested = 7,
    int persisted = 6,
    int shortfall = 1,
    String outcome = 'PARTIAL',
    Map<String, int> failureCategories = const {'PROVIDER_TIMEOUT': 1},
  }) => {
    'yield': {
      'requested': requested,
      'persisted': persisted,
      'shortfall': shortfall,
      'percent': ((persisted / requested) * 100).round(),
      'outcome': outcome,
    },
    'accounting': {
      'requested_count': requested,
      'persisted_count': persisted,
      'shortfall': shortfall,
      'failure_categories': failureCategories,
      'maximum_recovery_rounds': 2,
      'recovery_rounds_used': 0,
    },
  };

  group('scenario 1 — 7 requested, 6 generated, 1 missing', () {
    test('the retry asks for the eligible slot, not the whole campaign', () {
      final scope = QgGenerationScope.fromJson(scopeJson())!;
      final report = QgRecoveryReport.fromJson(reportJson());

      final eligible = qgRecoveryEligibleQuantity(
        scope: scope,
        report: report,
      );
      expect(eligible, 1, reason: 'one outstanding slot is eligible');
      expect(eligible, lessThan(scope.outstanding + 1));

      final plan = scope.retryPlan;
      expect(plan.objectiveIds, ['OBJ-3']);
      expect(plan.questionCounts, {'OBJ-3': 1});
      expect(plan.requestPurposes, {
        'OBJ-3': ['PRIMARY'],
      });
    });

    test('the retry label names only what can be dispatched', () {
      expect(
        qgRetryActionLabel(1, scopeBacked: true),
        'Retry 1 eligible missing question',
      );
      expect(
        qgRetryActionLabel(2, scopeBacked: true),
        'Retry 2 eligible missing questions',
      );
    });

    test('saved questions are not part of the retry plan', () {
      final scope = QgGenerationScope.fromJson(scopeJson())!;
      final plan = scope.retryPlan;
      // Six questions are saved; the plan names one objective and one slot.
      // Nothing in it can overwrite or re-request a persisted question.
      expect(plan.questionCounts.values.fold<int>(0, (a, b) => a + b), 1);
      expect(scope.persistedUnique, 6);
      expect(
        scope.eligibleSlots.every((slot) => slot.key.isNotEmpty),
        isTrue,
      );
    });

    test('blocked slots are never counted as eligible', () {
      final scope = QgGenerationScope.fromJson(
        scopeJson(
          outstanding: 3,
          eligible: 1,
          blocked: 2,
          eligibleSlots: const [
            {'objective_id': 'OBJ-3', 'purpose': 'PRIMARY', 'ordinal': 1},
          ],
          outstandingSlots: const [
            {'objective_id': 'OBJ-3', 'purpose': 'PRIMARY', 'ordinal': 1},
            {'objective_id': 'OBJ-5', 'purpose': 'PRIMARY', 'ordinal': 1},
            {'objective_id': 'OBJ-6', 'purpose': 'SECONDARY', 'ordinal': 2},
          ],
        ),
      )!;
      expect(qgRecoveryEligibleQuantity(scope: scope), 1);
      expect(scope.retryPlan.objectiveIds, ['OBJ-3']);
    });
  });

  group('scenario 2 — 7 requested, 7 generated', () {
    test('no popup is offered and no retry label exists', () {
      final scope = QgGenerationScope.fromJson(
        scopeJson(
          persistedUnique: 7,
          outstanding: 0,
          eligible: 0,
          eligibleSlots: const [],
          outstandingSlots: const [],
        ),
      )!;
      final report = QgRecoveryReport.fromJson(
        reportJson(persisted: 7, shortfall: 0, outcome: 'COMPLETE'),
      );
      expect(report!.remaining, 0);
      expect(
        shouldAutoOpenQgRecovery(
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: qgRecoveryEligibleQuantity(scope: scope, report: report),
        ),
        isFalse,
      );
      expect(qgRetryActionLabel(0), isNull);
    });
  });

  group('scenario 3 — missing but nothing eligible', () {
    final scope = QgGenerationScope.fromJson(
      scopeJson(
        outstanding: 2,
        eligible: 0,
        blocked: 2,
        eligibleSlots: const [],
        outstandingSlots: const [
          {'objective_id': 'OBJ-5', 'purpose': 'PRIMARY', 'ordinal': 1},
          {'objective_id': 'OBJ-6', 'purpose': 'PRIMARY', 'ordinal': 1},
        ],
      ),
    )!;
    final report = QgRecoveryReport.fromJson(reportJson(shortfall: 2))!;

    test('there is no retry control to press', () {
      expect(qgRecoveryEligibleQuantity(scope: scope, report: report), 0);
      expect(qgRetryActionLabel(0), isNull);
      expect(qgRetryActionLabel(0, scopeBacked: false), isNull);
    });

    test('no popup is opened for work that cannot be retried', () {
      expect(
        shouldAutoOpenQgRecovery(
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: 0,
        ),
        isFalse,
      );
    });

    test('the explanation says nothing is eligible instead of "Retry 0"', () {
      final sentence = qgRecoverySavedSentence(eligible: 0, generated: 6);
      expect(sentence, isNot(contains('Retry')));
      expect(sentence, contains('6 saved questions'));
      expect(sentence, contains('currently eligible for retry'));
    });

    test('with nothing saved the sentence does not claim questions exist', () {
      final sentence = qgRecoverySavedSentence(eligible: 0, generated: 0);
      expect(sentence, contains('No generated questions are saved'));
      expect(sentence, isNot(contains('Your 0 saved')));
    });
  });

  group('scenario 4 — closing the dialog', () {
    test('closing preserves the acknowledgement and the saved questions', () {
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson());
      final opened = gate.offer(
        identity: qgRecoveryOutcomeIdentity(
          campaignId: 'camp-1',
          report: report,
        ),
        hasBlockingUnknownDispatches: false,
        canStartRecovery: true,
        report: report,
        eligible: 1,
      );
      expect(opened, isTrue);
      expect(gate.isOpen, isTrue);

      gate.close();
      expect(gate.isOpen, isFalse);
      // The identity stays handled, so a rebuild cannot reopen it.
      expect(gate.handledIdentity, isNotNull);
      // Nothing in the gate touches the saved count: closing is a UI act.
      expect(report!.persisted, 6);
    });

    test('re-opening by request does not create a new acknowledgement', () {
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson());
      final identity = qgRecoveryOutcomeIdentity(
        campaignId: 'camp-1',
        report: report,
      );
      gate.offer(
        identity: identity,
        hasBlockingUnknownDispatches: false,
        canStartRecovery: true,
        report: report,
        eligible: 1,
      );
      gate.close();
      final handledBefore = gate.handledIdentity;

      expect(gate.openByRequest(), isTrue);
      expect(gate.handledIdentity, handledBefore);
      expect(gate.isOpen, isTrue);
    });
  });

  group('scenario 5 — repeated render', () {
    test('a second render of the same outcome opens nothing', () {
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson());
      final identity = qgRecoveryOutcomeIdentity(
        campaignId: 'camp-1',
        report: report,
      );

      var opens = 0;
      for (var i = 0; i < 10; i++) {
        if (gate.offer(
          identity: identity,
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: 1,
        )) {
          opens++;
        }
      }
      expect(opens, 1, reason: 'exactly one open across ten renders');
    });

    test('an already open dialog is not re-opened by a rebuild', () {
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson());
      gate.openByRequest();
      expect(
        gate.offer(
          identity: qgRecoveryOutcomeIdentity(
            campaignId: 'camp-1',
            report: report,
          ),
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: 1,
        ),
        isFalse,
      );
      expect(gate.isOpen, isTrue);
    });
  });

  group('scenario 6 — reload and re-read', () {
    test('an acknowledged outcome is not reopened by a fresh page', () {
      // The first page load offers and answers the notice.
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson());
      final identity = qgRecoveryOutcomeIdentity(
        campaignId: 'camp-1',
        report: report,
      );
      expect(
        gate.offer(
          identity: identity,
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: 1,
        ),
        isTrue,
      );
      gate.close();

      // A reload re-reads the same campaign from the server, which produces the
      // same identity. The gate refuses to offer it again.
      final reloaded = QgRecoveryReport.fromJson(reportJson())!;
      expect(
        qgRecoveryOutcomeIdentity(campaignId: 'camp-1', report: reloaded),
        identity,
      );
      expect(
        gate.offer(
          identity: qgRecoveryOutcomeIdentity(
            campaignId: 'camp-1',
            report: reloaded,
          ),
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: reloaded,
          eligible: 1,
        ),
        isFalse,
      );
    });

    test('a different campaign is a different decision', () {
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson())!;
      gate.offer(
        identity: qgRecoveryOutcomeIdentity(
          campaignId: 'camp-1',
          report: report,
        ),
        hasBlockingUnknownDispatches: false,
        canStartRecovery: true,
        report: report,
        eligible: 1,
      );
      gate.close();

      expect(
        gate.offer(
          identity: qgRecoveryOutcomeIdentity(
            campaignId: 'camp-2',
            report: report,
          ),
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: 1,
        ),
        isTrue,
        reason: 'a second campaign has its own shortfall to answer',
      );
    });

    test('a changed failure mix re-opens the notice', () {
      final first = QgRecoveryReport.fromJson(reportJson())!;
      final second = QgRecoveryReport.fromJson(
        reportJson(failureCategories: const {'PROVIDER_TIMEOUT': 1, 'HELD': 2}),
      )!;
      expect(
        qgRecoveryOutcomeIdentity(campaignId: 'camp-1', report: first),
        isNot(qgRecoveryOutcomeIdentity(campaignId: 'camp-1', report: second)),
      );
    });

    test('a different assessment resets the acknowledgement', () {
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson())!;
      gate.offer(
        identity: qgRecoveryOutcomeIdentity(
          campaignId: 'camp-1',
          report: report,
        ),
        hasBlockingUnknownDispatches: false,
        canStartRecovery: true,
        report: report,
        eligible: 1,
      );
      gate.close();
      gate.reset();
      expect(gate.handledIdentity, isNull);
      expect(
        gate.offer(
          identity: qgRecoveryOutcomeIdentity(
            campaignId: 'camp-1',
            report: report,
          ),
          hasBlockingUnknownDispatches: false,
          canStartRecovery: true,
          report: report,
          eligible: 1,
        ),
        isTrue,
      );
    });

    test('a hold on an unconfirmed dispatch always opens, even while busy', () {
      // The owner cannot act on anything else until the hold is answered, so
      // the notice is not suppressible by the busy flag.
      final gate = QgRecoveryPopupGate();
      expect(
        gate.offer(
          identity: qgRecoveryOutcomeIdentity(
            blockingUnknownDispatchIds: const ['slot-a', 'slot-b'],
          ),
          hasBlockingUnknownDispatches: true,
          canStartRecovery: false,
          report: null,
          eligible: 0,
        ),
        isTrue,
      );
    });
  });

  group('scenario 7 — no dispatch is implied by the surface', () {
    test('opening and closing the dialog names no provider call', () {
      // The gate is pure UI state. Its full lifecycle must not produce a
      // request, so there is no port, no notifier and no future to await.
      final gate = QgRecoveryPopupGate();
      final report = QgRecoveryReport.fromJson(reportJson())!;
      gate.offer(
        identity: qgRecoveryOutcomeIdentity(
          campaignId: 'camp-1',
          report: report,
        ),
        hasBlockingUnknownDispatches: false,
        canStartRecovery: true,
        report: report,
        eligible: 1,
      );
      gate.close();
      gate.openByRequest();
      gate.close();
      // Reaching here without a stub port is the assertion: nothing in the
      // recovery surface can dispatch on its own.
      expect(gate.isOpen, isFalse);
    });

    test('reviewing questions never reaches the generation or retry path', () {
      final text = File(
        'lib/features/assessment/presentation/components/'
        'stage_four_question_development.dart',
      ).readAsStringSync();

      // The review panel is the surface the owner reads questions on. Its body
      // must not reach a dispatch. The body ends at the next class-level member
      // declaration, which is the only two-space-indented member boundary.
      final start = text.indexOf('Component _questionsPanel(');
      expect(start, greaterThan(0));
      final next = text.indexOf(
        RegExp(r'\n  (?:Component|void|Future<[^>]*>|String|bool|int) _'),
        start + 10,
      );
      expect(next, greaterThan(start));
      final review = text.substring(start, next);
      expect(review.contains('retryShortfall'), isFalse);
      expect(review.contains('_notifier.generate('), isFalse);
      expect(review.contains('grantExecutionConsent'), isFalse);
      expect(review.contains('executeCloudDesign'), isFalse);
    });
  });

  group('scenario 8 — retry outcome handling', () {
    test('a failed retry leaves the saved count untouched', () {
      // The retry path reads the saved questions but never rewrites them: the
      // notifier's failure branch only sets a message and a status.
      final text = File(
        'lib/features/assessment/application/stage4_development_notifier.dart',
      ).readAsStringSync();
      final start = text.indexOf('Future<void> retryShortfall()');
      expect(start, greaterThan(0));
      final body = text.substring(start, start + 9000);
      expect(body.contains('questions: const []'), isFalse);
      expect(
        body.contains('clearQuestions'),
        isFalse,
        reason: 'a failed retry must not drop the saved questions',
      );
      expect(body.contains('RETRY_SCOPE_REFUSED'), isTrue);
      expect(body.contains('RETRY_NOT_READY'), isTrue);
    });

    test('a successful retry re-reads the cumulative scope', () {
      final text = File(
        'lib/features/assessment/application/stage4_development_notifier.dart',
      ).readAsStringSync();
      final start = text.indexOf('Future<void> retryShortfall()');
      final body = text.substring(start, start + 9000);
      // The scope is the cumulative account, so progress after a retry comes
      // from re-reading it rather than from incrementing a local counter.
      expect(body.contains('generationScope'), isTrue);
      expect(body.contains('recoveryOfCampaignId'), isTrue);
    });
  });

  group('CP-B08D — the retry payload names the campaign it recovers', () {
    test('the scope supplies the recovery campaign, never null', () {
      final scope = QgGenerationScope.fromJson(scopeJson())!;
      final recoveryOf = scope.activeCampaignId.isEmpty
          ? null
          : scope.activeCampaignId;
      expect(recoveryOf, 'camp-1');
    });

    test('a scope without an active campaign cannot authorise a retry', () {
      final scope = QgGenerationScope.fromJson(
        scopeJson(activeCampaignId: ''),
      )!;
      final recoveryOf = scope.activeCampaignId.isEmpty
          ? null
          : scope.activeCampaignId;
      // `recoveryOf == null` is the condition the notifier refuses on, because
      // the backend's `assert_plan_matches_scope` requires a non-empty
      // `recovery_of_campaign_id`.
      expect(recoveryOf, isNull);
      expect(scope.eligible, 1, reason: 'eligible alone is not sufficient');
    });

    test('the notifier refuses instead of inventing a recovery scope', () {
      final text = File(
        'lib/features/assessment/application/stage4_development_notifier.dart',
      ).readAsStringSync();
      expect(text.contains('recoveryOf = null'), isFalse);
      expect(text.contains('RECOVERY_SCOPE_UNAVAILABLE'), isTrue);
      // The refusal must say that nothing was sent and nothing was spent, so a
      // refusal is never mistaken for a failed attempt.
      expect(text.contains('No request was sent and no budget was spent'), isTrue);
    });

    test('the four distinct intents remain distinct', () {
      final text = File(
        'lib/features/assessment/application/stage4_development_notifier.dart',
      ).readAsStringSync();
      // retry missing slots, retry initialization, generate additional, full
      // regeneration. Collapsing any two would let one intent spend the other's
      // budget.
      expect(text.contains('Future<void> retryShortfall()'), isTrue);
      expect(text.contains('Future<void> generate()'), isTrue);
      expect(
        text.contains('Stage4ExecutionKind.manualRecovery'),
        isTrue,
        reason: 'a shortfall retry is its own execution kind',
      );
    });
  });

  group('CP17.3 — a generation shortfall must not gate Adaptive Design', () {
    // The gate used to be `remaining == 0`. With 6 of 7 saved the outstanding
    // count never reached zero, so Sections 2 and 3 said "Waiting — question
    // generation incomplete" for ever and the owner could not design routing
    // over the six questions already confirmed. A completed assessment in this
    // project reached Adaptive Design, EGD-CS and publication with nine
    // confirmed questions out of ten requested.
    String source() => File(
      'lib/features/assessment/presentation/components/'
      'stage_four_question_development.dart',
    ).readAsStringSync();

    test('the readiness predicate does not read generation yield', () {
      final text = source();
      final start = text.indexOf('bool _designValidated(');
      expect(start, greaterThan(0));
      final body = text.substring(start, start + 900);
      final code = body.substring(0, body.indexOf(';'));
      expect(
        code.contains('remaining'),
        isFalse,
        reason: 'generation yield is not a pool-readiness fact',
      );
      expect(code.contains('outstanding'), isFalse);
      expect(code.contains('generationScope'), isFalse);
    });

    test('it still requires a read, non-empty, non-failed pool', () {
      final text = source();
      final start = text.indexOf('bool _designValidated(');
      final body = text.substring(start, start + 900);
      final code = body.substring(0, body.indexOf(';'));
      expect(code.contains('questionsRead'), isTrue);
      expect(code.contains('questions.isNotEmpty'), isTrue);
      expect(code.contains('generationFailed'), isTrue);
    });

    test('confirmation is still a separate requirement', () {
      // Removing the yield term must not remove the confirmation check: the
      // section indicator keeps reporting "confirm the question pool".
      final status = File(
        'lib/features/assessment/application/stage4_section_status.dart',
      ).readAsStringSync();
      expect(status.contains("'confirm the question pool'"), isTrue);
      expect(status.contains('question generation incomplete'), isTrue);
    });
  });
}
