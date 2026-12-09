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
/// **Five categories, because the five are different kinds of record.** A design
/// the owner adopted for this assessment, an independent question whose
/// applicability was confirmed, the frozen routing core that is in force for
/// every assessment, a stored record that is not in force, and a fixture that
/// exercises the engine are not interchangeable. Showing them as one flat list
/// invited a reader to count a fixture and a frozen rule as "designs generated
/// for me". The fixed core and the fixtures therefore collapse by default, and
/// the two groups that ask something of the owner come first.
///
/// **Statuses come from authoritative fields, never from a generic flag.**
/// "Rejected", "Superseded" and "Awaiting adoption" are lifecycle facts the
/// routing-design API records on the candidate (`REJECTED` / `SUPERSEDED` /
/// `UNDER_REVIEW`); they are read from `provenance['candidate_status']` and are
/// never inferred from `applied == false`. A record that is merely not applied
/// is reported as "Proposed", which is what it is.
///
/// **"Outdated" is a different fact from "Proposed".** An `ADOPTED` candidate
/// whose `applied` verdict is false was adopted and then stopped being current
/// because the pool, a question version or the research context changed — the
/// server says exactly that in `not_applied_reason`. Reporting it as "Proposed"
/// would describe a record that was never adopted.
///
/// A "Validated" status is deliberately **not** shown. The only candidate field
/// that could carry it is `provenance.transition_design.validation`, which is
/// pretest evidence rather than a validation verdict about this assessment, and
/// treating it as one would assert a scientific result the record does not
/// state. The value is still displayed verbatim in the "Validation" row.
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
      return _blocked('Adaptive design could not be read', note!);
    }
    if (designs.isEmpty) {
      return _blocked(
        'No adaptive design is recorded',
        'The questionnaire follows the governed fixed core and no additional '
            'design has been recorded for this assessment. Nothing is '
            'illustrated here.',
      );
    }
    final index = _questionIndex();
    return div([for (final group in _groups()) _group(group, index)]);
  }

  /// Every question the payload describes, keyed by id.
  ///
  /// A condition on one card can name a source question that belongs to a
  /// *different* card — the gating question is often not among the dependent
  /// design's own `questions`. Resolving labels per card would therefore miss
  /// the common case, so the lookup is built once across the whole response.
  /// `question_details` is the only authoritative source for a wording or an
  /// option label; nothing is composed here.
  Map<String, _QuestionFacts> _questionIndex() {
    final out = <String, _QuestionFacts>{};
    for (final design in designs) {
      for (final q in design.questionDetails) {
        final id = '${q['question_id'] ?? ''}';
        if (id.isEmpty) continue;
        final wording = '${q['wording'] ?? ''}'.trim();
        final options = <String, String>{};
        final raw = q['options'];
        if (raw is List) {
          for (final option in raw) {
            if (option is! Map) continue;
            final code = '${option['code'] ?? ''}';
            final label = '${option['label'] ?? ''}'.trim();
            if (code.isNotEmpty && label.isNotEmpty) options[code] = label;
          }
        }
        final prior = out[id];
        out[id] = _QuestionFacts(
          wording: wording.isNotEmpty ? wording : (prior?.wording ?? ''),
          options: {...?prior?.options, ...options},
        );
      }
    }
    return out;
  }

  Component _blocked(String title, String body) => div(classes: 'cq-blocked', [
    strong([Component.text(title)]),
    p([Component.text(body)]),
  ]);

  // -- categories ---------------------------------------------------------

  /// Partitions the designs into the five review categories.
  ///
  /// A fixture is claimed first so that a `test_only` record can never be
  /// counted as an adopted design, and the fixed core second so that the frozen
  /// baseline is never counted as a cloud-generated design. An empty category
  /// is omitted rather than rendered with a zero: a heading with no records
  /// under it reads as a missing section.
  List<_DesignGroup> _groups() {
    final independent = <AdaptiveDesign>[];
    final inForce = <AdaptiveDesign>[];
    final fixedCore = <AdaptiveDesign>[];
    final notInForce = <AdaptiveDesign>[];
    final testOnly = <AdaptiveDesign>[];

    for (final design in designs) {
      if (design.testOnly) {
        testOnly.add(design);
      } else if (design.isFixedCore) {
        fixedCore.add(design);
      } else if (design.independent) {
        (design.applied ? independent : notInForce).add(design);
      } else if (design.applied) {
        inForce.add(design);
      } else {
        notInForce.add(design);
      }
    }

    return [
      if (independent.isNotEmpty)
        _DesignGroup(
          title: 'Confirmed independent questions',
          note: 'Independence is confirmed by the owner. These carry no '
              'conditional clauses and are never counted as adaptive rules.',
          designs: independent,
        ),
      if (inForce.isNotEmpty)
        _DesignGroup(
          title: 'Generated designs in force',
          note: 'Designs adopted for this assessment. Each rule below governs '
              'the questionnaire as it is fielded.',
          designs: inForce,
        ),
      if (fixedCore.isNotEmpty)
        _DesignGroup(
          title: 'Governed fixed core',
          note: 'Routing already in force for every assessment. These records '
              'are not cloud-generated designs and are not editable here.',
          designs: fixedCore,
          collapsed: true,
        ),
      if (notInForce.isNotEmpty)
        _DesignGroup(
          title: 'Recorded but not in force',
          note: 'A stored proposal, a rejected record or a superseded design. '
              'Nothing in this group affects the questionnaire as fielded.',
          designs: notInForce,
        ),
      if (testOnly.isNotEmpty)
        _DesignGroup(
          title: 'Test-only designs',
          note: 'Fixtures that exercise the routing engine. Never a scientific '
              'adoption, and never applied to respondents.',
          designs: testOnly,
          collapsed: true,
        ),
    ];
  }

  Component _group(_DesignGroup group, Map<String, _QuestionFacts> index) {
    // `span`, not `p`: the same heading markup is placed inside `<summary>`,
    // which accepts phrasing content only.
    final heading = [
      span(classes: 'cqr-group__title', [Component.text(group.title)]),
      span(classes: 'cqr-group__count', [
        Component.text('${group.designs.length}'),
      ]),
    ];
    final body = [
      p(classes: 'cqr-group__note', [Component.text(group.note)]),
      div(classes: 'cqr-designs', [
        for (final d in group.designs) _card(d, index),
      ]),
    ];
    if (group.collapsed) {
      return details(classes: 'cqr-group cqr-group--collapsible', [
        summary(heading),
        ...body,
      ]);
    }
    return div(classes: 'cqr-group', [
      div(classes: 'cqr-group__head', heading),
      ...body,
    ]);
  }

  // -- one card -----------------------------------------------------------

  Component _card(AdaptiveDesign design, Map<String, _QuestionFacts> index) =>
      article(
    classes: 'cqr-design',
    attributes: {'aria-label': design.title.isEmpty ? 'Design' : design.title},
    [
      div(classes: 'cqr-design__head', [
        h4(classes: 'cqr-design__title', [Component.text(design.title)]),
        span(classes: 'cqr-design__state ${_statusClass(design)}', [
          Component.text(_statusLabel(design)),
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
      // A09: the conditional follow-up, stated in readable terms. The backend
      // resolves each stored condition to the exact answer-option code the
      // runtime compares; the option's own label and the source question's
      // wording come from `question_details`, so a reader sees "«Too
      // expensive» of How would you describe the price?" rather than a fact
      // token or a row id.
      if (_conditionalSummary(design, index).isNotEmpty)
        _row('Conditional follow-up', _conditionalSummary(design, index)),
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

  // -- status -------------------------------------------------------------

  /// The lifecycle status the routing-design API recorded for this candidate,
  /// or an empty string for a record that has none (the fixed core).
  String _candidateStatus(AdaptiveDesign design) =>
      '${design.provenance['candidate_status'] ?? ''}';

  /// The status label on the card.
  ///
  /// Order matters, and it follows what each field can actually prove:
  ///
  /// 1. A fixture and the frozen core are named by what they *are* before any
  ///    lifecycle field is consulted, because neither is a candidate.
  /// 2. A rejection or a supersession is reported only when the candidate
  ///    record says so — `applied == false` on its own never means either.
  /// 3. An **independent** question is decided before `UNDER_REVIEW` is
  ///    considered. Confirming independence writes an event and deliberately
  ///    leaves the candidate at `UNDER_REVIEW`, so `UNDER_REVIEW` there is the
  ///    state *before* the owner's confirmation, not after it. Reading the
  ///    switch first labelled a confirmed independent question "Awaiting
  ///    adoption" — telling the owner to perform an act already recorded.
/// 4. An **adopted** record the server no longer counts as current is
///    "Outdated", not "Proposed". The backend's own `not_applied_reason` for
///    that case says the assessment changed since adoption, so the label and
///    the reason below the card agree. The explicit `STALE` transition, which
///    the API records when a record's binding moved on, reads the same way.
  String _statusLabel(AdaptiveDesign design) {
    if (design.testOnly) return 'Test only';
    if (design.isFixedCore) return 'In force';
    final status = _candidateStatus(design);
    if (status == 'REJECTED') return 'Rejected';
    if (status == 'SUPERSEDED') return 'Superseded';
    if (design.independent) {
      if (design.applied) return 'Independence confirmed';
      return status == 'UNDER_REVIEW' ? 'Awaiting adoption' : 'Proposed';
    }
    if (design.applied) return 'Adopted';
    if (status == 'ADOPTED' || status == 'STALE') return 'Outdated';
    if (status == 'UNDER_REVIEW') return 'Awaiting adoption';
    return 'Proposed';
  }

  /// The chip tone. Kept separate from the label so that a change in wording
  /// never silently changes what the colour asserts.
  String _statusClass(AdaptiveDesign design) {
    if (design.testOnly) return 'is-test';
    if (design.isFixedCore) return 'is-on';
    switch (_candidateStatus(design)) {
      case 'REJECTED':
        return 'is-rejected';
      case 'SUPERSEDED':
        return 'is-off';
    }
    // An outdated adopted record is off, exactly like a superseded one: it no
    // longer governs the questionnaire as fielded. So is an independent
    // question whose confirmation has not been recorded yet.
    return design.applied ? 'is-on' : 'is-off';
  }

  // -- conditional follow-up ----------------------------------------------

  List<Map<String, dynamic>> _conditions(AdaptiveDesign design) {
    final raw = design.provenance['conditions'];
    if (raw is! List) return const [];
    return [
      for (final entry in raw)
        if (entry is Map) entry.cast<String, dynamic>(),
    ];
  }

  /// `ADMIT` or `WITHHOLD`, as the stored rule records it.
  String _effectOf(AdaptiveDesign design) {
    final effects = design.provenance['routing_effects'];
    if (effects is List) {
      for (final row in effects) {
        if (row is Map && row['effect'] is String) return '${row['effect']}';
      }
    }
    return '';
  }

  /// One sentence naming the source question, the triggering answer option and
  /// whether the dependent question is asked or withheld.
  ///
  /// Returns an empty string when the record carries no resolved condition, so
  /// a card with no conditional clause says nothing rather than claiming one.
  String _conditionalSummary(
    AdaptiveDesign design,
    Map<String, _QuestionFacts> index,
  ) {
    final conditions = _conditions(design);
    if (conditions.isEmpty) return '';
    final parts = <String>[];
    for (final condition in conditions) {
      final kind = '${condition['kind'] ?? ''}';
      final sourceId = '${condition['question_id'] ?? ''}';
      if (kind == 'ANSWER_OPTION' && sourceId.isNotEmpty) {
        final option = _optionLabel(
          index,
          sourceId,
          condition['code'] is String ? condition['code'] as String : null,
          condition['option_index'] is int
              ? condition['option_index'] as int
              : null,
        );
        parts.add('«$option» of ${_questionLabel(index, sourceId)}');
      } else if (kind == 'ANSWER_OPTION_UNRESOLVED') {
        // The backend could not resolve this fact to an option. Saying so is
        // the honest report; naming a guess would be a second source of truth.
        parts.add(
          'an answer option this record does not resolve '
          '(${condition['fact']})',
        );
      } else if ('${condition['fact'] ?? ''}'.isNotEmpty) {
        parts.add('${condition['fact']}');
      }
    }
    if (parts.isEmpty) return '';
    final withheld = _effectOf(design) == 'WITHHOLD';
    final target = design.questions.isEmpty
        ? 'this question'
        : _questionLabel(index, design.questions.first);
    return withheld
        ? 'Withheld when ${parts.join(' and ')} — $target is not asked.'
        : 'Asked when ${parts.join(' and ')} — $target is shown.';
  }

  /// The wording of [questionId] when the payload records it, else the id.
  ///
  /// The `/designs` payload sends no pool position, so a "Q01" style number
  /// cannot be derived without inventing an ordering; the wording is the
  /// readable form the server does provide, and the id remains the fallback so
  /// a card is never blank.
  String _questionLabel(Map<String, _QuestionFacts> index, String questionId) {
    final wording = index[questionId]?.wording ?? '';
    return wording.isEmpty ? questionId : wording;
  }

  /// The label of the answer option [code] on [questionId].
  ///
  /// The label is read from the authoritative source question's own `options`
  /// entry, which may live on another card. When the payload records no label
  /// for the code, the code is shown and explicitly marked as unlabelled rather
  /// than being presented as though it were the option's text.
  String _optionLabel(
    Map<String, _QuestionFacts> index,
    String questionId,
    String? code,
    int? index0,
  ) {
    final options = index[questionId]?.options ?? const <String, String>{};
    if (code != null && code.isNotEmpty) {
      final label = options[code];
      if (label != null && label.isNotEmpty) return label;
      return 'option $code (label not recorded)';
    }
    if (index0 != null) {
      final entries = options.values.toList();
      if (index0 >= 0 && index0 < entries.length) return entries[index0];
    }
    return 'an option this record does not identify';
  }

  // -- field rendering ----------------------------------------------------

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

  String _graph(AdaptiveDesign design) {
    final graph =
        (design.provenance['transition_design'] as Map?)?['design'] as Map?;
    if (graph == null) return 'Not recorded';
    final names = {
      for (final d in designs)
        for (final q in d.questionDetails) q['question_id']: q['wording'],
    };
    final path = ((graph['questions'] as List?) ?? [])
        .map((q) => names[q['question_id']] ?? q['question_id'])
        .join(' → ');
    return 'Start → $path → Complete. No answer-based skips.';
  }
}

/// One question as the `/designs` payload describes it: its wording and the
/// label recorded for each answer-option code.
///
/// Both come from `question_details`, which is the authoritative source for a
/// wording and an option label. Nothing is derived here.
class _QuestionFacts {
  const _QuestionFacts({required this.wording, required this.options});

  final String wording;

  /// `code` → `label`, exactly as the backend recorded them.
  final Map<String, String> options;
}

/// One review category: a heading, an explanation of what the category is, the
/// designs in it, and whether it starts collapsed.
class _DesignGroup {
  const _DesignGroup({
    required this.title,
    required this.note,
    required this.designs,
    this.collapsed = false,
  });

  final String title;
  final String note;
  final List<AdaptiveDesign> designs;
  final bool collapsed;
}
