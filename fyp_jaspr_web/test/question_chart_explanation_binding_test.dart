import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_report.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/question_charts.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/pages/assessment_report_view.dart';

import 'fixtures/chart_spec_fixtures.dart';

/// The chart → explanation binding, and the report's Explanation slot.
///
/// Two defects motivated this suite, and both were visible in the running
/// application before it existed:
///
/// 1. the register printed `Explanation not yet available.` for all thirteen
///    questions whether or not a result existed, so a switched-off module and a
///    measurement nobody had explained read as the same fact;
/// 2. the section-level explanation card was bound to no chart, so it could
///    print one question's narrative above another question's bars.
///
/// The binding rule these tests pin is the one `chart-spec/1` declares:
/// `evidence_context_hash` is the EE-01 readback the chart was built from, and
/// the readback route refuses a request whose context hash differs. A narrative
/// may therefore be printed under a chart only when both name the same hash.
/// A missing hash on either side is a refusal — an unbound narrative is exactly
/// what the check exists to catch.

const _assessmentId = '7807c154-c945-442e-8c18-b59af65e0be4';

/// The hash the fixture spec carries (`'a' * 64`).
const _chartHash =
    'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';

const _otherHash =
    'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';

Map<String, dynamic> _explanation({
  required String state,
  String? reasonCode,
  String? message,
  String? contextHash,
  String? headline = 'Stated interest is concentrated in one response.',
  String? observation = 'One hundred and forty-two of 142 substantive answers '
      'selected the same code.',
}) => {
  'state': state,
  'reason_code': reasonCode,
  'message': message,
  'context_hash': contextHash,
  'result_id': state == 'BOUND' ? 'result-0001' : null,
  'registry_version': 'q01-q13-explanation/1',
  'validation_status': state == 'BOUND' ? 'valid' : null,
  'candidate': state == 'BOUND'
      ? {
          'headline': headline,
          'observation_interpretation': observation,
          'research_interpretation': 'Research reading.',
          'planning_implication': 'Planning reading.',
          'limitations': 'Limitations.',
          'summary': 'Summary.',
          'insufficient_evidence': false,
          'missing_evidence_references': <String>[],
        }
      : null,
};

Map<String, dynamic> _row({
  required String questionId,
  String state = 'MEASURED',
  Map<String, dynamic>? spec,
  Map<String, dynamic>? explanation,
  Map<String, dynamic>? snapshot,
}) => {
  'question_id': questionId,
  'title': 'A frozen question stem.',
  'construct_id': 'G01_AREA_AFFILIATION',
  'response_kind': 'multi_select_with_exclusive_terminals',
  'report_sections': <String>['R02'],
  'instrument_gate': 'NOT_AUTHORIZED',
  'chart_supported': true,
  'research_objective': 'Describe something the instrument declares.',
  'permitted_claim': 'May describe the stated distribution.',
  'prohibited_inference': 'May not be read as demand.',
  'coverage_limitation': 'The geographic predicate is not approved.',
  'state': state,
  'reason_code': null,
  'snapshot': snapshot ??
      {
        'snapshot_id': '669c440c-0000-0000-0000-000000000000',
        'cutoff': '2026-11-25T18:00:00+00:00',
        'question_version': spec?['question_version'] ?? 'CUST03-1',
        'admission_state': 'HELD',
        'candidates': 1,
        'selection': 'LATEST_CUTOFF_PER_SLOT_THEN_SNAPSHOT_ID/1',
      },
  'denominator': {'q': 142, 's': 142, 'a': 142, 'v': 142},
  'spec': spec == null ? null : {...spec, 'question_id': questionId,
    'campaign_id': 'de3121ff-8e96-46dc-9330-1cc438b143a5'},
  'admission': {'status': 'HELD', 'real_reportable': false},
  'explanation': explanation,
};

Map<String, dynamic> _envelope(
  List<Map<String, dynamic>> questions, {
  bool moduleEnabled = true,
}) => {
  'contract_version': 'question-charts/1',
  'assessment_id': _assessmentId,
  'campaign_id': 'de3121ff-8e96-46dc-9330-1cc438b143a5',
  'binding': {'status': 'READ', 'reason_code': null},
  'preview': {'enabled': true, 'reason_code': null},
  'selection_policy': 'LATEST_CUTOFF_PER_SLOT_THEN_SNAPSHOT_ID/1',
  'admission': {'status': 'HELD', 'real_reportable': false},
  'explanation': {
    'module_enabled': moduleEnabled,
    'reason_code': moduleEnabled ? null : 'EXPLANATION_MODULE_HOLD',
    'message': moduleEnabled
        ? null
        : 'Explanation candidates require an admitted measurement, a '
              'disclosure adapter and a reviewed attempt ledger row.',
  },
  'dynamic_question_binding': {
    'status': 'READ',
    'release_id': 'release-0001',
    'manifest_hash': 'manifest-0001',
    'released_question_count': questions.length,
  },
  'questions': questions,
};

Map<String, dynamic> _contextAwareDemo(Map<String, dynamic> chart) {
  final measurement = Map<String, dynamic>.from(chart['measurement'] as Map);
  final expected = (chart['options'] as List).firstWhere((row) => row['code'] == 'DEF_YES') as Map;
  return {
    'contract_version': 'ee01-context-explanation/1',
    'source_label': 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION',
    'llm_execution': 'NOT_ATTEMPTED',
    'admitted': false,
    'real_reportable': false,
    'context_version': 'EE01-CONTEXT-AWARE/1',
    'context_hash': 'context-hash-1',
    'bindings': {
      'assessment_id': _assessmentId,
      'release_id': 'release-0001',
      'release_manifest_hash': 'manifest-0001',
      'campaign_id': 'de3121ff-8e96-46dc-9330-1cc438b143a5',
      'question_id': 'Q01',
      'question_version': chart['question_version'],
      'snapshot_id': '669c440c-0000-0000-0000-000000000000',
      'evidence_context_hash': _chartHash,
    },
    'comparison': {
      'state': 'EXPECTED_CODE_NOT_HIGHEST',
      'expected_codes': ['DEF_YES'],
      'criterion': 'Observed frequency comparison only.',
      'measurement': measurement,
      'items': [
        {
          'code': 'DEF_YES',
          'label': expected['label'] ?? 'DEF YES',
          'count': expected['count'],
          'percentage': expected['percentage'],
          'denominator': measurement['V'],
          'status': 'EXPECTED_CODE_NOT_HIGHEST',
        },
      ],
    },
    'sections': {
      'customer_research_findings': 'The expected response has 8 of 50 substantive selections.',
      'expectation_comparison': 'The selected expectation is not the highest-count option.',
      'research_interpretation': 'This is a synthetic question-level demonstration.',
      'business_implications': 'No business recommendation is generated from synthetic evidence.',
      'limitations': ['Synthetic responses are not market findings.'],
    },
  };
}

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

QuestionCharts _parse(List<Map<String, dynamic>> rows, {bool moduleEnabled = true}) {
  final charts = QuestionCharts.tryParse(
    _envelope(rows, moduleEnabled: moduleEnabled),
    assessmentId: _assessmentId,
  );
  if (charts == null) throw StateError('the fixture should parse');
  return charts;
}

QuestionChartRow _single(Map<String, dynamic> row) {
  final charts = _parse([row]);
  return charts.questions.single;
}

void main() {
  for(final matching in [true,false]) {
    testComponents('offline fixture ${matching ? 'matches' : 'rejects'} chart binding',(tester){
      final row=_row(questionId:'Q01',spec:syntheticPreviewChartPayload());
      row['offline_explanation']={
        'validation_status':'valid','context_hash':matching ? _chartHash : _otherHash,
        'origin':'AUTHORIZED_OFFLINE_FIXTURE','admitted':false,
        'snapshot_id':(row['snapshot'] as Map)['snapshot_id'],
        'source_fingerprint':'fixture-source','candidate':{
          'observation_interpretation':'Source-bound offline observation.',
          'research_interpretation':'Offline research meaning.',
          'planning_implication':'Offline technical recommendation.',
          'limitations':'Synthetic only; production admission held.',
        },
      };
      tester.pumpComponent(_view(_parse([row])));
      expect(find.text('Source-bound offline observation.'),matching ? findsOneComponent : findsNothing);
      expect(find.textContaining('LLM call.'),matching ? findsOneComponent : findsNothing);
    });
  }
  group('explanation state parsing', () {
    test('an unrecognised state is unknown, never guessed', () {
      final slot = QuestionChartExplanation.tryParse(
        _explanation(state: 'SOMETHING_NEW'),
      )!;
      expect(slot.state, QuestionExplanationState.unknown);
      expect(slot.state.hasProse, isFalse);
    });

    test('a missing block is null, so the row can say the server did not say', () {
      expect(QuestionChartExplanation.tryParse(null), isNull);
      final row = _single(_row(questionId: 'Q01'));
      expect(row.explanation, isNull);
      expect(
        row.explanationLine,
        contains('did not report an explanation state'),
      );
    });

    test('the envelope states the module hold once', () {
      final held = _parse([_row(questionId: 'Q01')], moduleEnabled: false);
      expect(held.explanationModuleEnabled, isFalse);
      expect(held.explanationMessage, contains('admitted measurement'));

      final enabled = _parse([_row(questionId: 'Q01')]);
      expect(enabled.explanationModuleEnabled, isTrue);
      expect(enabled.explanationMessage, isNull);
    });
  });

  group('chart → explanation binding', () {
    test('prose is printed only when both sides name the same evidence', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          spec: syntheticPreviewChartPayload(),
          explanation: _explanation(state: 'BOUND', contextHash: _chartHash),
        ),
      );

      expect(row.explanation!.boundToChart(row.spec!.evidenceContextHash), isTrue);
      expect(row.explanationProse, contains('142 substantive answers'));
      expect(row.explanationLine, contains('142 substantive answers'));
    });

    test('a narrative built from other evidence is withheld, not printed', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          spec: syntheticPreviewChartPayload(),
          explanation: _explanation(state: 'BOUND', contextHash: _otherHash),
        ),
      );

      expect(row.explanation!.boundToChart(row.spec!.evidenceContextHash), isFalse);
      expect(row.explanationProse, isNull);
      expect(row.explanationLine, contains('different evidence than'));
    });

    test('a narrative with no evidence hash is never bound', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          spec: syntheticPreviewChartPayload(),
          explanation: _explanation(state: 'BOUND', contextHash: null),
        ),
      );

      expect(row.explanationProse, isNull);
      expect(row.explanationLine, contains('different evidence than'));
    });

    test('a narrative with no chart to bind to is not printed', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          state: 'MEASURED_HELD',
          spec: null,
          explanation: _explanation(state: 'BOUND', contextHash: _chartHash),
        ),
      );

      expect(row.isDrawable, isFalse);
      expect(row.explanationProse, isNull);
      expect(row.explanationLine, contains('no chart was drawn'));
    });
  });

  group('context-aware comparison binding', () {
    test('genuine label requires execution provenance and exact chart bindings', () {
      final rowData = _row(questionId: 'Q01', spec: syntheticPreviewChartPayload());
      final chart = Map<String, dynamic>.from(rowData['spec'] as Map);
      final context = _contextAwareDemo(chart);
      context['llm_execution'] = 'RETURNED_VALIDATED';
      rowData['context_aware_explanation'] = context;
      var row = _single(rowData);
      expect(row.contextAwareExplanation!.isGenuineLlm, isFalse);
      expect(row.contextAwareExplanation!.boundTo(row), isFalse);
      context['execution'] = {
        'execution_kind': 'AI_ATTEMPTED', 'outcome': 'AI_VALIDATED',
        'validation_status': 'valid', 'prompt_version': 'EE01-CONTEXT-AWARE-1-CAND',
        'model_requested': 'deepseek-v4.1-flash-1017', 'model_returned': 'deepseek-v4.1-flash-1017',
        'result_id': 'offline-test-result', 'run_id': 'offline-test-run', 'attempt_no': 1,
        'request_sha256': List.filled(64, 'b').join(),
      };
      row = _single(rowData);
      expect(row.contextAwareExplanation!.isGenuineLlm, isTrue);
      expect(row.contextAwareExplanation!.boundTo(row), isTrue);
      (context['bindings'] as Map)['release_id'] = 'stale';
      row = _single(rowData);
      expect(row.contextAwareExplanation!.boundTo(row), isFalse);
    });
    testComponents('validated genuine context result is labelled separately from offline prose', (tester) {
      final rowData = _row(questionId: 'Q01', spec: syntheticPreviewChartPayload());
      final chart = Map<String, dynamic>.from(rowData['spec'] as Map);
      final context = _contextAwareDemo(chart);
      context['llm_execution'] = 'RETURNED_VALIDATED';
      context['execution'] = {
        'execution_kind': 'AI_ATTEMPTED', 'outcome': 'AI_VALIDATED',
        'validation_status': 'valid', 'prompt_version': 'EE01-CONTEXT-AWARE-1-CAND',
        'model_requested': 'deepseek-v4.1-flash-1017', 'model_returned': 'deepseek-v4.1-flash-1017',
        'result_id': 'offline-component-test', 'run_id': 'offline-test', 'attempt_no': 1,
        'request_sha256': List.filled(64, 'b').join(),
      };
      rowData['context_aware_explanation'] = context;
      tester.pumpComponent(_view(_parse([rowData])));
      expect(find.text('LLM-generated interpretation'), findsOneComponent);
      expect(find.text('Deterministic offline interpretation'), findsNothing);
      expect(find.textContaining('not admitted as a market finding'), findsComponents);
    });

    test('uses released M2 identity while retaining marketplace envelope check', () {
      final rowData = _row(questionId: 'Q01', spec: syntheticPreviewChartPayload());
      final chart = Map<String, dynamic>.from(rowData['spec'] as Map);
      final context = _contextAwareDemo(chart);
      (context['bindings'] as Map)['assessment_id'] = 'm2-research-assessment';
      rowData['context_aware_explanation'] = context;
      final envelope = _envelope([rowData]);
      (envelope['dynamic_question_binding'] as Map)['assessment_id'] = 'm2-research-assessment';
      final parsed = QuestionCharts.tryParse(envelope, assessmentId: _assessmentId)!;
      expect(parsed.questions.single.contextAwareExplanation!.boundTo(parsed.questions.single), isTrue);
      expect(QuestionCharts.tryParse(envelope, assessmentId: 'another-marketplace-assessment'), isNull);
      (envelope['dynamic_question_binding'] as Map)['assessment_id'] = 'another-m2-assessment';
      final mismatch = QuestionCharts.tryParse(envelope, assessmentId: _assessmentId)!;
      expect(mismatch.questions.single.contextAwareExplanation!.boundTo(mismatch.questions.single), isFalse);
    });

    test('accepts exact versioned synthetic comparison and preserves EE-01 values', () {
      final rowData = _row(questionId: 'Q01', spec: syntheticPreviewChartPayload());
      final chart = Map<String, dynamic>.from(rowData['spec'] as Map);
      rowData['context_aware_explanation'] = _contextAwareDemo(chart);
      final row = _single(rowData);
      expect(row.contextAwareExplanation, isNotNull);
      expect(row.contextAwareExplanation!.boundTo(row), isTrue);
      expect(row.contextAwareExplanation!.hasExpectationComparison, isTrue);
      expect(row.contextAwareExplanation!.comparison['items'][0]['count'], 8);
    });

    test('rejects stale release and numerical mismatch without rendering comparison', () {
      final rowData = _row(questionId: 'Q01', spec: syntheticPreviewChartPayload());
      final chart = Map<String, dynamic>.from(rowData['spec'] as Map);
      final stale = _contextAwareDemo(chart);
      (stale['bindings'] as Map)['release_id'] = 'old-release';
      rowData['context_aware_explanation'] = stale;
      var row = _single(rowData);
      expect(row.contextAwareExplanation!.boundTo(row), isFalse);

      final mismatch = _contextAwareDemo(chart);
      ((mismatch['comparison'] as Map)['items'] as List).first['count'] = 999;
      rowData['context_aware_explanation'] = mismatch;
      row = _single(rowData);
      expect(row.contextAwareExplanation!.boundTo(row), isFalse);
    });

    testComponents('renders comparison before chart with clear synthetic source label', (tester) {
      final rowData = _row(questionId: 'Q01', spec: syntheticPreviewChartPayload());
      final chart = Map<String, dynamic>.from(rowData['spec'] as Map);
      rowData['context_aware_explanation'] = _contextAwareDemo(chart);
      tester.pumpComponent(_view(_parse([rowData])));
      expect(find.text('Entrepreneur expectation and observed comparison'), findsOneComponent);
      expect(find.textContaining('DEF YES: 8 of 50 substantive responses · 16.0000%'), findsOneComponent);
      expect(find.text('Deterministic offline interpretation'), findsOneComponent);
      expect(find.textContaining('Other options received more selections'), findsOneComponent);
      expect(find.textContaining('no LLM execution'), findsOneComponent);
      expect(find.text('Technical evidence and provenance'), findsOneComponent);
    });
  });

  group('explanation line by state', () {
    test('the module hold names the module reason, not a missing result', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          explanation: _explanation(
            state: 'HELD_MODULE',
            reasonCode: 'EXPLANATION_MODULE_HOLD',
            message: 'Explanation candidates require an admitted measurement.',
          ),
        ),
      );

      expect(row.explanationLine, startsWith('Explanation withheld.'));
      expect(row.explanationLine, contains('admitted measurement'));
      expect(row.explanationLine, isNot(contains('not yet available')));
    });

    test('never-generated is its own sentence', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          explanation: _explanation(
            state: 'NO_RESULT',
            reasonCode: 'EXPLANATION_RESULT_NOT_FOUND',
          ),
        ),
      );

      expect(row.explanationLine, contains('no explanation has been generated'));
    });

    test('stale and invalid are distinguished from absent', () {
      final stale = _single(
        _row(
          questionId: 'Q01',
          explanation: _explanation(
            state: 'STALE',
            reasonCode: 'EXPLANATION_RESULT_STALE:SOURCE_FINGERPRINT_MISMATCH',
          ),
        ),
      );
      expect(stale.explanationLine, contains('no longer matches'));
      expect(stale.explanationLine, contains('SOURCE_FINGERPRINT_MISMATCH'));

      final invalid = _single(
        _row(
          questionId: 'Q01',
          explanation: _explanation(
            state: 'INVALID',
            reasonCode: 'EXPLANATION_RESULT_INVALID',
          ),
        ),
      );
      expect(invalid.explanationLine, contains('failed governed validation'));
    });

    test('a mismatch reported by the server is rendered as one', () {
      final row = _single(
        _row(
          questionId: 'Q01',
          spec: syntheticPreviewChartPayload(),
          explanation: _explanation(
            state: 'BINDING_MISMATCH',
            reasonCode: 'CHART_EXPLANATION_HASH_MISMATCH',
            contextHash: _otherHash,
          ),
        ),
      );

      expect(row.explanationLine, contains('bound to a different measurement'));
    });

    test('an unshown item with no result is not labelled measured', () {
      final row = _single(_row(
        questionId: 'Q09',
        state: 'NOT_SHOWN',
        explanation: _explanation(state: 'NO_RESULT'),
      ));
      expect(row.explanationLine, contains('was not shown'));
      expect(row.explanationLine, contains('not zero demand'));
      expect(row.explanationLine, isNot(contains('Measured,')));
    });

    test('no measurement is not "no explanation"', () {
      final row = _single(
        _row(
          questionId: 'Q09',
          state: 'NOT_MEASURED',
          explanation: _explanation(
            state: 'NO_MEASUREMENT',
            reasonCode: 'NO_FROZEN_SNAPSHOT',
          ),
        ),
      );

      expect(row.explanationLine, contains('no frozen measurement'));
    });
  });

  group('report rendering', () {
    testComponents('the Explanation slot prints the server state', (tester) {
      tester.pumpComponent(
        _view(
          _parse([
            _row(
              questionId: 'Q01',
              spec: syntheticPreviewChartPayload(),
              explanation: _explanation(state: 'BOUND', contextHash: _chartHash),
            ),
          ]),
        ),
      );

      expect(find.textContaining('142 substantive answers'), findsComponents);
      expect(find.text('Explanation not yet available.'), findsNothing);
    });

    testComponents('a mismatched narrative never reaches the page', (tester) {
      tester.pumpComponent(
        _view(
          _parse([
            _row(
              questionId: 'Q01',
              spec: syntheticPreviewChartPayload(),
              explanation: _explanation(state: 'BOUND', contextHash: _otherHash),
            ),
          ]),
        ),
      );

      expect(find.textContaining('142 substantive answers'), findsNothing);
      expect(find.textContaining('different evidence than'), findsComponents);
    });

    testComponents('the section states the module hold once', (tester) {
      tester.pumpComponent(
        _view(
          _parse(
            [
              _row(
                questionId: 'Q01',
                explanation: _explanation(
                  state: 'HELD_MODULE',
                  reasonCode: 'EXPLANATION_MODULE_HOLD',
                  message: 'Explanation candidates require an admitted '
                      'measurement.',
                ),
              ),
            ],
            moduleEnabled: false,
          ),
        ),
      );

      expect(find.textContaining('Explanations are not currently available'), findsOneComponent);
      expect(find.textContaining('This does not establish whether responses were collected'), findsOneComponent);
    });
  });
}
