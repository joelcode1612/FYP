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
  String applicability = 'NO_DECISION',
  bool hasReceipt = false,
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
    'decision_applicability': applicability,
    if (hasReceipt) 'decision_receipt': {'decision_id': 'receipt-$id'},
    'objective_definition': {
      'id': objectiveId,
      'name': scope == 'Permanent'
          ? 'Price Acceptability'
          : 'Switching Intention',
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
  // The rendered component groups findings through the backend presentation
  // block. Supplying it here keeps this fixture aligned with the exact-
  // explanation contract: three suggested findings and one permanent finding
  // bound to O03, not four loose cards.
  'objectives': [
    {
      'id': 'O03',
      'name': 'Price Acceptability',
      'scope': 'Permanent',
      'definition': 'Defined concept, occasion and alternatives',
      'needs': 'Defined concept, occasion and alternatives',
      'ready': false,
    },
  ],
  'presentation': {
    'metrics': {'permanent': 1, 'suggested': 3, 'total': 4},
    'permanent_objectives': [
      {
        'id': 'O03',
        'related_finding_id': 'BP04',
        'plain': 'Defined concept, occasion and alternatives',
        'needs': 'Defined concept, occasion and alternatives',
        'ready': false,
      },
    ],
    'suggested_groups': [
      {
        'id': 'G1',
        'finding_ids': ['BP01', 'BP02', 'BP03'],
      },
    ],
    'future_objectives': const [],
  },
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

/// A BP05-shaped review with one finding, so decision assertions cannot be
/// satisfied by another card's control.
Map<String, dynamic> bp05Review(Map<String, dynamic> bp05) {
  final base = reviewFixture();
  return {
    ...base,
    'findings': [bp05],
    'presentation': {
      ...(base['presentation'] as Map),
      'permanent_objectives': const [],
      'suggested_groups': [
        {
          'id': 'G1',
          'finding_ids': ['BP05'],
        },
      ],
      'metrics': {'permanent': 0, 'suggested': 1, 'total': 1},
    },
  };
}

Finder decisionRecord() => find.byElementPredicate(
  (e) =>
      e is DomElement &&
      (e.component.classes ?? '').split(' ').contains('rv3-decision-record'),
);

Finder approveButton() => find.ancestor(
  of: find.text('✓ Approve objective'),
  matching: find.tag('button'),
);

Finder rejectButton() =>
    find.ancestor(of: find.text('Reject'), matching: find.tag('button'));

void main() {
  testComponents(
    'empty additional review has a concise summary without governance copy',
    (tester) {
      final review = reviewFixture();
      review['findings'] = <Map>[];
      review['objectives'] = <Map>[];
      review['presentation'] = {
        'metrics': {'permanent': 6, 'suggested': 0, 'total': 6},
      };
      review['history_available'] = true;
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: review,
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      expect(find.text('Business Insights & Research Needs'), findsNothing);
      expect(
        find.text('No additional objectives require review.'),
        findsOneComponent,
      );
      for (final text in [
        'Approved justifications',
        'Rejected justifications',
        'Pending justifications',
        'Approved additional objectives',
        'Rejected additional objectives',
        'Pending additional objectives',
      ]) {
        expect(find.textContaining(text), findsNothing);
      }
      expect(find.textContaining('Approval records agreement'), findsNothing);
      expect(find.textContaining('No live LLM'), findsNothing);
      expect(find.textContaining('AO04–AO07 remain backlog'), findsNothing);
      expect(find.text('Additional objectives: '), findsOneComponent);
      expect(find.text('Total objectives: '), findsOneComponent);
    },
  );

  testComponents(
    'multiple reviews for one objective do not inflate objective decision totals',
    (tester) {
      final review = reviewFixture()..['history_available'] = true;
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: review,
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      expect(
        find.text('Additional objectives awaiting review: '),
        findsOneComponent,
      );
      expect(find.text('Approved additional objectives: '), findsNothing);
      expect(find.text('Rejected additional objectives: '), findsNothing);
      expect(
        find.text('No additional objectives require review.'),
        findsNothing,
      );
    },
  );

  testComponents(
    'current one-to-one additional decisions may show supported totals',
    (tester) {
      final review = reviewFixture()..['history_available'] = true;
      review['findings'] = [
        finding(
          id: 'BP01',
          status: 'Information gap',
          scope: 'Initial candidate',
          objectiveId: 'AO01',
          decision: 'APPROVED',
          reviewable: true,
          canDecide: false,
          applicability: 'CURRENT',
          hasReceipt: true,
        ),
        finding(
          id: 'BP02',
          status: 'Information gap',
          scope: 'Initial candidate',
          objectiveId: 'AO02',
          decision: 'REJECTED',
          reviewable: true,
          canDecide: false,
          applicability: 'REVALIDATED',
          hasReceipt: true,
        ),
        finding(
          id: 'BP03',
          status: 'Information gap',
          scope: 'Initial candidate',
          objectiveId: 'AO03',
          decision: 'PENDING',
          reviewable: true,
          canDecide: true,
        ),
      ];
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: review,
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      for (final label in [
        'Approved additional objectives: ',
        'Rejected additional objectives: ',
        'Pending additional objectives: ',
      ]) {
        expect(find.text(label), findsOneComponent);
      }
    },
  );

  testComponents(
    'stale decisions do not become current counts or an empty-review claim',
    (tester) {
      final review = reviewFixture()..['history_available'] = true;
      review['findings'] = [
        finding(
          id: 'BP01',
          status: 'Information gap',
          scope: 'Initial candidate',
          objectiveId: 'AO01',
          decision: 'APPROVED',
          reviewable: true,
          canDecide: false,
          applicability: 'REVALIDATION_REQUIRED',
          hasReceipt: true,
        ),
      ];
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: review,
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      expect(find.text('Approved additional objectives: '), findsNothing);
      expect(
        find.text('No additional objectives require review.'),
        findsNothing,
      );
      expect(
        find.text('Some additional objective reviews need checking.'),
        findsOneComponent,
      );
    },
  );

  testComponents('reference card hierarchy uses authoritative labels', (
    tester,
  ) {
    tester.pumpComponent(
      RestoredV3DiagnosisView(
        initial: reviewFixture(),
        marketplaceAssessmentId: 'marketplace',
      ),
    );
    expect(css('rv3-finding-card'), findsNComponents(4));
    expect(
      find.text('Suggested additional objective: AO01 — Switching Intention'),
      findsNComponents(3),
    );
    expect(
      find.text(
        'Covered in principle by permanent objective: O03 — Price Acceptability',
      ),
      findsOneComponent,
    );
    // The exact-explanation rewrite replaced the old prototype headings with
    // source-labelled sections. Every finding must still carry the same four
    // explanatory parts; only their authoritative wording changed.
    expect(find.text('Why this matters to your business'), findsNComponents(4));
    expect(find.text('Research objective: '), findsNComponents(4));
    expect(find.text('Why this research topic? '), findsNComponents(4));
    expect(find.text('Ready for survey review? '), findsNComponents(4));
    expect(find.text('Technical research details'), findsNComponents(4));
    expect(css('rv3-audit'), findsNComponents(4));
    final openAudits = find.byElementPredicate(
      (e) =>
          e is DomElement &&
          (e.component.classes ?? '').split(' ').contains('rv3-audit') &&
          e.component.attributes?['open'] != null,
    );
    expect(openAudits, findsNothing);
  });

  testComponents(
    'eligible, approved, rejected and mandatory decisions stay governed',
    (tester) async {
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: reviewFixture(),
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      final approve = find.text('✓ Approve objective');
      expect(approve, findsOneComponent);
      // Only the pending additional finding is actionable. Recorded decisions
      // no longer render a disabled approve/reject pair at all.
      expect(
        find.byElementPredicate(
          (e) =>
              e is DomElement &&
              e.component.tag == 'button' &&
              e.component.attributes?['disabled'] == null,
        ),
        findsNComponents(2),
      );
      expect(find.text('Reject'), findsOneComponent);
    },
  );

  testComponents('held review does not render diagnosis findings', (tester) {
    tester.pumpComponent(
      RestoredV3DiagnosisView(
        initial: reviewFixture(status: 'HELD'),
        marketplaceAssessmentId: 'marketplace',
      ),
    );
    expect(find.text('Restored V3 confirmation required'), findsOneComponent);
    expect(css('rv3-finding-card'), findsNothing);
    expect(find.text('Routing audit'), findsNothing);
  });

  for (final (state, expected) in const [
    ('CURRENT', 'Decision recorded: Approved — CURRENT.'),
    ('REVALIDATED', 'Decision retained: Approved — REVALIDATED.'),
    (
      'REVALIDATION_REQUIRED',
      'Historical decision: Approved — REVALIDATION_REQUIRED. No reversal is accepted.',
    ),
  ]) {
    testComponents('$state shows the recorded decision and no controls', (
      tester,
    ) {
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: bp05Review(
            finding(
              id: 'BP05',
              status: 'Information gap',
              scope: 'Initial candidate',
              objectiveId: 'AO03',
              decision: 'APPROVED',
              reviewable: true,
              canDecide: false,
              applicability: state,
              hasReceipt: true,
            ),
          ),
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      expect(find.text(expected), findsOneComponent);
      expect(decisionRecord(), findsOneComponent);
      expect(approveButton(), findsNothing);
      expect(rejectButton(), findsNothing);
    });
  }

  testComponents('V3_DECISION_ALREADY_FINAL reconciles from GET, not a retry', (
    tester,
  ) async {
    final calls = <String>[];
    final finalized = bp05Review(
      finding(
        id: 'BP05',
        status: 'Information gap',
        scope: 'Initial candidate',
        objectiveId: 'AO03',
        decision: 'APPROVED',
        reviewable: true,
        canDecide: false,
        applicability: 'CURRENT',
        hasReceipt: true,
      ),
    );
    final pending = bp05Review(
      finding(
        id: 'BP05',
        status: 'Information gap',
        scope: 'Initial candidate',
        objectiveId: 'AO03',
        decision: 'PENDING',
        reviewable: true,
        canDecide: true,
      ),
    );
    Future<Map<String, dynamic>> request(
      String path, {
      String method = 'GET',
      Map<String, dynamic>? body,
    }) async {
      calls.add('$method ${path.split('/').last}');
      if (method == 'POST') {
        return {
          'ok': false,
          'status': 409,
          'code': 'V3_DECISION_ALREADY_FINAL',
          'message': 'V3 decision already final',
        };
      }
      return {'ok': true, 'body': finalized};
    }

    var hostRefreshes = 0;
    tester.pumpComponent(
      RestoredV3DiagnosisView(
        initial: pending,
        marketplaceAssessmentId: 'marketplace',
        request: request,
        onReviewReconciled: () => hostRefreshes++,
      ),
    );
    await tester.pump();
    await tester.click(approveButton().first);
    await tester.pump();
    await tester.pump();

    expect(calls.where((c) => c.startsWith('POST')).length, 1);
    expect(calls.where((c) => c.startsWith('GET')).length, 1);
    expect(
      find.text('Decision recorded: Approved — CURRENT.'),
      findsOneComponent,
    );
    expect(approveButton(), findsNothing);
    expect(find.textContaining('already recorded'), findsOneComponent);
    expect(hostRefreshes, 1);
  });

  testComponents('rapid repeated clicks cannot post a second decision', (
    tester,
  ) async {
    final calls = <String>[];
    final finalized = bp05Review(
      finding(
        id: 'BP05',
        status: 'Information gap',
        scope: 'Initial candidate',
        objectiveId: 'AO03',
        decision: 'APPROVED',
        reviewable: true,
        canDecide: false,
        applicability: 'CURRENT',
        hasReceipt: true,
      ),
    );
    Future<Map<String, dynamic>> request(
      String path, {
      String method = 'GET',
      Map<String, dynamic>? body,
    }) async {
      calls.add('$method ${path.split('/').last}');
      if (method == 'POST') {
        return {
          'ok': true,
          'body': {
            'receipt': {'decision_id': 'receipt-1'},
          },
        };
      }
      return {'ok': true, 'body': finalized};
    }

    tester.pumpComponent(
      RestoredV3DiagnosisView(
        initial: bp05Review(
          finding(
            id: 'BP05',
            status: 'Information gap',
            scope: 'Initial candidate',
            objectiveId: 'AO03',
            decision: 'PENDING',
            reviewable: true,
            canDecide: true,
          ),
        ),
        marketplaceAssessmentId: 'marketplace',
        request: request,
      ),
    );
    await tester.pump();
    // Two clicks before the first frame is pumped: only the first may post.
    tester.click(approveButton().first, pump: false);
    tester.click(approveButton().first, pump: false);
    await tester.pump();
    await tester.pump();

    expect(calls.where((c) => c.startsWith('POST')).length, 1);
    expect(
      find.text('Decision recorded: Approved — CURRENT.'),
      findsOneComponent,
    );
    expect(approveButton(), findsNothing);
  });
}
