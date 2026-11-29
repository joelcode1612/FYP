import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

/// What the initial question set will be built from, and why it is that size.
///
/// Two facts the owner cannot infer from a button label:
///
/// 1. **Which objectives** the initial set will use. The brief forbids asking
///    for the same objectives twice, so this is a *display* of the Stage 3
///    decision, not a selection.
/// 2. **How many questions that implies.** The QG contract authorises exactly
///    one attempt per objective per confirmed revision — `qg_authorization.issue`
///    refuses a second with `QG_AUTHORIZATION_ALREADY_SPENT` — so the initial
///    set is one question per eligible objective, not an arbitrary number.
///
/// When that total falls short of the target, the shortfall is stated here with
/// its cause rather than padded with a question the research does not support.
/// §4 of the brief requires exactly that: the target is functional, not a licence
/// to fabricate.
class StageFourInitialScope extends StatelessComponent {
  const StageFourInitialScope({
    super.key,
    required this.objectives,
    required this.questionCountFor,
    required this.target,
    this.onGenerate,
    this.busy = false,
    this.busySeconds = 0,
    this.explanation,
    this.notice,
  });

  /// The approved objectives the initial set will be generated from. Each entry
  /// carries at least `objective_id`, `exact_text` and `proposal_id`.
  final List<Map<String, dynamic>> objectives;

  /// How many questions already exist for one objective. Supplied by the caller
  /// so this component never reaches the network.
  final int Function(Map<String, dynamic>) questionCountFor;

  /// The functional target the brief asks for.
  final int target;

  final void Function()? onGenerate;
  final bool busy;
  final int busySeconds;

  /// Why the set is smaller than [target]. Only shown when it actually is.
  final String? explanation;

  /// An unrelated read problem (e.g. the proposal list could not be loaded).
  final String? notice;

  @override
  Component build(BuildContext context) {
    final generated = objectives.fold<int>(
      0,
      (sum, objective) => sum + questionCountFor(objective),
    );
    final outstanding = [
      for (final objective in objectives)
        if (questionCountFor(objective) == 0) objective,
    ];
    final short = objectives.length < target;
    final ready = outstanding.isEmpty;

    return section(classes: 'p1-card p1-scope', [
      div(classes: 'p1-filterbar', [
        div(classes: 'p1-filterbar__left', [
          h3(classes: 'p1-card__title', [
            Component.text('Initial Research Questions'),
          ]),
          span(classes: 'p1-filterbar__count', [
            Component.text('($generated)'),
          ]),
        ]),
      ]),
      if (notice != null)
        p(classes: 'p1-notice p1-notice--warn', [
          Component.text(notice!),
        ]),
      if (objectives.isEmpty && notice == null)
        p(classes: 'p1-notice p1-notice--soft', [
          strong(classes: 'p1-notice__title', [
            Component.text('No approved objective'),
          ]),
          Component.text(
            'The initial question set is built from the research objectives you '
            'approved at Stage 3. None is approved for this confirmation yet, '
            'so there is nothing to generate from.',
          ),
        ]),
      if (objectives.isNotEmpty) ...[
        p(classes: 'p1-muted', [
          Component.text(
            'These are the research objectives you approved at Stage 3. Each one '
            'is used once: the question-generation contract authorises a single '
            'attempt per objective for this confirmation, so the initial set is '
            'one question per objective.',
          ),
        ]),
        div(classes: 'p1-scope__list', [
          for (final objective in objectives)
            _row(objective, questionCountFor(objective)),
        ]),
        // The shortfall is a research finding, so it is stated with its cause.
        // Filling the gap with a question the evidence does not support would be
        // the fabrication the brief rules out.
        if (short && explanation != null)
          p(classes: 'p1-notice p1-notice--soft', [
            strong(classes: 'p1-notice__title', [
              Component.text(
                '${objectives.length} of $target questions available',
              ),
            ]),
            Component.text(explanation!),
          ]),
        if (ready)
          p(classes: 'p1-muted', [
            Component.text(
              'Every approved objective already has a question. Generate again '
              'only after adding an objective at Stage 3.',
            ),
          ])
        else
          div(classes: 'p1-scope__actions', [
            button(
              attributes: const {'type': 'button'},
              classes: 'p1-btn p1-btn--primary',
              onClick: busy || onGenerate == null ? null : onGenerate,
              [
                Component.text(
                  busy
                      ? 'Generating… ${busySeconds}s'
                      : 'Generate research questions',
                ),
              ],
            ),
            p(classes: 'p1-muted', [
              Component.text(
                'The server re-checks each objective\'s eligibility and your '
                'question-generation permission before anything is sent. An '
                'ineligible or unauthorised objective is refused with its own '
                'reason and no model is called for it.',
              ),
            ]),
          ]),
      ],
    ]);
  }

  Component _row(Map<String, dynamic> objective, int count) {
    final label = _s(objective['objective_id']);
    final text = _s(objective['exact_text']);
    return div(classes: 'p1-scope__row', [
      div(classes: 'p1-scope__main', [
        p(classes: 'p1-scope__id', [Component.text(label)]),
        p(classes: 'p1-scope__text', [Component.text(text)]),
      ]),
      // "Waiting" rather than "0": a zero reads as a failure, and nothing has
      // failed — the objective simply has not been used yet.
      span(
        classes: count > 0 ? 'p1-scope__state p1-scope__state--done'
            : 'p1-scope__state',
        [
          Component.text(
            count > 0
                ? '$count question${count == 1 ? '' : 's'}'
                : 'Awaiting generation',
          ),
        ],
      ),
    ]);
  }

  static String _s(Object? value) => value is String ? value : '';
}
