/// Routing disposition readiness must agree with the backend, not with the
/// design-card list.
///
/// Every case below is built from the exact shapes `assemble()` and
/// `GET …/candidates` return. The failures this file exists for are the ones
/// that read as a good report:
///
///   * an applied design card counted as a current disposition, when
///     `assemble()` re-checks the rule binding and the revision and refuses it;
///   * a missing disposition reported as a rejection or a supersession, neither
///     of which the pool policy says anything about;
///   * a failed read rendered as "ready" or as "nothing to do";
///   * a duplicate reported as merely missing.
library;

import 'package:test/test.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/routing_disposition_readiness.dart';

Map<String, dynamic> _policy({
  required bool ready,
  List<Map<String, dynamic>> blockers = const [],
}) => {'ready': ready, 'blockers': blockers, 'bundle': ready ? {} : null};

Map<String, dynamic> _blocker(String id, {int available = 0}) => {
  'question_id': id,
  'reason': 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
  'available': available,
};

Map<String, dynamic> _candidate(
  String id,
  String status, {
  String decision = 'PROPOSE',
  String? abstention,
}) => {
  'question_id': id,
  'status': status,
  'decision': decision,
  'abstention_code': ?abstention,
};

void main() {
  group('stage', () {
    test('a ready pool reports every question resolved', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: true),
        candidates: const [],
        confirmed: 7,
      );

      expect(r.stage, RoutingDispositionStage.resolved);
      expect(r.ready, isTrue);
      expect(r.resolved, 7);
      expect(r.unresolved, 0);
      expect(r.actionLabel, isNull);
    });

    test('a failed read is never reported as ready or as empty', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: null,
        candidates: const [],
        confirmed: 7,
        readError: 'RD_DESIGN_UNAVAILABLE',
      );

      expect(r.stage, RoutingDispositionStage.readFailed);
      expect(r.ready, isFalse);
      expect(r.detail, contains('not a report that the pool is ready'));
    });

    test('an in-flight read is processing, not a result', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: null,
        candidates: const [],
        confirmed: 7,
        loading: true,
      );

      expect(r.stage, RoutingDispositionStage.processing);
      expect(r.ready, isFalse);
    });

    test('no confirmed pool is not started', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: false),
        candidates: const [],
        confirmed: 0,
      );

      expect(r.stage, RoutingDispositionStage.notStarted);
    });

    test('blocked questions with no candidate at all are not started', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: false, blockers: [_blocker('v7:a')]),
        candidates: const [],
        confirmed: 7,
      );

      expect(r.stage, RoutingDispositionStage.notStarted);
      expect(r.blocked.single.gap, DispositionGap.missing);
    });

    test('every blocked question still at CANDIDATE is proposals generated', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(
          ready: false,
          blockers: [_blocker('v7:a'), _blocker('v7:b')],
        ),
        candidates: [_candidate('v7:a', 'CANDIDATE'), _candidate('v7:b', 'CANDIDATE')],
        confirmed: 7,
      );

      expect(r.stage, RoutingDispositionStage.proposalsGenerated);
      expect(r.unresolved, 2);
      expect(r.resolved, 5);
      expect(r.actionLabel, 'Review 2 unresolved routing dispositions');
    });

    test('a reviewed candidate awaiting adoption is a decision, not a proposal',
        () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: false, blockers: [_blocker('v7:a')]),
        candidates: [_candidate('v7:a', 'UNDER_REVIEW')],
        confirmed: 7,
      );

      expect(r.stage, RoutingDispositionStage.decisionsRequired);
      expect(r.blocked.single.gap, DispositionGap.awaitingAdoption);
    });

    test('an independent question at review awaits confirmation', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: false, blockers: [_blocker('v7:a')]),
        candidates: [
          _candidate(
            'v7:a',
            'UNDER_REVIEW',
            decision: 'ABSTAIN_NEEDS_REVIEW',
            abstention: 'INDEPENDENT_QUESTION',
          ),
        ],
        confirmed: 7,
      );

      expect(r.blocked.single.gap, DispositionGap.awaitingConfirmation);
      expect(r.stage, RoutingDispositionStage.decisionsRequired);
    });

    test('an adopted candidate the pool still refuses is outdated', () {
      // This is the case a card list gets wrong: the card says applied, and
      // `assemble()` still refuses it because the rule no longer binds this
      // revision.
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: false, blockers: [_blocker('v7:a')]),
        candidates: [_candidate('v7:a', 'ADOPTED')],
        confirmed: 7,
      );

      expect(r.blocked.single.gap, DispositionGap.outdated);
      expect(r.stage, RoutingDispositionStage.outdated);
      expect(r.actionLabel, 'Review 1 outdated routing disposition');
    });

    test('a superseded-only question is outdated, not proposed', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: false, blockers: [_blocker('v7:a')]),
        candidates: [_candidate('v7:a', 'SUPERSEDED')],
        confirmed: 7,
      );

      expect(r.blocked.single.gap, DispositionGap.outdated);
    });

    test('two eligible candidates are a duplicate, not a missing disposition',
        () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(
          ready: false,
          blockers: [_blocker('v7:a', available: 2)],
        ),
        candidates: [_candidate('v7:a', 'ADOPTED')],
        confirmed: 7,
      );

      expect(r.blocked.single.gap, DispositionGap.duplicate);
      expect(r.duplicates, 1);
    });

    test('an unrecognised blocker reason is invalid, not inferred', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(
          ready: false,
          blockers: [
            {
              'question_id': 'v7:a',
              'reason': 'RD_BINDING_CONFIRMED_POOL_STALE',
              'available': 0,
            },
          ],
        ),
        candidates: const [],
        confirmed: 7,
      );

      expect(r.blocked.single.gap, DispositionGap.invalid);
    });
  });

  group('counts', () {
    test('resolved plus unresolved is the confirmed pool', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(
          ready: false,
          blockers: [
            _blocker('v7:a', available: 2),
            _blocker('v7:b'),
            _blocker('v7:c'),
          ],
        ),
        candidates: [
          _candidate('v7:b', 'CANDIDATE'),
          _candidate('v7:c', 'ADOPTED'),
        ],
        confirmed: 7,
      );

      expect(r.unresolved, 3);
      expect(r.resolved, 4);
      expect(r.resolved + r.unresolved, r.confirmed);
      expect(r.breakdown.map((b) => b.count).reduce((a, b) => a + b), 3);
    });

    test('the breakdown omits gaps that are absent', () {
      final r = deriveRoutingDispositionReadiness(
        poolPolicy: _policy(ready: true),
        candidates: const [],
        confirmed: 7,
      );

      expect(r.breakdown, isEmpty);
    });
  });
}
