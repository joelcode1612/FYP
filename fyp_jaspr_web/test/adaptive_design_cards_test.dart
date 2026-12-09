/// The individual Adaptive Questionnaire Design cards must state the design, and
/// nothing that was not governed.
///
/// The fixtures are recorded server bodies, written by
/// ``backend/scripts/capture_routing_design_payloads.py`` after it re-runs the
/// CP-ARD-34 verification. They are not hand-written, so the card cannot agree
/// with a second opinion about the payload shape.
///
/// The failures this file exists for are the ones that read as a good report:
///
///   * a fixed-core card printing an internal gate token instead of a sentence;
///   * Q09 or Q10 presented as having a settled rule, when CUST03 lists both as
///     open decisions and only the unadopted policy supplies predicates for them;
///   * a TEST ONLY fixture, or a stale rule, shown as an applied design;
///   * a failed read rendered as "no design exists".
library;

import 'dart:convert';
import 'dart:io';

import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_design_cards.dart';

Map<String, dynamic> _recorded(String name) =>
    jsonDecode(
          File('test/fixtures/routing_design/$name.json').readAsStringSync(),
        )
        as Map<String, dynamic>;

List<AdaptiveDesign> _designsOf(String name) {
  final payload = _recorded(name)['designs'] as Map<String, dynamic>;
  return [
    for (final raw in (payload['designs'] as List?) ?? const [])
      if (raw is Map) AdaptiveDesign.fromJson(raw.cast<String, dynamic>()),
  ];
}

AdaptiveDesign _byQuestion(List<AdaptiveDesign> designs, String question) =>
    designs.firstWhere((d) => d.questions.contains(question));

void main() {
  group('designs parsed from recorded server payloads', () {
    test('a fresh assessment still has the thirteen fixed-core designs', () {
      final designs = _designsOf('empty');

      // "Empty" means no *additional* design. The governed fixed core is always
      // present, so an empty state that rendered nothing would be wrong.
      expect(designs.where((d) => d.isFixedCore).length, 13);
      expect(designs.where((d) => !d.isFixedCore), isEmpty);
    });

    test('every fixed-core design carries its six fields', () {
      for (final design in _designsOf('empty')) {
        expect(design.title, isNotEmpty, reason: '${design.designId} title');
        expect(design.questions, isNotEmpty, reason: '${design.designId} questions');
        expect(design.rule, isNotEmpty, reason: '${design.designId} rule');
        expect(design.contribution, isNotEmpty,
            reason: '${design.designId} contribution');
        expect(design.limitation, isNotEmpty,
            reason: '${design.designId} limitation');
      }
    });

    test('open routing decisions are stated, not resolved by the card', () {
      final designs = _designsOf('empty');
      for (final question in ['Q09', 'Q10']) {
        final design = _byQuestion(designs, question);
        expect(design.rule, startsWith('Not decided'),
            reason: '$question must not present a proposal as a rule');
      }
    });

    test('no internal gate token appears in a rendered rule', () {
      // The gate vocabulary is the one thing a report reader must never see.
      const tokens = [
        'Q01_ELIGIBLE',
        'OPEN_ROUTING_01',
        'OPEN_ROUTING_02',
        'Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO',
        'Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS',
        'Q01_SCREEN',
        'Q04_ANSWER',
        'CONCEPT_READY',
        'MENU_READY',
      ];
      for (final design in _designsOf('populated')) {
        for (final token in tokens) {
          expect(design.rule.contains(token), isFalse,
              reason: '${design.designId} rule leaked $token');
          expect(design.contribution.contains(token), isFalse,
              reason: '${design.designId} contribution leaked $token');
        }
      }
    });

    test('the adopted design is applied and the proposed ones are not', () {
      final designs = _designsOf('populated');
      final additional = designs.where((d) => !d.isFixedCore).toList();

      expect(additional, isNotEmpty);
      expect(additional.where((d) => d.applied).length, 1);
      expect(_byQuestion(additional, 'Q05').applied, isTrue);
      for (final question in ['Q06', 'Q08']) {
        expect(_byQuestion(additional, question).applied, isFalse,
            reason: '$question is proposed, not adopted');
      }
    });

    test('a TEST ONLY design is labelled and never applied', () {
      final designs = _designsOf('populated');
      final testOnly = designs.where((d) => d.testOnly).toList();

      expect(testOnly, hasLength(1));
      expect(testOnly.single.questions, contains('Q09'));
      expect(testOnly.single.applied, isFalse);
    });

    test('when the assessment moves, no additional design is applied', () {
      final designs = _designsOf('stale');
      final additional = designs.where((d) => !d.isFixedCore).toList();

      expect(additional, isNotEmpty);
      expect(additional.where((d) => d.applied), isEmpty);
      // The fixed core is unaffected by an assessment revision.
      expect(designs.where((d) => d.isFixedCore && !d.applied), isEmpty);
    });
  });

  group('the card renders', () {
    testComponents('the six labelled fields of one design', (tester) async {
      final design = _designsOf('populated').firstWhere(
        (d) => !d.isFixedCore && d.applied,
      );
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      // The title is field 1 and is the heading, not a labelled row.
      expect(find.text(design.title), findsOneComponent);
      for (final label in [
        'Related research objectives',
        'Related questionnaire questions',
        'Adaptive rule',
        'Research contribution',
        'Research limitation',
      ]) {
        expect(find.text(label), findsOneComponent, reason: 'missing $label');
      }
      expect(find.text('Adopted'), findsOneComponent);
    });

    testComponents('an independent question is confirmed, not "adopted"',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:independent-1',
        'kind': 'INDEPENDENT_QUESTION',
        'applied': true,
        'title': 'Independent question',
        'questions': ['Q12'],
        'rule': 'Ask independently; no answer-based condition or skip.',
        'contribution': 'Keeps the comparison unbiased.',
        'limitation': 'Sampling eligibility remains separate.',
        'test_only': false,
        'not_applied_reason': '',
        'provenance': {'candidate_status': 'ADOPTED'},
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Independence confirmed'), findsOneComponent);
      expect(find.text('Adopted'), findsNothing);
      expect(find.text('Confirmed independent questions'), findsOneComponent);
    });

    testComponents('rejection and supersession are read, never inferred',
        (tester) async {
      AdaptiveDesign proposed(String id, String status) =>
          AdaptiveDesign.fromJson({
            'design_id': 'candidate:$id',
            'kind': 'ADDITIONAL',
            'applied': false,
            'title': 'Design $id',
            'questions': ['Q06'],
            'rule': 'Show Q06 when Q05 is admitted.',
            'contribution': 'Keeps the gate explicit.',
            'limitation': 'Uncovered when the gate fails.',
            'test_only': false,
            'not_applied_reason': 'Proposed, not adopted',
            'provenance': {'candidate_status': status},
          });

      tester.pumpComponent(
        AdaptiveDesignCards(
          designs: [
            proposed('a', 'REJECTED'),
            proposed('b', 'SUPERSEDED'),
            proposed('c', 'CANDIDATE'),
          ],
        ),
      );

      // The two lifecycle facts are reported from the candidate record.
      expect(find.text('Rejected'), findsOneComponent);
      expect(find.text('Superseded'), findsOneComponent);
      // A plain unadopted candidate is "Proposed" — `applied == false` alone is
      // not evidence of a rejection or a supersession.
      expect(find.text('Proposed'), findsOneComponent);
      expect(find.text('Recorded but not in force'), findsOneComponent);
    });

    testComponents('an opened review says awaiting adoption, not adopted',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:review-1',
        'kind': 'ADDITIONAL',
        'applied': false,
        'title': 'Design under review',
        'questions': ['Q08'],
        'rule': 'Show Q08 when Q06 is admitted.',
        'contribution': 'Adds the post-trial measure.',
        'limitation': 'Uncovered when the gate fails.',
        'test_only': false,
        'not_applied_reason': 'Proposed, not adopted',
        'provenance': {'candidate_status': 'UNDER_REVIEW'},
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Awaiting adoption'), findsOneComponent);
      expect(find.text('Adopted'), findsNothing);
    });

    testComponents('a conditional follow-up names the option, not a fact token',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:conditional-1',
        'kind': 'ADDITIONAL',
        'applied': true,
        'title': 'Withhold the price question when the offer is rejected',
        'questions': ['v7:dep'],
        'rule': 'Show the price question only when the offer is accepted.',
        'contribution': 'Keeps the acceptability measure conditional.',
        'limitation': 'Uncovered when the offer is rejected.',
        'test_only': false,
        'not_applied_reason': '',
        'provenance': {
          'candidate_status': 'ADOPTED',
          'conditions': [
            {
              'fact': 'Q06_ANSWER',
              'kind': 'ANSWER_OPTION',
              'question_id': 'v7:src',
              'option_index': 2,
              'code': 'C2',
            },
          ],
          'routing_effects': [
            {'question_id': 'v7:dep', 'effect': 'WITHHOLD'},
          ],
        },
        'question_details': [
          {
            'question_id': 'v7:src',
            'wording': 'How would you describe the price?',
            'options': [
              {'code': 'C1', 'label': 'Good value'},
              {'code': 'C2', 'label': 'Too expensive'},
            ],
          },
          {
            'question_id': 'v7:dep',
            'wording': 'Would you order it at RM 18.90?',
            'options': [
              {'code': 'C1', 'label': 'Yes'},
            ],
          },
        ],
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      // The option label and the source question's wording, not `C2` or
      // `Q06_ANSWER`. The wording appears twice on purpose: once as its own
      // "Question wording" row and once inside the trigger sentence.
      expect(find.textContaining('Too expensive'), findsOneComponent);
      expect(find.textContaining('How would you describe the price?'),
          findsNComponents(2));
      expect(find.textContaining('Withheld when'), findsOneComponent);
      expect(find.textContaining('Q06_ANSWER'), findsNothing);
      expect(find.text('Conditional follow-up'), findsOneComponent);
    });

    testComponents('a card with no resolved condition claims none',
        (tester) async {
      final design = _designsOf('populated').firstWhere(
        (d) => d.provenance['conditions'] is! List,
      );
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Conditional follow-up'), findsNothing);
    });

    testComponents('a trigger resolves its label from another card\'s question',
        (tester) async {
      // The gating question usually belongs to a different design, so its
      // options are not on the dependent card. Resolution must look across the
      // whole payload, which is the only place the label exists.
      final dependent = AdaptiveDesign.fromJson({
        'design_id': 'candidate:dependent',
        'kind': 'ADDITIONAL',
        'applied': true,
        'title': 'Price question',
        'questions': ['v7:dep'],
        'rule': 'Show the price question when the offer is accepted.',
        'contribution': 'Conditional acceptability.',
        'limitation': 'Uncovered when rejected.',
        'test_only': false,
        'not_applied_reason': '',
        'provenance': {
          'candidate_status': 'ADOPTED',
          'conditions': [
            {
              'fact': 'Q06_ANSWER',
              'kind': 'ANSWER_OPTION',
              'question_id': 'v7:other',
              'option_index': 0,
              'code': 'ACCEPT',
            },
          ],
          'routing_effects': [
            {'question_id': 'v7:dep', 'effect': 'ADMIT'},
          ],
        },
        'question_details': [
          {'question_id': 'v7:dep', 'wording': 'Would you order it?', 'options': []},
        ],
      });
      final source = AdaptiveDesign.fromJson({
        'design_id': 'fixed-core:v7:other',
        'kind': 'FIXED_CORE',
        'applied': true,
        'title': 'Offer question',
        'questions': ['v7:other'],
        'rule': 'Always asked.',
        'contribution': 'Establishes the offer.',
        'limitation': 'None.',
        'test_only': false,
        'not_applied_reason': '',
        'question_details': [
          {
            'question_id': 'v7:other',
            'wording': 'Do you accept this offer?',
            'options': [
              {'code': 'ACCEPT', 'label': 'Yes, I accept'},
              {'code': 'REJECT', 'label': 'No'},
            ],
          },
        ],
      });

      tester.pumpComponent(
        AdaptiveDesignCards(designs: [dependent, source]),
      );

      expect(find.textContaining('Yes, I accept'), findsOneComponent);
      // Twice on purpose: the source card's own wording row, and the trigger
      // sentence on the dependent card.
      expect(find.textContaining('Do you accept this offer?'),
          findsNComponents(2));
      expect(find.textContaining('Asked when'), findsOneComponent);
      // Never the raw code or the fact token as the option text.
      expect(find.textContaining('label not recorded'), findsNothing);
      expect(find.textContaining('Q06_ANSWER'), findsNothing);
    });

    testComponents('an unlabelled option says so instead of inventing a label',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:unlabelled',
        'kind': 'ADDITIONAL',
        'applied': true,
        'title': 'Unlabelled trigger',
        'questions': ['v7:dep'],
        'rule': 'Withhold when the code matches.',
        'contribution': 'Keeps the gate explicit.',
        'limitation': 'Uncovered otherwise.',
        'test_only': false,
        'not_applied_reason': '',
        'provenance': {
          'candidate_status': 'ADOPTED',
          'conditions': [
            {
              'fact': 'Q06_ANSWER',
              'kind': 'ANSWER_OPTION',
              'question_id': 'v7:dep',
              'code': 'C2',
            },
          ],
          'routing_effects': [
            {'question_id': 'v7:dep', 'effect': 'WITHHOLD'},
          ],
        },
        'question_details': [
          {'question_id': 'v7:dep', 'wording': 'Wording here', 'options': []},
        ],
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.textContaining('option C2 (label not recorded)'),
          findsOneComponent);
    });

    testComponents('the fixed core and the fixtures are their own categories',
        (tester) async {
      tester.pumpComponent(AdaptiveDesignCards(designs: _designsOf('populated')));

      expect(find.text('Governed fixed core'), findsOneComponent);
      expect(find.text('Test-only designs'), findsOneComponent);
      // Collapsed by default: these two categories are the only <details>
      // elements, and neither is passed an `open` attribute.
      expect(find.tag('details'), findsNComponents(2));
    });

    testComponents('a TEST ONLY design says so and is not called applied',
        (tester) async {
      final design = _designsOf('populated').firstWhere((d) => d.testOnly);
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Test only'), findsOneComponent);
      expect(find.text('Applied'), findsNothing);
      expect(find.textContaining('not a scientific adoption'), findsOneComponent);
    });

    testComponents('a stale design shows why it is not applied', (tester) async {
      final design = _designsOf('stale').firstWhere((d) => !d.isFixedCore);
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Applied'), findsNothing);
      expect(find.textContaining('no longer current'), findsOneComponent);
    });

    // The recorded `stale` payload is a server response, not a synthetic one:
    // every additional design in it carries `candidate_status: 'ADOPTED'` with
    // `applied: false`, because the assessment moved after adoption. Calling
    // that "Proposed" would describe a record that was never adopted, and
    // would contradict the reason printed directly below the label.
    testComponents('an adopted design the assessment moved past is outdated',
        (tester) async {
      final design = _designsOf('stale').firstWhere(
        (d) => !d.isFixedCore && !d.testOnly,
      );
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Outdated'), findsOneComponent);
      expect(find.text('Proposed'), findsNothing);
      expect(find.text('Adopted'), findsNothing);
    });

    testComponents('an explicit STALE transition reads as outdated',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:stale',
        'kind': 'ADDITIONAL',
        'applied': false,
        'title': 'Stale rule',
        'questions': ['v7:q'],
        'rule': 'Withhold when the code matches.',
        'contribution': 'Keeps the gate explicit.',
        'limitation': 'Uncovered otherwise.',
        'test_only': false,
        'not_applied_reason': 'The assessment has changed since adoption.',
        'provenance': {'candidate_status': 'STALE'},
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Outdated'), findsOneComponent);
    });

    // `confirm_independent` writes an event and deliberately leaves the
    // candidate at UNDER_REVIEW. Reading the status switch before the
    // independent branch therefore labelled a *confirmed* question "Awaiting
    // adoption" — telling the owner to perform an act already recorded.
    testComponents('a confirmed independent question is not awaiting adoption',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:confirmed',
        'kind': 'INDEPENDENT_QUESTION',
        'applied': true,
        'title': 'Independent question',
        'questions': ['v7:q'],
        'rule': 'Ask independently; no answer-based condition or skip.',
        'contribution': 'Asked of every respondent.',
        'limitation': 'Sampling eligibility remains separate.',
        'test_only': false,
        'not_applied_reason': '',
        'provenance': {
          'candidate_status': 'UNDER_REVIEW',
          'candidate_id': 'c-confirmed',
        },
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Independence confirmed'), findsOneComponent);
      expect(find.text('Awaiting adoption'), findsNothing);
    });

    // An *unconfirmed* independent question genuinely awaits the owner's
    // confirmation — the card's own control is "Adopt independent question" —
    // so UNDER_REVIEW is the correct reading here. The defect was the confirmed
    // case above, not this one.
    testComponents('an unconfirmed independent question awaits adoption',
        (tester) async {
      final design = AdaptiveDesign.fromJson({
        'design_id': 'candidate:proposed',
        'kind': 'INDEPENDENT_QUESTION',
        'applied': false,
        'title': 'Independent question',
        'questions': ['v7:q'],
        'rule': 'Ask independently; no answer-based condition or skip.',
        'contribution': 'Asked of every respondent.',
        'limitation': 'Sampling eligibility remains separate.',
        'test_only': false,
        'not_applied_reason': 'Awaiting owner confirmation of independence.',
        'provenance': {
          'candidate_status': 'UNDER_REVIEW',
          'candidate_id': 'c-proposed',
        },
      });
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('Awaiting adoption'), findsOneComponent);
      expect(find.text('Independence confirmed'), findsNothing);
    });

    testComponents('the fixed core is rendered as in force', (tester) async {
      final design = _designsOf('empty').first;
      tester.pumpComponent(AdaptiveDesignCards(designs: [design]));

      expect(find.text('In force'), findsOneComponent);
      expect(find.text('Related research objectives'), findsOneComponent);
    });

    testComponents('no design at all says so instead of drawing a blank',
        (tester) async {
      tester.pumpComponent(const AdaptiveDesignCards(designs: []));

      expect(find.text('No adaptive design is recorded'), findsOneComponent);
      expect(find.textContaining('Nothing is illustrated here'), findsOneComponent);
    });

    testComponents('a failed read shows the reason, never an empty list',
        (tester) async {
      tester.pumpComponent(
        const AdaptiveDesignCards(
          designs: [],
          note: 'Adaptive design could not be read: RD_DESIGN_UNAVAILABLE',
        ),
      );

      expect(find.text('Adaptive design could not be read'), findsOneComponent);
      expect(find.textContaining('RD_DESIGN_UNAVAILABLE'), findsOneComponent);
      expect(find.text('No adaptive design is recorded'), findsNothing);
    });
  });
}
