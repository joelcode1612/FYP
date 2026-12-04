import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';

/// The individual Adaptive Questionnaire Design cards.
///
/// **One card per design.** Each carries the six fields a reader needs in order
/// to judge the design rather than merely count it: the title, the research
/// objectives it serves, the questions it governs, its adaptive rule, what it
/// contributes and what it cannot support.
///
/// **Nothing is composed here.** Every string is the server's: the rule is
/// rendered by the backend from the governed predicate clauses, the contribution
/// and limitation are copied from the contract or the stored record, and the
/// applied verdict is the backend's. A card that assembled its own sentences
/// would be a second source of truth about the design.
///
/// **The frozen core and the additional designs are shown as what they are.** A
/// fixed-core card describes routing that is already in force and is not
/// editable from this page. An additional card is labelled with its own status,
/// and the three cases that must never be read as "applied" are labelled
/// explicitly: a TEST ONLY fixture, a design that is no longer current, and a
/// design that is merely proposed.
///
/// **What is absent on purpose.** No routing graph, no coverage matrix, no
/// decision table, no raw model output, no gate token, no receipt. Those are the
/// working material of a review; a reader of the report needs the design, not
/// the machinery.
class AdaptiveDesignCards extends StatelessComponent {
  const AdaptiveDesignCards({
    required this.designs,
    this.note,
    this.onConfirmIndependent,
    super.key,
  });

  final List<AdaptiveDesign> designs;

  /// The server's refusal or transport message when the read failed. Shown
  /// instead of cards: an empty list after a failed read would say "no design
  /// exists", which is a different claim.
  final String? note;
  final void Function(AdaptiveDesign)? onConfirmIndependent;

  @override
  Component build(BuildContext context) {
    if (note != null) {
      return div(classes: 'cq-blocked', [
        strong([Component.text('Adaptive design could not be read')]),
        p([Component.text(note!)]),
      ]);
    }
    if (designs.isEmpty) {
      return div(classes: 'cq-blocked', [
        strong([Component.text('No adaptive design is recorded')]),
        p([
          Component.text(
            'The questionnaire follows the governed fixed core and no additional '
            'design has been recorded for this assessment. Nothing is '
            'illustrated here.',
          ),
        ]),
      ]);
    }
    return div(classes: 'cqr-designs', [
      for (final design in designs) _card(design),
    ]);
  }

  Component _card(AdaptiveDesign design) => article(
    classes: 'cqr-design',
    attributes: {'aria-label': design.title.isEmpty ? 'Design' : design.title},
    [
      div(classes: 'cqr-design__head', [
        h4(classes: 'cqr-design__title', [Component.text(design.title)]),
        span(classes: 'cqr-design__state ${_stateClass(design)}', [
          Component.text(_stateLabel(design)),
        ]),
      ]),
      _row('Related research objectives', _objectives(design)),
      _row('Related questionnaire questions', _questions(design)),
      for (final q in design.questionDetails)
        _row('Question wording', '${q['wording']}'),
      if (design.independent)
        _row(
          'Routing decision',
          'Independent — no conditional clauses required.',
        ),
      _row('Adaptive rule', design.rule),
      _row('Research contribution', design.contribution),
      _row('Research limitation', design.limitation),
      if (design.provenance['transition_design'] is Map) ...[
        _row(
          'Validation',
          '${(design.provenance['transition_design'] as Map)['validation']}',
        ),
        _row('Graph', _graph(design)),
      ],
      if (design.independent && !design.applied && onConfirmIndependent != null)
        button(
          attributes: {'type': 'button'},
          events: events(onClick: () => onConfirmIndependent!(design)),
          [Component.text('Adopt independent question')],
        ),
      if (design.testOnly)
        p(classes: 'cqr-design__flag', [
          Component.text(
            'TEST ONLY — this design exists so the routing engine can be '
            'exercised. It is not a scientific adoption and is not applied to '
            'respondents.',
          ),
        ]),
      if (!design.applied &&
          !design.testOnly &&
          design.notAppliedReason.isNotEmpty)
        p(classes: 'cqr-design__flag', [
          Component.text(design.notAppliedReason),
        ]),
    ],
  );

  Component _row(String label, String value) =>
      div(classes: 'cqr-design__row', [
        span(classes: 'cqr-design__k', [Component.text(label)]),
        span(classes: 'cqr-design__v', [
          Component.text(value.isEmpty ? 'Not recorded' : value),
        ]),
      ]);

  String _objectives(AdaptiveDesign design) {
    if (design.objectives.isEmpty) {
      // Not an omission. The repository records no verified question-to-objective
      // mapping (finding R-1), so a fixed-core card states the gap rather than
      // inferring an edge from a shared report section — which would be complete
      // for four objectives and invented for O4 and O6.
      return design.isFixedCore
          ? 'Not established — no verified mapping from this question to a '
                'fixed research objective is recorded'
          : 'None recorded for this design';
    }
    return design.objectives
        .map((o) => o.name.isEmpty ? o.id : '${o.id} — ${o.name}')
        .join(', ');
  }

  String _questions(AdaptiveDesign design) =>
      design.questions.isEmpty ? 'Not recorded' : design.questions.join(', ');

  String _stateLabel(AdaptiveDesign design) {
    if (design.independent)
      return design.applied ? 'Independence confirmed' : 'Awaiting adoption';
    if (design.testOnly) return 'Test only';
    if (design.isFixedCore) return 'In force';
    if (design.applied) return 'Applied';
    return design.notAppliedReason.startsWith('Proposed')
        ? 'Proposed'
        : 'Not applied';
  }

  String _stateClass(AdaptiveDesign design) {
    if (design.testOnly) return 'is-test';
    if (design.applied) return 'is-on';
    return 'is-off';
  }

  String _graph(AdaptiveDesign design) {
    final graph =
        (design.provenance['transition_design'] as Map?)?['design'] as Map?;
    if (graph == null) return 'Not recorded';
    final names = {
      for (final d in designs)
        for (final q in d.questionDetails) q['question_id']: q['wording'],
    };
    return 'Start → ' +
        ((graph['questions'] as List?) ?? [])
            .map((q) => names[q['question_id']] ?? q['question_id'])
            .join(' → ') +
        ' → Complete. No answer-based skips.';
  }
}
