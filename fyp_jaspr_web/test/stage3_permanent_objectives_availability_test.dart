import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/restored_v3_diagnosis_view.dart';

/// ERR-04 regression: the six permanent research objectives (O01–O06) are
/// fixed and immutable, so they must render independently of the Restored V3
/// review outcome — including held reviews and backend/transport failures —
/// and a failed GET must never be presented as a confirmation requirement.
Finder css(String value) => find.byElementPredicate(
  (e) =>
      e is DomElement && (e.component.classes ?? '').split(' ').contains(value),
);

Map<String, dynamic> unavailableReview() => {
  'status': 'UNAVAILABLE',
  'code': 'V3_REVIEW_UNAVAILABLE',
  'assessment_id': 'assessment',
  'history_available': false,
  'failure_kind': 'BACKEND_ERROR',
  'http_status': 500,
  'failure_message': 'HTTP 500: Internal Server Error',
  'findings': <Map>[],
  'objectives': <Map>[],
  'routing': <Map>[],
  'history': <Map>[],
};

Map<String, dynamic> heldReview() => {
  'status': 'HELD',
  'code': 'RESTORED_V3_CONTEXT_REQUIRED',
  'assessment_id': 'assessment',
  'assessment_revision': 21,
  'history_available': true,
  'findings': <Map>[],
  'objectives': <Map>[],
  'routing': <Map>[],
  'history': <Map>[],
};

Map<String, dynamic> readyReview() => {
  'status': 'READY',
  'code': null,
  'assessment_id': 'assessment',
  'assessment_revision': 21,
  'confirmation_id': 'confirmation',
  'context_packet_hash': 'context-hash',
  'history_available': true,
  'findings': <Map>[],
  'objectives': <Map>[],
  'routing': <Map>[],
  'history': <Map>[],
  'presentation': <String, dynamic>{},
};

void main() {
  testComponents(
    'a failed review read keeps the six permanent objectives visible and '
    'never claims a confirmation requirement',
    (tester) {
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: unavailableReview(),
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      // The six immutable permanent objectives are rendered from the exact
      // client-side definitions.
      expect(css('rv3-permanent-card'), findsNComponents(6));
      for (final id in ['O01', 'O02', 'O03', 'O04', 'O05', 'O06']) {
        expect(find.textContaining('$id —'), findsOneComponent);
      }
      expect(
        find.text('1. Permanent Research Objectives'),
        findsOneComponent,
      );
      // The backend execution failure is reported accurately: no substitute
      // diagnosis, and no misleading "confirmation required" copy.
      expect(
        find.text('Restored V3 confirmation required'),
        findsNothing,
      );
      expect(
        find.text('The Restored V3 review could not be read'),
        findsOneComponent,
      );
      expect(find.textContaining('V3_REVIEW_UNAVAILABLE'), findsOneComponent);
      expect(find.text('Try again'), findsOneComponent);
      expect(find.text('Business context: '), findsOneComponent);
      expect(find.text('Unavailable'), findsOneComponent);
    },
  );

  testComponents(
    'a held review still shows the six permanent objectives alongside the '
    'accurate confirmation message',
    (tester) {
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: heldReview(),
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      expect(css('rv3-permanent-card'), findsNComponents(6));
      expect(
        find.text('Restored V3 confirmation required'),
        findsOneComponent,
      );
      expect(
        find.text('The Restored V3 review could not be read'),
        findsNothing,
      );
      expect(find.text('Try again'), findsNothing);
    },
  );

  testComponents(
    'a ready review keeps rendering the permanent objectives section',
    (tester) {
      tester.pumpComponent(
        RestoredV3DiagnosisView(
          initial: readyReview(),
          marketplaceAssessmentId: 'marketplace',
        ),
      );
      expect(
        find.text('1. Permanent Research Objectives'),
        findsOneComponent,
      );
      expect(
        find.text('Restored V3 confirmation required'),
        findsNothing,
      );
      expect(
        find.text('The Restored V3 review could not be read'),
        findsNothing,
      );
    },
  );
}
