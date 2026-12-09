/// The section-header status chip, rendered.
///
/// The derivation is tested separately; this file checks the thing the owner
/// actually sees: that a completed section shows the blue check and the word,
/// that a non-completed section does not borrow either, and that the label the
/// derivation produced is the label printed.
library;

import 'package:jaspr_test/jaspr_test.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_section_status.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_section_status_chip.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

void main() {
  group('the completion chip', () {
    testComponents('a completed section shows the blue check and its label',
        (tester) async {
      tester.pumpComponent(
        const Stage4SectionStatusChip(
          Stage4SectionIndicator(Stage4SectionStatus.completed),
        ),
      );

      expect(find.text('Completed'), findsOneComponent);
      // The icon renders as a Material Symbols ligature, so the glyph name is
      // itself text in the tree — asserting on it proves which icon was used.
      expect(find.text('check_circle'), findsOneComponent);
    });

    testComponents('Section 1 shows Confirmed, not Completed', (tester) async {
      tester.pumpComponent(
        const Stage4SectionStatusChip(
          Stage4SectionIndicator(
            Stage4SectionStatus.completed,
            text: 'Confirmed',
          ),
        ),
      );

      expect(find.text('Confirmed'), findsOneComponent);
      expect(find.text('Completed'), findsNothing);
    });

    testComponents('a waiting section shows no check', (tester) async {
      tester.pumpComponent(
        Stage4SectionStatusChip(
          Stage4SectionIndicator(
            Stage4SectionStatus.waiting,
            text: 'Waiting — 3 of 12 selected',
          ),
        ),
      );

      expect(find.text('Waiting — 3 of 12 selected'), findsOneComponent);
      expect(find.byType(Icon), findsNothing);
      expect(find.text('check_circle'), findsNothing);
    });

    testComponents('a failed section shows the error mark, not the check',
        (tester) async {
      tester.pumpComponent(
        Stage4SectionStatusChip(
          Stage4SectionIndicator(
            Stage4SectionStatus.failed,
            text: 'Failed — readiness could not be read',
          ),
        ),
      );

      expect(find.text('error'), findsOneComponent);
      expect(find.text('check_circle'), findsNothing);
    });

    testComponents('an unavailable section shows the offline mark', (tester) async {
      tester.pumpComponent(
        Stage4SectionStatusChip(
          Stage4SectionIndicator(
            Stage4SectionStatus.unavailable,
            text: 'Unavailable — readiness not reported',
          ),
        ),
      );

      expect(find.text('cloud_off'), findsOneComponent);
      expect(find.textContaining('Unavailable'), findsOneComponent);
    });
  });
}
