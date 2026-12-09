import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/adaptive_pattern_status.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_pattern_rows.dart';

/// A design card carrying one conditional rule.
AdaptiveDesign _design({
  required String id,
  required String target,
  required String parent,
  required String code,
  String effect = 'ADMIT',
  bool applied = true,
  String kind = 'ADDITIONAL',
}) => AdaptiveDesign(
  designId: id,
  kind: kind,
  applied: applied,
  title: id,
  objectives: const [],
  questions: [target],
  rule: 'IF $parent CONTAINS $code',
  contribution: '',
  limitation: '',
  testOnly: false,
  notAppliedReason: '',
  provenance: {
    'conditions': [
      {
        'fact': 'Q_${parent}_C1',
        'kind': 'ANSWER_OPTION',
        'question_id': parent,
        'option_index': 0,
        'code': code,
      },
    ],
    'routing_effects': [
      {'question_id': target, 'effect': effect},
    ],
  },
);

AdaptivePatternStatus _derive({
  List<AdaptiveDesign> designs = const [],
  Map<String, dynamic>? contract,
  Map<String, dynamic>? prepared,
  bool wholePoolReady = false,
  bool contractReadFailed = false,
}) => deriveAdaptivePatternStatus(
  designs: designs,
  executionContract: contract,
  preparedPolicy: prepared,
  wholePoolReady: wholePoolReady,
  contractReadFailed: contractReadFailed,
);

Finder _withClass(String name) => find.byComponentPredicate(
  (component) =>
      component is DomComponent &&
      (component.classes ?? '').split(' ').contains(name),
  description: 'component with class "$name"',
);

void main() {
  group('TC-01 execution contract unavailable', () {
    final status = _derive(contractReadFailed: true);
    test('terminal patterns are unavailable, never adopted or applied', () {
      expect(status.p01ScreenOut.state, AdaptivePatternState.unavailable);
      expect(status.p04EarlyCompletion.state, AdaptivePatternState.unavailable);
      expect(status.p05NormalCompletion.state, AdaptivePatternState.unavailable);
      for (final view in [
        status.p01ScreenOut,
        status.p02ConditionalBranching,
        status.p03SkipLogic,
        status.p04EarlyCompletion,
        status.p05NormalCompletion,
      ]) {
        expect(
          adaptivePatternTone(view.state),
          isNot(AdaptivePatternTone.done),
          reason: '${view.state.name} must not be painted as done',
        );
      }
    });

    testComponents('no row is rendered as done', (tester) async {
      tester.pumpComponent(AdaptivePatternStatusRows(status: status));
      expect(_withClass('is-done'), findsNothing);
      expect(_withClass('is-warn'), findsNComponents(3));
    });
  });

  group('TC-02 no adaptive design recorded', () {
    final status = _derive(contract: const {'ready_set_policy_adopted': false});
    test('neutral states', () {
      expect(status.p02ConditionalBranching.state, AdaptivePatternState.notPresent);
      expect(status.p02ConditionalBranching.description, 'No design recorded');
      expect(status.p03SkipLogic.state, AdaptivePatternState.notPresent);
      expect(status.p01ScreenOut.state, AdaptivePatternState.notPresent);
    });
    testComponents('rendered muted', (tester) async {
      tester.pumpComponent(AdaptivePatternStatusRows(status: status));
      expect(_withClass('is-done'), findsNothing);
      expect(_withClass('is-warn'), findsNothing);
    });
  });

  group('TC-03 prepared policy is never adopted', () {
    final status = _derive(
      prepared: const {
        'manifest': {
          'terminal_policies': [
            {'kind': 'SCREEN_OUT'},
          ],
        },
      },
    );
    test('P01 is prepared, not adopted', () {
      expect(status.p01ScreenOut.state, AdaptivePatternState.prepared);
      expect(status.p01ScreenOut.description, 'Prepared — not adopted');
      expect(adaptivePatternTone(status.p01ScreenOut.state),
          AdaptivePatternTone.attention);
    });
  });

  group('TC-04 screen-out adopted', () {
    final status = _derive(
      contract: const {
        'ready_set_policy_adopted': true,
        'adopted_terminal_policy_kinds': ['NORMAL_COMPLETE', 'SCREEN_OUT'],
        'adopted_stopping_policy_id': 'ALL_APPLICABLE_RESOLVED/1',
      },
    );
    test('P01 adopted, P04 not part of the policy', () {
      expect(status.p01ScreenOut.state, AdaptivePatternState.adopted);
      expect(status.p04EarlyCompletion.state, AdaptivePatternState.notConfigured);
      expect(adaptivePatternTone(status.p01ScreenOut.state),
          AdaptivePatternTone.done);
      expect(adaptivePatternTone(status.p04EarlyCompletion.state),
          AdaptivePatternTone.muted);
    });
  });

  group('TC-05 conditional branching', () {
    final status = _derive(
      designs: [
        _design(id: 'd1', target: 'v7:child1', parent: 'v7:parent', code: 'A'),
        _design(id: 'd2', target: 'v7:child2', parent: 'v7:parent', code: 'B'),
      ],
    );
    test('one parent gating two different questions is a branch point', () {
      expect(status.p02ConditionalBranching.state, AdaptivePatternState.applied);
      expect(status.branchPointParents, ['v7:parent']);
      expect(status.p02ConditionalBranching.description,
          contains('1 branch point(s)'));
    });
  });

  group('TC-06 skip logic', () {
    final status = _derive(
      designs: [
        _design(id: 'd1', target: 'v7:child1', parent: 'v7:parent', code: 'A'),
      ],
    );
    test('ADMIT rules are counted as exclusion gates', () {
      expect(status.p03SkipLogic.state, AdaptivePatternState.applied);
      expect(status.p03SkipLogic.description, contains('1 question gate(s)'));
      expect(status.appliedConditionalRules.single.effect, RoutingEffect.admit);
      expect(status.appliedConditionalRules.single.isExclusionGate, isTrue);
    });
  });

  group('TC-07 early completion adopted', () {
    final status = _derive(
      contract: const {
        'ready_set_policy_adopted': true,
        'adopted_terminal_policy_kinds': ['NORMAL_COMPLETE', 'EARLY_COMPLETE'],
      },
    );
    test('P04 reflects adoption', () {
      expect(status.p04EarlyCompletion.state, AdaptivePatternState.adopted);
      expect(adaptivePatternTone(status.p04EarlyCompletion.state),
          AdaptivePatternTone.done);
    });
  });

  group('TC-08 normal completion adopted', () {
    final status = _derive(
      contract: const {
        'ready_set_policy_adopted': true,
        'adopted_terminal_policy_kinds': ['NORMAL_COMPLETE'],
        'adopted_stopping_policy_id': 'ALL_APPLICABLE_RESOLVED/1',
      },
      wholePoolReady: true,
    );
    test('P05 reflects adoption and names the stopping policy', () {
      expect(status.p05NormalCompletion.state, AdaptivePatternState.adopted);
      expect(status.p05NormalCompletion.description,
          contains('ALL_APPLICABLE_RESOLVED/1'));
    });
  });

  group('TC-09 display wording is not load-bearing', () {
    test('tone depends on state only', () {
      const renamed = AdaptivePatternStateView(
        AdaptivePatternState.adopted,
        'Vollständig übernommen — ein völlig anderer Satz',
      );
      expect(adaptivePatternTone(renamed.state), AdaptivePatternTone.done);
      expect(
        adaptivePatternRowClass(renamed.state),
        adaptivePatternRowClass(AdaptivePatternState.adopted),
      );
    });

    testComponents('rewording keeps the rendered class', (tester) async {
      final status = _submit(AdaptivePatternState.adopted);
      tester.pumpComponent(AdaptivePatternStatusRows(status: status));
      expect(_withClass('is-done'), findsNComponents(1));
    });
  });

  group('TC-10 unknown semantic state', () {
    test('never defaults to done', () {
      expect(adaptivePatternTone(AdaptivePatternState.unknown),
          AdaptivePatternTone.attention);
      expect(adaptivePatternRowClass(AdaptivePatternState.unknown), 'is-warn');
    });

    test('a rule with no readable effect yields unknown, not applied', () {
      final design = AdaptiveDesign(
        designId: 'd1',
        kind: 'ADDITIONAL',
        applied: true,
        title: 'd1',
        objectives: const [],
        questions: const ['v7:child1'],
        rule: '',
        contribution: '',
        limitation: '',
        testOnly: false,
        notAppliedReason: '',
        provenance: const {
          'conditions': [
            {
              'fact': 'Q_x_C1',
              'kind': 'ANSWER_OPTION',
              'question_id': 'v7:parent',
              'code': 'A',
            },
          ],
        },
      );
      final status = _derive(designs: [design]);
      expect(status.p03SkipLogic.state, AdaptivePatternState.unknown);
      expect(status.p03SkipLogic.description, contains('none stored'));
      expect(adaptivePatternTone(status.p03SkipLogic.state),
          isNot(AdaptivePatternTone.done));
    });
  });

  group('TC-11 / TC-12 / TC-13 routing effect semantics', () {
    test('TC-11 ADMIT is the only exclusion gate', () {
      expect(routingEffectOf('ADMIT'), RoutingEffect.admit);
      final status = _derive(
        designs: [
          _design(id: 'd1', target: 'v7:c1', parent: 'v7:p', code: 'A'),
        ],
      );
      expect(status.p03SkipLogic.state, AdaptivePatternState.applied);
    });

    test('TC-12 WITHHOLD is not classified under ADMIT', () {
      final status = _derive(
        designs: [
          _design(
            id: 'd1',
            target: 'v7:c1',
            parent: 'v7:p',
            code: 'A',
            effect: 'WITHHOLD',
          ),
        ],
      );
      expect(status.appliedConditionalRules.single.effect, RoutingEffect.withhold);
      expect(status.appliedConditionalRules.single.isExclusionGate, isFalse);
      expect(status.p03SkipLogic.state, AdaptivePatternState.unknown);
      expect(status.p03SkipLogic.description, contains('inverse of an exclusion gate'));
      expect(adaptivePatternTone(status.p03SkipLogic.state),
          isNot(AdaptivePatternTone.done));
    });

    test('TC-13 a mixed set counts only the admission gates', () {
      final status = _derive(
        designs: [
          _design(id: 'd1', target: 'v7:c1', parent: 'v7:p', code: 'A'),
          _design(
            id: 'd2',
            target: 'v7:c2',
            parent: 'v7:p',
            code: 'B',
            effect: 'WITHHOLD',
          ),
        ],
      );
      expect(status.p03SkipLogic.state, AdaptivePatternState.applied);
      expect(status.p03SkipLogic.description, contains('1 question gate(s)'));
      expect(status.p03SkipLogic.description, contains('1 withholding rule(s) not counted'));
    });

    test('an unrecognised effect is reported verbatim, never absorbed', () {
      final status = _derive(
        designs: [
          _design(
            id: 'd1',
            target: 'v7:c1',
            parent: 'v7:p',
            code: 'A',
            effect: 'DEFER',
          ),
        ],
      );
      expect(status.appliedConditionalRules.single.effect, RoutingEffect.unknown);
      expect(status.p03SkipLogic.state, AdaptivePatternState.unknown);
      expect(status.p03SkipLogic.description, contains('DEFER'));
    });
  });

  group('TC-21 preserved prototype integrity', () {
    const preserved = {
      'adaptive_assessment_panels.dart':
          'ba9e46718e5c2c45edbedd47635247a01667f9876ef385e15000c2180d7a986d',
      'customer_questionnaire_step5.dart.reference':
          'd4aabf7f43f335dd9b083bcb7dcfd4c6c60e22abf7068fcd81ffe5f562cb3ca6',
      'stage4_adaptive_routing_panel.dart':
          '04cc22f6d183f39ebf168ecd84436b8eec61fb4dc64f0be71769d672c40ad3cf',
      'stage_four_question_development.dart.reference':
          'aa75d848a2e12c4667f561d70d6afe2ab088097bfc746b2087883fdcc479d094',
    };
    final root = Directory('../backend/reports/adaptive_backend_integration_20261208/'
        'reference_preservation/fyp_jaspr_web/lib/features/assessment/'
        'presentation/components');
    for (final entry in preserved.entries) {
      test('${entry.key} is byte-for-byte unchanged', () {
        final file = File('${root.path}/${entry.key}');
        if (!file.existsSync()) {
          markTestSkipped('snapshot not present in this checkout');
          return;
        }
        expect(sha256.convert(file.readAsBytesSync()).toString(), entry.value);
      });
    }
  });
}

/// Builds a status whose only row is an adopted P01, so a rewording test can
/// assert the class without depending on any text.
AdaptivePatternStatus _submit(AdaptivePatternState state) => AdaptivePatternStatus(
  p01ScreenOut: AdaptivePatternStateView(state, 'arbitrary wording'),
  p02ConditionalBranching: const AdaptivePatternStateView(
    AdaptivePatternState.notPresent,
    'No design recorded',
  ),
  p03SkipLogic: const AdaptivePatternStateView(
    AdaptivePatternState.notPresent,
    'Not present in this design yet',
  ),
  p04EarlyCompletion: const AdaptivePatternStateView(
    AdaptivePatternState.notPresent,
    'Not present in this design yet',
  ),
  p05NormalCompletion: const AdaptivePatternStateView(
    AdaptivePatternState.notPresent,
    'Not present in this design yet',
  ),
  appliedConditionalRules: const [],
  branchPointParents: const [],
  independentConfirmedCount: 0,
  adoptedTerminalKinds: const [],
);
