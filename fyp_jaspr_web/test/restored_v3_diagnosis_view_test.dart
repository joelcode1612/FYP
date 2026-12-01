import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/restored_v3_diagnosis_view.dart';

Finder css(String value) => find.byElementPredicate(
      (e) =>
          e is DomElement && (e.component.classes ?? '').split(' ').contains(value),
    );

Map<String, dynamic> finding({
  required String id,
  required String status,
  required String scope,
  required String objectiveId,
  required String decision,
  required bool reviewable,
  required bool canDecide,
}) {
  return {
    'id': id,
    'status': status,
    'title': 'Finding $id',
    'evidence_text': 'Evidence for $id from the confirmed revision.',
    'obj': 'Objective for $id.',
    'method': 'Customer survey',
    'coverage_explanation': 'Coverage review explanation for $id.',
    'map': objectiveId,
    'justification_sha256': 'sha-$id',
    'decision': decision,
    'reviewable': reviewable,
    'can_decide': canDecide,
    'objective_definition': {
      'id': objectiveId,
      'name': scope == 'Permanent' ? 'Price Acceptability' : 'Switching Intention',
      'scope': scope,
      'needs': 'Defined concept, occasion and alternatives',
      'ready': scope == 'Permanent' ? false : true,
      'gap': 'uncertain',
    },
  };
}

Map<String, dynamic> reviewFixture({String status = 'READY'}) => {
  'status': status,
  'code': status == 'READY' ? null : 'RESTORED_V3_CONTEXT_REQUIRED',
  'assessment_id': 'assessment',
  'assessment_revision': 21,
  'confirmation_id': 'confirmation',
  'context_packet_hash': 'context-hash',
  'rules_source_sha256': 'rules-hash',
  'findings': [
    finding(
      id: 'BP01',
      status: 'Information gap',
      scope: 'Initial candidate',
      objectiveId: 'AO01',
      decision: 'PENDING',
      reviewable: true,
      canDecide: true,
    ),
    finding(
      id: 'BP02',
      status: 'Potential risk',
      scope: 'Initial candidate',
      objectiveId: 'AO01',
      decision: 'APPROVED',
      reviewable: true,
      canDecide: false,
    ),
    finding(
      id: 'BP03',
      status: 'Information gap',
      scope: 'Initial candidate',
      objectiveId: 'AO01',
      decision: 'REJECTED',
      reviewable: true,
      canDecide: false,
    ),
    finding(
      id: 'BP04',
      status: 'Information gap',
      scope: 'Permanent',
      objectiveId: 'O03',
      decision: 'PENDING',
      reviewable: false,
      canDecide: false,
    ),
  ],
  'objectives': const [],
  'routing': [
    {
      'id': 'A1',
      'outcome': 'NOT_TRIGGERED',
      'reason': 'Declared limit covers the listed rent.',
    },
    {
      'id': 'A2',
      'outcome': 'ANSWERED',
      'reason': 'Business concept is specified.',
    },
  ],
};

void main() {
  testComponents('reference card hierarchy uses authoritative labels', (tester) {
    tester.pumpComponent(RestoredV3DiagnosisView(initial: reviewFixture()));
    expect(css('rv3-finding-card'), findsNComponents(4));
    expect(find.text('Suggested additional objective: AO01 — Switching Intention'),
        findsNComponents(3));
    expect(
      find.text('Covered in principle by permanent objective: O03 — Price Acceptability'),
      findsOneComponent,
    );
    expect(find.textContaining('Why a possible additional objective?'),
        findsNComponents(3));
    expect(find.text('Coverage review: '), findsNComponents(4));
    expect(find.text('Routing audit'), findsNComponents(4));
    expect(css('rv3-divider'), findsNComponents(8));
    expect(css('rv3-audit'), findsNComponents(4));
    final openAudits = find.byElementPredicate(
      (e) =>
          e is DomElement &&
          (e.component.classes ?? '').split(' ').contains('rv3-audit') &&
          e.component.attributes?['open'] != null,
    );
    expect(openAudits, findsNothing);
  });

  testComponents('eligible, approved, rejected and mandatory decisions stay governed', (
    tester,
  ) async {
    tester.pumpComponent(RestoredV3DiagnosisView(initial: reviewFixture()));
    final approve = find.text('✓ Approve objective');
    expect(approve, findsNComponents(3));
    // Only the pending additional finding is actionable; all other controls are
    // disabled by the backend authorization flags.
    expect(
      find.byElementPredicate(
        (e) =>
            e is DomElement &&
            e.component.tag == 'button' &&
            e.component.attributes?['disabled'] == null,
      ),
      findsNComponents(2),
    );
    expect(find.text('Reject'), findsNComponents(3));
  });

  testComponents('held review does not render diagnosis findings', (tester) {
    tester.pumpComponent(
      RestoredV3DiagnosisView(initial: reviewFixture(status: 'HELD')),
    );
    expect(find.text('Restored V3 confirmation required'), findsOneComponent);
    expect(css('rv3-finding-card'), findsNothing);
    expect(find.text('Routing audit'), findsNothing);
  });
}
