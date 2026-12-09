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

import 'package:jaspr_riverpod/jaspr_riverpod.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_adaptive_routing_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_adaptive_routing_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart';

final _args = Stage4DevelopmentArgs(
  assessmentId: 'm2-panel-assessment',
  expectedRevision: 7,
  contextId: 'context-7',
  confirmationId: 'confirmation-7',
);

class _PanelPort implements Stage4AdaptiveRoutingPort {
  _PanelPort({
    this.readyForConsent = true,
    this.consentBlockers = const [],
    this.reuseExistingResults = false,
    this.outdatedResultCount = 0,
  });

  final bool readyForConsent;
  final List<String> consentBlockers;
  final bool reuseExistingResults;
  final int outdatedResultCount;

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
  Future<List<AdaptiveDesign>> designs(String assessmentId) async => const [];

  @override
  Future<Map<String, dynamic>> candidates(String assessmentId) async => {
    'candidates': const [],
  };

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
      expect(find.text('Adaptive patterns (P01–P05)'), findsOneComponent);
      expect(find.text('Review exact evidence catalogue'), findsOneComponent);
      expect(find.text('1. Prepare the confirmed pool'), findsNothing);
    });

    testComponents('each mount states its own purpose', (tester) async {
      await _mount(tester, section: Stage4RoutingSection.design);
      expect(
        find.textContaining('then review and adopt each routing disposition'),
        findsOneComponent,
      );
      expect(find.textContaining('check Stage 5 readiness'), findsNothing);
    });

    testComponents('the policy mount states the policy purpose', (tester) async {
      await _mount(tester, section: Stage4RoutingSection.policy);
      expect(
        find.textContaining('check Stage 5 readiness'),
        findsOneComponent,
      );
      expect(
        find.textContaining('then review and adopt each routing disposition'),
        findsNothing,
      );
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
      expect(
        find.textContaining('another generation is not offered'),
        findsOneComponent,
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
}
