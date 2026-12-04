/// Stage 4 — Question Development.
///
/// The layout, the wording of the controls and the two-column shape come from
/// the supplied `SiteWise_Stage4_Question_Development.html` reference. What does
/// **not** come from it is the data: the reference's fixture list of six
/// objectives and seven sample questions is replaced here by the assessment's own
/// persisted records, read through the routes Stage 4 already had.
///
/// Three things the reference could not express, and how they are handled
/// ----------------------------------------------------------------------
/// 1. **One attempt yields one question.** The reference lets the owner ask for
///    20 questions and returns 20 from a local bank. The governed engine issues
///    one single-use authorization per objective and the adapter persists at most
///    one candidate from it, so the requested count is a *target*. The rail
///    reports `requested` beside `actual returned` and the shortfall, and the
///    server computes the shortfall so the page cannot disagree with it.
/// 2. **Eligibility is not a local opinion.** A tick box is offered only for an
///    objective the server's own generation checks would accept, and an objective
///    it would refuse is listed with the server's reason instead of a disabled
///    control that explains nothing.
/// 3. **Confirming is three server acts, not a local flag.** Approving a question
///    requires a recorded intended answer (`QG_OWNER_INTENTION_REQUIRED`), and
///    selecting one requires that approval plus a `proposal:` objective. The
///    Confirm control therefore drives those routes in that order and prints what
///    each one answered.
///
/// It does not draft a question, does not retry a spent attempt, and does not
/// treat a failed read as an empty result.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';

class StageFourQuestionDevelopment extends StatefulComponent {
  const StageFourQuestionDevelopment({
    super.key,
    required this.marketplaceAssessmentId,
    this.onContinue,
  });

  /// The workspace assessment this checkpoint belongs to.
  ///
  /// Deliberately not the M2 identity: the linked M2 assessment, its current
  /// confirmation, that confirmation's revision and the persisted business
  /// context are *resolved* from this one id by [Stage4BindingPort], through the
  /// same repository calls the Stage 3/4 panel makes. Accepting them as
  /// constructor arguments would let a caller hand the page a binding the
  /// assessment does not have.
  final String marketplaceAssessmentId;

  /// Opens Stage 5. Null disables the control.
  final void Function()? onContinue;

  @override
  State<StageFourQuestionDevelopment> createState() =>
      _StageFourQuestionDevelopmentState();
}

class _StageFourQuestionDevelopmentState
    extends State<StageFourQuestionDevelopment> {
  Stage4DevelopmentNotifier get _notifier =>
      context.read(stage4DevelopmentProvider.notifier);

  @override
  void initState() {
    super.initState();
    // Reading the objective set is a read, not a generation attempt: it never
    // invokes a model and reserves nothing. Started here so the page is usable
    // without a second click.
    Future.microtask(() => _notifier.bind(component.marketplaceAssessmentId));
  }

  @override
  void didUpdateComponent(covariant StageFourQuestionDevelopment oldComponent) {
    super.didUpdateComponent(oldComponent);
    // A different assessment is a different objective set. `bind` is idempotent
    // for the same assessment, so calling it here cannot re-issue the reads on
    // every rebuild.
    if (oldComponent.marketplaceAssessmentId !=
        component.marketplaceAssessmentId) {
      Future.microtask(() => _notifier.bind(component.marketplaceAssessmentId));
    }
  }

  @override
  Component build(BuildContext context) {
    final state = context.watch(stage4DevelopmentProvider);
    // The property header and the five-stage timeline are NOT rendered here.
    //
    // `AssessmentWorkspacePage._workspace()` already renders both for every
    // checkpoint: the shared header comes from `_shell(...)` (title, property
    // subtitle, actions) and the timeline from the single `AssessmentJourneyStepper`
    // mount. This component draws them a second time — the duplicate the screenshot
    // showed — because the standalone reference it was transcribed from owned the
    // whole document and had to supply its own chrome.
    //
    // Removing them here rather than hiding them in CSS is deliberate: a second
    // stepper is a second set of navigation targets and a second progress claim,
    // and suppressing it visually would leave both in the accessibility tree.
    return div(classes: 's4d', [
      div(classes: 'layout', [_mainPanel(state), _rail(state)]),
    ]);
  }

  // -- left column -----------------------------------------------------------

  Component _mainPanel(Stage4DevelopmentState state) {
    return section(classes: 'panel', [
      h2([Component.text(stageHeading('ai_explanation'))]),
      p(classes: 'muted', [
        Component.text(
          'Choose the research objectives and the number of new questions to '
          'generate.',
        ),
      ]),
      if (state.loading)
        p(
          attributes: const {'role': 'status'},
          [
            Component.text(
              'Reading the confirmed context and saved questions...',
            ),
          ],
        )
      else if (state.error != null)
        p(
          classes: 'status-text error',
          attributes: const {'role': 'alert'},
          [Component.text(state.error!)],
        )
      else ...[
        _objectivesPanel(state),
        _settingsPanel(state),
        _questionsPanel(state),
      ],
      p(classes: 'note', [
        Component.text(
          'Every question below is a candidate persisted by the governed '
          'generator for an objective you approved. Confirming one records your '
          'review and, where the server allows it, your selection — it does not '
          'accept the question scientifically and does not authorise fielding.',
        ),
      ]),
    ]);
  }

  Component _objectivesPanel(Stage4DevelopmentState state) {
    final objectives = state.objectives.objectives;
    final eligible = state.objectives.generatable.length;
    final selected = state.selectedObjectiveIds.length;
    final allSelected = eligible > 0 && selected == eligible;
    return div(classes: 'subpanel', [
      div(classes: 'section-title', [
        h3([Component.text('Research objectives')]),
        span(
          classes: 'muted',
          attributes: const {'aria-live': 'polite'},
          [Component.text('$selected selected')],
        ),
      ]),
      p(classes: 'hint', [
        Component.text(
          'Select objectives for this generation batch. Permanent objectives '
          'remain in the overall research scope even when unchecked.',
        ),
      ]),
      if (state.objectives.readUnavailable)
        p(classes: 'status-text error', [
          Component.text(
            'The objectives could not be read'
            '${state.objectives.readCause.isEmpty ? '' : ' (${state.objectives.readCause})'}'
            '. This is not a statement that none exist.',
          ),
        ]),
      div(classes: 'tools', [
        label([
          input(
            checked: allSelected,
            attributes: {
              'type': 'checkbox',
              if (eligible == 0) 'disabled': 'true',
            },
            events: events(
              onChange: (_) => allSelected
                  ? _notifier.clearObjectives()
                  : _notifier.selectAllObjectives(),
            ),
          ),
          Component.text('Select all eligible'),
        ]),
        button(
          classes: 'quiet',
          attributes: {'type': 'button', if (selected == 0) 'disabled': 'true'},
          events: events(onClick: _notifier.clearObjectives),
          [Component.text('Clear selection')],
        ),
      ]),
      if (objectives.isEmpty)
        div(classes: 'empty', [
          strong([Component.text('No research objective has been approved')]),
          Component.text(
            'Stage 4 draws its questions from objectives you approved at Stage 3. '
            'Approve an objective there and it appears here.',
          ),
        ])
      else
        div(classes: 'obj-list', [
          for (final objective in objectives) _objectiveRow(state, objective),
        ]),
    ]);
  }

  Component _objectiveRow(
    Stage4DevelopmentState state,
    Stage4Objective objective,
  ) {
    final checked = state.selectedObjectiveIds.contains(objective.objectiveId);
    final selectable = objective.selectable && !state.confirmed;
    return label(classes: 'obj${selectable ? '' : ' held'}', [
      input(
        checked: checked,
        attributes: {
          'type': 'checkbox',
          'aria-label': '${objective.objectiveId} ${objective.label}',
          if (!selectable) 'disabled': 'true',
        },
        events: events(
          onChange: (_) => _notifier.toggleObjective(objective.objectiveId),
        ),
      ),
      div(classes: 'name', [
        span(classes: 'code', [Component.text(objective.objectiveId)]),
        Component.text(objective.label),
        p(classes: 'desc', [Component.text(objective.description)]),
        // The gate, in the server's own words. A held objective is not a
        // disabled box: it is a box with a reason, so the owner knows which
        // action (if any) would release it.
        if (!objective.selectable && objective.holdReason.isNotEmpty)
          small([Component.text(objective.holdReason)]),
        if (objective.selectable)
          small([
            Component.text(
              '${_questionCount(objective.existingQuestions)} already generated'
              '${objective.measurementReady ? ' · measurement applies' : ''}',
            ),
          ]),
      ]),
      span(classes: 'suffix', [Component.text(objective.scope.suffix)]),
    ]);
  }

  String _questionCount(int count) => switch (count) {
    0 => 'No question',
    1 => '1 question',
    _ => '$count questions',
  };

  Component _settingsPanel(Stage4DevelopmentState state) {
    // Only an in-flight pass locks the controls. A stored batch is a result the
    // owner can read, not a lock: the server owns the pass ceiling, the consent
    // grant and the budget, and it refuses a generation it will not allow. A
    // pool confirmation is likewise a different state from a generation state,
    // so confirming questions must not silently disable quantity controls.
    final locked = state.generating;
    final ready = state.selectedObjectiveIds.isNotEmpty && !locked;
    return div(classes: 'subpanel', [
      h3([Component.text('Question generation settings')]),
      label(
        attributes: const {'for': 's4d-quantity'},
        [Component.text('Number of new questions to generate')],
      ),
      div(classes: 'count-row', [
        button(
          attributes: {
            'type': 'button',
            'aria-label': 'Decrease quantity',
            if (locked || state.quantity <= 1) 'disabled': 'true',
          },
          events: events(
            onClick: () => _notifier.setQuantity(state.quantity - 1),
          ),
          [Component.text('−')],
        ),
        input(
          classes: 's4d-quantity',
          attributes: {
            'id': 's4d-quantity',
            'type': 'number',
            'min': '1',
            'max': '20',
            'step': '1',
            'value': '${state.quantity}',
            'aria-label': 'Number of new questions to generate',
            if (locked) 'disabled': 'true',
          },
          events: events<String>(
            onInput: (value) {
              final parsed = int.tryParse(value.trim());
              if (parsed != null) _notifier.setQuantity(parsed);
            },
          ),
        ),
        button(
          attributes: {
            'type': 'button',
            'aria-label': 'Increase quantity',
            if (locked || state.quantity >= 20) 'disabled': 'true',
          },
          events: events(
            onClick: () => _notifier.setQuantity(state.quantity + 1),
          ),
          [Component.text('+')],
        ),
        span(classes: 'muted', [Component.text('questions in this batch')]),
      ]),
      div(classes: 'presets', [
        for (final preset in const [5, 10, 15, 20])
          button(
            attributes: {
              'type': 'button',
              'aria-pressed': '${state.quantity == preset}',
              if (locked) 'disabled': 'true',
            },
            events: events(onClick: () => _notifier.setQuantity(preset)),
            [Component.text('$preset')],
          ),
      ]),
      p(classes: 'hint', [
        Component.text(
          'Range 1–20. One authorized objective can produce several draft '
          'questions. The server reports the actual count and any shortfall.',
        ),
      ]),
      button(
        classes: 'primary full',
        attributes: {
          'type': 'button',
          if (!ready) ...{
            'disabled': 'true',
            'title': state.selectedObjectiveIds.isEmpty
                ? 'Tick at least one research objective to generate for.'
                : 'A generation pass is already running.',
          },
        },
        events: events(onClick: _notifier.generate),
        [
          Component.text(
            state.generating
                ? 'Generating…'
                : state.hasBatch
                ? 'Generate again'
                : 'Generate Questions',
          ),
        ],
      ),
      if (state.generationMessage != null)
        p(
          classes: 'status-text${state.generationFailed ? ' error' : ''}',
          attributes: const {'role': 'status'},
          [Component.text(state.generationMessage!)],
        ),
    ]);
  }

  Component _questionsPanel(Stage4DevelopmentState state) {
    final selected = state.selectedQuestionIds.length;
    final total = state.questions.length;
    final eligible = state.selectableQuestions;
    final allSelected =
        eligible.isNotEmpty &&
        eligible.every(
          (question) =>
              state.selectedQuestionIds.contains(question.candidateId),
        );
    final canConfirm =
        selected > 0 && !state.confirming && state.selectionReady;
    return div(classes: 'subpanel', [
      div(classes: 'section-title', [
        h3([Component.text('Generated questions')]),
        span(classes: 'muted', [
          Component.text('$total question${total == 1 ? '' : 's'}'),
        ]),
      ]),
      p(classes: 'hint', [
        Component.text(
          'Review each proposed question and select those you want to use.',
        ),
      ]),
      div(classes: 'tools', [
        label([
          input(
            checked: allSelected,
            attributes: {
              'type': 'checkbox',
              if (eligible.isEmpty) ...{
                'disabled': 'true',
                'title': 'No question is currently eligible for selection.',
              },
            },
            events: events(
              onChange: (_) => allSelected
                  ? _notifier.clearQuestions()
                  : _notifier.selectAllQuestions(),
            ),
          ),
          Component.text('Select all eligible'),
        ]),
        button(
          attributes: {
            'type': 'button',
            if (selected == 0) ...{
              'disabled': 'true',
              'title': 'Nothing is ticked yet.',
            },
          },
          events: events(onClick: _notifier.clearQuestions),
          [Component.text('Clear selection')],
        ),
        span(classes: 'muted', [Component.text('$selected selected')]),
        if (state.confirmed)
          button(
            attributes: {'type': 'button'},
            events: events(onClick: _notifier.editConfirmedSelection),
            [Component.text('Edit confirmed selection')],
          ),
      ]),
      if (state.questionsError != null)
        p(classes: 'status-text error', [
          Component.text(
            '${state.questionsError!} This is not a statement that no question '
            'exists.',
          ),
        ])
      else if (state.loading)
        div(classes: 'empty', [
          strong([Component.text('Reading question records…')]),
          Component.text('The persisted candidates are being read.'),
        ])
      else if (total == 0)
        div(classes: 'empty', [
          strong([Component.text('No questions generated yet')]),
          Component.text(
            state.hasBatch
                ? 'The batch returned no question. Each objective\'s own result '
                      'is reported above.'
                : 'Choose research objectives and click Generate Questions.',
          ),
        ])
      else
        ..._questionGroups(state),
      button(
        classes: 'primary full',
        attributes: {'type': 'button', if (!canConfirm) 'disabled': 'true'},
        events: events(onClick: _notifier.confirmSelected),
        [
          Component.text(
            state.confirming
                ? 'Confirming…'
                : state.confirmed
                ? 'Selection confirmed'
                : selected == 0
                ? 'Confirm selected questions'
                : 'Confirm $selected selected question${selected == 1 ? '' : 's'}',
          ),
        ],
      ),
      // The one precondition a reader cannot guess: the server refuses an
      // approval with no intended answer, so the page names the question that is
      // holding the control rather than leaving it disabled with no explanation.
      if (selected > 0 && !state.selectionReady)
        p(classes: 'status-text error', [
          Component.text(
            'Question ${state.firstQuestionWithoutIntention?.candidateId ?? ''} '
            'has no intended answer recorded. Open its response options and '
            'choose one — the server refuses an approval that carries no '
            'intention.',
          ),
        ]),
      if (state.confirmLines.isNotEmpty)
        div(
          classes: 'confirm-lines',
          attributes: const {'role': 'status'},
          [
            for (final line in state.confirmLines)
              p(classes: 'status-text', [Component.text(line)]),
          ],
        ),
    ]);
  }

  /// The cards, grouped by objective.
  ///
  /// Grouping is the reference's own layout, and it is also the only arrangement
  /// that keeps a question under the objective it was generated for: a flat list
  /// loses that association the moment two objectives are in one batch.
  List<Component> _questionGroups(Stage4DevelopmentState state) {
    final groups = <String, List<Stage4Question>>{};
    for (final question in state.questions) {
      groups.putIfAbsent(question.objectiveId, () => []).add(question);
    }
    return [
      for (final entry in groups.entries) ...[
        div(classes: 'group-title', [
          Component.text(_groupTitle(state, entry.key)),
        ]),
        for (final question in entry.value) _questionCard(state, question),
      ],
    ];
  }

  String _groupTitle(Stage4DevelopmentState state, String objectiveId) {
    final objective = state.objectives.byId(objectiveId);
    if (objective == null) {
      return '$objectiveId — objective wording not in this payload';
    }
    return '${objective.objectiveId} — ${objective.label}';
  }

  Component _questionCard(
    Stage4DevelopmentState state,
    Stage4Question question,
  ) {
    final candidate = question.candidate;
    final checked = state.selectedQuestionIds.contains(question.candidateId);
    final busy = state.busyQuestionId == question.candidateId;
    final error = state.questionErrors[question.candidateId];
    return article(classes: 'question${checked ? ' checked' : ''}', [
      div(classes: 'qtop', [
        div(classes: 'qbody', [
          small([
            Component.text(
              '${question.candidateId} · ${_formatLabel(candidate.responseFormat)}'
              ' · ${candidate.candidateState}',
            ),
          ]),
          h4([Component.text(candidate.question)]),
          // Provenance, stated in one line. A simulated candidate looks
          // identical to a live one apart from this, and the difference is the
          // whole evidential value of the card.
          p(classes: 'qprov', [Component.text(_executionLine(candidate))]),
        ]),
        label(classes: 'use', [
          input(
            checked: checked,
            attributes: {
              'type': 'checkbox',
              'aria-label': 'Use question ${question.candidateId}',
              // Per-question eligibility only. A pool-level "confirmed" flag
              // must not disable a question the server would still accept.
              if (!question.eligibleForSelection) ...{
                'disabled': 'true',
                'title': question.blockedReason.isEmpty
                    ? 'The server will not accept a selection for this question.'
                    : question.blockedReason,
              },
            },
            events: events(
              onChange: (_) => _notifier.toggleQuestion(question.candidateId),
            ),
          ),
          Component.text('Use question'),
        ]),
      ]),
      if (!question.eligibleForSelection)
        p(classes: 'qblocked', [
          Component.text(
            candidate.selectionBlockers.contains('NOT_APPROVED')
                ? 'Review the question and measurement specification, then use Approve question below to enable selection.'
                : question.blockedReason,
          ),
        ]),
      if (candidate.measurementRules.isNotEmpty ||
          candidate.measurementSpecification.isNotEmpty)
        _measurementDetails(candidate),
      if (candidate.options.isNotEmpty)
        details(classes: 'qoptions', [
          summary([
            Component.text(
              'View response options'
              '${question.hasIntendedAnswer ? ' · intended answer recorded' : ''}',
            ),
          ]),
          p(classes: 'hint', [
            Component.text(
              'Choosing an option records what you expect respondents to answer. '
              'It is not a respondent answer and is never counted in a CQ or '
              'EE-01 calculation. The server requires an intended answer before '
              'questionnaire pool confirmation; question approval is separate.',
            ),
          ]),
          div(classes: 'choices', [
            for (final option in candidate.options)
              button(
                classes: question.intendedAnswer.contains(option.code)
                    ? 'choice is-chosen'
                    : 'choice',
                attributes: {
                  'type': 'button',
                  'aria-pressed':
                      '${question.intendedAnswer.contains(option.code)}',
                  // Per-question, not page-level: a question the server already
                  // holds as confirmed keeps its recorded intention, but the
                  // owner can still set intentions on the questions that are
                  // not confirmed yet.
                  if (busy || candidate.selectionConfirmed) ...{
                    'disabled': 'true',
                    'title': candidate.selectionConfirmed
                        ? 'This question is in the confirmed pool; its recorded '
                              'intention cannot be changed here.'
                        : 'A request for this question is in flight.',
                  },
                },
                events: events(
                  onClick: () => _notifier.recordIntention(
                    question.candidateId,
                    _nextIntention(question, option),
                  ),
                ),
                [
                  span(classes: 'choice-code', [Component.text(option.code)]),
                  span([Component.text(option.label)]),
                ],
              ),
          ]),
        ]),
      if (candidate.candidateId.startsWith('v7:') &&
          candidate.executionMode == 'LIVE' &&
          !candidate.review.reviewed)
        div([
          button(
            attributes: {'type': 'button', if (busy) 'disabled': 'true'},
            events: events(
              onClick: () =>
                  _notifier.reviewV7Question(question.candidateId, 'APPROVED'),
            ),
            [Component.text('Approve question')],
          ),
          button(
            attributes: {'type': 'button', if (busy) 'disabled': 'true'},
            events: events(
              onClick: () =>
                  _notifier.reviewV7Question(question.candidateId, 'REJECTED'),
            ),
            [Component.text('Reject question')],
          ),
        ]),
      if (!candidate.candidateId.startsWith('v7:'))
        button(
          attributes: {
            'type': 'button',
            if (busy || state.confirming) 'disabled': 'true',
          },
          events: events(
            onClick: () => _notifier.rejectQuestion(question.candidateId),
          ),
          [Component.text('Reject question')],
        ),
      if (error != null)
        p(classes: 'status-text error', [Component.text(error)]),
    ]);
  }

  /// The intention an option click produces, matched to the response format.
  ///
  /// A multiple-choice question keeps every option already chosen; every other
  /// format replaces the set, because a single-choice question cannot represent
  /// two intentions and writing a second one would store an answer the question
  /// cannot ask for. Clicking the only chosen option clears it.
  List<String> _nextIntention(Stage4Question question, CandidateOption option) {
    final current = question.intendedAnswer;
    if (option.exclusive) {
      return current.length == 1 && current.first == option.code
          ? const []
          : [option.code];
    }
    if (question.candidate.responseFormat.toUpperCase() == 'MULTIPLE_CHOICE') {
      final exclusiveCodes = question.candidate.options
          .where((o) => o.exclusive)
          .map((o) => o.code)
          .toSet();
      final next = [
        for (final code in current)
          if (code != option.code && !exclusiveCodes.contains(code)) code,
      ];
      if (!current.contains(option.code)) next.add(option.code);
      return next;
    }
    return current.length == 1 && current.first == option.code
        ? const []
        : [option.code];
  }

  String _formatLabel(String raw) => switch (raw.toUpperCase()) {
    'SINGLE_SELECT' || 'SINGLE_CHOICE' => 'Single choice',
    'MULTI_SELECT' || 'MULTI_CHOICE' || 'MULTIPLE_CHOICE' => 'Multiple choice',
    '' => 'Format not recorded',
    _ => raw,
  };

  String _executionLine(QgCandidate candidate) {
    if (candidate.manualRevision.isNotEmpty) {
      return 'Revised measurement interpretation of an original live question. '
          'Original version ${candidate.manualRevision['parent_question_id']}; '
          'this revision needs its own review and selection.';
    }
    final provider = candidate.modelProvider.isEmpty
        ? 'an unnamed provider'
        : candidate.modelProvider;
    if (candidate.executionMode == 'DETERMINISTIC' ||
        candidate.modelRequested == 'deterministic-fixture') {
      return 'Deterministic fixture via $provider, stored run ${candidate.runId ?? 'not recorded'}. No live provider call produced this question.';
    }
    if (candidate.isSimulated) {
      return 'Simulated via $provider — no provider call produced this '
          'question, so it is a simulator artifact rather than live output.';
    }
    if (!candidate.dispatched) {
      return 'Mode ${candidate.executionMode} via $provider, but no ledger run '
          'exists for this candidate.';
    }
    return 'Live via $provider, ledger run ${candidate.runId ?? 'not recorded'}.';
  }

  Component _measurementDetails(QgCandidate candidate) {
    final rules = candidate.measurementRules;
    final specification = candidate.measurementSpecification;
    final denominator = rules['denominator_codes'];
    final separate = rules['non_substantive_codes'];
    return details(classes: 'qoptions qmeasurement', [
      summary([Component.text('Measurement specification')]),
      if (candidate.questionPurpose != null)
        p([Component.text('Purpose: ${candidate.questionPurpose}')]),
      p([
        Component.text(
          'Construct: ${rules['construct'] ?? specification['construct'] ?? 'Not recorded'}',
        ),
      ]),
      p([
        Component.text(
          'Population: ${rules['population'] ?? specification['population'] ?? 'Not recorded'}',
        ),
      ]),
      p([
        Component.text(
          'Interpretation: ${rules['interpretation'] ?? specification['interpretation'] ?? 'Not recorded'}',
        ),
      ]),
      p([
        Component.text(
          'Reference period: ${rules['reference_period'] ?? specification['reference_period'] ?? 'Not specified'}',
        ),
      ]),
      if (denominator is List)
        p([Component.text('Denominator codes: ${denominator.join(', ')}')]),
      if (separate is List && separate.isNotEmpty)
        p([Component.text('Reported separately: ${separate.join(', ')}')]),
      if (specification['min_selections'] != null)
        p([
          Component.text(
            'Selections: ${specification['min_selections']}–${specification['max_selections']}',
          ),
        ]),
      if (specification['options'] is List)
        for (final option
            in (specification['options'] as List).whereType<Map>())
          p([
            Component.text(
              'Order ${option['order']}: ${option['code']} — ${option['label']}',
            ),
          ]),
      if (specification['limitations'] != null)
        p([
          Component.text(
            'Measurement limitations: ${specification['limitations']}',
          ),
        ]),
      if (candidate.manualRevision.isNotEmpty)
        p([
          Component.text(
            'Revision reason: ${candidate.manualRevision['rationale']}',
          ),
        ]),
    ]);
  }

  // -- right rail ------------------------------------------------------------

  Component _rail(Stage4DevelopmentState state) {
    final set = state.objectives;
    final batch = state.batch;
    final selectedQuestions = state.selectedQuestionIds.length;
    final returned = batch?.questionsReturned ?? 0;
    final requested = batch?.questionsRequested ?? state.quantity;
    final percent = batch == null || requested == 0
        ? 0
        : ((returned / requested) * 100).clamp(0, 100).round();
    return aside(classes: 'panel sticky', [
      h2([Component.text('Question development')]),
      p(classes: 'muted', [Component.text('Research scope')]),
      _railRow('Permanent objectives', '${set.permanentCount}'),
      _railRow(
        'Approved additional objectives',
        '${set.approvedAdditionalCount}',
      ),
      _railRow('Eligible in this batch', '${set.generatable.length}'),
      _railRow('Held objectives', '${set.heldCount}'),
      _railRow(
        'Selected for generation',
        '${state.selectedObjectiveIds.length}',
      ),
      hr(),
      h3([Component.text('Generation progress')]),
      div(classes: 'progress-value', [Component.text('$percent%')]),
      div(
        classes: 'meter',
        attributes: {
          'role': 'progressbar',
          'aria-label': 'Requested questions actually returned',
          'aria-valuemin': '0',
          'aria-valuemax': '100',
          'aria-valuenow': '$percent',
        },
        [
          span(attributes: {'style': 'width: $percent%'}, const []),
        ],
      ),
      p(
        classes: 'muted',
        attributes: const {'aria-live': 'polite'},
        [Component.text(_railStatus(state))],
      ),
      _railRow('Requested new questions', '${state.quantity}'),
      _railRow('Actual returned', '$returned'),
      _railRow('Shortfall', batch == null ? '—' : '${batch.shortfall}'),
      hr(),
      h3([Component.text('Question selection')]),
      _railRow('Generated questions', '${state.questions.length}'),
      _railRow('Selected for use', '$selectedQuestions'),
      _railRow(
        'Not selected',
        '${(state.questions.length - selectedQuestions).clamp(0, 1 << 30)}',
      ),
      hr(),
      h3([Component.text('Business context')]),
      p(classes: 'hint', [
        Component.text(
          'Stage 3 research objectives · confirmation '
          '${_shortId(state.binding?.confirmationId ?? '')}. Questions are drawn '
          'from the confirmed declaration, not from catalogue evidence.',
        ),
      ]),
      button(
        classes: 'primary full',
        attributes: {
          'type': 'button',
          if (!state.confirmed || component.onContinue == null)
            'disabled': 'true',
        },
        events: events(onClick: component.onContinue),
        [Component.text('Continue to Stage 5 →')],
      ),
      p(
        classes: 'demo',
        attributes: const {'role': 'status'},
        [
          Component.text(
            state.confirmed
                ? 'Confirmed questions are recorded against their objectives. '
                      'Stage 5 composes the questionnaire from those records, not '
                      'from this page.'
                : 'Confirm at least one selected question to enable the '
                      'continuation.',
          ),
        ],
      ),
    ]);
  }

  String _railStatus(Stage4DevelopmentState state) {
    if (state.generating) return 'Generation in progress';
    if (state.batch == null) return 'Ready to generate';
    if (state.batch!.questionsReturned == 0) return 'No question returned';
    if (state.batch!.hasShortfall) {
      return 'Returned ${state.batch!.questionsReturned} of '
          '${state.batch!.questionsRequested} requested';
    }
    return 'Requested count met';
  }

  Component _railRow(String label, String value) => div(classes: 'rail-row', [
    span([Component.text(label)]),
    strong([Component.text(value)]),
  ]);

  String _shortId(String id) {
    if (id.isEmpty) return 'not bound';
    return id.length <= 8 ? id : '${id.substring(0, 8)}…';
  }
}
