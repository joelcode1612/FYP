// Presentation-only verification for the guided Stage 2 copy.
import 'package:test/test.dart';

import 'package:sitewise_jaspr_web/features/assessment/presentation/components/guided_assessment_presentation.dart';

void main() {
  group('guided Stage 2 presentation copy', () {
    test('friendly headings cover the restored V3 main questions', () {
      expect(guidedHeading('F2', 'What type of F&B business are you planning?'),
          'What would you like to open?');
      expect(guidedHeading('A3', 'How do you intend to differentiate?'),
          'How will your business stand out?');
      expect(guidedHeading('D1', 'Registered stem'),
          'Have customers confirmed your competitive advantage?');
    });

    test('M2V2 gets friendly headings too', () {
      expect(guidedHeading('M2V2-06', 'What aspect do you currently plan...'),
          'What will your concept focus on?');
      expect(guidedHeading('M2V2-19', 'What stage is your cafe business at?'),
          'What stage is your business at?');
      expect(guidedCategory('M2V2-06'), 'Business details');
    });

    test('unknown keys keep the authoritative server wording', () {
      expect(guidedHeading('NEW-01', 'Server stem'), 'Server stem');
      expect(guidedCategory('NEW-01'), 'Supporting details');
    });

    test('F2 option descriptions are presentation copy only', () {
      expect(guidedOptionHint('F2', 'Café'),
          'Coffee, drinks and light meals.');
      expect(guidedOptionHint('F2', 'Restaurant'), 'Main meals and dining.');
      expect(guidedOptionHint('F2', 'Fast food'), 'Quick-service meals.');
      expect(guidedOptionHint('F2', 'Bakery, dessert or beverage shop'),
          'Bread, desserts or drinks.');
      expect(guidedOptionHint('F2', 'Not decided'),
          'Still exploring your options.');
      expect(guidedOptionHint('A3', 'Price'), isNull);
    });

    test('supplementary composite fields are not counted as main questions', () {
      expect(guidedIsMainQuestion('F1'), isTrue);
      expect(guidedIsMainQuestion('A6'), isTrue);
      expect(guidedIsMainQuestion('D1'), isTrue);
      // M2V2 has its own 19-item instrument; its count comes from the server.
      expect(guidedIsMainQuestion('M2V2-01'), isTrue);
      expect(guidedIsMainQuestion('M2V2-19'), isTrue);
      expect(guidedIsMainQuestion('V3_DETAILS'), isFalse);
      expect(guidedIsMainQuestion('V3_SETUP'), isFalse);
      expect(guidedCategory('A1'), 'Follow-up question');
      expect(guidedCategory('D1'), 'Strategy evidence');
    });
  });
}
