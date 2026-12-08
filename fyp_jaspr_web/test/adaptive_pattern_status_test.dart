/// Authoritative P01–P05 pattern status derivation — regression tests.
///
/// Recorded-style payloads only; no provider call, no database. Each test
/// pins one acceptance requirement from the functional verification track:
///
/// 1. Independent questions are never counted as conditional rules.
/// 2. P02 (branch points) and P03 (exclusion gates) are evaluated separately.
/// 3. Prepared terminal policies are never reported as adopted.
/// 4. Stale (non-applied) rules are never reported as current.
/// 5. Unsupported or unevaluated patterns are reported honestly.
/// 6. Displayed statuses correspond to the structured transition evidence.
/// 7. Terminal adoption is read from the contract ledger, not a manifest.
library;

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/adaptive_pattern_status.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';

AdaptiveDesign _design({
  required String designId,
  String kind = 'ADDITIONAL',
  bool applied = true,
  bool testOnly = false,
  List<String> questions = const ['v7:q2'],
  Map<String, dynamic> provenance = const {},
}) {
  return AdaptiveDesign(
    designId: designId,
    kind: kind,
    applied: applied,
    title: designId,
    objectives: const [],
    questions: questions,
    rule: 'When the parent answer matches, the question is shown.',
    contribution: 'Evidence',
    limitation: 'None',
    testOnly: testOnly,
    notAppliedReason: applied ? '' : 'not current',
    provenance: provenance,
  );
}

/// An applied ADDITIONAL rule gated on Q1's first answer option.
Map<String, dynamic> _ruleProvenance({
  String parent = 'v7:q1',
  String code = 'DINE_IN',
  String target = 'v7:q2',
  String effect = 'ADMIT',
}) {
  return {
    'routing_effects': [
      {'question_id': target, 'effect': effect},
    ],
    'logical_operator': 'ALL',
    'conditions': [
      {
        'fact': 'Q_V7Q1_C0',
        'kind': 'ANSWER_OPTION',
        'question_id': parent,
        'option_index': 0,
        'code': code,
      },
    ],
  };
}

void main() {
  group('independent questions are never conditional rules', () {
    test('a confirmed independent question produces no P02/P03 evidence', () {
      final status = deriveAdaptivePatternStatus(
        designs: [
          _design(
            designId: 'independent',
            kind: 'INDEPENDENT_QUESTION',
            applied: true,
            questions: ['v7:q3'],
            provenance: {
              'conditions': <Map<String, dynamic>>[
                {
                  'fact': 'Q_V7Q1_C0',
                  'kind': 'ANSWER_OPTION',
                  'question_id': 'v7:q1',
                  'code': 'DINE_IN',
                },
              ],
              'routing_effects': [
                {'question_id': 'v7:q3', 'effect': 'ADMIT'},
              ],
            },
          ),
        ],
        executionContract: {'ready_set_policy_adopted': false},
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.appliedConditionalRules, isEmpty);
      expect(status.p02ConditionalBranching, 'No applied conditional rules');
      expect(status.p03SkipLogic, 'Not present in this design yet');
      expect(status.independentConfirmedCount, 1);
    });
  });

  group('P02 and P03 are evaluated separately', () {
    test('one exclusion gate yields P03 without a P02 branch point', () {
      final status = deriveAdaptivePatternStatus(
        designs: [
          _design(designId: 'r1', provenance: _ruleProvenance()),
        ],
        executionContract: const {},
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.appliedConditionalRules, hasLength(1));
      expect(status.p03SkipLogic, contains('1 question gate(s)'));
      expect(status.p02ConditionalBranching, contains('no answer-option branch point'));
      expect(status.branchPointParents, isEmpty);
    });

    test('two different answers gating different questions is a P02 branch point',
        () {
      final status = deriveAdaptivePatternStatus(
        designs: [
          _design(
              designId: 'r1',
              questions: ['v7:q2'],
              provenance: _ruleProvenance(code: 'DINE_IN')),
          _design(
              designId: 'r2',
              questions: ['v7:q3'],
              provenance: _ruleProvenance(code: 'TAKEAWAY', target: 'v7:q3')),
        ],
        executionContract: const {},
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.branchPointParents, ['v7:q1']);
      expect(status.p02ConditionalBranching,
          contains('1 answer-option branch point(s)'));
      expect(status.p03SkipLogic, contains('2 question gate(s)'));
    });
  });

  group('prepared is never adopted', () {
    test('a prepared SCREEN_OUT manifest is reported as prepared', () {
      final status = deriveAdaptivePatternStatus(
        designs: const [],
        executionContract: {'ready_set_policy_adopted': false},
        preparedPolicy: {
          'manifest': {
            'terminal_policies': [
              {'kind': 'SCREEN_OUT'},
            ],
          },
        },
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.p01ScreenOut, 'Prepared — not adopted');
      expect(status.adoptedScreenOut, isFalse);
    });

    test('adopted kinds come from the contract ledger, not the manifest', () {
      final status = deriveAdaptivePatternStatus(
        designs: const [],
        executionContract: {
          'ready_set_policy_adopted': true,
          'adopted_terminal_policy_kinds': ['NORMAL_COMPLETE'],
        },
        preparedPolicy: {
          'manifest': {
            'terminal_policies': [
              {'kind': 'SCREEN_OUT'},
              {'kind': 'EARLY_COMPLETE'},
            ],
          },
        },
        wholePoolReady: true,
        contractReadFailed: false,
      );

      expect(status.p01ScreenOut, 'Prepared — not adopted');
      expect(status.p04EarlyCompletion, 'Prepared — not adopted');
      expect(status.p05NormalCompletion,
          startsWith('Adopted policy — completes when all applicable'));
    });

    test('an adopted terminal kind is reported as adopted', () {
      final status = deriveAdaptivePatternStatus(
        designs: const [],
        executionContract: {
          'ready_set_policy_adopted': true,
          'adopted_terminal_policy_kinds': ['NORMAL_COMPLETE', 'SCREEN_OUT'],
          'adopted_stopping_policy_id': 'ALL_APPLICABLE_RESOLVED/1',
        },
        preparedPolicy: null,
        wholePoolReady: true,
        contractReadFailed: false,
      );

      expect(status.p01ScreenOut, 'Adopted terminal policy for this questionnaire');
      expect(status.adoptedScreenOut, isTrue);
    });
  });

  group('stale and unsupported patterns are honest', () {
    test('a stale rule (applied: false) is not reported as current', () {
      final status = deriveAdaptivePatternStatus(
        designs: [
          _design(designId: 'stale', applied: false, provenance: _ruleProvenance()),
        ],
        executionContract: const {},
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.appliedConditionalRules, isEmpty);
      expect(status.p03SkipLogic, 'Not present in this design yet');
    });

    test('test-only and fixed-core cards never produce pattern evidence', () {
      final status = deriveAdaptivePatternStatus(
        designs: [
          _design(designId: 'fixture', testOnly: true, provenance: _ruleProvenance()),
          _design(
              designId: 'fixed',
              kind: 'FIXED_CORE',
              provenance: _ruleProvenance()),
        ],
        executionContract: const {},
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.appliedConditionalRules, isEmpty);
      expect(status.p02ConditionalBranching, 'No applied conditional rules');
    });

    test('a failed contract read reports Not read, never not adopted', () {
      final status = deriveAdaptivePatternStatus(
        designs: const [],
        executionContract: null,
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: true,
      );

      expect(status.p01ScreenOut, 'Contract not read');
      expect(status.p04EarlyCompletion, 'Contract not read');
      expect(status.p05NormalCompletion, 'Contract not read');
    });

    test('an empty design list says no design was recorded', () {
      final status = deriveAdaptivePatternStatus(
        designs: const [],
        executionContract: const {},
        preparedPolicy: null,
        wholePoolReady: false,
        contractReadFailed: false,
      );

      expect(status.p02ConditionalBranching, 'No design recorded');
    });

    test('pool readiness alone does not claim completion authority', () {
      final status = deriveAdaptivePatternStatus(
        designs: const [],
        executionContract: {'ready_set_policy_adopted': false},
        preparedPolicy: null,
        wholePoolReady: true,
        contractReadFailed: false,
      );

      expect(status.p05NormalCompletion,
          'Pool fully dispositioned — execution policy not yet adopted');
    });
  });
}
