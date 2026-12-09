/// Stage 4 section completion indicators.
///
/// Each header is a claim about whether a section is finished, so these tests
/// pin every claim to the evidence allowed to support it. The important ones are
/// the negatives: the states that must **never** render Completed, because that
/// is where a completion indicator becomes a lie.
library;

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/routing_disposition_readiness.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_section_status.dart';

RoutingDispositionReadiness _readiness(
  RoutingDispositionStage stage, {
  int confirmed = 3,
  Map<DispositionGap, int> gaps = const {},
}) => RoutingDispositionReadiness(
  stage: stage,
  confirmed: confirmed,
  blocked: [
    for (final entry in gaps.entries)
      for (var i = 0; i < entry.value; i++)
        BlockedDisposition(
          questionId: '${entry.key.name}-$i',
          available: 0,
          reason: 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
          gap: entry.key,
        ),
  ],
);

const _readyPolicy = {'ready': true, 'blockers': <Object>[]};

/// A confirmed pool whose routing is complete, used as the baseline for
/// Section 3 so each test changes exactly one thing.
Stage4SectionIndicator _policy({
  bool designValidated = true,
  bool confirmed = true,
  RoutingDispositionReadiness? readiness,
  Map<String, dynamic>? poolPolicy = _readyPolicy,
  String? contractReadError,
  Map<String, dynamic>? executionContract = const {
    'ready_set_policy_adopted': true,
  },
  bool policyAdopted = true,
}) => policySectionIndicator(
  designValidated: designValidated,
  confirmed: confirmed,
  readiness: readiness ?? _readiness(RoutingDispositionStage.resolved),
  poolPolicy: poolPolicy,
  contractReadError: contractReadError,
  executionContract: executionContract,
  policyAdopted: policyAdopted,
);

Stage4SectionIndicator _adaptive({
  bool designValidated = true,
  bool confirmed = true,
  RoutingDispositionReadiness? readiness,
  Map<String, dynamic>? poolPolicy = _readyPolicy,
}) => adaptiveSectionIndicator(
  designValidated: designValidated,
  confirmed: confirmed,
  readiness: readiness ?? _readiness(RoutingDispositionStage.resolved),
  poolPolicy: poolPolicy,
);

void main() {
  group('the eight states are the whole vocabulary', () {
    test('exactly eight statuses, each with a distinct label', () {
      expect(Stage4SectionStatus.values, hasLength(8));
      final labels = {for (final s in Stage4SectionStatus.values) s.label};
      expect(labels, hasLength(8));
    });

    test('only Completed is blue and carries the check', () {
      for (final status in Stage4SectionStatus.values) {
        final indicator = Stage4SectionIndicator(status);
        if (status == Stage4SectionStatus.completed) {
          expect(indicator.tone, 'is-done');
          expect(indicator.icon, 'check_circle');
          expect(indicator.isFilled, isTrue);
          expect(indicator.isCompleted, isTrue);
        } else {
          expect(indicator.tone, isNot('is-done'),
              reason: '${status.name} must not borrow the completion tone');
          expect(indicator.icon, isNot('check_circle'),
              reason: '${status.name} must not borrow the completion check');
          expect(indicator.isCompleted, isFalse);
        }
      }
    });
  });

  group('Section 1 — generated questions', () {
    test('a confirmed selection reads Confirmed, not Completed', () {
      final i = questionsSectionIndicator(confirmed: true, saved: 12, selected: 12);
      expect(i.isCompleted, isTrue);
      expect(i.label, 'Confirmed');
      expect(i.icon, 'check_circle');
    });

    test('saved questions that are not confirmed are not complete', () {
      final i = questionsSectionIndicator(confirmed: false, saved: 12, selected: 3);
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.waiting);
      expect(i.label, 'Waiting — 3 of 12 selected');
    });

    test('no saved questions is not started, not complete', () {
      final i = questionsSectionIndicator(confirmed: false, saved: 0, selected: 0);
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.notStarted);
      expect(i.label, 'Not started — no questions saved');
    });
  });

  group('Section 2 — adaptive design', () {
    test('a ready pool with no blockers is complete', () {
      final i = _adaptive();
      expect(i.isCompleted, isTrue);
      expect(i.label, 'Completed');
    });

    test('ready=true with blockers contradicts itself and is never complete', () {
      final i = _adaptive(
        poolPolicy: const {
          'ready': true,
          'blockers': [
            {'reason': 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED'},
          ],
        },
      );
      expect(i.isCompleted, isFalse,
          reason: 'a payload that contradicts itself must not complete');
    });

    test('a failed readiness read is Failed, never complete', () {
      final i = _adaptive(
        readiness: _readiness(RoutingDispositionStage.readFailed),
      );
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.failed);
      expect(i.label, 'Failed — readiness could not be read');
    });

    test('an unobserved verdict is Unavailable, never complete', () {
      final i = _adaptive(poolPolicy: null);
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.unavailable);
    });

    test('an in-flight read is Processing, never complete', () {
      final i = _adaptive(
        readiness: _readiness(RoutingDispositionStage.processing),
      );
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.processing);
    });

    test('superseded adopted designs are Outdated, never complete', () {
      final i = _adaptive(
        readiness: _readiness(
          RoutingDispositionStage.outdated,
          gaps: {DispositionGap.outdated: 2},
        ),
      );
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.outdated);
    });

    test('remaining owner acts are Awaiting adoption', () {
      final i = _adaptive(
        readiness: _readiness(
          RoutingDispositionStage.decisionsRequired,
          confirmed: 12,
          gaps: {DispositionGap.awaitingAdoption: 3},
        ),
      );
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.awaitingAdoption);
      expect(i.label, 'Awaiting adoption — 3 of 12');
    });

    test('unreviewed proposals are Waiting, not complete', () {
      final i = _adaptive(
        readiness: _readiness(
          RoutingDispositionStage.proposalsGenerated,
          confirmed: 12,
          gaps: {DispositionGap.awaitingReview: 2},
        ),
      );
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.waiting);
      expect(i.label, 'Waiting — 2 proposals awaiting review');
    });

    test('an unconfirmed pool is not complete', () {
      expect(_adaptive(confirmed: false).isCompleted, isFalse);
      expect(
        _adaptive(designValidated: false, confirmed: false).status,
        Stage4SectionStatus.notStarted,
      );
    });
  });

  group('Section 3 — EGD-CS execution policy', () {
    test('adopted on a ready pool is complete', () {
      final i = _policy();
      expect(i.isCompleted, isTrue);
      expect(i.label, 'Completed');
    });

    test('routing incomplete blocks completion even if a policy is adopted', () {
      final i = _policy(
        readiness: _readiness(
          RoutingDispositionStage.decisionsRequired,
          gaps: {DispositionGap.awaitingAdoption: 1},
        ),
      );
      expect(i.isCompleted, isFalse,
          reason: 'an adopted policy over an incomplete pool is not completion');
    });

    test('a failed contract read cannot display cached adoption success', () {
      final i = _policy(contractReadError: 'RD_CURRENT_REVISION_REQUIRED');
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.failed);
      expect(i.label, 'Failed — execution policy could not be read');
    });

    test('an unread contract is Unavailable, never complete', () {
      final i = _policy(executionContract: null, policyAdopted: false);
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.unavailable);
    });

    test('an adopted-but-not-yet policy is Awaiting adoption', () {
      final i = _policy(policyAdopted: false);
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.awaitingAdoption);
      expect(i.label, 'Awaiting adoption — execution policy adoption');
    });

    test('a failed readiness read outranks an adopted contract', () {
      final i = _policy(
        readiness: _readiness(RoutingDispositionStage.readFailed),
      );
      expect(i.isCompleted, isFalse);
      expect(i.status, Stage4SectionStatus.failed);
      expect(i.label, 'Failed — readiness could not be read');
    });
  });

  group('Completed is never inferred from data merely existing', () {
    test('saved questions alone do not complete Section 1', () {
      expect(
        questionsSectionIndicator(confirmed: false, saved: 15, selected: 15)
            .isCompleted,
        isFalse,
      );
    });

    test('applied designs alone do not complete Section 2', () {
      // A blocked pool with proposals recorded is still not ready.
      expect(
        _adaptive(
          readiness: _readiness(
            RoutingDispositionStage.proposalsGenerated,
            gaps: {DispositionGap.awaitingReview: 3},
          ),
        ).isCompleted,
        isFalse,
      );
    });

    test('a policy payload that is not adopted does not complete Section 3', () {
      expect(_policy(policyAdopted: false).isCompleted, isFalse);
    });
  });
}
