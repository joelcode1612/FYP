/// Stage 4 — the Adaptive Routing panel's two dashboard mounts.
///
/// The panel renders Section 2 (design generation and review) and Section 3
/// (the EGD-CS execution policy) from the same provider state; only the
/// presentation split differs. That split was decided by comparing the wrong
/// value — the DOM builder function instead of the `routingSection` field — so
/// Section 3 never rendered at all and the section description never matched
/// its section. Neither fault was visible without mounting the panel.
///
/// Nothing here reaches the network: every port is a recorded payload.
library;

import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_adaptive_routing_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_section_status.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_adaptive_routing_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart';

final _args = Stage4DevelopmentArgs(
  assessmentId: 'm2-panel-assessment',
  expectedRevision: 7,
  contextId: 'context-7',
  confirmationId: 'confirmation-7',
);

/// Row UUIDs — the identifier every lifecycle route is typed for. The payloads
/// below also carry a logical `candidate_id` that is deliberately not a UUID,
/// which is what the real API returns and what the review queue used to send.
const _rowReview = '3f2a6c1e-0b7d-4f5a-9c8e-1d2b3a4c5d6e';
const _rowAdopt = '7b1e4d2f-5c3a-4e6b-8f9d-2a3b4c5d6e7f';
const _rowIndependent = '9d4c2b1a-6e5f-4a3b-8c7d-3e2f1a0b9c8d';

/// One row per lifecycle action, each with both identifiers.
const _lifecycleRows = [
  {
    'id': _rowReview,
    'candidate_id': 'cand-Q14-a',
    'status': 'CANDIDATE',
    'decision': 'PROPOSE',
    'semantic_state': 'NEW',
    'question_id': 'Q14',
  },
  {
    'id': _rowAdopt,
    'candidate_id': 'cand-Q15-a',
    'status': 'UNDER_REVIEW',
    'decision': 'PROPOSE',
    'semantic_state': 'REVIEWED',
    'question_id': 'Q15',
  },
  {
    'id': _rowIndependent,
    'candidate_id': 'cand-Q16-a',
    'status': 'UNDER_REVIEW',
    'decision': 'ABSTAIN_NEEDS_REVIEW',
    'abstention_code': 'INDEPENDENT_QUESTION',
    'semantic_state': 'REVIEWED',
    'question_id': 'Q16',
  },
];

class _PanelPort implements Stage4AdaptiveRoutingPort {
  _PanelPort({
    this.readyForConsent = true,
    this.consentBlockers = const [],
    this.reuseExistingResults = false,
    this.outdatedResultCount = 0,
    this.candidateRows = const [],
    this.designsPayload = const [],
  });

  final bool readyForConsent;
  final List<String> consentBlockers;
  final bool reuseExistingResults;
  final int outdatedResultCount;

  /// Rows returned by `GET …/candidates`, shaped like the real payload: a
  /// non-UUID logical `candidate_id` **and** the row UUID under `id`.
  final List<Map<String, dynamic>> candidateRows;

  /// Cards returned by `GET …/designs`.
  final List<AdaptiveDesign> designsPayload;

  /// Every lifecycle call the panel made, as `route:id`.
  final dispatched = <String>[];

  @override
  Future<Map<String, dynamic>> preparePool(
    String assessmentId, {
    int? expectedRevision,
  }) async => {
    'confirmed_question_count': 3,
    'revision': expectedRevision,
    'blockers': ['RD_FRESH_EXECUTION_CONSENT_REQUIRED'],
    'ready_for_cloud_dispatch': false,
    'reuse_existing_results': reuseExistingResults,
    'outdated_result_count': outdatedResultCount,
  };

  @override
  Future<Map<String, dynamic>> executionPreview(
    String assessmentId,
    int expectedRevision,
  ) async => {
    'manifest': {'provider': 'test-provider', 'model': 'test-model'},
    'manifest_sha256': 'a' * 64,
    'ready_for_consent': readyForConsent,
    'blockers': consentBlockers,
    'serialized_request_bytes': 4096,
  };

  @override
  Future<List<AdaptiveDesign>> designs(String assessmentId) async =>
      designsPayload;

  @override
  Future<Map<String, dynamic>> candidates(String assessmentId) async => {
    'candidates': candidateRows,
  };

  @override
  Future<Map<String, dynamic>> reviewCandidate(
    String assessmentId,
    String candidateId,
    String receipt,
  ) async {
    dispatched.add('review:$candidateId');
    return {'status': 'UNDER_REVIEW'};
  }

  @override
  Future<Map<String, dynamic>> adoptCandidate(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  ) async {
    dispatched.add('adopt:$candidateId');
    return {'status': 'ADOPTED'};
  }

  @override
  Future<Map<String, dynamic>> confirmIndependent(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  ) async {
    dispatched.add('independent:$candidateId');
    return {'independent_confirmed': true};
  }

  @override
  Future<Map<String, dynamic>> poolPolicy(
    String assessmentId,
    int expectedRevision,
  ) async => {'ready': false, 'blockers': const []};

  @override
  Future<Map<String, dynamic>> executionContract(
    String assessmentId,
    int expectedRevision,
  ) async => {
    'ready_set_policy_adopted': false,
    'publication_authorized': false,
    'blockers': const [],
  };

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Future<void> _mount(
  ComponentTester tester, {
  required Stage4RoutingSection section,
  _PanelPort? port,
  Stage4SectionIndicator? indicator,
}) async {
  final container = ProviderContainer(
    overrides: [
      stage4AdaptiveRoutingPortsProvider.overrideWithValue(port ?? _PanelPort()),
    ],
  );
  addTearDown(container.dispose);
  tester.pumpComponent(
    UncontrolledProviderScope(
      container: container,
      child: Stage4AdaptiveRoutingPanel(
        args: _args,
        questionsConfirmed: true,
        routingSection: section,
        indicator: indicator,
      ),
    ),
  );
  // The panel binds on first build and then reads six sources.
  for (var i = 0; i < 6; i++) {
    await tester.pump();
  }
}

void main() {
  group('the panel renders the section it was asked for', () {
    testComponents('the design mount renders Section 2 and not Section 3',
        (tester) async {
      await _mount(tester, section: Stage4RoutingSection.design);

      expect(find.text('1. Prepare the confirmed pool'),
          findsOneComponent);
      // Section 3 is a different mount; it must not appear here.
      expect(find.text('Adaptive patterns (P01–P05)'), findsNothing);
      expect(find.text('Review exact evidence catalogue'), findsNothing);
    });

    testComponents('the policy mount renders Section 3, the EGD-CS policy',
        (tester) async {
      await _mount(tester, section: Stage4RoutingSection.policy);

      // The regression: `section == Stage4RoutingSection.policy` compared the
      // DOM builder function and was always false, so this whole section was
      // unreachable and the owner could never prepare or adopt the policy.
      // The approved reference states the patterns as rows rather than under a
      // "Adaptive patterns" heading, so the row itself is the proof of mount.
      expect(find.text('P01 — Screen-out'), findsOneComponent);
      expect(find.text('Review exact evidence catalogue'), findsOneComponent);
      expect(find.text('1. Prepare the confirmed pool'), findsNothing);
    });

    testComponents('each mount states its own purpose', (tester) async {
      await _mount(tester, section: Stage4RoutingSection.design);
      expect(
        find.text('Section 2 — Adaptive design generation and review'),
        findsOneComponent,
      );
      expect(find.text('Adaptive Routing design'), findsOneComponent);
      expect(find.text('Section 3 — EGD-CS execution policy'), findsNothing);
    });

    testComponents('the policy mount states the policy purpose', (tester) async {
      await _mount(tester, section: Stage4RoutingSection.policy);
      expect(
        find.text('Section 3 — EGD-CS execution policy'),
        findsOneComponent,
      );
      expect(
        find.text('Execution policy and Stage 5 readiness'),
        findsOneComponent,
      );
      expect(find.text('Section 2 — Adaptive design generation and review'),
          findsNothing);
    });
  });

  group('the panel states why generation is not offered', () {
    testComponents('a current pool is reported as needing no regeneration',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        port: _PanelPort(reuseExistingResults: true),
      );

      expect(
        find.text('Existing routing results are current'),
        findsOneComponent,
      );
      // CP-F03: the copy now names the operation that is still available
      // rather than the one that is not, and the consent control is gone
      // entirely instead of sitting there disabled.
      expect(
        find.textContaining('No additional generation is required'),
        findsOneComponent,
      );
      expect(
        find.text('No execution consent is required'),
        findsOneComponent,
      );
      expect(
        find.text('Record execution consent'),
        findsNothing,
      );
    });

    testComponents('earlier results are marked outdated, never silently kept',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        port: _PanelPort(outdatedResultCount: 2),
      );

      expect(
        find.text('Earlier routing results are outdated'),
        findsOneComponent,
      );
      expect(find.textContaining('2 recorded results belong'), findsOneComponent);
      expect(find.textContaining('not authority for this revision'),
          findsOneComponent);
    });

    testComponents('a refused consent explains the server code it received',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        port: _PanelPort(
          readyForConsent: false,
          consentBlockers: const ['RD_ADAPTIVE_RESULTS_ALREADY_CURRENT'],
        ),
      );

      // A disabled control with no stated reason is a dead end; the catalogue
      // turns the code into the owner's own next step.
      expect(find.text('Consent is not available yet'), findsOneComponent);
      expect(
        find.text('Valid routing results already exist for this pool'),
        findsOneComponent,
      );
    });

    testComponents('an in-flight call is explained, not just refused',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        port: _PanelPort(
          readyForConsent: false,
          consentBlockers: const ['RD_ADAPTIVE_EXECUTION_IN_PROGRESS'],
        ),
      );

      expect(
        find.text('An Adaptive Routing call is already in progress'),
        findsOneComponent,
      );
    });

    testComponents('a ready disclosure shows no refusal explanation',
        (tester) async {
      await _mount(tester, section: Stage4RoutingSection.design);

      expect(find.text('Consent is not available yet'), findsNothing);
      expect(find.text('Record execution consent'), findsOneComponent);
    });

    testComponents('a refusal with no named code invents no reason',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        port: _PanelPort(readyForConsent: false),
      );

      expect(find.text('Consent is not available yet'), findsOneComponent);
      expect(find.textContaining('named no reason'), findsOneComponent);
      // No catalogue entry may be claimed for a code the server did not send.
      expect(find.text('Valid routing results already exist for this pool'),
          findsNothing);
    });
  });

  // The collapsed summary and the expanded panel must never disagree about the
  // same pool, so the badge is not re-derived here — it prints the indicator it
  // was handed, which is the one the header above it shows.
  group('the expanded badge repeats the section status', () {
    testComponents('a completed section shows Completed, not a fallback',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        indicator: const Stage4SectionIndicator(Stage4SectionStatus.completed),
      );

      expect(find.text('Completed'), findsOneComponent);
      expect(find.text('Preparation required'), findsNothing);
      expect(find.text('Pool routing complete'), findsNothing);
    });

    testComponents('a waiting section shows its real state, not Preparation required',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.design,
        indicator: Stage4SectionIndicator(
          Stage4SectionStatus.waiting,
          text: 'Waiting — routing dispositions',
        ),
      );

      expect(find.text('Waiting — routing dispositions'), findsOneComponent);
      // The old three-way fallback claimed "Preparation required" regardless of
      // what the backend said; it must be gone.
      expect(find.text('Preparation required'), findsNothing);
    });

    testComponents('a failed section says Failed rather than looking merely unready',
        (tester) async {
      await _mount(
        tester,
        section: Stage4RoutingSection.policy,
        indicator: Stage4SectionIndicator(
          Stage4SectionStatus.failed,
          text: 'Failed — execution policy could not be read',
        ),
      );

      expect(
        find.text('Failed — execution policy could not be read'),
        findsOneComponent,
      );
      expect(find.text('Completed'), findsNothing);
    });

    testComponents('no indicator states no completion claim', (tester) async {
      await _mount(tester, section: Stage4RoutingSection.design);

      expect(find.text('Completed'), findsNothing);
      expect(find.text('Preparation required'), findsNothing);
    });
  });

  // FIX-01. The endpoints are typed `candidate_id: UUID` and resolve the row by
  // primary key, so a logical label is refused as malformed. These payloads
  // carry both identifiers, which is the shape that exposed the defect.
  group('each lifecycle control addresses the row UUID', () {
    testComponents('review, adoption and independence all dispatch the UUID',
        (tester) async {
      final port = _PanelPort(candidateRows: _lifecycleRows);
      await _mount(tester, section: Stage4RoutingSection.design, port: port);

      // The owner reads the logical label; the UUID is not shown as a name.
      expect(find.text('cand-Q14-a'), findsOneComponent);
      expect(find.text('cand-Q15-a'), findsOneComponent);
      expect(find.text('cand-Q16-a'), findsOneComponent);
      expect(find.text(_rowReview), findsNothing);

      await tester.click(
        find.byKey(ValueKey('s4d-ar-action-$_rowReview')),
      );
      for (var i = 0; i < 8; i++) {
        await tester.pump();
      }
      await tester.click(
        find.byKey(ValueKey('s4d-ar-action-$_rowAdopt')),
      );
      for (var i = 0; i < 8; i++) {
        await tester.pump();
      }
      await tester.click(
        find.byKey(ValueKey('s4d-ar-action-$_rowIndependent')),
      );
      for (var i = 0; i < 8; i++) {
        await tester.pump();
      }

      expect(port.dispatched, contains('review:$_rowReview'));
      expect(port.dispatched, contains('adopt:$_rowAdopt'));
      expect(port.dispatched, contains('independent:$_rowIndependent'));

      // No label was ever sent, and no call was dropped or duplicated.
      expect(port.dispatched, hasLength(3));
      for (final call in port.dispatched) {
        expect(call, isNot(contains('cand-')));
      }
    });

    testComponents('a row without a primary key offers no control',
        (tester) async {
      // Only the logical label is present. There is nothing addressable, and a
      // fallback would only produce a request the server must refuse.
      final port = _PanelPort(
        candidateRows: const [
          {
            'candidate_id': 'cand-Q14-a',
            'status': 'CANDIDATE',
            'decision': 'PROPOSE',
            'question_id': 'Q14',
          },
        ],
      );
      await _mount(tester, section: Stage4RoutingSection.design, port: port);

      expect(find.text('Open for review'), findsNothing);
      expect(find.text('cand-Q14-a'), findsOneComponent);
    });

    testComponents('a confirmed independent question stops offering confirmation',
        (tester) async {
      // The design card records the confirmation against the row UUID, so the
      // review queue must recognise the act as done — the candidate row itself
      // stays UNDER_REVIEW for ever because confirmation writes an event.
      final port = _PanelPort(
        candidateRows: [_lifecycleRows[2]],
        designsPayload: const [
          AdaptiveDesign(
            designId: 'd1',
            kind: 'INDEPENDENT_QUESTION',
            applied: true,
            title: 'Independent question',
            objectives: [],
            questions: ['Q16'],
            rule: 'Ask independently; no answer-based condition or skip.',
            contribution: 'Asked of every respondent.',
            limitation: 'Sampling eligibility remains separate.',
            testOnly: false,
            notAppliedReason: '',
            provenance: {
              'candidate_id': _rowIndependent,
              'candidate_status': 'UNDER_REVIEW',
            },
          ),
        ],
      );
      await _mount(tester, section: Stage4RoutingSection.design, port: port);

      expect(find.text('Confirm independent question'), findsNothing);
      expect(find.text('Independence confirmed'), findsOneComponent);
    });
  });
}
