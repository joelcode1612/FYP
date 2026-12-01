/// The QG explanation panel: model decoding, and the states that matter.
///
/// The rendered case is the easy one and the least interesting. What these tests
/// concentrate on is the set of states a healthy deployment never produces —
/// withheld, not found, unauthenticated, service failure — because those are
/// exactly the ones that go unrendered until something goes wrong. A panel that
/// shows a blank box when the packet is missing is indistinguishable from a
/// panel that failed to load, and a reader cannot tell whether the record is
/// thin or the service is down.
///
/// The harness is `testComponents` + `tester.pumpComponent`. `pumpComponent` is
/// synchronous and only attaches the root; the component's own read is scheduled
/// as a microtask from `initState`, so every assertion that depends on the read
/// settling is preceded by two `tester.pump()` calls — the same pattern the
/// other panel tests in this directory use.
library;

import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_explanation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/qg_explanation_panel.dart';

Map<String, dynamic> _renderedPayload() => {
  'contract_version': 'qg-explanation-readback/1',
  'candidate_id': 'cand-1',
  'assessment_id': 'assess-1',
  'explanation_state': 'RENDERED',
  'refusal_code': null,
  'grounded': true,
  'authority': 'NONE',
  'explanation': {
    'schema_version': 'qg-explanation/1',
    'response_format': 'ORDERED_SCALE',
    'decision': 'DRAFT',
    'intended_construct': 'Perceived speed of service at the collection point.',
    'format_adequacy': 'APPROPRIATE',
    'format_rationale': 'Five labels form one ordinal family.',
    'stem_option_alignment': 'MISALIGNED',
    'stem_option_rationale':
        'The stem asks the respondent to describe, which invites free text.',
    'measurement_requirements_satisfied': false,
    'requirement_findings': [
      {
        'requirement_id': 'MV-01',
        'title': 'Applicable measurement specification exists',
        'status': 'UNVERIFIED',
        'code': 'MEASUREMENT_PROPOSED_NOT_CONFIRMED',
        'bearing': 'The item proposes a measurement rather than using one.',
        'source': 'PERSISTED_STATUS',
      },
      {
        'requirement_id': 'MV-04',
        'title': 'Supported response format',
        'status': 'FAILED',
        'code': 'FORMAT_NOT_SUPPORTED',
        'bearing': 'The declared format is not supported by the construct.',
        'source': 'PERSISTED_REPORT',
      },
    ],
    'supporting_facts': [
      {'value': 'objective:proposal:abc', 'kind': 'SOURCE_REF', 'used_in': []},
    ],
    'unverified_assumptions': [
      'Respondents interpret "short break" consistently.',
    ],
    'recommended_action': 'REVISE',
    'action_rationale': 'One defect is recorded.',
    'corrections': ['Rewrite the stem as a closed interrogative.'],
    'limitations': ['This is a proposal, not an approved measurement.'],
    'origin': 'DETERMINISTIC_TEMPLATE',
  },
};

Map<String, dynamic> _withheldPayload() => {
  'contract_version': 'qg-explanation-readback/1',
  'candidate_id': 'cand-2',
  'assessment_id': 'assess-1',
  'explanation_state': 'WITHHELD',
  'refusal_code': QgExplanationCodes.withheldNoPacket,
  'explanation': null,
  'grounding': const [],
  'grounded': false,
  'authority': 'NONE',
};

final class _StubApi implements QgExplanationPort {
  _StubApi(this._result);
  final ApiResult<QgExplanation> _result;

  /// Every display confirmation the panel made, in order.
  final List<String> displayed = [];

  @override
  Future<ApiResult<QgExplanation>> fetch({
    required String assessmentId,
    required String candidateId,
  }) async => _result;

  @override
  Future<void> confirmDisplayed({
    required String assessmentId,
    required String candidateId,
    required String auditId,
  }) async => displayed.add(auditId);
}

QgExplanationPanel _panel({
  required String candidateId,
  required ApiResult<QgExplanation> result,
  bool initiallyExpanded = true,
}) => QgExplanationPanel(
  assessmentId: 'assess-1',
  candidateId: candidateId,
  initiallyExpanded: initiallyExpanded,
  api: _StubApi(result),
);

/// A panel plus the stub behind it, so a test can read what the panel recorded.
(QgExplanationPanel, _StubApi) _panelAndStub({
  required ApiResult<QgExplanation> result,
  bool initiallyExpanded = true,
}) {
  final stub = _StubApi(result);
  return (
    QgExplanationPanel(
      assessmentId: 'assess-1',
      candidateId: 'cand-1',
      initiallyExpanded: initiallyExpanded,
      api: stub,
    ),
    stub,
  );
}

/// The rendered payload as a deployment with the audit trail installed returns it.
Map<String, dynamic> _renderedWithAudit() => {
  ..._renderedPayload(),
  'audit': {'audit_id': 'audit-1', 'recorded': true, 'reason': null},
};

void main() {
  group('model', () {
    test('decodes a rendered explanation without dropping a field', () {
      final explanation = QgExplanation.fromJson(_renderedPayload());
      expect(explanation.isRendered, isTrue);
      expect(explanation.authority, 'NONE');
      expect(explanation.grounded, isTrue);
      expect(explanation.intendedConstruct, isNotEmpty);
      expect(explanation.formatAdequacy, 'APPROPRIATE');
      expect(explanation.stemOptionAlignment, 'MISALIGNED');
      expect(explanation.requirementFindings, hasLength(2));
      expect(explanation.supportingFacts, hasLength(1));
      expect(explanation.corrections, hasLength(1));
      expect(explanation.limitations, hasLength(1));
    });

    test('distinguishes unverified from failed', () {
      final explanation = QgExplanation.fromJson(_renderedPayload());
      final unverified = explanation.requirementFindings.firstWhere(
        (f) => f.requirementId == 'MV-01',
      );
      final failed = explanation.requirementFindings.firstWhere(
        (f) => f.requirementId == 'MV-04',
      );
      expect(unverified.isUnverified, isTrue);
      expect(unverified.isFailed, isFalse);
      expect(failed.isFailed, isTrue);
      expect(failed.isUnverified, isFalse);
    });

    test('carries the finding provenance', () {
      final explanation = QgExplanation.fromJson(_renderedPayload());
      expect(
        explanation.requirementFindings.map((f) => f.source),
        containsAll(<String>['PERSISTED_STATUS', 'PERSISTED_REPORT']),
      );
    });

    test('labels a deterministic explanation from its origin', () {
      final explanation = QgExplanation.fromJson(_renderedPayload());
      expect(explanation.isDeterministic, isTrue);
    });

    test('a different origin is not labelled deterministic', () {
      final payload = _renderedPayload();
      (payload['explanation'] as Map<String, dynamic>)['origin'] = 'LLM';
      expect(QgExplanation.fromJson(payload).isDeterministic, isFalse);
    });

    test('decodes a withheld explanation and keeps its refusal code', () {
      final explanation = QgExplanation.fromJson(_withheldPayload());
      expect(explanation.isWithheld, isTrue);
      expect(explanation.refusalCode, QgExplanationCodes.withheldNoPacket);
      expect(explanation.requirementFindings, isEmpty);
    });
  });

  group('panel', () {
    testComponents(
      'is collapsed until asked, so it costs nothing on load',
      (tester) async {
        tester.pumpComponent(
          _panel(
            candidateId: 'cand-1',
            result: ApiResult<QgExplanation>.success(
              QgExplanation.fromJson(_renderedPayload()),
            ),
            initiallyExpanded: false,
          ),
        );
        await tester.pump();

        expect(find.text('Show explanation'), findsOneComponent);
        expect(find.text('Deterministic QG Explanation'), findsNothing);
      },
    );

    testComponents(
      'renders the deterministic label and the standing statement',
      (tester) async {
        tester.pumpComponent(
          _panel(
            candidateId: 'cand-1',
            result: ApiResult<QgExplanation>.success(
              QgExplanation.fromJson(_renderedPayload()),
            ),
          ),
        );
        await tester.pump();
        await tester.pump();

        // The label is derived from `origin`, so a deterministic renderer can
        // never be presented as model output.
        expect(find.text('Deterministic QG Explanation'), findsOneComponent);
        expect(find.text('LLM'), findsNothing);
        // The standing statement, matched on its own closing clause: the
        // fixture's limitation bullet also says "not an approved measurement",
        // so the shorter phrase is ambiguous by construction and would pass for
        // the wrong reason.
        expect(
          find.textContaining('carries no scientific authority'),
          findsOneComponent,
        );
        // The directive's required display fields.
        expect(
          find.textContaining('Perceived speed of service'),
          findsOneComponent,
        );
        expect(
          find.textContaining('Five labels form one ordinal family'),
          findsOneComponent,
        );
        expect(find.textContaining('Rewrite the stem'), findsOneComponent);
      },
    );

    testComponents(
      'separates unverified from failed requirements',
      (tester) async {
        tester.pumpComponent(
          _panel(
            candidateId: 'cand-1',
            result: ApiResult<QgExplanation>.success(
              QgExplanation.fromJson(_renderedPayload()),
            ),
          ),
        );
        await tester.pump();
        await tester.pump();

        // Two groups, not one merged list of "problems".
        expect(find.text('Failed (1)'), findsOneComponent);
        expect(find.text('Unverified (1)'), findsOneComponent);
        expect(
          find.textContaining('it is not a defect in the question'),
          findsOneComponent,
        );
      },
    );

    testComponents(
      'explains a withheld packet instead of showing a blank',
      (tester) async {
        tester.pumpComponent(
          _panel(
            candidateId: 'cand-2',
            result: ApiResult<QgExplanation>.success(
              QgExplanation.fromJson(_withheldPayload()),
            ),
          ),
        );
        await tester.pump();
        await tester.pump();

        expect(find.text('Explanation withheld'), findsOneComponent);
        expect(
          find.textContaining('no bound business-context packet'),
          findsOneComponent,
        );
        expect(
          find.textContaining(QgExplanationCodes.withheldNoPacket),
          findsOneComponent,
        );
        // A withheld explanation still carries the standing statement.
        expect(find.textContaining('carries no scientific authority'),
            findsOneComponent);
      },
    );

    testComponents(
      'names a missing candidate without disclosing ownership',
      (tester) async {
        tester.pumpComponent(
          _panel(
            candidateId: 'cand-x',
            result: ApiResult<QgExplanation>.error(
              const AssessmentFailure(
                status: 404,
                code: QgExplanationCodes.notFound,
                message: 'not found',
              ),
            ),
          ),
        );
        await tester.pump();
        await tester.pump();

        expect(
          find.textContaining('Explanation not available'),
          findsOneComponent,
        );
        expect(
          find.textContaining('belongs to another owner'),
          findsOneComponent,
        );
        // Permanent for this id: no retry control offered.
        expect(find.text('Try again'), findsNothing);
      },
    );

    testComponents('offers a retry for a service failure', (tester) async {
      tester.pumpComponent(
        _panel(
          candidateId: 'cand-1',
          result: ApiResult<QgExplanation>.error(
            const AssessmentFailure(
              status: 503,
              code: QgExplanationCodes.readUnavailable,
              message: 'down',
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump();

      expect(
        find.textContaining('The explanation service is unavailable'),
        findsOneComponent,
      );
      expect(find.text('Try again'), findsOneComponent);
    });

    testComponents('reports an authentication failure as such', (tester) async {
      tester.pumpComponent(
        _panel(
          candidateId: 'cand-1',
          result: ApiResult<QgExplanation>.error(
            const AssessmentFailure(
              status: 401,
              code: 'UNAUTHENTICATED',
              message: 'sign in',
            ),
          ),
        ),
      );
      await tester.pump();
      await tester.pump();

      expect(find.textContaining('Sign in'), findsOneComponent);
      // Signing in is the remedy, not retrying the same anonymous read.
      expect(find.text('Try again'), findsNothing);
    });
  });

  group('display confirmation', () {
    test('decodes the audit id when the deployment records one', () {
      expect(QgExplanation.fromJson(_renderedWithAudit()).auditId, 'audit-1');
      // A deployment without the audit tables sends no `audit` key at all.
      expect(QgExplanation.fromJson(_renderedPayload()).auditId, isNull);
    });

    testComponents('confirms display for a rendered explanation that carries an audit id',
        (tester) async {
      final (panel, stub) = _panelAndStub(
        result: ApiResult<QgExplanation>.success(
          QgExplanation.fromJson(_renderedWithAudit()),
        ),
      );
      tester.pumpComponent(panel);
      await tester.pump();
      await tester.pump();

      expect(stub.displayed, ['audit-1']);
    });

    testComponents('does not confirm display for a withheld explanation', (tester) async {
      final (panel, stub) = _panelAndStub(
        result: ApiResult<QgExplanation>.success(
          QgExplanation.fromJson({
            ..._withheldPayload(),
            'audit': {'audit_id': 'audit-2', 'recorded': true, 'reason': null},
          }),
        ),
      );
      tester.pumpComponent(panel);
      await tester.pump();
      await tester.pump();

      // Nothing was presented, so nothing may be claimed as presented.
      expect(stub.displayed, isEmpty);
    });

    testComponents('does not confirm display when no audit id came back',
        (tester) async {
      final (panel, stub) = _panelAndStub(
        result: ApiResult<QgExplanation>.success(
          QgExplanation.fromJson(_renderedPayload()),
        ),
      );
      tester.pumpComponent(panel);
      await tester.pump();
      await tester.pump();

      expect(stub.displayed, isEmpty);
    });
  });
}
