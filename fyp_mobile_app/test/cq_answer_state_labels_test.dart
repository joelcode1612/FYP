import 'package:flutter_test/flutter_test.dart';
import 'package:fyp/features/assessment/presentation/cq_session_page.dart';

void main() {
  test('server answer states are shown as respondent-facing wording', () {
    expect(cqAnswerStateLabel('ANSWERED_SUBSTANTIVE'), 'Answer saved');
    expect(cqAnswerStateLabel('ANSWERED_NON_SUBSTANTIVE'), 'Answer recorded');
    expect(cqAnswerStateLabel('SKIPPED'), 'Skipped');
    expect(cqAnswerStateLabel('REFUSED'), 'Prefer not to answer');
    expect(cqAnswerStateLabel('INVALID'), 'Not counted');
    expect(cqAnswerStateLabel('SHOWN_NO_ANSWER'), 'No answer saved');
    expect(cqAnswerStateLabel('NOT_SHOWN'), 'Not shown');
  });

  test('unknown states remain visible but are not emitted as uppercase codes', () {
    expect(cqAnswerStateLabel('FUTURE_STATE'), 'future state');
  });
}
