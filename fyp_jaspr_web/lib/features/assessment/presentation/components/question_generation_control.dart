import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/copy/research_copy.dart';

/// The one control that starts a question-generation attempt.
///
/// Why this is a component and not a block of markup
/// -------------------------------------------------
/// The panel used to render **two** generate buttons under the same objective
/// heading: a legacy one keyed on an admitted M2 research-objective row, and the
/// contract-2.1 one keyed on an approved objective proposal. They had different
/// labels, different busy states, different progress bars and different failure
/// vocabularies, and only one of them could ever be reached for an objective
/// approved through the Stage 3 review. Two controls for one act is what the
/// brief calls the duplicated generation interface.
///
/// This component holds the single control. It knows nothing about which
/// objective it is for: the identity is supplied by the caller and the button
/// carries no objective code, so it is reusable for `O1`…`O6` and for additional
/// objectives alike. Eligibility, authorization and the attempt itself are
/// decided by the server on the request this button sends — the control only
/// reports that a request is in flight.
class QuestionGenerationControl extends StatelessComponent {
  const QuestionGenerationControl({
    super.key,
    required this.onGenerate,
    this.busy = false,
    this.elapsedSeconds = 0,
    this.timeoutSeconds = 90,
    this.label = 'Generate questions for this objective',
    this.busyLabel,
  });

  /// Starts one attempt. `null` disables the control.
  final void Function()? onGenerate;

  /// True while *this* objective's request is in flight.
  final bool busy;

  /// Seconds elapsed since the request was sent.
  final int elapsedSeconds;

  /// The transport budget the server actually enforces.
  final int timeoutSeconds;

  final String label;

  /// Overrides the derived `Generating… Ns` text.
  final String? busyLabel;

  @override
  Component build(BuildContext context) {
    final enabled = onGenerate != null && !busy;
    return div(classes: 'p1-genctl', [
      button(
        attributes: {
          'type': 'button',
          // The control starts an attempt; it does not grant permission. Stated
          // for assistive technology too, because the distinction matters and
          // is invisible in a screenshot.
          'aria-describedby': 'p1-genctl-note',
        },
        classes: 'p1-btn p1-btn--primary',
        onClick: enabled ? onGenerate : null,
        [
          Component.text(
            busy ? (busyLabel ?? 'Generating… ${elapsedSeconds}s') : label,
          ),
        ],
      ),
      // An attempt is not a permission. Eligibility (G-01…G-05S) and an
      // unconsumed QG authorization are re-derived by the server on this exact
      // request, so nothing here is disabled on a locally guessed verdict: a
      // refused attempt is reported with the server's own code and reserves
      // nothing.
      p(classes: 'p1-muted', attributes: const {'id': 'p1-genctl-note'}, [
        Component.text(
          'The server re-checks the objective\'s eligibility and your QG '
          'permission before anything is sent. This button grants neither: an '
          'ineligible or unauthorised objective is refused with its own reason '
          'and no model is called.',
        ),
      ]),
      if (busy) _progress(),
    ]);
  }

  /// Deliberately a *progress* indicator and not a fake percentage of "work
  /// done": the server does not report model progress, and inventing one would
  /// be the same class of lie as presenting a simulated candidate as evidence.
  /// What is shown is elapsed time against the timeout the server actually
  /// enforces, which is a fact the caller knows.
  Component _progress() {
    final remaining = timeoutSeconds - elapsedSeconds;
    final overBudget = remaining <= 0;
    final percent = ((elapsedSeconds / timeoutSeconds) * 100).clamp(0, 100);
    return div(classes: 'p1-notice p1-notice--soft', [
      p(classes: 'p1-muted', [
        Component.text(
          overBudget
              ? 'The model call has passed its ${timeoutSeconds}s transport '
                    'budget. The server will report a timeout rather than a '
                    'candidate; nothing has been approved.'
              : 'Waiting for the model. ${elapsedSeconds}s elapsed of a '
                    '${timeoutSeconds}s transport budget. The attempt is already '
                    'spent, so do not close this page and press Generate again — '
                    'that would be refused, not retried.',
        ),
      ]),
      div(classes: 'p1-progress', [
        div(
          classes: overBudget
              ? 'p1-progress__bar p1-progress__bar--over'
              : 'p1-progress__bar',
          attributes: {'style': 'width: ${percent.toStringAsFixed(1)}%'},
          const [],
        ),
      ]),
    ]);
  }
}

/// One objective offered to the additional-question generator.
///
/// Every field is a server fact the caller already holds: the objective's
/// identity, the label the server records for it (or the plain-language name of
/// its kind), the research objective sentence it stands for, and how many
/// questions already exist for it. Nothing here is derived by the selector.
final class GenerationObjectiveChoice {
  const GenerationObjectiveChoice({
    required this.objectiveId,
    required this.descriptiveLabel,
    required this.description,
    required this.questionCount,
    this.proposalId,
  });

  /// The objective's identity exactly as the server names it.
  final String objectiveId;

  /// How the objective reads to the owner — never the identifier.
  final String descriptiveLabel;

  /// The research objective sentence, verbatim.
  final String description;

  /// Questions already persisted for this objective.
  final int questionCount;

  /// The proposal that establishes the objective, when it came from one. It is
  /// what makes the eligibility question mean the same thing the generation
  /// request means.
  final String? proposalId;
}

/// Choose which objective an additional question should be generated for.
///
/// Why this is a chooser and not a second generate pipeline
/// -------------------------------------------------------
/// The brief asks for a reusable objective selector: the owner picks an
/// objective, sees what already exists for it, and then presses one Generate
/// action. Selecting is therefore **not** an act of generation — it only moves
/// the selection. The attempt itself goes through [QuestionGenerationControl],
/// the same control the initial set uses, on the same server route, with the
/// same eligibility, authorisation, validation, persistence and review path.
///
/// It is stateful for one reason only: the selection, and the per-objective
/// eligibility report the server answers. Neither is a generation attempt, and
/// neither is stored anywhere.
class ObjectiveGenerationSelector extends StatefulComponent {
  const ObjectiveGenerationSelector({
    super.key,
    required this.objectives,
    required this.onGenerate,
    this.loadEligibility,
    this.loadAttempt,
    this.busy = false,
    this.elapsedSeconds = 0,
    this.timeoutSeconds = 90,
  });

  /// The objectives that may receive an additional question.
  final List<GenerationObjectiveChoice> objectives;

  /// Starts one attempt for the selected objective. Null disables Generate.
  final void Function(GenerationObjectiveChoice objective)? onGenerate;

  /// Asks the server whether an objective can still be generated for. The
  /// selector never guesses this: an unread answer is reported as unread.
  final Future<ApiResult<QgEligibility>> Function(
    String objectiveId,
    String? proposalId,
  )?
  loadEligibility;

  /// Asks the server whether this objective's one attempt has already been
  /// taken, and whether a recovery could still be authorised.
  ///
  /// Eligibility cannot answer this: it deliberately leaves G-06 unevaluated,
  /// because G-06 is the authorisation the generate route issues itself. So an
  /// objective whose attempt is spent still reports "eligible", and without
  /// this read the selector offers a Generate button the server is certain to
  /// refuse. That is the difference between a control that explains itself and
  /// one that looks broken.
  final Future<ApiResult<QgRecoveryState>> Function(
    String objectiveId,
    String? proposalId,
  )?
  loadAttempt;

  final bool busy;
  final int elapsedSeconds;
  final int timeoutSeconds;

  @override
  State<ObjectiveGenerationSelector> createState() =>
      _ObjectiveGenerationSelectorState();
}

class _ObjectiveGenerationSelectorState
    extends State<ObjectiveGenerationSelector> {
  String? _selectedId;
  final Map<String, QgEligibility> _eligibility = {};
  final Map<String, QgRecoveryState> _attempt = {};
  final Set<String> _checking = {};

  @override
  void initState() {
    super.initState();
    _readEligibility();
  }

  @override
  void didUpdateComponent(covariant ObjectiveGenerationSelector oldComponent) {
    super.didUpdateComponent(oldComponent);
    _readEligibility();
  }

  /// One eligibility and one attempt read per objective, run concurrently. A
  /// failed read leaves the objective unread, which the row states rather than
  /// filling in.
  Future<void> _readEligibility() async {
    final loader = component.loadEligibility;
    final attemptLoader = component.loadAttempt;
    if (loader == null && attemptLoader == null) return;
    final pending = [
      for (final objective in component.objectives)
        if (objective.objectiveId.isNotEmpty &&
            !_eligibility.containsKey(objective.objectiveId) &&
            !_checking.contains(objective.objectiveId))
          objective,
    ];
    if (pending.isEmpty) return;
    for (final objective in pending) {
      _checking.add(objective.objectiveId);
    }
    await Future.wait([
      for (final objective in pending) ...[
        if (loader != null)
          loader(objective.objectiveId, objective.proposalId).then((result) {
            final report = result.value;
            if (report != null) _eligibility[objective.objectiveId] = report;
          }).catchError((_) {
            // Reported as unread, never as a passed check.
          }),
        if (attemptLoader != null)
          attemptLoader(objective.objectiveId, objective.proposalId).then((
            result,
          ) {
            final state = result.value;
            if (state != null) _attempt[objective.objectiveId] = state;
          }).catchError((_) {
            // An unread attempt state is not "no attempt was made".
          }),
      ],
    ]);
    if (!mounted) return;
    setState(() {
      for (final objective in pending) {
        _checking.remove(objective.objectiveId);
      }
    });
  }

  GenerationObjectiveChoice? get _selected {
    for (final objective in component.objectives) {
      if (objective.objectiveId == _selectedId) return objective;
    }
    return null;
  }

  @override
  Component build(BuildContext context) {
    final selected = _selected;
    return section(classes: 'p1-card p1-genobj', [
      div(classes: 'p1-filterbar', [
        div(classes: 'p1-filterbar__left', [
          h3(classes: 'p1-card__title', [
            Component.text('Generate Additional Questions'),
          ]),
          span(classes: 'p1-filterbar__count', [
            Component.text('(${component.objectives.length})'),
          ]),
        ]),
      ]),
      p(classes: 'p1-muted', [
        Component.text(
          'Choose the research objective the additional question should answer. '
          'Selecting an objective does not generate anything: it only chooses '
          'which objective the Generate action below applies to.',
        ),
      ]),
      if (component.objectives.isEmpty)
        p(classes: 'p1-notice p1-notice--soft', [
          Component.text(
            'No approved objective is available, so there is nothing to '
            'generate an additional question from.',
          ),
        ])
      else ...[
        div(classes: 's4-opts', [
          for (final objective in component.objectives) _row(objective),
        ]),
        QuestionGenerationControl(
          busy: component.busy,
          elapsedSeconds: component.elapsedSeconds,
          timeoutSeconds: component.timeoutSeconds,
          label: selected == null
              ? 'Generate questions for the selected objective'
              : 'Generate a question for ${selected.descriptiveLabel}',
          onGenerate: selected == null || component.onGenerate == null
              ? null
              : () => component.onGenerate!(selected),
        ),
      ],
    ]);
  }

  Component _row(GenerationObjectiveChoice objective) {
    final chosen = _selectedId == objective.objectiveId;
    final status = _status(objective);
    return button(
      classes: 's4-opt s4-genobj__row${chosen ? ' is-chosen' : ''}',
      attributes: {
        'type': 'button',
        // One objective at a time, so the control is a radio group even though
        // nothing is generated by choosing.
        'role': 'radio',
        'aria-checked': chosen.toString(),
      },
      onClick: component.busy
          ? null
          : () => setState(() => _selectedId = objective.objectiveId),
      [
        span(classes: 's4-opt__radio', []),
        span(classes: 's4-opt__code', [Component.text(objective.objectiveId)]),
        div(classes: 's4-genobj__body', [
          p(classes: 's4-opt__label', [
            Component.text(objective.descriptiveLabel),
          ]),
          p(classes: 's4-genobj__description', [
            Component.text(objective.description),
          ]),
          p(
            classes:
                's4-genobj__status${status.blocked ? ' s4-genobj__status--hold' : ''}',
            [Component.text(status.text)],
          ),
        ]),
        if (chosen)
          span(classes: 's4-opt__mark', [Component.text('selected')]),
      ],
    );
  }

  /// What already exists for this objective, and whether it can still be used.
  ///
  /// The count is the caller's, from the candidate list it already holds. The
  /// verdict is the server's, from the same eligibility report the generation
  /// request is checked against. A code the copy module cannot explain falls
  /// back to the check's own title, which the server writes in ordinary words.
  ({String text, bool blocked}) _status(GenerationObjectiveChoice objective) {
    final count = objective.questionCount;
    final generated = switch (count) {
      0 => 'No question generated yet',
      1 => '1 question already generated',
      _ => '$count questions already generated',
    };
    if (_checking.contains(objective.objectiveId)) {
      return (
        text: '$generated · checking whether it can still be used',
        blocked: false,
      );
    }
    final report = _eligibility[objective.objectiveId];
    if (report == null) {
      return (
        text: '$generated · whether it can still be used could not be checked',
        blocked: false,
      );
    }
    if (report.prepareStatus == 'PASS' &&
        _attempt[objective.objectiveId]?.priorAuthorizationId == null) {
      return (text: '$generated · still eligible for a question', blocked: false);
    }
    // Mirror the route's own refusal rule, exactly.
    //
    // The route blocks on a generation check that is not PASS *and* is not
    // G-06, because G-06 is the authorisation it is about to issue itself --
    // asking it beforehand would make the gate impossible to pass. Its
    // `QG_AUTHORIZATION_NOT_CHECKED` / UNVERIFIED reading is therefore the
    // normal state before dispatch, not a refusal.
    //
    // Counting it as a blocker made *every* objective read "not currently
    // eligible" even when pressing Generate would have worked, which is what
    // made this control look broken. The scientific axis is excluded for the
    // same reason: it gates scientific acceptance, not generation, and research
    // suitability is already covered by G-05S inside `checks`.
    final blocking = [
      for (final check in report.checks)
        if (check.checkId != 'G-06' && check.status != 'PASS') check,
    ];
    if (blocking.isNotEmpty) {
      final first = blocking.first;
      final reason =
          first.reasonCode.isEmpty ? null : blockingReason(first.reasonCode);
      final detail = reason?.headline ??
          (first.title.trim().isEmpty ? null : first.title.trim());
      return (
        text: detail == null
            ? '$generated · not currently eligible'
            : '$generated · not currently eligible: $detail',
        blocked: true,
      );
    }
    // Nothing blocks generation, but the objective may have spent its one
    // attempt. Eligibility cannot see that -- G-06 is deliberately unevaluated
    // -- so it is read separately, and saying it here is the whole difference
    // between a control that explains itself and one that looks broken.
    final attempt = _attempt[objective.objectiveId];
    if (attempt != null && attempt.priorAuthorizationId != null) {
      if (attempt.available) {
        return (
          text: '$generated · its one attempt is already used; a recovery can '
              'be authorised',
          blocked: false,
        );
      }
      final blockedBy = attempt.blockedBy;
      final reason = blockedBy == null ? null : blockingReason(blockedBy);
      final detail = reason?.headline ?? blockedBy;
      return (
        text: detail == null
            ? '$generated · its one attempt is already used'
            : '$generated · its one attempt is already used: $detail',
        blocked: true,
      );
    }
    return (text: '$generated · still eligible for a question', blocked: false);
  }
}
