import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/research_objective_card.dart';

import 'fixtures/bdj_objective_fixtures.dart';

/// The owner's research intention is recorded once per assessment. Showing it
/// inside an objective card is only honest if the card says whether *this*
/// objective cites any of it.
///
/// The live record that motivated these tests: the foot-traffic objective
/// (`3bb74170`) has an empty `source_refs`, and the card still printed the
/// owner's coffee-price expectation directly beneath it. The expectation was
/// real and the objective was real; the relationship between them was invented
/// by adjacency.
///
/// The scope below is never inferred here. It comes from the server, which
/// reads `source_refs` — a recorded citation — rather than guessing that two
/// sentences look related.

/// One intention row in the shape `objective_review.owner_intention` emits.
Map<String, dynamic> _row(
  String label,
  String value,
  String scope, {
  bool emphasis = false,
}) => {
  'label': label,
  'value': value,
  'scope': scope,
  'emphasis': emphasis,
};

/// A review payload for one proposal.
///
/// `rows` is passed through untouched so a test can state exactly which scope
/// the server reported. Every other block is the recorded shape, kept minimal
/// because it is not what these tests are about.
Map<String, dynamic> _review({
  required List<Map<String, dynamic>> rows,
  String scope = 'ASSESSMENT_LEVEL_ONLY',
  List<String> citedItems = const [],
  String? note,
}) => {
  'objective': {
    'objective_id': 'proposal:3bb74170-0000-4000-8000-000000000000',
    'objective_kind': 'ADDITIONAL_ASSESSMENT_OBJECTIVE',
    'descriptive_label': null,
    'mandatory': false,
  },
  'mandatory_objective': null,
  'declarations': <Map<String, dynamic>>[],
  'owner_intention': {
    'recorded': true,
    'declaration_count': 5,
    'scope': scope,
    'cited_items': citedItems,
    'assessment_level_items': const [
      'M2V2-09',
      'M2V2-10',
      'M2V2-11',
      'M2V2-18',
      'M2V2-19',
    ],
    'investigation_topics': const [],
    'primary_topic': null,
    'position': null,
    'hypothesis': null,
    'hypothesis_status': null,
    'business_stage': null,
    'rows': rows,
    // The server owns this sentence: it is the only side that can read
    // `source_refs`, so it is the only side that can say whether the objective
    // cites any of this. Default is the uncited wording, verbatim from
    // `objective_review.owner_intention`.
    'note': note ??
        'These are your own recorded declarations, recorded once for the whole '
            'assessment. This objective cites none of them, so they are '
            'background rather than evidence for it. Your expectation is not a '
            'customer answer, and the question is not written to confirm it.',
  },
  'measurement': {
    'basis': 'NOT_YET_PROPOSED',
    'approved_specification': false,
    'construct': null,
    'response_format': null,
    'specification_id': null,
    'statement':
        'This objective is not bound to a fixed research construct, and no '
        'measurement specification has been approved, so the measurement '
        'approach is still to be proposed.',
  },
  'expected_evidence': {
    'available': false,
    'statement':
        'No expected evidence can be stated until a measurement approach is '
        'proposed for this objective.',
  },
  'limitations': {
    'recorded': null,
    'statement':
        'Answers record what a respondent says at one point in time. They are '
        'not observed purchase behaviour and do not establish demand on their '
        'own.',
    'is_recorded': false,
    'duplicates_justification': false,
  },
};

/// The exploratory proposal from the recorded fixture, with [review] attached.
///
/// It is used because its `source_refs` is genuinely empty, which is the state
/// this whole distinction exists to handle.
BdjObjectiveProposal _proposal(Map<String, dynamic> review) {
  final base = Map<String, dynamic>.from(
    (evaluationPayload()['proposals'] as List)[2] as Map,
  );
  base['review'] = review;
  return BdjObjectiveProposal.fromJson(base);
}

void main() {
  group('owner intention scope', () {
    test('an objective that cites nothing leaves every line assessment-level', () {
      final intention = BdjOwnerIntention.fromJson(
        _review(
          rows: [
            _row('Most important to investigate', 'Price acceptability', 'ASSESSMENT_LEVEL'),
            _row('Your recorded expectation', 'Office workers will pay RM9.50',
                'ASSESSMENT_LEVEL',
                emphasis: true),
          ],
        )['owner_intention'] as Map<String, dynamic>,
      );

      expect(intention.scope, 'ASSESSMENT_LEVEL_ONLY');
      expect(intention.citedItems, isEmpty);
      expect(intention.hasObjectiveSpecific, isFalse);
      expect(intention.objectiveSpecificRows, isEmpty);
      expect(intention.assessmentLevelRows, hasLength(2));
    });

    test('only the cited declarations become objective-specific', () {
      final intention = BdjOwnerIntention.fromJson(
        _review(
          scope: 'OBJECTIVE_SPECIFIC',
          citedItems: const ['M2V2-18'],
          rows: [
            _row('Most important to investigate', 'Price acceptability', 'ASSESSMENT_LEVEL'),
            _row('Your recorded expectation', 'Office workers will pay RM9.50',
                'OBJECTIVE_SPECIFIC',
                emphasis: true),
          ],
        )['owner_intention'] as Map<String, dynamic>,
      );

      expect(intention.scope, 'OBJECTIVE_SPECIFIC');
      expect(intention.citedItems, ['M2V2-18']);
      expect(intention.objectiveSpecificRows, hasLength(1));
      expect(intention.objectiveSpecificRows.single.label, 'Your recorded expectation');
      expect(intention.assessmentLevelRows, hasLength(1));
      expect(intention.assessmentLevelRows.single.label, 'Most important to investigate');
    });

    test('a payload without rows is never promoted to objective-specific', () {
      // Written before scoping existed. Nothing in it records a citation, so
      // every derived line has to be background rather than evidence.
      final intention = BdjOwnerIntention.fromJson({
        'recorded': true,
        'declaration_count': 3,
        'investigation_topics': [
          {'code': 'PRICE_ACCEPTABILITY', 'label': 'Price acceptability'},
        ],
        'hypothesis': 'Office workers will pay RM9.50',
        'note': 'These are your own recorded declarations.',
      });

      expect(intention.rows, hasLength(2));
      expect(intention.hasObjectiveSpecific, isFalse);
      expect(intention.scope, 'ASSESSMENT_LEVEL_ONLY');
      expect(intention.assessmentLevelRows, hasLength(2));
      expect(intention.assessmentLevelRows.last.emphasis, isTrue);
    });
  });

  group('the card states the relationship it can prove', () {
    testComponents('an uncited objective shows background, not support', (
      tester,
    ) async {
      tester.pumpComponent(
        ResearchObjectiveCard(
          proposal: _proposal(
            _review(
              rows: [
                _row('Your recorded expectation', 'Office workers will pay RM9.50',
                    'ASSESSMENT_LEVEL',
                    emphasis: true),
              ],
            ),
          ),
        ),
      );
      await tester.pump();

      expect(find.text('Your recorded research intention'), findsOneComponent);
      // No objective-specific group exists, so the heading for it must not
      // appear — that heading is a claim about a citation.
      expect(find.textContaining('Cited by this objective'), findsNothing);
      // The statement is the server's, and it appears exactly once. The client
      // used to print a second, shorter caption saying the same thing.
      expect(
        find.textContaining('This objective cites none of them'),
        findsOneComponent,
      );
      // The owner's own words are still shown. The card does not hide the
      // record; it labels what the record is.
      expect(find.text('Office workers will pay RM9.50'), findsOneComponent);
    });

    testComponents('the relationship is stated once, not twice', (tester) async {
      // The card printed the server's `note` *and* a client caption that said
      // the same thing in fewer words. Two paragraphs for one fact is the
      // duplication the brief's §9 asks to remove, and the client's copy was
      // the less accurate of the two.
      tester.pumpComponent(
        ResearchObjectiveCard(
          proposal: _proposal(
            _review(
              rows: [
                _row('Your recorded expectation', 'Office workers will pay RM9.50',
                    'ASSESSMENT_LEVEL',
                    emphasis: true),
              ],
            ),
          ),
        ),
      );
      await tester.pump();

      expect(
        find.textContaining('recorded once for the whole assessment'),
        findsOneComponent,
      );
    });

    testComponents('a cited objective separates its declarations from background', (
      tester,
    ) async {
      tester.pumpComponent(
        ResearchObjectiveCard(
          proposal: _proposal(
            _review(
              scope: 'OBJECTIVE_SPECIFIC',
              citedItems: const ['M2V2-18'],
              note:
                  'These are your own recorded declarations. The items this '
                  'objective cites are marked as such; everything else was '
                  'recorded once for the whole assessment and is background, '
                  'not evidence for this objective.',
              rows: [
                _row('Your recorded expectation', 'Office workers will pay RM9.50',
                    'OBJECTIVE_SPECIFIC',
                    emphasis: true),
                _row('Your position', 'I have a preferred choice', 'ASSESSMENT_LEVEL'),
              ],
            ),
          ),
        ),
      );
      await tester.pump();

      expect(find.textContaining('Cited by this objective'), findsOneComponent);
      expect(find.text('Assessment-level context'), findsOneComponent);
      // The "cites none of them" wording would contradict a citation that
      // exists, so the server's cited-case sentence is what appears — once.
      expect(find.textContaining('cites none of them'), findsNothing);
      expect(
        find.textContaining('The items this objective cites are marked as such'),
        findsOneComponent,
      );
    });
  });

  group('one source is stated once', () {
    testComponents('a readable record does not repeat the cited item key', (
      tester,
    ) async {
      // The fixture's exploratory proposal has no source_refs, so a cited
      // declaration is added here. With the declarations block populated, the
      // "Supporting answer" row would only repeat the same key without its
      // value.
      final review = _review(
        rows: [
          _row('Your position', 'I have a preferred choice', 'OBJECTIVE_SPECIFIC'),
        ],
        scope: 'OBJECTIVE_SPECIFIC',
        citedItems: const ['M2V2-11'],
      );
      review['declarations'] = [
        {
          'item_key': 'M2V2-11',
          'question': 'What is your position on the concept?',
          'answer_state': 'ANSWERED',
          'value_text': 'I have a preferred choice but want customer feedback',
        },
      ];

      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[0] as Map,
      );
      base['review'] = review;

      tester.pumpComponent(
        ResearchObjectiveCard(proposal: BdjObjectiveProposal.fromJson(base)),
      );
      await tester.pump();

      expect(find.text('Supporting business declarations'), findsOneComponent);
      expect(
        find.text('I have a preferred choice but want customer feedback'),
        findsOneComponent,
      );
      // The value is on the page once, and the key is not restated as a
      // separate "Supporting answer" finding.
      expect(find.text('Supporting answer'), findsNothing);
    });

    testComponents('an unreadable record still names the source', (tester) async {
      // No `review` at all: the declarations block cannot cover the citation,
      // so the fallback row is the only thing that can.
      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[0] as Map,
      );
      base.remove('review');

      tester.pumpComponent(
        ResearchObjectiveCard(proposal: BdjObjectiveProposal.fromJson(base)),
      );
      await tester.pump();

      expect(find.text('Supporting answer'), findsOneComponent);
      expect(find.text('The answer to M2V1-01.'), findsOneComponent);
    });

    testComponents('a source recorded without an item is not called uncited', (
      tester,
    ) async {
      // Two approved proposals in the live data record a source whose item key
      // is absent. Reporting those as "no declaration is cited" while a second
      // row reported the unnamed source made the card contradict itself.
      final review = _review(rows: const []);
      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[0] as Map,
      );
      base['review'] = review;
      base['source_refs'] = [
        {'item_key': null, 'answer_revision_id': null},
      ];

      tester.pumpComponent(
        ResearchObjectiveCard(proposal: BdjObjectiveProposal.fromJson(base)),
      );
      await tester.pump();

      expect(
        find.textContaining('the declaration it names could not be read'),
        findsOneComponent,
      );
      expect(find.text('No declaration is cited for this objective.'), findsNothing);
      // The statement lives in one row, not two.
      expect(find.text('Supporting answer'), findsNothing);
    });
  });

  group('the measurement badge names the record it rests on', () {
    Future<void> pumpWithBasis(ComponentTester tester, Map<String, dynamic> basis) async {
      final review = _review(rows: const []);
      review['measurement'] = {
        'basis': '',
        'approved_specification': false,
        'construct': null,
        'response_format': null,
        'specification_id': null,
        'specification_status': null,
        'statement': 'Statement from the server.',
        ...basis,
      };
      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[2] as Map,
      );
      base['review'] = review;
      tester.pumpComponent(
        ResearchObjectiveCard(proposal: BdjObjectiveProposal.fromJson(base)),
      );
      await tester.pump();
    }

    testComponents('no proposal yet does not read as a proposal', (tester) async {
      await pumpWithBasis(tester, {'basis': 'NOT_YET_PROPOSED'});
      expect(find.text('Not yet proposed'), findsOneComponent);
      expect(find.text('Proposed, not approved'), findsNothing);
    });

    testComponents('a real proposal reads as proposed, not approved', (tester) async {
      await pumpWithBasis(tester, {'basis': 'PROPOSED_NOT_APPROVED'});
      expect(find.text('Proposed, not approved'), findsOneComponent);
      expect(find.text('Not yet proposed'), findsNothing);
    });

    testComponents('a drafted specification is not hidden as a proposal', (
      tester,
    ) async {
      await pumpWithBasis(tester, {
        'basis': 'SPECIFICATION_NOT_APPROVED',
        'specification_id': 'm-1',
        'specification_status': 'DRAFT',
      });
      expect(find.text('Specification not approved'), findsOneComponent);
      expect(find.text('Proposed, not approved'), findsNothing);
    });

    testComponents('a refused objective reads as not applicable', (tester) async {
      await pumpWithBasis(tester, {'basis': 'NOT_APPLICABLE_CUSTOMER_RESEARCH'});
      expect(find.text('Not applicable'), findsOneComponent);
      expect(find.text('Not yet proposed'), findsNothing);
      expect(find.text('Proposed, not approved'), findsNothing);
    });

    testComponents('an approved specification is the only success state', (
      tester,
    ) async {
      await pumpWithBasis(tester, {
        'basis': 'APPROVED_SPECIFICATION',
        'approved_specification': true,
        'specification_id': 'm-2',
        'specification_status': 'APPROVED',
      });
      expect(find.text('Approved specification'), findsOneComponent);
    });

    testComponents('an unknown basis falls back to the least claim', (tester) async {
      // A basis the client does not know must never be shown as approved.
      await pumpWithBasis(tester, {'basis': 'SOMETHING_NEW'});
      expect(find.text('Not yet proposed'), findsOneComponent);
      expect(find.text('Approved specification'), findsNothing);
    });

    testComponents('a legacy payload without a basis does not claim a proposal', (
      tester,
    ) async {
      // The regression DD-151 fixed at the server, reintroduced at the client:
      // an empty `basis` used to fall through to "Proposed, not approved" on the
      // strength of `approved_specification == false` alone. That is the absence
      // of an approval being read as the presence of a proposal.
      await pumpWithBasis(tester, {'basis': ''});
      expect(find.text('Not yet proposed'), findsOneComponent);
      expect(find.text('Proposed, not approved'), findsNothing);
    });

    testComponents('a legacy payload with a fixed construct may say proposed', (
      tester,
    ) async {
      // A construct is a real preliminary measurement, so this claim rests on a
      // record rather than on a missing one.
      await pumpWithBasis(tester, {
        'basis': '',
        'construct': 'Stated likelihood of a first visit',
      });
      expect(find.text('Proposed, not approved'), findsOneComponent);
      expect(find.text('Not yet proposed'), findsNothing);
    });
  });

  group('a refusal is explained once, in the owner’s terms', () {
    testComponents('the server sentence is not printed beside the explanation', (
      tester,
    ) async {
      // The server's `pending_requirement` for a refusal carries internal codes
      // (`disposition …`, `text resolution …`) and, before the fix, claimed a
      // customer survey could not answer the objective. Printing it alongside
      // the mapped explanation said the same thing twice, once in jargon.
      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[1] as Map,
      );
      base['review'] = _review(rows: const []);

      tester.pumpComponent(
        ResearchObjectiveCard(
          proposal: BdjObjectiveProposal.fromJson(base),
          decision: BdjObjectiveDecision.fromJson(
            decisionPayload(
              decision: 'APPROVED',
              admissionState: 'NOT_ADMISSIBLE',
              admissionReason:
                  'ADMISSION_NOT_RESEARCH_SUITABLE_NO_VERIFIED_BUSINESS_ANCHOR',
              pendingRequirement:
                  'The candidate policy refuses this gap (text resolution '
                  'NOT_CUSTOMER_RESEARCH_SUITABLE). No objective admission is '
                  'available.',
            ),
          ),
        ),
      );
      await tester.pump();

      expect(find.text('Not admitted for research'), findsOneComponent);
      expect(
        find.textContaining('not tied to anything you have recorded'),
        findsOneComponent,
      );
      // Exactly one explanation: the mapped one. The server's coded sentence
      // does not appear as well.
      expect(find.textContaining('candidate policy refuses this gap'), findsNothing);
    });

    testComponents('a held objective still shows what is outstanding', (
      tester,
    ) async {
      // HELD has no mapped explanation, and its server sentence is the
      // actionable requirement rather than a restatement — so it must survive.
      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[1] as Map,
      );
      base['review'] = _review(rows: const []);

      tester.pumpComponent(
        ResearchObjectiveCard(
          proposal: BdjObjectiveProposal.fromJson(base),
          decision: BdjObjectiveDecision.fromJson(
            decisionPayload(
              decision: 'APPROVED',
              admissionState: 'HELD',
              admissionReason: 'M2_UNCERTAINTY_LINK_REQUIRED',
              pendingRequirement: 'An admission decision is required.',
            ),
          ),
        ),
      );
      await tester.pump();

      expect(find.textContaining('An admission decision is required'), findsOneComponent);
    });
  });

  group('the heading states the kind, not the decision', () {
    // The live defect these tests exist for: the subtitle under an additional
    // objective read "An additional objective you approved" for *every*
    // additional objective, because it was keyed on `isAdditional` alone and
    // never looked at `review_state`. Candidate `495044db` therefore carried
    // that sentence directly beside a badge reading "Awaiting your decision",
    // and rejected `d4c7a097` / `6a08f389` carried it beside "Rejected by
    // you". Two fields on one card contradicted each other, and the one
    // claiming an approval was the one the record did not support.
    //
    // The card is allowed to say what the objective *is* — additional to the
    // mandatory set — in any state. It is not allowed to say what the owner
    // *decided* anywhere except the badge that reads the decision.
    BdjObjectiveProposal inState(String state) {
      final base = Map<String, dynamic>.from(
        (evaluationPayload()['proposals'] as List)[2] as Map,
      );
      base['review'] = _review(rows: const []);
      base['review_state'] = state;
      return BdjObjectiveProposal.fromJson(base);
    }

    testComponents('a candidate objective is not described as approved', (
      tester,
    ) async {
      tester.pumpComponent(ResearchObjectiveCard(proposal: inState('CANDIDATE')));
      await tester.pump();

      expect(find.text('Awaiting your decision'), findsOneComponent);
      expect(find.textContaining('you approved'), findsNothing);
      expect(
        find.text('Additional to the mandatory research objectives'),
        findsOneComponent,
      );
    });

    testComponents('a rejected objective is not described as approved', (
      tester,
    ) async {
      tester.pumpComponent(ResearchObjectiveCard(proposal: inState('REJECTED')));
      await tester.pump();

      expect(find.text('Rejected by you'), findsOneComponent);
      expect(find.textContaining('you approved'), findsNothing);
      expect(
        find.text('Additional to the mandatory research objectives'),
        findsOneComponent,
      );
    });

    testComponents('an approved objective says so once, in the badge', (
      tester,
    ) async {
      tester.pumpComponent(ResearchObjectiveCard(proposal: inState('APPROVED')));
      await tester.pump();

      expect(find.text('Approved by you'), findsOneComponent);
      // The subtitle repeats nothing about the decision.
      expect(find.textContaining('you approved'), findsNothing);
    });
  });
}
