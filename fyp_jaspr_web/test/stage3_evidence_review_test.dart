import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart' show M2Draft;
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage3_evidence_review.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/research_objective_selection_page.dart';

// Synthetic source envelopes for tests only; never mounted by the application.
M2Draft draft({String version = 'M2V2-20261122-1'}) => M2Draft.fromJson({
  'assessment': {
    'id': 'm2-owned',
    'instrument_id': 'instrument',
    'revision': 7,
  },
  'instrument': {'id': 'instrument', 'version_tag': version},
  'items': [
    {
      'id': 'item',
      'instrument_id': 'instrument',
      'item_key': 'M2V2-06',
      'option_labels': {'AFFORDABILITY': 'Affordable pricing'},
      'effective_options': ['AFFORDABILITY'],
      'option_values': {
        'options': [
          {'code': 'AFFORDABILITY', 'label': 'Affordable pricing'},
        ],
      },
    },
  ],
  'answers': <String, dynamic>{
    'M2V2-06': <String, dynamic>{
      'id': 'answer',
      'assessment_id': 'm2-owned',
      'item_version_id': 'item',
      'assessment_revision': 7,
      'answer_state': 'ANSWERED',
      'value_json': 'AFFORDABILITY',
    },
  },
}, assessmentId: 'm2-owned');

const confirmation = {
  'id': 'confirmation',
  'assessment_id': 'm2-owned',
  'assessment_revision': 7,
  'is_current': true,
};
Stage3EvidenceReview sample({
  num? count,
  String status = 'available',
  bool confirmed = true,
  String assessment = 'owned',
  String version = 'M2V2-20261122-1',
  bool historyAvailable = true,
}) => Stage3EvidenceReview(
  assessmentId: assessment,
  propertyId: 'actual-property-reference',
  confirmedDraft: draft(version: version),
  confirmation: confirmed ? confirmation : null,
  evidence: count == null
      ? null
      : EvidencePayload(
          propertyId: 'actual-property-reference',
          available: true,
          groups: [
            EvidenceGroup(
              key: 'competition',
              label: 'Competition',
              metrics: [
                EvidenceMetric(
                  key: 'competitor_count_500m',
                  label: 'F&B competitors within 500m',
                  unit: 'count',
                  value: count,
                  status: status,
                ),
              ],
            ),
          ],
        ),
  savedObjectives: historyAvailable
      ? [
          {
            'id': 'existing-objective',
            'exact_text': 'An existing owner-confirmed objective',
          },
        ]
      : null,
);

Finder css(String value) => find.byElementPredicate(
  (e) =>
      e is DomElement && (e.component.classes ?? '').split(' ').contains(value),
);

void main() {
  test(
    'missing and invalid metrics never become illustrative counts; zero stays zero',
    () {
      expect(sample().competitorEvidence, contains('not available'));
      expect(sample(count: 0).competitorEvidence, startsWith('0 mapped'));
      expect(sample(count: 23).competitorEvidence, startsWith('23 mapped'));
      for (final value in [-1, 1.5, double.nan, double.infinity]) {
        expect(
          sample(count: value).competitorEvidence,
          contains('not available'),
        );
      }
      expect(
        sample(count: 23, status: 'unavailable').competitorEvidence,
        contains('not available'),
      );
    },
  );

  test(
    'declaration labels require current confirmation and the known instrument family',
    () {
      expect(sample().declaration('M2V2-06'), 'Affordable pricing');
      expect(
        sample(confirmed: false).declaration('M2V2-06'),
        contains('Not available'),
      );
      expect(
        sample(version: 'UNAPPROVED').declaration('M2V2-06'),
        contains('Not available'),
      );
      expect(sample().declaration('MISSING'), contains('Not reported'));
      expect(sample().contextCurrent, isFalse);
      expect(sample().sourceRef('M2V2-06'), contains('revision 7'));
    },
  );

  testComponents(
    'evidence cards mirror the requested hierarchy with one rail and no fake selections',
    (tester) async {
      var reads = 0;
      tester.pumpComponent(
        ResearchObjectiveSelectionPage(
          assessmentId: 'owned',
          load: (_) async {
            reads++;
            return sample(count: 23);
          },
        ),
      );
      await tester.pump();
      expect(css('s3e-fixed-item'), findsNComponents(6));
      expect(
        find.text(
          'Review the research objectives for your business before developing your customer questionnaire.',
        ),
        findsOneComponent,
      );
      expect(find.text('Step 3 of 5'), findsOneComponent);
      expect(find.text('Research Objectives'), findsOneComponent);
      expect(css('s3e-concern'), findsNComponents(7));
      expect(css('s3e-rail'), findsOneComponent);
      expect(
        find.text('Competitive differentiation needs investigation'),
        findsOneComponent,
      );
      expect(find.text('Proposed method: '), findsNComponents(7));
      expect(find.text('More details'), findsNComponents(7));
      expect(find.text('Affordable pricing'), findsOneComponent);
      expect(
        find.text('An existing owner-confirmed objective'),
        findsNComponents(2),
      );
      expect(
        find.byElementPredicate(
          (e) =>
              e is DomElement &&
              e.component.tag == 'input' &&
              e.component.attributes?['disabled'] != null,
        ),
        findsNComponents(7),
      );
      // Filtering is local view state only; it does not refetch or change decisions.
      final search =
          find.byType(input<String>).evaluate().single.component
              as input<String>;
      search.onInput!('AO01');
      await tester.pump();
      expect(css('s3e-concern'), findsOneComponent);
      expect(reads, 1);
      search.onInput!('no-such-objective');
      await tester.pump();
      expect(find.text('No objectives match this view.'), findsOneComponent);
      expect(reads, 1);
    },
  );

  testComponents(
    'failed and cross-assessment envelopes cannot display research evidence',
    (tester) async {
      tester.pumpComponent(
        ResearchObjectiveSelectionPage(
          assessmentId: 'owned',
          load: (_) async => sample(assessment: 'someone-else'),
        ),
      );
      await tester.pump();
      expect(
        find.text('Unable to verify your research information'),
        findsOneComponent,
      );
      expect(css('s3e-concern'), findsNothing);
      tester.pumpComponent(const Component.fragment([]));
      await tester.pump();
      tester.pumpComponent(
        ResearchObjectiveSelectionPage(
          assessmentId: 'owned',
          load: (_) async => throw StateError('Source unavailable'),
        ),
      );
      await tester.pump();
      expect(
        find.text('Unable to verify your research information'),
        findsOneComponent,
      );
      expect(css('s3e-concern'), findsNothing);
    },
  );

  testComponents('an unavailable decision read is unknown rather than zero', (
    tester,
  ) async {
    tester.pumpComponent(
      ResearchObjectiveSelectionPage(
        assessmentId: 'owned',
        load: (_) async => sample(historyAvailable: false),
      ),
    );
    await tester.pump();
    expect(find.text('Unknown'), findsNComponents(2));
    expect(find.text('Saved decisions not verified'), findsOneComponent);
  });
}
