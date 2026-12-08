/// Stage 4/5 readback of backend-derived P01–P05 status.
///
/// These tests pin that the UI renders the server state rather than deciding
/// that a pattern is prepared, adopted or available locally.
library;

import 'package:jaspr_test/jaspr_test.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_assessment_panels.dart';

void main() {
  group('adaptive pattern readback', () {
    testComponents('all five patterns and their server states are shown', (
      tester,
    ) async {
      tester.pumpComponent(
        AdaptiveExecutionPolicyPanel(
          status: const AdaptiveUiStatus('Adopted', tone: AdaptiveUiTone.done),
          requirements: const [],
          patterns: const [
            AdaptivePatternStatusView(
              code: 'P01',
              state: 'ADOPTED',
              detail: 'Qualification requirement: AO03:VALIDATION:Q1.',
            ),
            AdaptivePatternStatusView(
              code: 'P02',
              state: 'PREPARED',
              detail:
                  '1 evidence requirement carries an applicability condition.',
            ),
            AdaptivePatternStatusView(
              code: 'P03',
              state: 'PREPARED',
              detail: '1 governed condition set can skip an inapplicable item.',
            ),
            AdaptivePatternStatusView(
              code: 'P04',
              state: 'ADOPTED',
              detail: 'Early completion policy: EARLY/1.',
            ),
            AdaptivePatternStatusView(
              code: 'P05',
              state: 'ADOPTED',
              detail: 'Normal completion remains the authoritative terminal.',
            ),
          ],
        ),
      );

      for (final label in [
        'P01 Screen-out',
        'P02 Conditional branching',
        'P03 Skip logic',
        'P04 Early completion',
        'P05 Normal completion',
      ]) {
        expect(find.text(label), findsOneComponent, reason: 'missing $label');
      }
      // Three pattern rows plus the panel's own adopted status.
      expect(find.text('Adopted'), findsNComponents(4));
      expect(find.text('Prepared'), findsNComponents(2));
    });

    testComponents('an unavailable pattern is not presented as adopted', (
      tester,
    ) async {
      tester.pumpComponent(
        AdaptiveExecutionPolicyPanel(
          status: const AdaptiveUiStatus('No adopted design'),
          requirements: const [],
          patterns: const [
            AdaptivePatternStatusView(
              code: 'P01',
              state: 'NOT_AVAILABLE',
              detail: 'No exact EGD-CS policy has been prepared or adopted.',
            ),
          ],
        ),
      );

      expect(find.text('Not available'), findsOneComponent);
      expect(find.text('Adopted'), findsNothing);
    });

    testComponents(
      'Stage 5 displays pattern status without publish authority',
      (tester) async {
        tester.pumpComponent(
          AdaptivePublicationPanel(
            status: const AdaptiveUiStatus('Ready to publish'),
            requirements: const [],
            backendReady: true,
            releasePublished: false,
            currentBinding: true,
            patterns: const [
              AdaptivePatternStatusView(
                code: 'P04',
                state: 'ADOPTED',
                detail: 'Early completion policy: EARLY/1.',
              ),
            ],
          ),
        );

        expect(find.text('P04 Early completion'), findsOneComponent);
        expect(find.text('Adopted'), findsOneComponent);
        expect(find.text('Publish Questionnaire'), findsOneComponent);
      },
    );
  });
}
