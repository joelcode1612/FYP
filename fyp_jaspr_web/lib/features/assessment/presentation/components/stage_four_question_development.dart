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

import 'dart:convert';

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';
import 'package:jaspr_riverpod/jaspr_riverpod.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/qg_generation_api.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// The build that produced the served bundle, shown on the page.
///
/// The script file name never changes (`main.client.dart.js`), so a browser tab
/// that was opened before a rebuild keeps running the old code with nothing on
/// the page to say so. This stamp is the answer to "which code am I looking
/// at": if the rendered page does not carry it, the tab is stale and a reload
/// is the fix — not another round of debugging the state.
const String kStage4BuildStamp = 'stage4-20261204-workflow-simplified';

class StageFourQuestionDevelopment extends StatefulComponent {
  const StageFourQuestionDevelopment({
    super.key,
    required this.marketplaceAssessmentId,
    this.onContinue,
    this.onCompleteMissingInputs,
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
  final void Function()? onCompleteMissingInputs;

  @override
  State<StageFourQuestionDevelopment> createState() =>
      _StageFourQuestionDevelopmentState();
}

class _StageFourQuestionDevelopmentState
    extends State<StageFourQuestionDevelopment>
    with AssessmentChangeSync<StageFourQuestionDevelopment> {
  final Map<String, bool> _poolExpanded = {};
  Stage4DevelopmentNotifier get _notifier =>
      context.read(stage4DevelopmentProvider.notifier);

  @override
  void initState() {
    super.initState();
    attachChangeSyncTo(component.marketplaceAssessmentId);
    // Reading the objective set is a read, not a generation attempt: it never
    // invokes a model and reserves nothing. Started here so the page is usable
    // without a second click.
    Future.microtask(
      () => _notifier.bind(component.marketplaceAssessmentId, refresh: true),
    );
  }

  @override
  void didUpdateComponent(covariant StageFourQuestionDevelopment oldComponent) {
    super.didUpdateComponent(oldComponent);
    // A different assessment is a different objective set. `bind` is idempotent
    // for the same assessment, so calling it here cannot re-issue the reads on
    // every rebuild.
    if (oldComponent.marketplaceAssessmentId !=
        component.marketplaceAssessmentId) {
      attachChangeSyncTo(component.marketplaceAssessmentId);
      Future.microtask(() => _notifier.bind(component.marketplaceAssessmentId));
    }
  }

  @override
  Future<void> onAssessmentChanged() async {
    await _notifier.bind(component.marketplaceAssessmentId, refresh: true);
  }

  /// Refreshes only what the write could have moved.
  ///
  /// Every change used to re-resolve the binding and re-read every objective,
  /// eligibility report and question: ticking one question cost the same six
  /// reads as a fresh page load, and replaced the objective set under the
  /// reader. A question decision cannot change the binding or the objectives,
  /// so it re-reads the question list and the pool only. Anything unrecognised
  /// keeps the full refresh.
  @override
  Future<void> onAssessmentChangedFor(String reason) async {
    final scopes = scopesFor(reason);
    final narrow = scopes.contains(ChangeScope.questions) &&
        !scopes.contains(ChangeScope.record);
    if (!narrow) {
      await onAssessmentChanged();
      return;
    }
    await _notifier.refreshQuestions();
  }

  @override
  void dispose() {
    detachChangeSync();
    super.dispose();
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
          'Review saved questions and their measurements, record your decisions, '
          'then select questions and intended responses for the questionnaire pool.',
        ),
      ]),
      if (state.loading)
        div(
          classes: 'stack stack--md',
          attributes: const {'role': 'status', 'aria-busy': 'true'},
          [
            const Skeleton(variant: 'title'),
            const Skeleton(variant: 'text', count: 2),
            const Skeleton(variant: 'block'),
            const Skeleton(variant: 'row', count: 3),
            p(classes: 'small asw-muted', [
              Component.text('Loading your business details and questions…'),
            ]),
          ],
        )
      else ...[
        // A targeted re-read keeps the verified content in place and says so
        // here. It must not be confused with the initial skeleton above.
        if (state.refreshing)
          p(
            classes: 'small asw-muted',
            attributes: const {'role': 'status', 'aria-live': 'polite'},
            [Component.text('Refreshing your objectives and saved questions…')],
          ),
        if (state.error != null)
          p(
            classes: 'status-text error',
            attributes: const {'role': 'alert'},
            [Component.text(state.error!)],
          )
        else ...[
          _objectivesPanel(state),
          _settingsPanel(state),
          // One report, beside the control that produced it. Not a second
          // generation panel: it has no inputs and starts nothing.
          if (state.recovery != null || state.generating)
            _generationReportPanel(state),
        ],
        // Existing-question review is an independent read. A generation-side
        // objective failure must not hide successful question/pool readback.
        if (state.questionsRead || state.questionsError != null)
          _questionsPanel(state),
      ],
      p(classes: 'note', [
        Component.text(
          'Review the generated questions and select those you want to include. '
          'Confirmation records your selection; it does not publish the '
          'questionnaire or establish scientific validity.',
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
          [Component.text('$selected / ${objectives.length} selected')],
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
    // Objective selection feeds *generation*, which the server authorises
    // separately. A question confirmation is a different state and must not
    // lock the objective ticks: unticking and regenerating is a normal act,
    // and the server refuses a pass it will not allow.
    final selectable = objective.selectable;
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
        if (objective.measurementIntents.isNotEmpty)
          details([
            summary([Component.text('Measurement intents and coverage')]),
            for (final intent in objective.measurementIntents)
              p([
                Component.text(
                  '${intent['intent_id']} | ${intent['label']} | ${intent['purpose']} | ${intent['role']}: ${intent['ready'] == true ? 'Ready to plan; approved items: ${intent['approved_question_count'] ?? 0}' : intent['blocker']}',
                ),
              ]),
          ]),
        // The gate, in the server's own words. A held objective is not a
        // disabled box: it is a box with a reason, so the owner knows which
        // action (if any) would release it.
        if (!objective.selectable && objective.holdReason.isNotEmpty)
          small([Component.text(objective.holdReason)]),
        if (objective.selectable)
          small([
            Component.text(
              '${_questionCount(objective.existingQuestions)} already generated'
              ' · ${objective.readinessLabel}',
            ),
          ]),
        // An exploratory objective is usable, but its exact-price validation
        // construct is still held. Say why in one disclosure rather than
        // hiding the gap, duplicating the card, or implying that exploratory
        // answers are price acceptance.
        if (objective.selectable && objective.explorationOnly)
          details([
            summary([const Component.text('More details')]),
            p(classes: 'desc', [
              Component.text(
                objective.validationHoldReason.isEmpty
                    ? 'Exact-price validation needs a complete exact offer '
                          '(product, quantity, price, service format and charge '
                          'condition). Exploration remains available and does '
                          'not measure stated price acceptability or '
                          'willingness to pay.'
                    : '${objective.validationHoldReason} Exploration remains '
                          'available and does not measure stated price '
                          'acceptability or willingness to pay.',
              ),
            ]),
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
    final locked =
        state.generating || state.consentBusy || state.consentRequired != null;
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
          'Request between 1 and 20 questions. The number generated may be '
          'lower than requested.',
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
            state.generating ? 'Generating…' : 'Generate questions',
          ),
        ],
      ),
      if (state.generationMessage != null)
        p(
          classes: 'status-text${state.generationFailed ? ' error' : ''}',
          attributes: const {'role': 'status'},
          [
            Component.text(
              state.generationMessage!.length > 180
                  ? "${state.generationMessage!.substring(0, 180)}…"
                  : state.generationMessage!,
            ),
          ],
        ),
      if (state.consentRequired != null)
        _consentPanel(state, state.consentRequired!),
      if (state.consentError != null && state.consentRequired == null)
        p(classes: 'status-text error', [Component.text(state.consentError!)]),
    ]);
  }

  /// What the campaign produced, round by round, including any recovery.
  ///
  /// This panel is a report, not a control: it starts nothing, grants nothing
  /// and approves nothing. Every number is the server's — requested, persisted,
  /// remaining, yield, per-objective results and failure categories — so the
  /// page cannot report a shortfall the backend does not agree with.
  Component _generationReportPanel(Stage4DevelopmentState state) {
    final report = state.recovery;
    if (report == null) {
      // A pass is running and has not reported yet. Say so rather than showing
      // zeroes, which would read as "nothing was produced".
      return div(classes: 'subpanel s4d-report', [
        div(classes: 'section-title', [
          h3([Component.text('Generation result')]),
          span(classes: 's4d-report__badge is-running', [
            Component.text('Running'),
          ]),
        ]),
        p(classes: 'hint', [
          Component.text(
            'The first round is running. Recovery rounds, if needed, are '
            'reported here when the campaign stops.',
          ),
        ]),
      ]);
    }
    final outcomeLabel = switch (report.outcome) {
      'COMPLETE' => 'Complete',
      'PARTIAL' => 'Partial',
      _ => 'No questions saved',
    };
    final outcomeTone = switch (report.outcome) {
      'COMPLETE' => 'is-complete',
      'PARTIAL' => 'is-partial',
      _ => 'is-none',
    };
    final current = report.currentRound;
    final totalRounds = 1 + report.maximumRecoveryRounds;
    final roundLine = current == null
        ? null
        : current.isRecovery
        ? '${current.label} of ${report.maximumRecoveryRounds} · round '
              '${current.round + 1} of $totalRounds'
        : 'Initial round · round 1 of $totalRounds';
    return div(classes: 'subpanel s4d-report', [
      div(classes: 'section-title', [
        h3([Component.text('Generation result')]),
        span(classes: 's4d-report__badge $outcomeTone', [
          Component.text(outcomeLabel),
        ]),
      ]),
      div(classes: 's4d-report__counts', [
        _reportCount('Requested', '${report.requested}'),
        _reportCount('Validated and saved', '${report.persisted}'),
        _reportCount('Remaining', '${report.remaining}'),
        _reportCount('Generation yield', '${report.percent}%'),
      ]),
      if (roundLine != null)
        div(classes: 's4d-report__round', [
          span(classes: 's4d-report__round-title', [Component.text(roundLine)]),
          span(classes: 'muted', [
            Component.text(
              '${report.maximumRecoveryRounds == 0 ? 'No automatic recovery was authorized · ' : '${report.recoveryRoundsUsed} of ${report.maximumRecoveryRounds} automatic recovery round(s) used · '}'
              '${report.providerCallsPlanned} provider call(s)'
              '${report.providerCallsAuthorized == null ? '' : ' of ${report.providerCallsAuthorized} authorized'}',
            ),
          ]),
        ]),
      if (report.byObjective.isNotEmpty) ...[
        p(classes: 's4d-report__heading', [
          Component.text('Per-objective results'),
        ]),
        for (final row in report.byObjective)
          div(classes: 's4d-report__row', [
            span(classes: 's4d-report__row-label', [
              Component.text(_groupTitle(state, row.objectiveId)),
            ]),
            span(classes: 's4d-report__row-value', [
              Component.text(
                '${row.persisted} of ${row.requested} saved'
                '${row.shortfall > 0 ? ' · ${row.shortfall} remaining' : ''}',
              ),
            ]),
          ]),
      ],
      if (report.failureCategories.isNotEmpty) ...[
        p(classes: 's4d-report__heading', [
          Component.text('Why the remaining questions were not saved'),
        ]),
        for (final entry in report.failureCategories.entries)
          div(classes: 's4d-report__failure', [
            span(classes: 's4d-report__failure-label', [
              Component.text(
                '${_failureLabel(entry.key, report)} '
                '(${entry.value} slot${entry.value == 1 ? '' : 's'})',
              ),
            ]),
            ?_failureReason(entry.key, report),
          ]),
      ],
      p(
        classes: 's4d-report__outcome',
        attributes: {'role': 'status'},
        [Component.text(_outcomeSentence(report))],
      ),
      if (report.persisted > 0)
        p(classes: 'hint', [
          Component.text(
            'The saved questions are available for review below. Generating '
            'them does not approve, publish or authorize them for fielding.',
          ),
        ]),
    ]);
  }

  Component _reportCount(String label, String value) => div(
    classes: 's4d-report__count',
    [
      span(classes: 's4d-report__value', [Component.text(value)]),
      span(classes: 's4d-report__label', [Component.text(label)]),
    ],
  );

  /// The server's own reason for the first slot in this category, when it gave
  /// one. A category without a code still names what the owner must change.
  Component? _failureReason(String category, QgRecoveryReport report) {
    for (final round in report.rounds.reversed) {
      for (final verdict in round.verdicts) {
        if (verdict.category != category) continue;
        final reason = verdict.reason;
        if (reason == null || reason.isEmpty) continue;
        return span(classes: 's4d-report__failure-reason', [
          Component.text(reason),
        ]);
      }
    }
    return null;
  }

  String _failureLabel(String category, QgRecoveryReport report) {
    for (final round in report.rounds.reversed) {
      for (final verdict in round.verdicts) {
        if (verdict.category == category && verdict.label.isNotEmpty) {
          return verdict.label;
        }
      }
    }
    return switch (category) {
      'TRANSIENT_PROVIDER' => 'Provider was temporarily unavailable',
      'UNKNOWN_OUTCOME' => 'Execution outcome unknown',
      'CORRECTABLE_VALIDATION' => 'Response did not meet the measurement contract',
      'DUPLICATE' => 'Measurement already exists',
      'STIMULUS_HELD' => 'Required business information is missing',
      'OBJECTIVE_HELD' => 'Objective is not eligible for generation',
      'AUTHORIZATION' => 'Execution is not authorized',
      'BUDGET' => 'Execution budget exhausted',
      'PERSISTENCE' => 'Question could not be stored',
      'ABSTAINED' => 'Model declined to measure this construct',
      _ => 'Unclassified failure',
    };
  }

  String _outcomeSentence(QgRecoveryReport report) {
    final recovery = report.recoveryRoundsUsed == 0
        ? ''
        : report.recoveryRoundsUsed == 1
        ? ' One automatic recovery round ran.'
        : ' ${report.recoveryRoundsUsed} automatic recovery rounds ran.';
    return switch (report.outcome) {
      'COMPLETE' =>
        'Every requested question was validated and saved.$recovery',
      'PARTIAL' =>
        '${report.persisted} of ${report.requested} questions were saved; '
            '${report.remaining} could not be produced.$recovery',
      _ =>
        'No question could be produced for this request.$recovery The reasons '
            'above are what must change before another attempt.',
    };
  }

  /// The owner-facing disclosure for the exact requests a pass would send.
  ///
  /// Nothing here grants anything by itself. The server's manifest is shown
  /// verbatim, the acknowledgement is a separate act, and the grant button is
  /// the only thing that writes a consent row.
  Component _consentPanel(
    Stage4DevelopmentState state,
    Map<String, dynamic> preview,
  ) {
    final body = Map<String, dynamic>.from(preview['manifest'] as Map? ?? {});
    final calls = (body['calls'] as List? ?? []).whereType<Map>().toList();
    final objectives = (body['selected_objective_ids'] as List? ?? []).join(
      ', ',
    );
    final first = calls.isEmpty ? <String, dynamic>{} : calls.first;
    final canApprove =
        preview['ready_for_consent'] == true &&
        state.consentAcknowledged &&
        !state.consentBusy;
    return div(classes: 'consent-overlay', [
      div(
        classes: 'consent-dialog',
        attributes: {
          'role': 'dialog',
          'aria-modal': 'true',
          'aria-labelledby': 's4-consent-title',
        },
        [
          h3(id: 's4-consent-title', [
            Component.text('Question generation consent'),
          ]),
          p([
            Component.text(
              'Your selected business information will be sent to an external AI provider to draft questionnaire questions. Review the request before approving.',
            ),
          ]),
          _railRow(
            'Research objectives',
            objectives.isEmpty ? 'No executable objectives' : objectives,
          ),
          _railRow(
            'Requested questions',
            '${body['requested_question_count'] ?? state.quantity}',
          ),
          _railRow(
            'AI provider',
            Uri.tryParse('${first['endpoint'] ?? ''}')?.host ?? 'Not available',
          ),
          _railRow(
            'Purpose',
            'Draft customer research questions for your review',
          ),
          p(classes: 'hint', [
            Component.text(
              'No automatic retries. No monetary spending cap is enforced. Questions are not approved or published automatically.',
            ),
          ]),
          details(classes: 'technical-details', [
            summary([Component.text('More details')]),
            p([
              Component.text(
                'Model: ${first['model'] ?? "Not available"}. Calls: ${calls.length}.',
              ),
            ]),
            p([
              Component.text(
                'Data shared: ${(body['data_shared'] as List? ?? []).join('; ')}',
              ),
            ]),
            p([
              Component.text(
                'Execution limits: ${jsonEncode(body['execution_limits'] ?? {})}',
              ),
            ]),
            p([
              Component.text(
                'Assessment: ${body['assessment_id'] ?? ""}. Manifest: ${preview['manifest_sha256'] ?? ""}',
              ),
            ]),
            p([
              Component.text(
                'Consent is single-use, expires after one hour, and is bound to this exact request and business context.',
              ),
            ]),
            pre([
              Component.text(
                const JsonEncoder.withIndent('  ').convert({
                  'requests': body['requests'],
                  'held': body['held'],
                  'calls': body['calls'],
                }),
              ),
            ]),
          ]),
          label(classes: 'consent-check', [
            input(
              checked: state.consentAcknowledged,
              attributes: {
                'type': 'checkbox',
                'aria-label':
                    'I approve external AI processing for this question request',
                if (state.consentBusy) 'disabled': 'true',
              },
              events: events(
                onChange: (_) => _notifier.setConsentAcknowledged(
                  !state.consentAcknowledged,
                ),
              ),
            ),
            Component.text(
              'I have reviewed this request and approve the described external AI processing.',
            ),
          ]),
          if (state.consentError != null)
            p(
              classes: 'status-text error',
              attributes: {'role': 'alert'},
              [Component.text(state.consentError!)],
            ),
          if (preview['ready_for_consent'] != true)
            p(classes: 'hint', [
              Component.text(
                'No authorized executable request is available. Review the holds in More details.',
              ),
            ]),
          div(classes: 'consent-footer', [
            button(
              attributes: {
                'type': 'button',
                if (state.consentBusy) 'disabled': 'true',
              },
              events: events(onClick: _notifier.cancelExecutionConsent),
              [Component.text('Cancel')],
            ),
            button(
              classes: 'primary',
              attributes: {
                'type': 'button',
                if (!canApprove) 'disabled': 'true',
              },
              events: events(onClick: _notifier.grantExecutionConsent),
              [
                Component.text(
                  state.consentBusy ? 'Approving…' : 'Approve & Generate',
                ),
              ],
            ),
          ]),
        ],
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
        selected > 0 &&
        !state.confirming &&
        state.selectionReady &&
        state.questionsError == null;
    final confirmBlock = state.confirmBlockReason;
    return div(classes: 'subpanel', [
      div(classes: 'section-title', [
        h3([Component.text('Generated questions')]),
        button(
          attributes: const {'type': 'button'},
          events: events(onClick: () => _notifier.refreshQuestions()),
          [Component.text('Refresh saved questions')],
        ),
        span(classes: 'muted', [
          Component.text('$total question${total == 1 ? '' : 's'}'),
        ]),
      ]),
      p(classes: 'hint', [
        Component.text(
          'Review each proposed question and select those you want to use.',
        ),
      ]),
      div(
        classes: 'qcombined',
        attributes: const {'aria-live': 'polite'},
        [
          strong([Component.text('Combined selection: $selected questions')]),
          span([
            Component.text(
              'Requested selection: $selected · ready for development: ${state.selectedQuestions.where((q) => q.eligibleForSelection && q.hasIntendedAnswer).length} · confirmed within selection: ${state.selectedQuestions.where((q) => q.alreadySelected).length} · unresolved: ${state.selectedQuestions.where((q) => !q.eligibleForSelection || !q.hasIntendedAnswer).length}',
            ),
          ]),
          p([
            Component.text(
              'Last persisted confirmation: ${state.questions.where((q) => q.candidate.selectionConfirmed).length} questions',
            ),
          ]),
          for (final hash
              in state.questions
                  .map((q) => q.candidate.contextPacketHash)
                  .toSet())
            p([
              Component.text(
                'BCB ${hash == null ? 'not recorded' : _shortId(hash)}: ${state.questions.where((q) => q.candidate.contextPacketHash == hash && state.selectedQuestionIds.contains(q.candidateId)).length} selected',
              ),
            ]),
        ],
      ),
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
            'Your saved questions could not be loaded. ${state.questionsError!}',
          ),
        ]),
      if (state.loading && total == 0)
        div(classes: 'empty', [
          strong([Component.text('Loading questions…')]),
        ])
      else if (total == 0)
        div(classes: 'empty', [
          strong([Component.text('No questions generated yet')]),
          Component.text(
            state.hasBatch
                ? 'No new questions were generated. Review the generation '
                      'results above.'
                : 'Choose research objectives and click Generate Questions.',
          ),
        ])
      else
        ..._questionGroups(state),
      button(
        classes: 'primary full',
        attributes: {
          'type': 'button',
          if (!canConfirm) ...{'disabled': 'true', 'title': confirmBlock},
        },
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
      // Every disabled state now names its own reason. Before this change a
      // pool with nothing ticked — or one already confirming — was disabled
      // with no sentence at all, which read as a broken Confirm button.
      if (!canConfirm && confirmBlock.isNotEmpty)
        p(classes: 'status-text error', [Component.text(confirmBlock)]),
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
    final pools = <String, List<Stage4Question>>{};
    for (final question in state.questions) {
      // Source identity is the immutable recorded BCB, never a generation run
      // or the revision at which the question happened to be generated.
      final fingerprint = question.candidate.contextPacketHash;
      final key = fingerprint?.isNotEmpty == true
          ? fingerprint!
          : 'unbound:${question.candidateId}';
      pools.putIfAbsent(key, () => []).add(question);
    }
    final ordered = pools.entries.toList()
      ..sort((left, right) {
        final ac =
            left.value.first.candidate.applicability['current_context_hash'] ==
            left.key;
        final bc =
            right.value.first.candidate.applicability['current_context_hash'] ==
            right.key;
        return ac == bc
            ? left.key.compareTo(right.key)
            : ac
            ? -1
            : 1;
      });
    return [
      for (final pool in ordered)
        div(classes: 'qsource-pool', [
          button(
            classes: 'qsource-title',
            attributes: {
              'type': 'button',
              'aria-expanded':
                  '${_poolExpanded[pool.key] ?? (pool.value.first.candidate.applicability['current_context_hash'] == pool.key)}',
            },
            events: events(
              onClick: () => setState(() {
                _poolExpanded[pool.key] =
                    !(_poolExpanded[pool.key] ??
                        (pool
                                .value
                                .first
                                .candidate
                                .applicability['current_context_hash'] ==
                            pool.key));
              }),
            ),
            [
              Component.text(
                pool.key.startsWith('unbound:')
                    ? 'Source pool not recorded'
                    : 'BCB source pool ${_shortId(pool.key)}',
              ),
            ],
          ),
          p(classes: 'hint', [
            Component.text(
              'Original revisions ${pool.value.map((q) => q.candidate.assessmentRevision).toSet().join(', ')} · ${pool.value.length} questions · ${pool.value.where((q) => state.selectedQuestionIds.contains(q.candidateId)).length} selected · '
              '${pool.value.first.candidate.applicability['current_context_hash'] == pool.key ? 'Current business context' : 'Original business context'}',
            ),
          ]),
          if (_poolExpanded[pool.key] ??
              (pool
                      .value
                      .first
                      .candidate
                      .applicability['current_context_hash'] ==
                  pool.key))
            for (final objective
                in pool.value.map((q) => q.objectiveId).toSet()) ...[
              div(classes: 'group-title', [
                Component.text(_groupTitle(state, objective)),
              ]),
              for (final question in pool.value.where(
                (q) => q.objectiveId == objective,
              ))
                _questionCard(state, question),
            ],
        ]),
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
    final number =
        state.questions.indexWhere(
          (q) => q.candidateId == question.candidateId,
        ) +
        1;
    final multiple = {
      'MULTIPLE_CHOICE',
      'MULTI_SELECT',
      'MULTI_CHOICE',
    }.contains(candidate.responseFormat.toUpperCase());
    final status = candidate.review.reviewed
        ? question.approvedForReview
              ? 'Approved'
              : {'REJECTED', 'REJECT'}.contains(candidate.review.decision)
              ? 'Rejected'
              : 'Reviewed'
        : 'Pending review';
    return article(
      classes: 'question${checked ? ' checked' : ''}',
      attributes: {'aria-label': 'Question $number'},
      [
        div(classes: 'qtop', [
          strong(classes: 'qnumber', [Component.text('Question $number')]),
          span(classes: 'qformat', [
            Component.text(_formatLabel(candidate.responseFormat)),
          ]),
          span(
            classes:
                'qreview-status ${status == "Approved"
                    ? "approved"
                    : status == "Rejected"
                    ? "rejected"
                    : "pending"}',
            attributes: {'role': 'status'},
            [Component.text(status)],
          ),
        ]),
        div(classes: 'qbody', [
          h4([Component.text(candidate.question)]),
          div(classes: 'qmeta', [
            span([Component.text(_groupTitle(state, question.objectiveId))]),
            span([
              Component.text(
                'Purpose: ${_purposeLabel(candidate.questionPurpose)}',
              ),
            ]),
            span([Component.text('Pool: ${_poolLabel(candidate)}')]),
          ]),
          p(classes: 'qprov', [Component.text(_executionLine(candidate))]),
        ]),
        if (candidate.compatibility['advisory_only'] == true)
          p(classes: 'qapplicability', [
            Component.text(
              'Research review deferred; available for development selection.',
            ),
          ]),
        if (!question.eligibleForSelection && status != 'Pending review')
          p(classes: 'qblocked', [
            Component.text(_selectionExplanation(question)),
          ]),
        p(
          classes:
              'qintention ${question.hasIntendedAnswer ? "complete" : "pending"}',
          [
            Component.text(
              question.hasIntendedAnswer
                  ? 'Expected answer completed'
                  : 'Expected answer not selected',
            ),
          ],
        ),
        if (busy)
          p(
            classes: 'status-text',
            attributes: {'role': 'status'},
            [Component.text('Saving review…')],
          ),
        if (candidate.options.isNotEmpty)
          details(
            attributes: {
              if (!candidate.review.reviewed ||
                  checked && !question.hasIntendedAnswer)
                'open': 'true',
            },
            classes: 'qoptions',
            [
              summary([
                Component.text(
                  'Response options & expected answer'
                  '${question.hasIntendedAnswer ? ' · completed' : ''}',
                ),
              ]),
              p(classes: 'hint', [
                Component.text(
                  'Choose the answer you expect customers to give. This planning answer is not a customer response or research evidence.',
                ),
              ]),
              div(
                classes: 'choices',
                attributes: {
                  'role': multiple ? 'group' : 'radiogroup',
                  'aria-label': 'Expected answer for question $number',
                },
                [
                  for (final option in candidate.options)
                    button(
                      classes: question.intendedAnswer.contains(option.code)
                          ? 'choice is-chosen'
                          : 'choice',
                      attributes: {
                        'type': 'button',
                        'role': multiple ? 'checkbox' : 'radio',
                        'aria-checked':
                            '${question.intendedAnswer.contains(option.code)}',
                        'aria-label': '${option.code} — ${option.label}',
                        // Per-question, not page-level: a question the server already
                        // holds as confirmed keeps its recorded intention, but the
                        // owner can still set intentions on the questions that are
                        // not confirmed yet.
                        if (busy ||
                            candidate.selectionConfirmed ||
                            state.questionsError != null) ...{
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
                        span(
                          classes: multiple
                              ? 'choice-mark square'
                              : 'choice-mark radio',
                          attributes: {'aria-hidden': 'true'},
                          [
                            Component.text(
                              question.intendedAnswer.contains(option.code)
                                  ? (multiple ? '✓' : '●')
                                  : '',
                            ),
                          ],
                        ),
                        span(classes: 'choice-code', [
                          Component.text(option.code),
                        ]),
                        span([Component.text(option.label)]),
                      ],
                    ),
                ],
              ),
            ],
          ),
        details(classes: 'qdetails', [
          summary([Component.text('More details')]),
          p([Component.text('Question identity: ${candidate.candidateId}')]),
          p([
            Component.text('Applicability: ${_applicabilityLabel(candidate)}'),
          ]),
          p([
            Component.text(
              'Original revision: ${candidate.assessmentRevision ?? 'Not recorded'}',
            ),
          ]),
          p([
            Component.text(
              'Original context hash: ${candidate.contextPacketHash ?? 'Not recorded'}',
            ),
          ]),
          if (candidate.applicability['current_revision'] != null)
            p([
              Component.text(
                'Current confirmed revision: ${candidate.applicability['current_revision']}',
              ),
            ]),
          if (candidate.applicability['current_context_hash'] != null)
            p([
              Component.text(
                'Current context hash: ${candidate.applicability['current_context_hash']}',
              ),
            ]),
          if (candidate.applicability['reason'] != null)
            p([
              Component.text(
                'Applicability reason: ${candidate.applicability['reason']}',
              ),
            ]),
          if (candidate.compatibility.isNotEmpty)
            p([
              Component.text(
                'Compatibility: ${candidate.compatibility['status']}. ${(candidate.compatibility['reasons'] as List? ?? []).join(' ')}',
              ),
            ]),
          p([
            Component.text(
              'Generation origin: ${candidate.executionMode}; provider: ${candidate.modelProvider}; requested model: ${candidate.modelRequested}; dispatched: ${candidate.dispatched}',
            ),
          ]),
          if (candidate.manualRevision.isNotEmpty)
            p([
              Component.text(
                'Revision provenance: ${candidate.manualRevision}',
              ),
            ]),
          if (candidate.measurementRules.isNotEmpty ||
              candidate.measurementSpecification.isNotEmpty)
            _measurementDetails(candidate),
          if (candidate.runId != null)
            p([Component.text('Generation run: ${candidate.runId}')]),
          if (candidate.generationBatchId != null)
            p([
              Component.text(
                'Generation batch: ${candidate.generationBatchId}',
              ),
            ]),
          if (candidate.selectionBlockers.isNotEmpty)
            p([
              Component.text(
                'Backend selection reasons: ${candidate.selectionBlockers.join(', ')}',
              ),
            ]),
        ]),
        if (candidate.candidateId.startsWith('v7:') &&
            candidate.executionMode == 'LIVE' &&
            !candidate.review.reviewed)
          div(classes: 'qreview-actions', [
            button(
              classes: 'primary',
              attributes: {
                'type': 'button',
                if (busy || state.confirming || state.questionsError != null)
                  'disabled': 'true',
              },
              events: events(
                onClick: () => _notifier.reviewV7Question(
                  question.candidateId,
                  'APPROVED',
                ),
              ),
              [Component.text('Approve question')],
            ),
            button(
              classes: 'review-reject',
              attributes: {
                'type': 'button',
                if (busy || state.confirming || state.questionsError != null)
                  'disabled': 'true',
              },
              events: events(
                onClick: () => _notifier.reviewV7Question(
                  question.candidateId,
                  'REJECTED',
                ),
              ),
              [Component.text('Reject question')],
            ),
          ]),
        if (!candidate.candidateId.startsWith('v7:'))
          button(
            attributes: {
              'type': 'button',
              if (busy || state.confirming || state.questionsError != null)
                'disabled': 'true',
            },
            events: events(
              onClick: () => _notifier.rejectQuestion(question.candidateId),
            ),
            [Component.text('Reject question')],
          ),
        if (error != null)
          p(
            classes: 'status-text error',
            attributes: {'role': 'alert'},
            [Component.text(error)],
          ),
        div(classes: 'qfooter', [
          label(classes: 'use', [
            input(
              checked: checked,
              attributes: {
                'type': 'checkbox',
                'aria-label': 'Use question ${question.candidateId}',
                // Keep the existing backend eligibility; revision comparisons
                // and displayed metadata must never override that verdict.
                if (state.confirming ||
                    !question.eligibleForSelection && !checked) ...{
                  'disabled': 'true',
                  'title': _selectionExplanation(question),
                },
              },
              events: events(
                onChange: (_) => _notifier.toggleQuestion(question.candidateId),
              ),
            ),
            Component.text('Use question'),
          ]),
          span(
            classes: 'qselection',
            attributes: const {'role': 'status', 'aria-live': 'polite'},
            [
              Component.text(
                checked
                    ? candidate.selectionConfirmed
                          ? 'Selected · confirmed in pool'
                          : 'Selected · confirmation pending'
                    : candidate.selectionConfirmed
                    ? 'Unselected locally · saved pool unchanged until confirmation'
                    : 'Not selected',
              ),
            ],
          ),
        ]),
      ],
    );
  }

  String _purposeLabel(String? purpose) => switch (purpose) {
    'VALIDATION' => 'Validation',
    'EXPLORATION' => 'Exploration',
    _ => 'Not recorded',
  };

  String _poolLabel(QgCandidate candidate) =>
      switch (candidate.poolMembership) {
        'CONFIRMED' => 'Confirmed questionnaire pool',
        'SELECTED_PENDING_CONFIRMATION' =>
          'Saved selection · confirmation pending',
        'NOT_CONFIRMED' => 'Not in confirmed questionnaire pool',
        _ => 'Membership not available',
      };

  String _applicabilityLabel(QgCandidate candidate) =>
      candidate.compatibility['advisory_only'] == true
      ? 'Research review deferred'
      : switch (candidate.applicability['status']) {
          'APPLICABLE' => 'Available for selection',
          'APPLICABLE_DECLARATION_UNCHANGED' =>
            'Business information unchanged',
          'NEEDS_REVALIDATION' => 'Review required before reuse',
          'STALE' => 'Previous business context requires verification',
          _ => 'Not reported by the server',
        };

  String _selectionExplanation(Stage4Question question) {
    final reasons = question.candidate.selectionBlockers;
    if (reasons.isEmpty) {
      return question.blockedReason.isEmpty
          ? 'The server will not accept a selection for this question.'
          : question.blockedReason;
    }
    return reasons
        .map(
          (reason) => switch (reason) {
            'NOT_APPROVED' =>
              'Review the question and measurement specification, then use Approve question below to enable selection.',
            'NEEDS_REVALIDATION' || 'STALE' =>
              '${_applicabilityLabel(question.candidate)}. ${question.candidate.applicability['reason'] ?? 'The server cannot establish that the previous business context remains applicable.'}',
            'QUESTION_VERSION_SUPERSEDED' =>
              'A corrected version replaces this question. Select the current version.',
            'PROVENANCE_NOT_ELIGIBLE' || 'DETERMINISTIC_FIXTURE' =>
              'This question has no eligible generation provenance for the current pool.',
            'OBJECTIVE_NOT_QUESTIONNAIRE_ELIGIBLE' ||
            'OBJECTIVE_NOT_ELIGIBLE' =>
              'The research objective is not currently eligible for questionnaire selection.',
            'OBJECTIVE_APPROVAL_NOT_CURRENT' =>
              'The research objective needs current execution authorization.',
            'OWNER_INTENTION_INVALID' =>
              'Choose a valid intended response before confirming this question.',
            'QUESTION_DIGEST_MISMATCH' ||
            'VALIDATION_RECEIPT_MISSING' ||
            'VALIDATION_NOT_PASS' ||
            'NOT_VALIDATED' =>
              'The saved question or its validation evidence requires verification.',
            _ => 'Selection is unavailable. Backend reason: $reason.',
          },
        )
        .join(' ');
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
    if ({
      'MULTIPLE_CHOICE',
      'MULTI_SELECT',
      'MULTI_CHOICE',
    }.contains(question.candidate.responseFormat.toUpperCase())) {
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
    if (candidate.manualRevision.isNotEmpty)
      return 'Owner-revised version of an AI-generated question';
    if (candidate.executionMode == 'DETERMINISTIC' ||
        candidate.modelRequested == 'deterministic-fixture')
      return 'Deterministic test question';
    if (candidate.isSimulated) return 'Simulated test question';
    if (!candidate.dispatched) return 'Generation origin not verified';
    return 'AI-generated · ${candidate.modelProvider.isEmpty ? "Provider not recorded" : candidate.modelProvider}';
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

  List<Component> _requiredInputDisplay(Stage4DevelopmentState state) {
    final data = state.requiredInputs;
    if (data == null || data['verified'] != true)
      return [
        p(classes: 'hint', [
          Component.text(
            data?['message'] as String? ?? 'Checking required inputs…',
          ),
        ]),
      ];
    final rows = (data['missing_inputs'] as List? ?? [])
        .whereType<Map>()
        .toList();
    if (rows.isEmpty)
      return [
        p(classes: 'required-inputs-complete', [
          Component.text('✓ All required inputs completed'),
        ]),
      ];
    return [
      h3([Component.text('Missing required inputs (${rows.length})')]),
      for (final row in rows)
        div(classes: 'missing-input', [
          strong([Component.text('${row['name']}')]),
          small([Component.text('Stage 2 · ${row['stage']}')]),
          p([Component.text('${row['explanation']}')]),
        ]),
      button(
        attributes: {
          'type': 'button',
          if (component.onCompleteMissingInputs == null) 'disabled': 'true',
        },
        events: events(onClick: component.onCompleteMissingInputs),
        [Component.text('Complete missing inputs')],
      ),
    ];
  }

  Component _checklistRow(String label, bool complete, {bool active = false}) {
    final status = complete
        ? 'Completed'
        : active
        ? 'In progress'
        : 'Pending';
    return div(
      classes:
          'checklist-row ${complete
              ? "complete"
              : active
              ? "active"
              : "pending"}',
      attributes: {'role': 'listitem', 'aria-label': '$label: $status'},
      [
        span(
          classes: 'completion-indicator',
          attributes: {'aria-hidden': 'true'},
          [
            Component.text(
              complete
                  ? '✓'
                  : active
                  ? '…'
                  : '○',
            ),
          ],
        ),
        span(classes: 'checklist-label', [Component.text(label)]),
        small([Component.text(status)]),
      ],
    );
  }

  /// The rail before anything has been read: shell, heading and skeletons.
  ///
  /// Same containers and class names as the loaded rail, so the swap keeps the
  /// column's width, padding and gap instead of collapsing the layout.
  Component _railLoading() => aside(classes: 'panel sticky', [
    h2([Component.text('Question development')]),
    div(attributes: const {'aria-busy': 'true'}, [
      const Skeleton(variant: 'row', count: 4),
      const Skeleton(variant: 'block'),
      const Skeleton(variant: 'row', count: 3),
    ]),
    p(classes: 'small asw-muted', [
      Component.text('Loading your objectives and saved questions…'),
    ]),
  ]);

  Component _rail(Stage4DevelopmentState state) {
    // Initial loading renders the rail's own shell and skeletons only. The
    // populated rail states counters, a checklist of ticked/unticked steps and
    // a "Continue to Stage 5" control — every one of which is a claim about a
    // read that has not answered yet. A zero next to "Generated questions" is
    // not "no questions exist", it is "we have not looked".
    if (state.loading) return _railLoading();
    final set = state.objectives;
    final batch = state.batch;
    final account = batch?.accounting ?? {};
    final planned = (account['planned_executable'] as num?)?.toInt();
    final terminal = (account['terminal_executable'] as num?)?.toInt();
    // Null when the campaign has not reported an execution percentage yet.
    // Coercing that to 0 printed "0%" above a campaign that was running, which
    // reads as a stalled run rather than as a figure that does not exist.
    final percent = (account['execution_percent'] as num?)?.round();
    final complete =
        batch != null &&
        state.consentRequired == null &&
        !state.generating &&
        (planned != null && terminal == planned ||
            account.isEmpty && batch.completed >= batch.requested);
    final selected = state.selectedQuestions;
    final consent =
        state.consentRequired == null &&
        (state.consentGrantedFor != null ||
            batch?.dispatchesModel == true ||
            batch?.campaignId != null);
    return aside(classes: 'panel sticky', [
      h2([Component.text('Question development')]),
      _railRow('Permanent objectives', '${set.permanentCount}'),
      if (set.approvedAdditionalCount > 0)
        _railRow(
          'Approved additional objectives',
          '${set.approvedAdditionalCount}',
        ),
      _railRow(
        'Selected for generation',
        '${state.selectedObjectiveIds.length} / ${set.objectives.length}',
      ),
      ..._requiredInputDisplay(state),
      div(
        classes: 'workflow-checklist',
        attributes: {'role': 'list'},
        [
          _checklistRow(
            'Business context confirmed',
            state.binding != null && !state.loading,
            active: state.loading,
          ),
          _checklistRow(
            'Research objectives selected',
            state.selectedObjectiveIds.isNotEmpty,
          ),
          _checklistRow(
            'AI consent approved',
            consent,
            active: state.consentBusy,
          ),
          _checklistRow(
            'Question generation completed',
            complete,
            active: state.generating,
          ),
          _checklistRow(
            'Questions reviewed and selected',
            selected.isNotEmpty && selected.every((q) => q.approvedForReview),
          ),
          _checklistRow(
            'Intended answers completed',
            selected.isNotEmpty && state.selectionReady,
          ),
          _checklistRow(
            'Question selection confirmed',
            state.confirmed && selected.isNotEmpty,
            active: state.confirming,
          ),
        ],
      ),
      hr(),
      if (state.generating) ...[
        if (percent == null)
          p(
            classes: 'small asw-muted',
            attributes: const {'aria-busy': 'true'},
            [
              Component.text(
                'The campaign is running. Its completion percentage appears '
                'once the first request reports back.',
              ),
            ],
          )
        else ...[
          div(classes: 'progress-value', [Component.text('$percent%')]),
          div(
            classes: 'meter',
            attributes: {
              'role': 'progressbar',
              'aria-label': 'Executable requests completed',
              'aria-valuemin': '0',
              'aria-valuemax': '100',
              'aria-valuenow': '$percent',
            },
            [
              span(attributes: {'style': 'width: $percent%'}, const []),
            ],
          ),
        ],
        _railRow(
          'Completed executable requests',
          planned == null ? 'Awaiting campaign status' : '$terminal / $planned',
        ),
        _railRow(
          'Newly persisted questions',
          '${batch?.questionsReturned ?? 0}',
        ),
      ] else ...[
        _railRow('Generated questions', '${state.questions.length}'),
        _railRow('Selected questions', '${state.selectedQuestionIds.length}'),
        _railRow(
          'Confirmed questions',
          '${state.questions.where((q) => q.alreadySelected).length}',
        ),
      ],
      details(classes: 'technical-details', [
        summary([Component.text('More details')]),
        if (state.generationMessage != null)
          p(classes: 'hint', [Component.text(state.generationMessage!)]),

        if (batch != null) ...[
          _railRow('Campaign', batch.campaignId ?? 'Identity unavailable'),
          _railRow(
            'Campaign requested questions',
            '${batch.questionsRequested}',
          ),
          _railRow(
            'Execution completion',
            percent == null ? 'Awaiting status' : '$percent%',
          ),
          _railRow(
            'Generation yield',
            batch.questionsRequested == 0
                ? '0%'
                : '${(100 * batch.questionsReturned / batch.questionsRequested).round()}%',
          ),
          _railRow('Questions not generated', '${batch.shortfall}'),
          for (final entry in (account['outcome_counts'] as Map? ?? {}).entries)
            _railRow(
              '${entry.key}'.replaceAll('_', ' ').toLowerCase(),
              '${entry.value}',
            ),
          p(classes: 'hint', [Component.text(_railStatus(state))]),
        ],
        ..._researchLimitations(state),
        if (state.binding != null) ...[
          _railRow('Assessment', state.binding!.assessmentId),
          _railRow('Confirmed revision', '${state.binding!.expectedRevision}'),
          _railRow('Confirmation', state.binding!.confirmationId),
          _railRow('Business context', state.binding!.contextId),
        ],
        p(classes: 'hint', [
          Component.text(
            'Deferred research checks are advisory for development. This checklist grants no scientific acceptance, publication or customer collection authority. The blue stage circle and Stage 5 entry still follow server readiness.',
          ),
        ]),
        p(classes: 'hint', [
          Component.text('Stage 4 build $kStage4BuildStamp'),
        ]),
      ]),
      button(
        classes: 'primary full',
        attributes: {
          'type': 'button',
          // `confirmed` is the pool readback's verdict for the current ticked
          // set, so this is the server's answer, not this page's claim. An
          // empty selection cannot enable it: nothing has been confirmed.
          if (!state.confirmed ||
              state.selectedQuestionIds.isEmpty ||
              component.onContinue == null) ...{
            'disabled': 'true',
            'title': state.selectedQuestionIds.isEmpty
                ? 'Tick the questions to use, then confirm them.'
                : 'The confirmed-question-pool readback does not yet hold '
                      'every ticked question. Re-confirm the ones named above.',
          },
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
                ? 'The server holds every ticked question in its confirmed '
                      'pool. Stage 5 composes the questionnaire from those '
                      'records, not from this page.'
                : state.selectedQuestionIds.isEmpty
                ? 'Tick the questions to use and confirm them to enable the '
                      'continuation.'
                : 'Not every ticked question is in the confirmed pool yet. '
                      'Re-confirm; the questions named above are the ones '
                      'missing.',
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

  /// Objectives that are in scope but contribute nothing to the confirmed pool,
  /// shown as research limitations rather than as navigation blockers.
  ///
  /// Two distinct kinds, each named in its own words: a held objective (the
  /// engine's own verdict — no question can exist for it until the hold
  /// clears) and an eligible objective that returned no question (a generation
  /// shortfall). Neither blocks Stage 5 continuation or Adaptive Routing
  /// preparation: those need a non-empty confirmed pool, not full coverage.
  /// Stage 4's completion marker still reports the uncovered objective as
  /// outstanding work — that is the measurement contract, not this display.
  List<Component> _researchLimitations(Stage4DevelopmentState state) {
    final set = state.objectives;
    final held = [
      for (final objective in set.objectives)
        if (objective.approved &&
            !objective.measurementReady &&
            objective.holdReason.isNotEmpty)
          objective,
    ];
    final unreturned = [
      for (final objective in set.objectives)
        if (objective.approved &&
            objective.measurementReady &&
            objective.existingQuestions == 0)
          objective,
    ];
    if (held.isEmpty && unreturned.isEmpty) return const [];
    return [
      h3([Component.text('Research limitations')]),
      p(
        classes: 'hint',
        attributes: const {'role': 'status'},
        [
          Component.text(
            'Reported as limitations of this research scope. They do not '
            'block Stage 5 continuation or Adaptive Routing preparation, '
            'which need a confirmed pool, not full coverage.',
          ),
        ],
      ),
      for (final objective in held)
        _railRow('Held — ${objective.objectiveId}', objective.holdReason),
      for (final objective in unreturned)
        _railRow(
          'No question — ${objective.objectiveId}',
          'generation returned none; a research limitation, not a '
              'continuation block',
        ),
    ];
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
