/// Stage 4 dashboard section summaries.
///
/// The two strings beside "2 · Adaptive design" and "3 · EGD-CS execution
/// policy" are claims about whether the workflow is finished. They used to say
/// `confirmed pool read` and `waiting: adaptive design review` no matter what
/// routing or the execution contract actually reported, so the owner could not
/// tell a completed section from an untouched one. These tests pin each claim to
/// the evidence that is allowed to support it.
library;

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/routing_disposition_readiness.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_section_state.dart';

RoutingDispositionReadiness _readiness(
  RoutingDispositionStage stage, {
  int confirmed = 3,
  int blocked = 0,
}) => RoutingDispositionReadiness(
  stage: stage,
  confirmed: confirmed,
  blocked: [
    for (var i = 0; i < blocked; i++)
      BlockedDisposition(
        questionId: 'Q${i + 1}',
        available: 0,
        reason: 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
        gap: DispositionGap.missing,
      ),
  ],
);

void main() {
  group('Section 2 states the routing disposition position', () {
    test('no confirmed pool yet asks for a selection', () {
      expect(
        adaptiveSectionSummary(
          designValidated: false,
          confirmed: false,
          readiness: _readiness(RoutingDispositionStage.notStarted),
          outdatedResultCount: 0,
        ),
        'waiting: confirm a question selection',
      );
    });

    test('a validated but unconfirmed pool names the dispositions it waits on',
        () {
      expect(
        adaptiveSectionSummary(
          designValidated: false,
          confirmed: true,
          readiness: _readiness(RoutingDispositionStage.notStarted),
          outdatedResultCount: 0,
        ),
        'waiting: whole-pool dispositions',
      );
    });

    test('a confirmed pool is not reported as read before it is', () {
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: false,
          readiness: _readiness(RoutingDispositionStage.notStarted),
          outdatedResultCount: 0,
        ),
        'ready for the confirmed-pool read',
      );
    });

    test('unresolved dispositions are counted, singular and plural', () {
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: true,
          readiness: _readiness(
            RoutingDispositionStage.decisionsRequired,
            blocked: 1,
          ),
          outdatedResultCount: 0,
        ),
        'waiting: 1 unresolved disposition',
      );
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: true,
          readiness: _readiness(
            RoutingDispositionStage.decisionsRequired,
            blocked: 4,
          ),
          outdatedResultCount: 0,
        ),
        'waiting: 4 unresolved dispositions',
      );
    });

    test('every disposition resolved is reported as complete', () {
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: true,
          readiness: _readiness(RoutingDispositionStage.resolved),
          outdatedResultCount: 0,
        ),
        'all dispositions resolved',
      );
    });

    test('resolved routing with superseded results says so', () {
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: true,
          readiness: _readiness(RoutingDispositionStage.resolved),
          outdatedResultCount: 2,
        ),
        'all dispositions resolved · earlier results outdated',
      );
    });

    test('a failed readiness read is unknown, not complete', () {
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: true,
          readiness: _readiness(RoutingDispositionStage.readFailed),
          outdatedResultCount: 0,
        ),
        'routing readiness could not be read',
      );
    });

    test('an in-flight read is not reported as a verdict', () {
      expect(
        adaptiveSectionSummary(
          designValidated: true,
          confirmed: true,
          readiness: _readiness(RoutingDispositionStage.processing),
          outdatedResultCount: 0,
        ),
        'reading routing readiness…',
      );
    });
  });

  group('Section 3 states routing first, then adoption', () {
    test('an unvalidated design waits on the whole pool', () {
      expect(
        policySectionSummary(
          designValidated: false,
          readiness: _readiness(RoutingDispositionStage.notStarted),
          contractReadError: null,
          policyAdopted: false,
        ),
        'waiting: whole-pool dispositions',
      );
    });

    test('unresolved routing blocks the policy section', () {
      expect(
        policySectionSummary(
          designValidated: true,
          readiness: _readiness(
            RoutingDispositionStage.decisionsRequired,
            blocked: 2,
          ),
          contractReadError: null,
          policyAdopted: false,
        ),
        'waiting: routing dispositions',
      );
    });

    test('a failed readiness read is unknown', () {
      expect(
        policySectionSummary(
          designValidated: true,
          readiness: _readiness(RoutingDispositionStage.readFailed),
          contractReadError: null,
          policyAdopted: false,
        ),
        'routing readiness could not be read',
      );
    });

    test('adoption is claimed only when the contract says adopted', () {
      expect(
        policySectionSummary(
          designValidated: true,
          readiness: _readiness(RoutingDispositionStage.resolved),
          contractReadError: null,
          policyAdopted: true,
        ),
        'execution policy adopted',
      );
      expect(
        policySectionSummary(
          designValidated: true,
          readiness: _readiness(RoutingDispositionStage.resolved),
          contractReadError: null,
          policyAdopted: false,
        ),
        'waiting: execution policy adoption',
      );
    });

    test('a failed contract read cannot display cached adoption success', () {
      // The state still holds `ready_set_policy_adopted: true` from an earlier
      // read, but the read that would confirm it for this revision failed. The
      // summary must not repeat the cached verdict.
      expect(
        policySectionSummary(
          designValidated: true,
          readiness: _readiness(RoutingDispositionStage.resolved),
          contractReadError: 'RD_REVISION_STALE',
          policyAdopted: true,
        ),
        'execution policy could not be read',
      );
    });

    test('an unadopted contract does not claim adoption', () {
      expect(
        policySectionSummary(
          designValidated: true,
          readiness: _readiness(RoutingDispositionStage.resolved),
          contractReadError: null,
          policyAdopted: false,
        ),
        isNot('execution policy adopted'),
      );
    });
  });
}
