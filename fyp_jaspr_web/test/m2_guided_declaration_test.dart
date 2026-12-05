import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_test/jaspr_test.dart';
import 'package:shared_logic/shared_logic.dart';
import 'package:sitewise_jaspr_web/core/di/app_locator.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/m2_workflow_panel.dart';

const _mid = '00000000-0000-4000-8000-000000000011';
const _iid = '00000000-0000-4000-8000-000000000012';

/// A Restored V3 shaped payload: five required main questions, one adaptive
/// question the routing did not select, and the two supporting composites.
///
/// The transport is synthetic; the component, its schema reading and its
/// persistence rules are the real ones.
class _GuidedClient extends ApiClient {
  _GuidedClient({required this.answerFirst, this.adaptiveApplies = false});

  /// Whether F1 already has a saved answer. Everything else is always answered,
  /// so exactly one required answer is outstanding when this is false.
  final bool answerFirst;

  /// Whether deterministic routing selected A1 for this assessment.
  final bool adaptiveApplies;

  final calls = <String>[];

  Map<String, dynamic> _item(
    String key,
    String text, {
    String kind = 'SINGLE',
    String requiredness = 'REQUIRED',
    bool required = true,
    bool applicable = true,
    Map<String, dynamic>? optionValues,
  }) => {
    'id': 'item-$key',
    'instrument_id': _iid,
    'item_key': key,
    'question_text': text,
    'answer_kind': kind,
    'requiredness': requiredness,
    'effective_required': required,
    'applicable': applicable,
    'allowed_states': ['ANSWERED', 'NOT_PROVIDED'],
    'option_values':
        optionValues ??
        {
          'options': [
            {'code': 'A', 'label': 'Option A'},
            {'code': 'B', 'label': 'Option B'},
          ],
        },
    'effective_options': ['A', 'B'],
    'option_labels': {'A': 'Option A', 'B': 'Option B'},
  };

  @override
  Future<Map<String, dynamic>> get(
    String path, {
    Map<String, String>? query,
  }) async {
    calls.add('GET $path');
    if (path == '/api/v1/m2/assessments') {
      return {
        'contract_version': 'm2-assessment-list/1',
        'items': [
          {'id': _mid},
        ],
      };
    }
    if (path.endsWith('/$_mid')) {
      final answers = <String, dynamic>{
        for (final key in ['F2', 'F3', 'F4', 'F5'])
          key: {
            'id': 'answer-$key',
            'assessment_id': _mid,
            'item_version_id': 'item-$key',
            'assessment_revision': 3,
            'answer_state': 'ANSWERED',
            'value_json': key == 'F5' ? ['A'] : 'A',
          },
        if (answerFirst)
          'F1': {
            'id': 'answer-F1',
            'assessment_id': _mid,
            'item_version_id': 'item-F1',
            'assessment_revision': 3,
            'answer_state': 'ANSWERED',
            'value_json': 'A',
          },
      };
      return {
        'assessment': {
          'id': _mid,
          'instrument_id': _iid,
          'revision': 3,
          'confirmed_revision': null,
        },
        'instrument': {
          'id': _iid,
          'version_tag': 'M2V3-RESTORED-06c074e10dc6',
        },
        'items': [
          _item('F1', 'Authoritative F1 stem'),
          _item('F2', 'Authoritative F2 stem'),
          _item('F3', 'Authoritative F3 stem'),
          _item('F4', 'Authoritative F4 stem'),
          _item('F5', 'Authoritative F5 stem', kind: 'MULTI'),
          // Not selected by the deterministic routing unless [adaptiveApplies]
          // says otherwise: it must not appear, and it must not be counted as
          // an outstanding requirement when it does not apply.
          _item(
            'A1',
            'Adaptive stem selected by routing',
            requiredness: 'CONDITIONAL',
            required: adaptiveApplies,
            applicable: adaptiveApplies,
          ),
          _item(
            'V3_DETAILS',
            'Supporting business details â€” optional context',
            kind: 'COMPOSITE',
            requiredness: 'OPTIONAL',
            required: false,
            optionValues: {
              'options': <dynamic>[],
              'value_schema': {
                'fields': [
                  {
                    'name': 'products',
                    'label': 'Planned product categories',
                    'type': 'MULTI',
                    'values': ['Coffee and tea', 'Bread and pastries'],
                  },
                  {
                    'name': 'services',
                    'label': 'Planned service formats',
                    'type': 'MULTI',
                    'values': ['Dine-in', 'Takeaway'],
                  },
                ],
              },
            },
          ),
          _item(
            'V3_SETUP',
            'Optional monthly rental limit',
            kind: 'COMPOSITE',
            requiredness: 'OPTIONAL',
            required: false,
            optionValues: {
              'options': <dynamic>[],
              'value_schema': {
                'fields': [
                  {
                    'name': 'budget',
                    'label': 'Monthly rental limit (RM)',
                    'type': 'AMOUNT_MYR',
                  },
                ],
              },
            },
          ),
        ],
        'answers': answers,
      };
    }
    return {};
  }

  @override
  Future<Map<String, dynamic>> put(
    String path,
    Map<String, dynamic> body,
  ) async {
    calls.add('PUT $path');
    return {'revision': 4};
  }

  @override
  dynamic noSuchMethod(Invocation invocation) =>
      throw StateError('Unexpected call: ${invocation.memberName}');
}

Finder _css(String name) => find.byElementPredicate(
  (element) =>
      element is DomElement &&
      (element.component.classes ?? '').split(' ').contains(name),
);

Finder _button(String label) =>
    find.ancestor(of: find.text(label), matching: find.tag('button'));

/// True when the matched DOM element carries [name] in its class list.
bool _hasClass(Finder finder, String name) {
  final elements = finder.evaluate();
  if (elements.isEmpty) return false;
  final element = elements.first;
  if (element is! DomElement) return false;
  return (element.component.classes ?? '').split(' ').contains(name);
}

void main() {
  late ApiM2Repository original;
  late _GuidedClient client;

  void install({required bool answerFirst, bool adaptiveApplies = false}) {
    original = AppLocator.m2;
    client = _GuidedClient(
      answerFirst: answerFirst,
      adaptiveApplies: adaptiveApplies,
    );
    AppLocator.m2 = ApiM2Repository(client);
  }

  tearDown(() {
    AppLocator.m2 = original;
  });

  Component panel() => const M2WorkflowPanel(
    assessmentId: _mid,
    requireExplicitId: true,
    embedded: true,
    marketplaceAssessmentId: '00000000-0000-4000-8000-000000000013',
  );

  testComponents('guided questionnaire shows one question and gates Continue', (
    tester,
  ) async {
    install(answerFirst: false);
    tester.pumpComponent(panel());
    await tester.pump();

    // CP-01: one question at a time, and only the current one is on screen.
    expect(_css('guided-m2__question'), findsOneComponent);
    expect(find.text('Question 1 of 5'), findsOneComponent);
    expect(find.text('What\'s your business experience?'), findsOneComponent);
    expect(find.text('What would you like to open?'), findsNothing);
    // An adaptive question the routing did not select is not in the sequence.
    expect(find.text('Adaptive stem selected by routing'), findsNothing);

    // CP-01: no technical instrument/revision banner in the primary surface.
    // Provenance survives only inside the collapsed disclosure.
    expect(find.textContaining('V3 presentation'), findsNothing);
    expect(_css('guided-m2__provenance'), findsOneComponent);

    // CP-02: a required, unanswered question blocks forward navigation.
    expect(_hasClass(_button('Continue'), 'is-disabled'), isTrue);
    expect(find.text('Select an answer to continue'), findsOneComponent);

    // CP-03: supporting details are a collapsed section, not inline fields.
    expect(_css('guided-m2__support'), findsOneComponent);
    expect(_css('guided-m2__section'), findsNothing);
    expect(find.text('Supporting business details'), findsOneComponent);

    // CP-04: outstanding required answers are counted, inapplicable ones are not.
    expect(find.text('1 answer(s)'), findsOneComponent);
    expect(find.text('Not confirmed'), findsOneComponent);
  });

  testComponents('a saved required answer unlocks Continue', (tester) async {
    install(answerFirst: true);
    tester.pumpComponent(panel());
    await tester.pump();

    expect(find.text('Question 1 of 5'), findsOneComponent);
    expect(_hasClass(_button('Continue'), 'is-disabled'), isFalse);
    expect(find.text('✓ Answer saved'), findsOneComponent);
    expect(find.text('None'), findsOneComponent);
  });

  testComponents('supporting details expand into labelled sections', (
    tester,
  ) async {
    install(answerFirst: true);
    tester.pumpComponent(panel());
    await tester.pump();

    await tester.click(_button('Supporting business details'));
    await tester.pump();

    expect(find.text('Planned products'), findsOneComponent);
    expect(find.text('Service formats'), findsOneComponent);
    expect(find.text('Monthly Rental Budget'), findsOneComponent);
    await tester.click(_button('Monthly Rental Budget'));
    await tester.pump();
    expect(find.text('Maximum Monthly Rent'), findsOneComponent);
    expect(find.text('RM 2,000'), findsOneComponent);
    expect(find.text('Clear input'), findsOneComponent);
    // Sections start closed; opening one reveals only that section's fields.
    expect(find.text('Planned product categories'), findsNothing);
    await tester.click(_button('Planned products'));
    await tester.pump();
    expect(find.text('Planned product categories'), findsOneComponent);
    expect(find.text('Planned service formats'), findsNothing);
    // Optional supporting details never block the questionnaire.
    expect(_hasClass(_button('Continue'), 'is-disabled'), isFalse);
  });

  testComponents('adaptive applicability moves the question count', (
    tester,
  ) async {
    // Same saved answers, but the deterministic routing now selects A1. The
    // questionnaire must report six questions, not seven, and the follow-up
    // must be reachable by continuing.
    install(answerFirst: true, adaptiveApplies: true);
    tester.pumpComponent(panel());
    await tester.pump();

    expect(find.text('Question 1 of 6'), findsOneComponent);
    expect(find.text('0 of 1 answered'), findsOneComponent);
    for (var i = 0; i < 5; i++) {
      await tester.click(_button('Continue'));
      await tester.pump();
    }
    expect(find.text('Adaptive stem selected by routing'), findsOneComponent);
    expect(find.text('Question 6 of 6'), findsOneComponent);
    // An unanswered required follow-up blocks the final step.
    expect(_hasClass(_button('Review answers'), 'is-disabled'), isTrue);
  });
}
