import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_report.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/chart_spec.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/question_charts.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/assessment_report_view.dart';

import 'fixtures/chart_spec_fixtures.dart';

/// The fixed-question register: what the client may draw, what it must say
/// instead, and what it must refuse.
///
/// The backend decides every state. These tests therefore do not re-derive a
/// funnel or a percentage. They assert the four things the client owns:
///
/// * a row is drawable only when the state is `MEASURED` **and** the attached
///   spec discloses counts — a `NOT_SHOWN` row that happens to carry a spec is
///   described, never charted, because an empty axis reads as a measured zero;
/// * a register describing another assessment is refused outright rather than
///   relabelled;
/// * every panel prints the Explanation slot from the server's own state, and
///   prints the two fixed sentences for the slots no contract fills yet;
/// * the register supersedes the older per-slot preview block, so one question
///   is never given two denominators.

const _assessmentId = '7807c154-c945-442e-8c18-b59af65e0be4';

/// The explanation block the backend sends while the module is held: one
/// stated reason, no result, no evidence hash.
const _heldModuleExplanation = <String, dynamic>{
  'state': 'HELD_MODULE',
  'reason_code': 'EXPLANATION_MODULE_HOLD',
  'message': 'Explanation candidates require an admitted measurement, a '
      'disclosure adapter and a reviewed attempt ledger row.',
  'context_hash': null,
  'result_id': null,
  'registry_version': null,
  'validation_status': null,
  'candidate': null,
};

Map<String, dynamic> _row({
  required String questionId,
  String state = 'NOT_MEASURED',
  String? reasonCode = 'NO_FROZEN_SNAPSHOT',
  Map<String, dynamic>? spec,
  Map<String, dynamic>? denominator,
  Map<String, dynamic>? snapshot,
  String title = 'A frozen question stem.',
  String objective = 'Describe something the instrument declares.',
  String constructId = 'G01_AREA_AFFILIATION',
  bool chartSupported = true,
  String? gate = 'NOT_AUTHORIZED',
  Map<String, dynamic>? explanation = _heldModuleExplanation,
}) => {
  'question_id': questionId,
  'title': title,
  'construct_id': constructId,
  'response_kind': 'multi_select_with_exclusive_terminals',
  'report_sections': <String>['R02', 'R08'],
  'instrument_gate': gate,
  'chart_supported': chartSupported,
  'research_objective': objective,
  'permitted_claim': 'May describe the stated distribution.',
  'prohibited_inference': 'May not be read as demand.',
  'coverage_limitation': 'The geographic predicate is not approved.',
  'state': state,
  'reason_code': reasonCode,
  'snapshot': snapshot,
  'denominator': denominator,
  'spec': spec == null ? null : {...spec, 'question_id': questionId,
    'campaign_id': 'de3121ff-8e96-46dc-9330-1cc438b143a5'},
  'admission': {'status': 'HELD', 'real_reportable': false},
  'explanation': explanation,
};

Map<String, dynamic> _envelope(
  List<Map<String, dynamic>> questions, {
  String assessmentId = _assessmentId,
  String contract = 'question-charts/1',
  bool previewEnabled = true,
  String bindingStatus = 'READ',
}) => {
  'contract_version': contract,
  'assessment_id': assessmentId,
  'campaign_id': 'de3121ff-8e96-46dc-9330-1cc438b143a5',
  'binding': {'status': bindingStatus, 'reason_code': null},
  'preview': {
    'enabled': previewEnabled,
    'reason_code': previewEnabled ? null : 'SYNTHETIC_PREVIEW_DISABLED',
  },
  'selection_policy': 'LATEST_CUTOFF_PER_SLOT_THEN_SNAPSHOT_ID/1',
  'admission': {'status': 'HELD', 'real_reportable': false},
  'explanation': {
    'module_enabled': false,
    'reason_code': 'EXPLANATION_MODULE_HOLD',
    'message': 'Explanation candidates require an admitted measurement, a '
        'disclosure adapter and a reviewed attempt ledger row.',
  },
  'questions': questions,
};

/// Thirteen rows: one drawn, one `NOT_SHOWN` carrying a spec, one missing its
/// approved stimulus, and ten that were never measured.
List<Map<String, dynamic>> _thirteen() => [
  _row(
    questionId: 'Q01',
    state: 'MEASURED',
    reasonCode: null,
    spec: syntheticPreviewChartPayload(),
    denominator: {'q': 142, 's': 142, 'a': 142, 'v': 142},
    snapshot: {
      'snapshot_id': '669c440c-0000-0000-0000-000000000000',
      'cutoff': '2026-11-25T18:00:00+00:00',
      'question_version': 'q05-v1',
      'admission_state': 'HELD',
      'candidates': 1,
      'selection': 'LATEST_CUTOFF_PER_SLOT_THEN_SNAPSHOT_ID/1',
    },
  ),
  _row(
    questionId: 'Q02',
    state: 'NOT_SHOWN',
    reasonCode: 'NOT_SHOWN',
    spec: notShownChartPayload(),
    denominator: {'q': 142, 's': 0, 'a': 0, 'v': 0},
  ),
  _row(
    questionId: 'Q05',
    state: 'UNAVAILABLE_MISSING_APPROVED_STIMULUS',
    reasonCode: 'MISSING_APPROVED_STIMULUS',
    spec: missingStimulusChartPayload(),
    denominator: {'q': 142, 's': 135, 'a': 135, 'v': 135},
  ),
  for (var i = 3; i <= 13; i++)
    if (i != 5) _row(questionId: 'Q${i.toString().padLeft(2, '0')}'),
];

AssessmentRecord _record() => AssessmentRecord.fromJson({
  'assessment_id': _assessmentId,
  'property_id': 'prop-0001',
  'status': 'in_progress',
  'current_stage': 4,
  'current_stage_key': 'question_review',
  'completed_stages': 3,
  'total_stages': 5,
  'progress_percent': 60,
  'report_available': false,
});

AssessmentReportPayload _payload() => const AssessmentReportPayload(
  assessmentId: _assessmentId,
  propertyId: 'prop-0001',
  status: 'in_progress',
  generatedAt: null,
  requirementsVersion: 1,
  questionnaire: ReportSection.empty,
  property: ReportSection.empty,
  listingMedia: ReportSection.empty,
  geospatialFeatures: ReportSection.empty,
  evidenceCategories: ReportSection.empty,
  researchAssociation: ReportSection.empty,
  explanation: ReportSection.empty,
  requirementMatching: RequirementMatching(),
  missingInformation: [],
  modelInformation: {},
  exportPdf: false,
  exportReason: null,
);

AssessmentReportView _view(QuestionCharts? charts) => AssessmentReportView(
  report: _payload(),
  record: _record(),
  register: const [],
  decisions: const {},
  scope: const [],
  objective: 'Decide whether the area supports the concept.',
  extraQuestions: const [],
  questionCharts: charts,
  onBack: () {},
);

QuestionCharts _parse(List<Map<String, dynamic>> rows) {
  final charts = QuestionCharts.tryParse(
    _envelope(rows),
    assessmentId: _assessmentId,
  );
  if (charts == null) throw StateError('the fixture should parse');
  return charts;
}

void main() {
  group('questionnaire-based report presentation', () {
    test('keeps published interleaved order and refuses duplicate identities', () {
      final raw = _envelope([
        _row(questionId: 'fixed-last', objective: 'O02'),
        _row(questionId: 'additional', objective: 'AO03'),
        _row(questionId: 'fixed-first', objective: 'O01'),
      ]);
      raw['dynamic_question_binding'] = {
        'status': 'READ', 'released_question_count': 3,
        'release_id': 'frozen-release', 'manifest_hash': 'frozen-digest',
      };
      final parsed = QuestionCharts.tryParse(raw, assessmentId: _assessmentId)!;
      expect(parsed.questions.map((row) => row.questionId),
          ['fixed-last', 'additional', 'fixed-first']);
      expect(parsed.releaseId, 'frozen-release');
      expect(QuestionCharts.tryParse(_envelope([
        _row(questionId: 'duplicate'), _row(questionId: 'duplicate'),
      ]), assessmentId: _assessmentId), isNull);
      (raw['dynamic_question_binding'] as Map)['released_question_count'] = 4;
      expect(QuestionCharts.tryParse(raw, assessmentId: _assessmentId), isNull);
    });

    testComponents('renders numbered question cards even with objective narratives', (tester) {
      final raw = _envelope([
        _row(questionId: 'permanent', objective: 'O01', title: 'Published permanent wording'),
        _row(questionId: 'additional', objective: 'AO03', title: 'Published additional wording'),
      ]);
      raw['objective_explanations'] = {'objectives': [{
        'objective_id': 'O01', 'state': 'AVAILABLE',
        'candidate': {'summary': 'Objective synthesis must not hide question cards'},
      }]};
      tester.pumpComponent(_view(QuestionCharts.tryParse(raw, assessmentId: _assessmentId)));
      expect(find.text('Question 1'), findsOneComponent);
      expect(find.text('Question 2'), findsOneComponent);
      expect(find.text('Published permanent wording'), findsOneComponent);
      expect(find.text('Published additional wording'), findsOneComponent);
      expect(find.text('Research objectives and questionnaire scope'), findsOneComponent);
      expect(find.text('Historical question explanation details'), findsNothing);
      expect(find.text('Objective synthesis must not hide question cards'), findsNothing);
      expect(find.text('Key measured finding'), findsComponents);
    });

    testComponents('a chart from another campaign cannot enter a question card', (tester) {
      final row = _row(questionId: 'Q05', state: 'MEASURED',
          spec: syntheticPreviewChartPayload());
      (row['spec'] as Map)['campaign_id'] = 'different-campaign';
      tester.pumpComponent(_view(_parse([row])));
      expect(find.text('Share of V'), findsNothing);
      expect(find.textContaining('No result is disclosed.'), findsOneComponent);
    });

    testComponents('a matching hash alone does not validate a stored narrative', (tester) {
      final row = _row(questionId: 'Q05', state: 'MEASURED',
          spec: syntheticPreviewChartPayload());
      row['explanation'] = {
        'state': 'BOUND', 'context_hash': 'a' * 64, 'result_id': 'stored-id',
        'validation_status': 'invalid',
        'candidate': {'observation_interpretation': 'Invalid prose must stay withheld'},
      };
      tester.pumpComponent(_view(_parse([row])));
      expect(find.text('Share of V'), findsOneComponent);
      expect(find.textContaining('Invalid prose must stay withheld'), findsNothing);
      expect(find.textContaining('stored result is not validated'), findsOneComponent);
    });
  });

  group('seven-section report admission', () {
    Map<String, dynamic> admittedIntent(String id) {
      final spec = conformanceChartPayload();
      spec['source_provenance'] = 'PRODUCTION';
      spec['question_id'] = id;
      spec['campaign_id'] = 'de3121ff-8e96-46dc-9330-1cc438b143a5';
      (spec['admission'] as Map<String, dynamic>)['real_reportable'] = true;
      return _row(questionId: id, constructId: 'D01_CONCEPT_INTENT',
          state: 'MEASURED', spec: spec);
    }

    testComponents('synthetic previews never become customer findings', (tester) {
      tester.pumpComponent(_view(_parse([
        _row(questionId: 'Q05', constructId: 'D01_CONCEPT_INTENT',
            state: 'MEASURED', spec: syntheticPreviewChartPayload()),
      ])));
      expect(find.text('Potential Customers — Stated Interest'), findsNothing);
      expect(find.textContaining('leading answer'), findsNothing);
      expect(find.textContaining('no finding to summarise'), findsOneComponent);
    });

    testComponents('admitted concept-intent measurement supports classification',
        (tester) {
      tester.pumpComponent(_view(_parse([admittedIntent('Q05')])));
      expect(find.text('Potential Customers — Stated Interest'), findsOneComponent);
      expect(find.textContaining('22 respondent(s) · 44.0%'), findsOneComponent);
    });

    testComponents('shared response codes do not establish a different construct',
        (tester) {
      final row = admittedIntent('Q05');
      row['construct_id'] = 'OTHER_CONSTRUCT';
      (row['spec'] as Map<String, dynamic>)['construct_id'] = 'OTHER_CONSTRUCT';
      tester.pumpComponent(_view(_parse([row])));
      expect(find.text('Potential Customers — Stated Interest'), findsNothing);
    });

    testComponents('multiple eligible questions do not choose an arbitrary split',
        (tester) {
      tester.pumpComponent(_view(_parse([admittedIntent('Q05'), admittedIntent('Q99')])));
      expect(find.text('Potential Customers — Stated Interest'), findsNothing);
    });

    testComponents('dynamic admitted question renders without development preview',
        (tester) {
      const id = 'v7:11111111-1111-4111-8111-111111111111';
      final row = admittedIntent(id);
      row['title'] = 'Exact released dynamic customer question';
      // A valid offline fallback must not hide a current bound explanation.
      row['offline_explanation'] = {
        'validation_status':'valid', 'context_hash':'a' * 64,
        'origin':'AUTHORIZED_OFFLINE_FIXTURE', 'admitted':false,
        'candidate': {'observation_interpretation':'Offline fallback must not replace the saved result.'},
      };
      row['research_objective'] = 'O01 — Concept Interest';
      row['explanation'] = {
        'state':'BOUND', 'context_hash':'a' * 64, 'result_id':'live-result-1',
        'registry_version':'dynamic-registry-1', 'validation_status':'valid',
        'candidate': {
          'headline':'Stored explanation headline',
          'observation_interpretation':'Stored question-level observation.',
          'research_interpretation':'Stored research interpretation.',
          'planning_implication':'Stored planning implication.',
          'limitations':'Stored evidence limitation.',
          'summary':'Stored question summary.',
        },
      };
      final charts = QuestionCharts.tryParse(
          _envelope([row], previewEnabled:false), assessmentId:_assessmentId)!;
      tester.pumpComponent(_view(charts));
      expect(find.text('Exact released dynamic customer question'),findsOneComponent);
      // The existing grouped report names the objective in its group heading
      // and in the question's provenance metadata.
      expect(find.text('O01 — Concept Interest'),findsNComponents(2));
      expect(find.text('Share of V'),findsOneComponent);
      expect(find.textContaining('Demo Mode — Sample Questionnaire Data'),findsNothing);
      expect(find.textContaining('Q 55 · S 53 · A 50 · V 50.'),findsOneComponent);
      expect(find.text('Stored research interpretation.'),findsOneComponent);
      expect(find.text('Offline fallback must not replace the saved result.'),findsNothing);
      expect(find.text('Stored planning implication.'),findsOneComponent);
      expect(find.text('Stored evidence limitation.'),findsOneComponent);
      expect(find.text('Stored question summary.'),findsOneComponent);
      expect(find.textContaining('context ${'a' * 64}'),findsOneComponent);
      expect(find.textContaining('Result live-result-1'),findsOneComponent);
    });

    testComponents('wrong question identity withholds chart and bound narrative',
        (tester) {
      final row=admittedIntent('v7:11111111-1111-4111-8111-111111111111');
      (row['spec'] as Map<String,dynamic>)['question_id']='another-question';
      row['explanation']={'state':'BOUND','context_hash':'a' * 64,
        'candidate':{'headline':'Must not disclose this narrative',
                     'observation_interpretation':'Must not disclose this observation'}};
      tester.pumpComponent(_view(_parse([row])));
      expect(find.text('Share of V'),findsNothing);
      expect(find.textContaining('Must not disclose'),findsNothing);
      expect(find.textContaining('No result is disclosed.'),findsOneComponent);
    });

    testComponents('question-version mismatch does not disclose a distribution',
        (tester) {
      final row=admittedIntent('v7:11111111-1111-4111-8111-111111111111');
      row['snapshot']={'question_version':'different-version'};
      tester.pumpComponent(_view(_parse([row])));
      expect(find.text('Share of V'),findsNothing);
      expect(find.textContaining('No result is disclosed.'),findsOneComponent);
    });
  });

  group('question-charts parsing', () {
    test('reads thirteen rows and their declared objective', () {
      final charts = _parse(_thirteen());

      expect(charts.questions.length, 13);
      expect(charts.questions.first.questionId, 'Q01');
      expect(
        charts.questions.first.researchObjective,
        'Describe something the instrument declares.',
      );
      expect(charts.campaignId, 'de3121ff-8e96-46dc-9330-1cc438b143a5');
      expect(charts.previewEnabled, isTrue);
    });

    test('refuses a register that describes another assessment', () {
      // Section 05 attributes a cohort and a hold to the assessment above it, so
      // another record's register is refused rather than relabelled.
      expect(
        QuestionCharts.tryParse(_envelope(_thirteen()),
            assessmentId: 'some-other-assessment'),
        isNull,
      );
    });

    test('refuses an unknown contract version', () {
      expect(
        QuestionCharts.tryParse(
          _envelope(_thirteen(), contract: 'question-charts/2'),
          assessmentId: _assessmentId,
        ),
        isNull,
      );
    });

    test('refuses an incomplete inventory rather than silently dropping a row', () {
      final charts = QuestionCharts.tryParse(_envelope([
        _row(questionId: 'Q01'),
        {'state': 'MEASURED', 'title': 'no id'},
      ]), assessmentId: _assessmentId);
      expect(charts, isNull);
    });

    test('an unknown state becomes unknown rather than being guessed at', () {
      final charts = _parse([_row(questionId: 'Q01', state: 'SOMETHING_NEW')]);

      expect(charts.questions.single.state, QuestionChartState.unknown);
      expect(
        charts.questions.single.stateLine,
        contains('State not recognised'),
      );
    });
  });

  group('question-charts drawability', () {
    test('a MEASURED row with a count-disclosing spec is drawable', () {
      final charts = _parse([
        _row(
          questionId: 'Q01',
          state: 'MEASURED',
          reasonCode: null,
          spec: syntheticPreviewChartPayload(),
        ),
      ]);

      final row = charts.questions.single;
      expect(row.spec!.renderState, ChartRenderState.syntheticPreviewOnly);
      expect(row.isDrawable, isTrue);
      // Still a demonstration: the admission block is untouched.
      expect(row.spec!.isReportAdmissible, isFalse);
      expect(charts.drawable.length, 1);
    });

    test('a NOT_SHOWN row carrying a spec is described, never charted', () {
      // The backend converts a routing skip into a spec so the refusal can be
      // inspected; that spec must not become a chart with an empty axis.
      final charts = _parse([
        _row(
          questionId: 'Q02',
          state: 'NOT_SHOWN',
          reasonCode: 'NOT_SHOWN',
          spec: notShownChartPayload(),
        ),
      ]);

      final row = charts.questions.single;
      expect(row.spec, isNotNull);
      expect(row.isDrawable, isFalse);
      expect(row.stateLine, contains('Not shown'));
      expect(row.stateLine, contains('not a zero'));
      expect(charts.drawable, isEmpty);
    });

    test('a missing-stimulus row carrying a spec is described, never charted', () {
      final charts = _parse([
        _row(
          questionId: 'Q05',
          state: 'UNAVAILABLE_MISSING_APPROVED_STIMULUS',
          reasonCode: 'MISSING_APPROVED_STIMULUS',
          spec: missingStimulusChartPayload(),
        ),
      ]);

      final row = charts.questions.single;
      expect(row.isDrawable, isFalse);
      expect(row.stateLine, contains('approved stimulus'));
      expect(charts.heldCount, 1);
    });

    test('a MEASURED row whose spec will not parse is not drawable', () {
      final broken = syntheticPreviewChartPayload()
        ..['schema_version'] = 'chart-spec/9';
      final charts = _parse([
        _row(
          questionId: 'Q01',
          state: 'MEASURED',
          reasonCode: null,
          spec: broken,
        ),
      ]);

      final row = charts.questions.single;
      expect(row.spec, isNull);
      expect(row.specRefusalCode, 'E_SCHEMA_VERSION_UNSUPPORTED');
      expect(row.isDrawable, isFalse);
      expect(row.isMeasuredNotDrawn, isTrue);
      expect(row.stateLine, contains('could not be converted'));
    });
  });

  group('fixed question register in the report', () {
    testComponents('renders one panel per fixed question with the fixed sentences',
        (tester) {
      tester.pumpComponent(_view(_parse(_thirteen())));

      expect(
        find.text('Questionnaire Results'),
        findsOneComponent,
      );
      // The panel label names what the block is, not just that one figure is a
      // demonstration.
      expect(
        find.textContaining('Demo Mode — Sample Questionnaire Data'),
        findsComponents,
      );
      // Every panel carries the one narrative slot the server sent. The two
      // permanently-empty placeholders (Interpretation, Score) are gone.
      expect(find.textContaining('Explanation withheld.'), findsComponents);
      expect(find.textContaining('Explanation and business implications'),
          findsComponents);
      expect(find.text('Interpretation not yet available.'), findsNothing);
      expect(find.text('Score not yet available.'), findsNothing);
      // The coverage line counts the register rather than asserting a total.
      expect(find.textContaining('of 13 questions carry'), findsOneComponent);
    });

    testComponents('draws the measured question and describes the withheld ones',
        (tester) {
      tester.pumpComponent(_view(_parse(_thirteen())));

      // Q01 is MEASURED with a synthetic spec, so the shared chart renderer is
      // used — the same bars, table and limitations as every other figure.
      expect(find.text('Share of V'), findsOneComponent);
      // Q02 and Q05 carry specs and are still not charted.
      expect(find.textContaining('Not shown: the routing rules'), findsOneComponent);
      expect(
        find.textContaining('approved stimulus that does not exist'),
        findsComponents,
      );
    });

    testComponents('an unreadable register keeps the section in its held state',
        (tester) {
      // `null` is what the caller passes when the read failed, so the section
      // must not print a register it never received.
      tester.pumpComponent(_view(null));

      expect(find.text('Questionnaire Results'), findsNothing);
      expect(find.textContaining('Explanation withheld.'), findsNothing);
      expect(
        find.text('Concept interest — results unavailable'),
        findsOneComponent,
      );
    });

    testComponents('says so when the server switch is off', (tester) {
      final charts = QuestionCharts.tryParse(
        _envelope(_thirteen(), previewEnabled: false),
        assessmentId: _assessmentId,
      )!;
      tester.pumpComponent(_view(charts));

      expect(
        find.textContaining('not running the development preview switch'),
        findsOneComponent,
      );
    });
  });
}
