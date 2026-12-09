/// Stage 4 Adaptive Routing state machine.
///
/// These tests use recorded-style server payloads, not a live provider call.
/// They exist for the safety boundaries an ordinary UI test cannot prove:
/// consent must precede execution, adoption receipts must name a candidate, and
/// EGD-CS policy approval must be a separate owner act.
library;

import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_adaptive_routing_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_adaptive_routing_api.dart';

final args = Stage4DevelopmentArgs(
  assessmentId: 'm2-routing-assessment',
  expectedRevision: 7,
  contextId: 'context-7',
  confirmationId: 'confirmation-7',
);

/// The candidate row UUIDs.
///
/// A real `GET …/candidates` row carries **both** identifiers: a logical
/// `candidate_id` the model assigns (text, here deliberately not a UUID) and the
/// table's `id` primary key. Every lifecycle route is typed
/// `candidate_id: UUID` and resolves by primary key, so only [id] is
/// addressable. Fixtures that omitted `id` and reused the label as the key hid
/// a mismatch between the review queue and the design cards, so they are now
/// shaped like the real payload.
const rowC1 = '3f2a6c1e-0b7d-4f5a-9c8e-1d2b3a4c5d6e';
const rowC2 = '7b1e4d2f-5c3a-4e6b-8f9d-2a3b4c5d6e7f';
const rowC3 = '9d4c2b1a-6e5f-4a3b-8c7d-3e2f1a0b9c8d';

class _FakeRoutingPort implements Stage4AdaptiveRoutingPort {
  final calls = <String>[];
  bool failDesigns = false;
  bool poolReady = false;

  /// Contract read health and the adoption verdict it reports. Set together by
  /// tests that prove a failed read cannot keep asserting an old adoption.
  bool failContract = false;
  bool contractAdopted = false;

  /// Makes the confirmed-pool input read throw, so the readiness payload it
  /// carries is not available.
  bool failPool = false;

  /// Set by [execute], so the next disclosure read reports what the real server
  /// reports after a run: the pool now has valid results, so consent is not
  /// offered again.
  bool executed = false;

  /// Whether the backend reports the independent question as already confirmed.
  bool independentConfirmed = false;

  @override
  Future<Map<String, dynamic>> preparePool(
    String assessmentId, {
    int? expectedRevision,
  }) async {
    calls.add('preparePool');
    if (failPool) throw StateError('RD_POOL_READ_FAILED');
    return {
      'confirmed_question_count': 3,
      'revision': expectedRevision,
      'blockers': ['RD_FRESH_EXECUTION_CONSENT_REQUIRED'],
      'ready_for_cloud_dispatch': false,
      'reuse_existing_results': executed,
      'outdated_result_count': executed ? 0 : 2,
    };
  }

  @override
  Future<Map<String, dynamic>> executionPreview(
    String assessmentId,
    int expectedRevision,
  ) async {
    calls.add('executionPreview');
    return {
      'manifest': {'provider': 'test-provider', 'model': 'test-model'},
      'manifest_sha256': 'a' * 64,
      'ready_for_consent': !executed,
      'blockers': executed ? ['RD_ADAPTIVE_RESULTS_ALREADY_CURRENT'] : [],
      'serialized_request_bytes': 4096,
    };
  }

  @override
  Future<Map<String, dynamic>> grantExecution(
    String assessmentId,
    int expectedRevision,
    String manifestSha256,
    String requestId,
  ) async {
    calls.add('grantExecution');
    return {'authorization_id': 'authorization-1', 'already_recorded': false};
  }

  @override
  Future<Map<String, dynamic>> execute(
    String assessmentId,
    String authorizationId,
  ) async {
    calls.add('execute');
    executed = true;
    return {'assessment_id': assessmentId};
  }

  @override
  Future<Map<String, dynamic>> executionResult(
    String assessmentId,
    String authorizationId,
  ) async {
    calls.add('executionResult');
    return {
      'transition_design': {'validation': 'VALID', 'design_digest': 'd' * 64},
      'persisted_candidate_ids': ['c1', 'c2'],
    };
  }

  @override
  Future<Map<String, dynamic>> candidates(String assessmentId) async {
    calls.add('candidates');
    return {
      'candidates': [
        {
          'id': rowC1,
          'candidate_id': 'cand-Q14-a',
          'status': 'CANDIDATE',
          'decision': 'PROPOSE',
          'question_id': 'Q14',
        },
        {
          'id': rowC2,
          'candidate_id': 'cand-Q15-a',
          'status': 'UNDER_REVIEW',
          'decision': 'PROPOSE',
          'question_id': 'Q15',
        },
        {
          'id': rowC3,
          'candidate_id': 'cand-Q16-a',
          'status': 'UNDER_REVIEW',
          'decision': 'ABSTAIN_NEEDS_REVIEW',
          'abstention_code': 'INDEPENDENT_QUESTION',
          'question_id': 'Q16',
        },
      ],
    };
  }

  @override
  Future<List<AdaptiveDesign>> designs(String assessmentId) async {
    calls.add('designs');
    if (failDesigns) throw StateError('DESIGN_READ_FAILED');
    return [
      AdaptiveDesign(
        designId: 'd1',
        kind: 'INDEPENDENT_QUESTION',
        applied: independentConfirmed,
        title: 'Independent question',
        objectives: const [],
        questions: const ['Q16'],
        rule: 'Independent',
        contribution: 'Evidence',
        limitation: 'No inference',
        testOnly: false,
        notAppliedReason: '',
        // The composer fills this key with the row UUID, not the label.
        provenance: {'candidate_id': rowC3, 'candidate_status': 'UNDER_REVIEW'},
      ),
    ];
  }

  @override
  Future<Map<String, dynamic>> poolPolicy(
    String assessmentId,
    int expectedRevision,
  ) async {
    calls.add('poolPolicy');
    return {
      'ready': poolReady,
      'blockers': poolReady
          ? []
          : [
              {
                'question_id': 'Q14',
                'reason': 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED',
                'available': 0,
              },
            ],
    };
  }

  @override
  Future<Map<String, dynamic>> executionContract(
    String assessmentId,
    int expectedRevision,
  ) async {
    calls.add('executionContract');
    if (failContract) throw StateError('RD_REVISION_STALE');
    return {
      'ready_set_policy_adopted': contractAdopted,
      'future_compilation_mode': 'LEGACY_TRAVERSAL/1',
      'publication_authorized': contractAdopted,
      'blockers': contractAdopted
          ? const <String>[]
          : ['AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED'],
    };
  }

  @override
  Future<Map<String, dynamic>> policyDraft(
    String assessmentId,
    int expectedRevision,
  ) async {
    calls.add('policyDraft');
    return {
      'question_count': 3,
      'requirement_count': 2,
      'manifest_digest': 'e' * 64,
      'policy': {'catalogue_id': 'CATALOGUE'},
      'terminal_policies': [],
    };
  }

  @override
  Future<Map<String, dynamic>> preparePolicy(
    String assessmentId,
    int expectedRevision,
    Map<String, dynamic> policy,
    List<dynamic> terminalPolicies,
    String receipt,
  ) async {
    calls.add('preparePolicy');
    return {'manifest_sha256': 'f' * 64};
  }

  @override
  Future<Map<String, dynamic>> adoptPolicy(
    String assessmentId,
    int expectedRevision,
    String manifestSha256,
    String receipt,
  ) async {
    calls.add('adoptPolicy');
    return {'adopted': true, 'event_id': 'event-1'};
  }

  @override
  Future<Map<String, dynamic>> reviewCandidate(
    String assessmentId,
    String candidateId,
    String receipt,
  ) async {
    calls.add('review:$candidateId');
    return {'status': 'UNDER_REVIEW'};
  }

  @override
  Future<Map<String, dynamic>> adoptCandidate(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  ) async {
    calls.add('adopt:$candidateId');
    return {'status': 'ADOPTED'};
  }

  @override
  Future<Map<String, dynamic>> confirmIndependent(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  ) async {
    calls.add('independent:$candidateId');
    return {'independent_confirmed': true};
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

(ProviderContainer, Stage4AdaptiveRoutingNotifier, _FakeRoutingPort) _setup({
  bool poolReady = false,
  bool failDesigns = false,
  bool independentConfirmed = false,
  bool contractAdopted = false,
  bool failContract = false,
}) {
  final port = _FakeRoutingPort()
    ..poolReady = poolReady
    ..failDesigns = failDesigns
    ..independentConfirmed = independentConfirmed
    ..contractAdopted = contractAdopted
    ..failContract = failContract;
  final container = ProviderContainer(
    overrides: [
      stage4AdaptiveRoutingPortsProvider.overrideWithValue(port),
    ],
  );
  addTearDown(container.dispose);
  container.listen(stage4AdaptiveRoutingProvider, (_, _) {});
  final notifier = container.read(stage4AdaptiveRoutingProvider.notifier);
  return (container, notifier, port);
}

void main() {
  group('Stage 4 Adaptive Routing preparation', () {
    test('bind reads each authoritative source and keeps the real blocker', () async {
      final (_, notifier, port) = _setup();

      await notifier.bind(args);

      expect(notifier.state.loading, isFalse);
      expect(notifier.state.poolInput, isNotNull);
      expect(notifier.state.executionPreview, isNotNull);
      expect(notifier.state.candidates, hasLength(3));
      expect(notifier.state.designs, hasLength(1));
      expect(notifier.state.executionContract, isNotNull);
      expect(
        notifier.state.blockers.map((b) => b['reason']),
        contains('RD_FRESH_EXECUTION_CONSENT_REQUIRED'),
      );
      expect(notifier.state.wholePoolReady, isFalse);
      expect(port.calls, contains('poolPolicy'));
    });

    test('one failed source does not erase a good contract read', () async {
      final (_, notifier, _) = _setup(failDesigns: true);

      await notifier.bind(args);

      expect(notifier.state.sourceErrors['designs'], contains('DESIGN_READ_FAILED'));
      expect(notifier.state.executionContract, isNotNull);
      expect(notifier.state.executionPreview, isNotNull);
    });

    test('execution-scope codes are never preparation or routing blockers',
        () async {
      final (_, notifier, _) = _setup();

      await notifier.bind(args);

      // The server does report this code on the execution disclosure.
      expect(
        notifier.state.executionBlockers.map((b) => b['reason']),
        contains('RD_FRESH_EXECUTION_CONSENT_REQUIRED'),
      );
      // It must not appear in either scope that decides completion.
      expect(
        notifier.state.preparationBlockers.map((b) => b['reason']),
        isNot(contains('RD_FRESH_EXECUTION_CONSENT_REQUIRED')),
      );
      expect(
        notifier.state.routingBlockers.map((b) => b['reason']),
        isNot(contains('RD_FRESH_EXECUTION_CONSENT_REQUIRED')),
      );
      // The union still carries everything, for the technical details view.
      expect(
        notifier.state.blockers.map((b) => b['reason']),
        contains('RD_FRESH_EXECUTION_CONSENT_REQUIRED'),
      );
    });

    test('routing blockers come only from the whole-pool policy', () async {
      final (_, notifier, _) = _setup(poolReady: true);

      await notifier.bind(args);

      expect(notifier.state.wholePoolReady, isTrue);
      expect(notifier.state.routingBlockers, isEmpty);
    });

    test('the two acceptance codes are classified as execution scope', () {
      expect(
        Stage4AdaptiveRoutingState.isExecutionScopeCode(
          'RD_FRESH_EXECUTION_CONSENT_REQUIRED',
        ),
        isTrue,
      );
      expect(
        Stage4AdaptiveRoutingState.isExecutionScopeCode(
          'RD_ADAPTIVE_RESULTS_ALREADY_CURRENT',
        ),
        isTrue,
      );
      expect(
        Stage4AdaptiveRoutingState.isExecutionScopeCode(
          'RD_CONFIRMED_POOL_EMPTY',
        ),
        isFalse,
      );
    });

    test('an explicit acknowledgement is required before consent is recorded',
        () async {
      final (_, notifier, port) = _setup();
      await notifier.bind(args);

      await notifier.grantConsent();

      expect(port.calls, isNot(contains('grantExecution')));
      expect(notifier.state.authorizationId, isNull);
      expect(notifier.state.actionFailed, isTrue);
    });

    test('consent and execution are separate; no cloud call precedes both acknowledgements', () async {
      final (_, notifier, port) = _setup();
      await notifier.bind(args);

      notifier.setConsentAcknowledged(true);
      await notifier.grantConsent();
      expect(notifier.state.authorizationId, 'authorization-1');
      expect(port.calls, isNot(contains('execute')));

      await notifier.executeCloudDesign();
      expect(port.calls, isNot(contains('execute')));

      notifier.setExecuteAcknowledged(true);
      await notifier.executeCloudDesign();
      expect(port.calls, contains('execute'));
      expect(port.calls, contains('executionResult'));
      expect(notifier.state.executionResult?['transition_design']['validation'], 'VALID');
    });

    test('review, rule adoption and independent confirmation call distinct routes', () async {
      final (_, notifier, port) = _setup();
      await notifier.bind(args);

      await notifier.reviewCandidate(rowC1);
      await notifier.adoptCandidate(rowC2);
      await notifier.confirmIndependentCandidate(rowC3);

      // The UUID reaches the port, never the logical label.
      expect(port.calls, contains('review:$rowC1'));
      expect(port.calls, contains('adopt:$rowC2'));
      expect(port.calls, contains('independent:$rowC3'));
      expect(
        stage4RoutingCandidateAction({'status': 'CANDIDATE'}),
        'review',
      );
      expect(
        stage4RoutingCandidateAction({
          'status': 'UNDER_REVIEW',
          'decision': 'PROPOSE',
        }),
        'adopt',
      );
      expect(
        stage4RoutingCandidateAction({
          'id': rowC3,
          'status': 'UNDER_REVIEW',
          'decision': 'ABSTAIN_NEEDS_REVIEW',
          'abstention_code': 'INDEPENDENT_QUESTION',
        }),
        'independent',
      );

      // A row with no primary key cannot be addressed by any lifecycle route,
      // so no control is offered and the logical label is never substituted.
      expect(
        stage4RoutingCandidateAction({
          'candidate_id': 'cand-Q16-a',
          'status': 'UNDER_REVIEW',
          'decision': 'ABSTAIN_NEEDS_REVIEW',
          'abstention_code': 'INDEPENDENT_QUESTION',
        }),
        '',
      );
    });

    test('the row UUID is the only identifier a lifecycle call accepts', () async {
      // `id` wins; the logical label is never read, even when both are present.
      expect(
        stage4CandidateRowId({'id': rowC1, 'candidate_id': 'cand-Q14-a'}),
        rowC1,
      );
      // No fallback: a label alone yields nothing addressable.
      expect(stage4CandidateRowId({'candidate_id': 'cand-Q14-a'}), '');
      expect(stage4CandidateRowId({'id': '  '}), '');
      expect(stage4CandidateRowId(const {}), '');

      // The same contract decides whether confirmation is still offered.
      final confirmed = {'id': rowC3, 'candidate_id': 'cand-Q16-a'};
      expect(
        stage4RoutingCandidateAction(
          {
            ...confirmed,
            'status': 'UNDER_REVIEW',
            'decision': 'ABSTAIN_NEEDS_REVIEW',
            'abstention_code': 'INDEPENDENT_QUESTION',
          },
          confirmedIndependent: {rowC3},
        ),
        '',
      );
      // A set keyed by the label must not match, which is the defect that was
      // fixed: the set is built from row UUIDs.
      expect(
        stage4RoutingCandidateAction(
          {
            ...confirmed,
            'status': 'UNDER_REVIEW',
            'decision': 'ABSTAIN_NEEDS_REVIEW',
            'abstention_code': 'INDEPENDENT_QUESTION',
          },
          confirmedIndependent: {'cand-Q16-a'},
        ),
        'independent',
      );
    });

    test('EGD-CS policy cannot be previewed until the whole pool is ready', () async {
      final (_, notifier, port) = _setup();
      await notifier.bind(args);

      await notifier.previewPolicy();

      expect(port.calls, isNot(contains('policyDraft')));
      expect(notifier.state.policyDraft, isNull);
      expect(notifier.state.actionFailed, isTrue);
    });

    test('policy preview, preparation and adoption require three separate owner acts', () async {
      final (_, notifier, port) = _setup(poolReady: true);
      await notifier.bind(args);

      await notifier.previewPolicy();
      expect(notifier.state.policyDraft, isNotNull);
      expect(port.calls, isNot(contains('preparePolicy')));

      await notifier.preparePolicy();
      expect(port.calls, isNot(contains('preparePolicy')));

      notifier.setPolicyAcknowledged(true);
      await notifier.preparePolicy();
      expect(port.calls, contains('preparePolicy'));
      expect(port.calls, isNot(contains('adoptPolicy')));

      expect(notifier.state.policyAcknowledged, isFalse);
      notifier.setPolicyAcknowledged(true);
      await notifier.adoptPolicy();
      expect(port.calls, contains('adoptPolicy'));
    });
  });

  group('Stage 4 Adaptive Routing button lifecycle', () {
    test('the server decides whether the pool already has valid results', () async {
      final (_, notifier, _) = _setup();

      await notifier.bind(args);

      // Read from `prepare()`'s own fields, never inferred from a design card.
      expect(notifier.state.reuseExistingResults, isFalse);
      expect(notifier.state.outdatedResultCount, 2);
    });

    test('a completed run spends its single-use consent and stops offering it', () async {
      final (_, notifier, port) = _setup();
      await notifier.bind(args);
      final previewsBefore =
          port.calls.where((c) => c == 'executionPreview').length;

      notifier.setConsentAcknowledged(true);
      await notifier.grantConsent();
      notifier.setExecuteAcknowledged(true);
      await notifier.executeCloudDesign();

      expect(port.calls, contains('execute'));
      // The dispatcher marks the call consumed before the socket, so this
      // authorization can never dispatch again. Keeping it in state would
      // re-offer a control whose only outcome is RD_CALL_ALREADY_CONSUMED.
      expect(notifier.state.authorizationId, isNull);
      // Behaviour 3: the results are retained for review and adoption.
      expect(notifier.state.executionResult, isNotNull);
      expect(notifier.state.candidates, isNotEmpty);
      // The disclosure is re-read, so the panel shows the server's verdict
      // rather than a stale "ready for consent".
      expect(
        port.calls.where((c) => c == 'executionPreview').length,
        greaterThan(previewsBefore),
      );
      expect(notifier.state.consentReady, isFalse);
      expect(
        notifier.state.consentBlockers,
        contains('RD_ADAPTIVE_RESULTS_ALREADY_CURRENT'),
      );
    });

    test('a confirmed independent question is not offered the same act twice', () async {
      final (_, notifier, _) = _setup(independentConfirmed: true);
      await notifier.bind(args);

      // Confirming independence writes an event and leaves the candidate at
      // UNDER_REVIEW, so the row stays in the queue. The applied verdict on the
      // design card is the only evidence that the act is done.
      expect(notifier.state.confirmedIndependentCandidates, contains(rowC3));
      final confirmed = notifier.state.candidates.firstWhere(
        (c) => c['id'] == rowC3,
      );
      expect(
        stage4RoutingCandidateAction(
          confirmed,
          confirmedIndependent: notifier.state.confirmedIndependentCandidates,
        ),
        '',
      );

      // Every other candidate keeps its control.
      final pending = notifier.state.candidates.firstWhere(
        (c) => c['id'] == rowC1,
      );
      expect(
        stage4RoutingCandidateAction(
          pending,
          confirmedIndependent: notifier.state.confirmedIndependentCandidates,
        ),
        'review',
      );
    });

    test('an unconfirmed independent question keeps its confirmation control', () async {
      final (_, notifier, _) = _setup();
      await notifier.bind(args);

      expect(notifier.state.confirmedIndependentCandidates, isEmpty);
      final row = notifier.state.candidates.firstWhere(
        (c) => c['id'] == rowC3,
      );
      expect(stage4RoutingCandidateAction(row), 'independent');
    });
  });

  group('Stage 4 execution-contract read health', () {
    test('an adopted contract is reported once the server confirms it', () async {
      final (_, notifier, _) = _setup(
        poolReady: true,
        contractAdopted: true,
      );
      await notifier.bind(args);

      expect(notifier.state.policyAdopted, isTrue);
      expect(notifier.state.sourceErrors['contract'], isNull);
    });

    test('a failed contract read drops the adoption verdict it cannot confirm', () async {
      final (_, notifier, port) = _setup(
        poolReady: true,
        contractAdopted: true,
      );
      await notifier.bind(args);
      expect(notifier.state.policyAdopted, isTrue);

      // The revision moved on, so the server now refuses the read. The previous
      // verdict is no longer authority for this revision and must not be shown
      // as a current adoption.
      port
        ..contractAdopted = false
        ..failContract = true;
      await notifier.refresh();

      expect(notifier.state.sourceErrors['contract'], isNotNull);
      expect(notifier.state.executionContract, isNull);
      expect(notifier.state.policyAdopted, isFalse);
      // The failure is attributable, not silent.
      expect(notifier.state.sourceErrors['contract'], contains('RD_REVISION_STALE'));
    });

    test('a failed pool read drops the readiness verdict it cannot confirm', () async {
      final (_, notifier, port) = _setup(poolReady: true);
      await notifier.bind(args);
      expect(notifier.state.poolInput, isNotNull);

      port.failPool = true;
      await notifier.refresh();

      expect(notifier.state.poolInput, isNull);
      expect(notifier.state.sourceErrors['pool'], isNotNull);
      // No cached count survives to be read as an empty or a ready pool.
      expect(notifier.state.poolInput?['confirmed_question_count'], isNull);
    });

    test('a later successful read clears the error and restores the verdict', () async {
      final (_, notifier, port) = _setup(
        poolReady: true,
        contractAdopted: true,
        failContract: true,
      );
      await notifier.bind(args);
      expect(notifier.state.policyAdopted, isFalse);

      port.failContract = false;
      await notifier.refresh();

      expect(notifier.state.sourceErrors['contract'], isNull);
      expect(notifier.state.policyAdopted, isTrue);
    });
  });
}
