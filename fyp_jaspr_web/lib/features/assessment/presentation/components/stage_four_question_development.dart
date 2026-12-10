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
import 'package:sitewise_jaspr_web/features/assessment/application/qg_recovery_policy.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/routing_disposition_readiness.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_section_status.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_adaptive_routing_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/assessment_change_bus.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_question_development.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage_four_five_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_section_status_chip.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/adaptive_preparation_panel_v2.dart';
import 'package:sitewise_jaspr_web/features/assessment/presentation/components/stage4_recovery_shortfall_dialog.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/dashboard_kit.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// The build that produced the served bundle, shown on the page.
///
/// The script file name never changes (`main.client.dart.js`), so a browser tab
/// that was opened before a rebuild keeps running the old code with nothing on
/// the page to say so. This stamp is the answer to "which code am I looking
/// at": if the rendered page does not carry it, the tab is stale and a reload
/// is the fix — not another round of debugging the state.
const String kStage4BuildStamp = 'stage4-20261208-adaptive-preparation-v2';

class StageFourQuestionDevelopment extends StatefulComponent {
  const StageFourQuestionDevelopment({
    super.key,
    required this.marketplaceAssessmentId,
    this.onContinue,
    this.onCompleteMissingInputs,
    this.onStage4StateChanged,
    this.workflowReadiness,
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

  /// CP19: invoked after a Stage 4 action changes persisted state (selection
  /// confirmation, a generation pass). The workspace refetches the
  /// authoritative `/workflow-readiness` payload so the checklist and the
  /// shared stepper reflect the new verdict instead of a stale snapshot.
  final Future<void> Function()? onStage4StateChanged;

  /// The workspace's read-only `/workflow-readiness` payload.
  ///
  /// Stage 4 completion is **not** decided by the generation campaign or by
  /// this component. This payload carries the server's `stage_4.complete`
  /// verdict from `assessment_progress.STAGE_4_RULE`, so the rail can show the
  /// same completion state as the workspace stepper.
  final Map<String, dynamic>? workflowReadiness;

  @override
  State<StageFourQuestionDevelopment> createState() =>
      _StageFourQuestionDevelopmentState();
}

class _StageFourQuestionDevelopmentState
    extends State<StageFourQuestionDevelopment>
    with AssessmentChangeSync<StageFourQuestionDevelopment> {
  /// The single authority over the recovery popup.
  ///
  /// CP-B08B: one popup, one acknowledgement, one retry. The gate owns both
  /// facts (is it warranted, has this outcome been answered) so no second
  /// surface can track the same state and disagree. It is not a completion
  /// claim: a new campaign has a different identity and is offered on its own
  /// merits.
  final QgRecoveryPopupGate _recoveryGate = QgRecoveryPopupGate();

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
      _recoveryGate.reset();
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
    // A write this notifier made has already re-read the candidates. Consume
    // that revision so the same operation does not issue a second request; the
    // workspace stepper and other listeners still receive the change.
    if (_notifier.consumeHandledAssessmentChange(
      component.marketplaceAssessmentId,
    )) {
      return;
    }
    final scopes = scopesFor(reason);
    final narrow =
        scopes.contains(ChangeScope.questions) &&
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
    // The routing notifier is read here, not only inside the panel, because the
    // dashboard's readiness strip and its single primary action both depend on
    // the confirmed-pool policy. Its `build()` returns the initial state and
    // loads nothing, so watching it adds no request.
    final routing = context.watch(stage4AdaptiveRoutingProvider);
    _scheduleRecoveryPopup(state);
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
    final layout = div(classes: 'layout', [
      _mainPanel(state, routing),
      _rail(state, routing),
    ]);
    if (!_recoveryGate.isOpen) return div(classes: 's4d', [layout]);
    return div(classes: 's4d', [layout, _recoveryDialog(state)]);
  }

  /// Opens the recovery popup once for one finished campaign outcome.
  ///
  /// The identity comes from the server's campaign report: campaign id,
  /// requested/persisted/remaining, outcome and recovery rounds. No new
  /// fingerprint contract is introduced, and an ordinary rebuild cannot reopen
  /// a notice the owner has already answered.
  void _scheduleRecoveryPopup(Stage4DevelopmentState state) {
    final opened = _recoveryGate.offer(
      identity: _recoveryOutcomeIdentity(state),
      hasBlockingUnknownDispatches: state.hasBlockingUnknownDispatches,
      canStartRecovery: _canStartRecovery(state),
      report: state.recovery,
      eligible: _recoveryEligibleQuantity(state),
    );
    if (!opened) return;
    Future.microtask(() {
      if (!mounted) return;
      setState(() {});
    });
  }

  void _openRecoveryPopup() {
    if (!mounted) return;
    if (!_recoveryGate.openByRequest()) return;
    setState(() {});
  }

  void _closeRecoveryPopup() {
    if (!mounted || !_recoveryGate.isOpen) return;
    _recoveryGate.close();
    setState(() {});
  }

  Future<void> _retryRecovery() async {
    _closeRecoveryPopup();
    await _notifier.retryShortfall();
  }

  // -- left column -----------------------------------------------------------

  Component _mainPanel(
    Stage4DevelopmentState state,
    Stage4AdaptiveRoutingState routing,
  ) {
    // Derived once, here, because this is where the three section headers are
    // built. The collapsed summary and the expanded panel badge both read these
    // values, so they cannot report different things about the same pool.
    final readiness = _readiness(routing);
    final adaptiveIndicator = adaptiveSectionIndicator(
      designValidated: _designValidated(state),
      confirmed: state.confirmed,
      readiness: readiness,
      poolPolicy: routing.poolPolicy,
    );
    final policyIndicator = policySectionIndicator(
      designValidated: _designValidated(state),
      confirmed: state.confirmed,
      readiness: readiness,
      poolPolicy: routing.poolPolicy,
      contractReadError: routing.sourceErrors['contract'],
      executionContract: routing.executionContract,
      policyAdopted: routing.policyAdopted,
    );
    return section(classes: 'panel', [
      // The approved reference names this panel "Question Development &
      // Preparation" and states its three obligations in one line. The shared
      // stage vocabulary still supplies the *navigation* name (the stepper and
      // the breadcrumb leaf), so only this heading changes.
      h2([Component.text('Question Development & Preparation')]),
      p(classes: 'muted', [
        Component.text(
          'Review and confirm questions, complete Adaptive Design and adopt the '
          'execution policy.',
        ),
      ]),
      if (state.loading)
        loadingState(
          'Loading your business details and questions…',
          mode: LoadingMode.skeleton,
          skeletonVariant: 'block',
          skeletonCount: 4,
          classes: 's4d-loading',
        )
      else ...[
        // Approved preparation dashboard (2026-12-09): one header with the
        // authoritative counts and the single context-sensitive primary
        // action, then the three expandable review sections. The dashboard
        // reorganises presentation only — every control inside the sections
        // keeps its existing notifier call and backend gate.
        _stage4Dashboard(state, routing),
        // A targeted re-read keeps the verified content in place and says so
        // here. It must not be confused with the initial skeleton above.
        // A generation or confirmation pass owns the progress message. A
        // refresh underneath it is an internal reconciliation, not a second
        // operation the owner needs to read.
        if (state.refreshing && !state.generating && !state.confirming)
          loadingState(
            'Refreshing saved questions…',
            mode: LoadingMode.inline,
            classes: 's4d-loading s4d-loading--quiet',
          ),
        if (state.error != null)
          p(
            classes: 'status-text error',
            attributes: const {'role': 'alert'},
            [Component.text(state.error!)],
          )
        else ...[
          _objectivesPanel(state),
          // V2 replaces the old generation/result/recovery cards with one
          // preparation surface. The parent owns every real action and count.
          _adaptivePreparationPanel(state),
        ],
        // The questionnaire list is an owner review surface, not a fixture.
        // Visibility follows what the server actually persisted, not whether
        // the latest generation pass completed. It is the first expandable
        // dashboard section, open by default because review is the owner's
        // main work.
        if (state.questionsRead || state.questions.isNotEmpty)
          details(
            attributes: const {'open': 'true'},
            classes: 's4d-dash__section',
            [
              summary([
                Component.text('1 · Generated questions'),
                _sectionStatus(
                  questionsSectionIndicator(
                    confirmed: state.confirmed,
                    saved: state.questions.length,
                    selected: state.selectedQuestions.length,
                  ),
                ),
              ]),
              _questionsPanel(state),
            ],
          ),
        // CP16: Sections 2 and 3 mount whenever the assessment has a routing
        // binding, even while generation or confirmation is incomplete. They
        // are collapsed dashboard sections whose summary names the waiting
        // status; every execution control inside stays disabled by its own
        // backend gate until its prerequisite is genuinely satisfied.
        if (state.binding != null) ...[
          _routingSectionDetails(
            state: state,
            indicator: adaptiveIndicator,
            key: 's4d-ar-design',
            title: '2 · Adaptive design',
            section: Stage4RoutingSection.design,
          ),
          _routingSectionDetails(
            state: state,
            indicator: policyIndicator,
            key: 's4d-ar-policy',
            title: '3 · EGD-CS execution policy',
            section: Stage4RoutingSection.policy,
          ),
        ],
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

  /// The server has answered the current preparation pass with a usable pool,
  /// and that pool can carry an Adaptive Design.
  ///
  /// This is deliberately not the same as `confirmed`: an owner must still be
  /// able to see the saved questions and record intended answers before the
  /// confirmed-pool readback can exist. It is also not a completion claim —
  /// the Continue control and Stage 5 remain gated by the server's own
  /// readiness verdict.
  ///
  /// CP17.3: this is deliberately **not** a generation-yield test. It used to
  /// require `remaining == 0`, which turned a historical shortfall into a
  /// permanent block: with 6 of 7 questions saved the outstanding count never
  /// reached zero, so Sections 2 and 3 rendered "Waiting — question generation
  /// incomplete" for ever and the owner could not design routing over the six
  /// questions already confirmed. A completed assessment in this project
  /// reached Adaptive Design, EGD-CS and publication with nine confirmed
  /// questions out of ten requested, which is the behaviour this must allow.
  ///
  /// Three different authorities are kept apart:
  /// * **generation yield** — reported by the preparation surface and by the
  ///   retry action, and it gates nothing downstream;
  /// * **pool confirmation** — `state.confirmed`, checked by both section
  ///   indicators and enforced by the backend;
  /// * **measurement validity and execution readiness** — the server's own
  ///   verdicts, read by Section 2 and Section 3.
  ///
  /// Dropping the term weakens nothing. An unconfirmed pool still reports
  /// "confirm the question pool", and the backend still refuses a consent or a
  /// dispatch whose confirmed pool is empty, stale or over the 15-question
  /// maximum.
  bool _designValidated(Stage4DevelopmentState state) =>
      state.questionsRead &&
      state.questions.isNotEmpty &&
      !state.generationFailed;

  AdaptivePreparationViewV2 _preparationView(Stage4DevelopmentState state) {
    if (state.loading) return AdaptivePreparationViewV2.busy;
    return switch (state.executionState) {
      Stage4ExecutionState.preparing ||
      Stage4ExecutionState.awaitingConsent ||
      Stage4ExecutionState.processing ||
      Stage4ExecutionState.validating ||
      Stage4ExecutionState.saving => AdaptivePreparationViewV2.busy,
      Stage4ExecutionState.failed ||
      Stage4ExecutionState.actionRequired => AdaptivePreparationViewV2.failed,
      Stage4ExecutionState.completed => AdaptivePreparationViewV2.validated,
      Stage4ExecutionState.unavailable ||
      Stage4ExecutionState.unknown => AdaptivePreparationViewV2.unavailable,
      Stage4ExecutionState.notStarted =>
        state.error != null || state.questionsError != null
            ? AdaptivePreparationViewV2.unavailable
            : AdaptivePreparationViewV2.idle,
    };
  }

  String _preparationStatusLabel(AdaptivePreparationViewV2 view) =>
      switch (view) {
        AdaptivePreparationViewV2.idle => 'Not started',
        AdaptivePreparationViewV2.busy => 'Preparing',
        AdaptivePreparationViewV2.failed => 'Action required',
        AdaptivePreparationViewV2.validated => 'Validated',
        AdaptivePreparationViewV2.unavailable => 'Unavailable',
      };

  /// Approved preparation dashboard (2026-12-09): heading, authoritative
  /// counts and the single context-sensitive primary action. Every metric
  /// comes from the campaign or batch the server reported; when neither
  /// exists the counts say unavailable instead of fabricating zeros. The
  /// action names the one operation the assessment needs next — it never
  /// duplicates a second primary control inside a section.
  Component _stage4Dashboard(
    Stage4DevelopmentState state,
    Stage4AdaptiveRoutingState routing,
  ) {
    final counts = _generationCounts(state);
    final initialized = state.recovery != null || state.batch != null;
    final view = _preparationView(state);
    final readiness = _readiness(routing);
    return div(classes: 's4d-dash', [
      // Reference `.row`: the dashboard's own name on the left, its verdict on
      // the right. The panel heading above already names the stage, so this is
      // a level-3 heading and carries no second subtitle.
      div(classes: 'row s4d-dash__head', [
        h3([Component.text('Question development')]),
        _dashStatusChip(view, state.executionState),
      ]),
      div(classes: 'metrics three s4d-dash__metrics', [
        _dashMetric('Requested', initialized ? '${counts.requested}' : '—'),
        _dashMetric('Saved', initialized ? '${counts.generated}' : '—'),
        _dashMetric('Unresolved', initialized ? '${counts.remaining}' : '—'),
      ]),
      if (!initialized)
        p(classes: 'hint', [
          Component.text(
            'Generation did not initialize, so the server holds no campaign '
            'counts for this attempt. These values are unavailable rather '
            'than zero.',
          ),
        ]),
      // Readiness is a property of the confirmed pool, so it is shown only once
      // a pool exists. Before that the section would be reporting on a pool the
      // backend has not built.
      if (_designValidated(state)) _readinessStrip(readiness),
      ..._stage4PrimaryAction(state),
    ]);
  }

  /// One dashboard section header's status, rendered from the authoritative
  /// indicator by the shared chip.
  Component _sectionStatus(Stage4SectionIndicator indicator) =>
      Stage4SectionStatusChip(indicator);

  /// Section 2 or 3: the expandable card, its summary status, and the panel
  /// whose own badge reads the same indicator.
  Component _routingSectionDetails({
    required Stage4DevelopmentState state,
    required Stage4SectionIndicator indicator,
    required String key,
    required String title,
    required Stage4RoutingSection section,
  }) => details(classes: 's4d-dash__section', [
    summary([Component.text(title), _sectionStatus(indicator)]),
    Stage4AdaptiveRoutingPanel(
      key: ValueKey(key),
      args: state.binding!,
      questionsConfirmed: state.confirmed,
      waiting: !_designValidated(state),
      routingSection: section,
      indicator: indicator,
    ),
  ]);

  /// Derives the routing-disposition readiness the dashboard and the primary
  /// action both read.
  ///
  /// The confirmed count comes from the confirmed-pool input, and the blockers
  /// from the `assemble()` response — never from the design-card list, which
  /// cannot re-check a rule's binding, its revision or an independent
  /// confirmation event.
  RoutingDispositionReadiness _readiness(Stage4AdaptiveRoutingState routing) {
    // The authoritative confirmed count. The preparation read is the usual
    // source, but the whole-pool policy already carries the question versions it
    // was assembled from, so a failed preparation read does not have to be
    // reported as an empty pool — and must not be, because that would turn a
    // verified policy into an invented "not ready".
    final raw = routing.poolInput?['confirmed_question_count'];
    final versions =
        (routing.poolPolicy?['bundle'] as Map?)?['question_versions'];
    final confirmed = raw is int
        ? raw
        : versions is Map
        ? versions.length
        : 0;
    return deriveRoutingDispositionReadiness(
      poolPolicy: routing.poolPolicy,
      candidates: routing.candidates,
      confirmed: confirmed,
      loading: routing.loading,
      busy: routing.busy != null,
      // Routing readiness is decided by the routing read. A preparation-pool or
      // execution-disclosure failure is a different scope: it cannot verify or
      // invalidate a whole-pool policy that was read successfully, so it is not
      // passed here. A policy failure still reports as unverifiable.
      readError: routing.sourceErrors['policy'],
    );
  }

  /// The readiness strip: authoritative counts, the gaps behind them, and the
  /// sentence that names the situation. The action is deliberately absent — the
  /// dashboard has one primary control and this strip feeds it.
  Component _readinessStrip(RoutingDispositionReadiness readiness) {
    final tone = switch (readiness.stage) {
      RoutingDispositionStage.resolved => 'success',
      RoutingDispositionStage.processing => 'info',
      RoutingDispositionStage.readFailed => 'danger',
      RoutingDispositionStage.notStarted => 'neutral',
      _ => 'warning',
    };
    return div(classes: 'readiness s4d-dash__readiness', [
      div(classes: 's4d-dash__readiness-head', [
        h3([Component.text('Routing disposition readiness')]),
        span(classes: 's4d-dash__chip s4d-dash__chip--$tone', [
          Component.text(readiness.headline),
        ]),
      ]),
      div(classes: 'metrics four s4d-dash__metrics', [
        _dashMetric(
          'Confirmed',
          readiness.stage == RoutingDispositionStage.readFailed
              ? '—'
              : '${readiness.confirmed}',
        ),
        _dashMetric(
          'Resolved',
          readiness.stage == RoutingDispositionStage.readFailed
              ? '—'
              : '${readiness.resolved}',
        ),
        _dashMetric(
          'Unresolved',
          readiness.stage == RoutingDispositionStage.readFailed
              ? '—'
              : '${readiness.unresolved}',
          flag: readiness.unresolved > 0,
        ),
        _dashMetric(
          'Outdated',
          readiness.stage == RoutingDispositionStage.readFailed
              ? '—'
              : '${readiness.outdated}',
        ),
      ]),
      // Only the gaps that are actually present. A zero row would read as a
      // finding, and the six gap kinds are not all distinguishable from one
      // backend response.
      if (readiness.breakdown.isNotEmpty)
        ul(classes: 's4d-dash__gaps', [
          for (final row in readiness.breakdown)
            li([
              span(classes: 's4d-dash__gap-label', [Component.text(row.label)]),
              strong([Component.text('${row.count}')]),
            ]),
        ]),
      p(classes: 'hint s4d-dash__readiness-note', [
        Component.text(readiness.detail),
      ]),
    ]);
  }

  Component _dashStatusChip(
    AdaptivePreparationViewV2 view,
    Stage4ExecutionState state,
  ) {
    final (label, tone) = switch (view) {
      AdaptivePreparationViewV2.failed => ('Action needed', 'is-warn'),
      AdaptivePreparationViewV2.busy => ('Preparing', 'is-muted'),
      AdaptivePreparationViewV2.validated => ('Validated', 'is-done'),
      AdaptivePreparationViewV2.unavailable => ('Unavailable', 'is-fail'),
      AdaptivePreparationViewV2.idle => ('Not started', 'is-muted'),
    };
    // The approved visible chip keeps its five labels; the precise state is
    // carried on the element so assistive technology and debugging can tell
    // "awaiting consent" from "validating" without changing the layout.
    final precise = switch (state) {
      Stage4ExecutionState.notStarted => 'Not started',
      Stage4ExecutionState.preparing => 'Preparing',
      Stage4ExecutionState.awaitingConsent => 'Awaiting authorization',
      Stage4ExecutionState.processing => 'Processing',
      Stage4ExecutionState.validating => 'Validating',
      Stage4ExecutionState.saving => 'Saving',
      Stage4ExecutionState.completed => 'Validated',
      Stage4ExecutionState.actionRequired => 'Action required',
      Stage4ExecutionState.failed => 'Failed',
      Stage4ExecutionState.unavailable => 'Unavailable',
      Stage4ExecutionState.unknown => 'Unknown status',
    };
    return span(
      classes: 'status-chip $tone',
      attributes: {'title': precise, 'aria-label': precise},
      [Component.text(label)],
    );
  }

  Component _dashMetric(String label, String value, {bool flag = false}) =>
      div(classes: 'metric s4d-dash__metric${flag ? ' is-flag' : ''}', [
        span([Component.text(label)]),
        strong([Component.text(value)]),
      ]);

  /// The single primary action for the current required operation. Ordering
  /// follows the execution sequence; each branch returns at most one control.
  List<Component> _stage4PrimaryAction(Stage4DevelopmentState state) {
    if (state.generating || state.consentBusy) return const [];
    if (state.consentRequired != null) {
      // The consent overlay is the active interaction; the dashboard adds
      // nothing on top of a mandatory modal disclosure.
      return const [];
    }
    final report = state.recovery;
    final scope = state.generationScope;
    final remaining = scope?.outstanding ?? report?.remaining ?? 0;
    final eligible = scope?.eligible ?? _recoveryEligibleQuantity(state);
    if (remaining > 0) {
      // One source of truth for "can a retry be offered": the label is null
      // exactly when no remaining slot is eligible, so the button and the
      // explanation can never disagree about whether the action exists.
      final retryLabel = qgRetryActionLabel(eligible, scopeBacked: scope != null);
      // "Retry 0" is not an action. When no remaining slot is eligible, the
      // honest surface states why and offers a refresh; a Retry button here
      // opened a dialog whose only action could not dispatch.
      if (retryLabel == null) {
        return [
          div(classes: 's4d-dash__primary', [
            p([
              Component.text(
                'Question generation is incomplete. '
                '${scope?.persistedUnique ?? report?.persisted ?? 0} of '
                '${scope?.originalRequested ?? report?.requested ?? 0} '
                'questions saved; $remaining remain unresolved. No remaining '
                'question is currently eligible for retry. '
                '${_notifier.retryBlockReason(state)}',
              ),
            ]),
            button(
              attributes: const {'type': 'button'},
              events: events(onClick: _notifier.load),
              [Component.text('Re-check generation state')],
            ),
          ]),
        ];
      }
      return [
        div(classes: 's4d-dash__primary', [
          p([
            Component.text(
              'Question generation incomplete. '
              '${scope?.persistedUnique ?? report?.persisted ?? 0} of '
              '${scope?.originalRequested ?? report?.requested ?? 0} '
              'questions saved; $remaining remain unresolved. Retrying targets '
              'only the eligible missing scope.',
            ),
          ]),
          button(
            classes: 'primary',
            attributes: const {'type': 'button'},
            events: events(onClick: _openRecoveryPopup),
            [Component.text(retryLabel)],
          ),
        ]),
      ];
    }
    if (state.generationFailed) {
      return [
        div(classes: 's4d-dash__primary', [
          p([
            Component.text(
              state.generationMessage ??
                  'Question generation incomplete. The generation request did '
                      'not initialize; nothing was dispatched or spent.',
            ),
          ]),
          button(
            classes: 'primary',
            attributes: const {'type': 'button'},
            events: events(onClick: _openRecoveryPopup),
            [Component.text('Retry generation')],
          ),
        ]),
      ];
    }
    final selected = state.selectedQuestions;
    if (!_designValidated(state)) {
      if (state.questionsRead && state.questions.isNotEmpty) {
        return [
          div(classes: 's4d-dash__primary', [
            p([
              Component.text(
                selected.isEmpty
                    ? 'Review the saved questions, record decisions and '
                          'intended responses, then confirm your selection.'
                    : 'Finish reviewing your selection and confirm it to '
                          'continue.',
              ),
            ]),
            a(href: '#s4d-generated-questions', classes: 'primary btn', [
              Component.text('Review generated questions'),
            ]),
          ]),
        ];
      }
      return const [];
    }
    if (!state.confirmed) {
      return [
        div(classes: 's4d-dash__primary', [
          p([
            Component.text(
              'The validated design is ready for confirmation. Confirming '
              'records your selection; it does not authorize fielding.',
            ),
          ]),
          a(href: '#s4d-generated-questions', classes: 'primary btn', [
            Component.text('Confirm questions'),
          ]),
        ]),
      ];
    }
    // Routing dispositions are reported by the readiness strip, not acted on
    // from here. The operations that actually clear them already exist inside
    // Section 2 — generation, the recovery action, review, adoption and the
    // independent confirmation — so the dashboard adds no second route into
    // them and no navigation action that merely expands a section.
    if (component.onContinue != null) {
      return [
        div(classes: 's4d-dash__primary', [
          p([
            Component.text(
              'Preparation is complete. Continue to the Stage 5 readiness '
              'check when you are ready.',
            ),
          ]),
          button(
            classes: 'primary',
            attributes: const {'type': 'button'},
            events: events(onClick: component.onContinue),
            [Component.text('Continue to Stage 5')],
          ),
        ]),
      ];
    }
    return const [];
  }

  Component _adaptivePreparationPanel(Stage4DevelopmentState state) {
    final view = _preparationView(state);
    final counts = _generationCounts(state);
    final readyToGenerate =
        state.selectedObjectiveIds.isNotEmpty &&
        !state.generating &&
        !state.consentBusy &&
        state.consentRequired == null;

    return AdaptivePreparationPanelV2(
      view: view,
      statusLabel: _preparationStatusLabel(view),
      quantityControl:
          (view == AdaptivePreparationViewV2.idle ||
              view == AdaptivePreparationViewV2.validated)
          ? _quantityControlV2(state)
          : null,
      generateControl: view == AdaptivePreparationViewV2.idle
          ? button(
              classes: 'primary full',
              attributes: {
                'type': 'button',
                if (!readyToGenerate) ...{
                  'disabled': 'true',
                  'title': 'Select at least one research objective.',
                },
              },
              events: events(onClick: _notifier.generate),
              [Component.text('Generate questions')],
            )
          : null,
      // A validated design is not the end of preparation: the notifier's
      // generate() supports subsequent passes, and the backend owns the pass
      // ceiling, consent, duplicate detection and per-revision budget. The
      // control is labelled for what it does — adding candidates — and is
      // distinct from recovery, which retries the missing scope only.
      moreControl: view == AdaptivePreparationViewV2.validated
          ? button(
              classes: 'primary full',
              attributes: {
                'type': 'button',
                if (!readyToGenerate) ...{
                  'disabled': 'true',
                  'title': 'Select at least one research objective.',
                },
              },
              events: events(onClick: _notifier.generate),
              [Component.text('Generate more questions')],
            )
          : null,
      // The dashboard header carries the single primary action (retry /
      // initialization retry). No in-card duplicate is drawn.
      fixControl: null,
      activity:
          (view == AdaptivePreparationViewV2.busy ||
              view == AdaptivePreparationViewV2.unavailable)
          ? _preparationActivity(state)
          : null,
      failureDetails: view == AdaptivePreparationViewV2.failed
          ? _preparationFailureDetails(state, counts)
          : null,
      validatedSummary: view == AdaptivePreparationViewV2.validated
          ? _preparationValidatedSummary(state)
          : null,
    );
  }

  Component _quantityControlV2(Stage4DevelopmentState state) {
    final locked =
        state.generating || state.consentBusy || state.consentRequired != null;
    return div([
      label(
        attributes: const {'for': 's4d-quantity'},
        [Component.text('Number of questions')],
      ),
      div(classes: 'count-row', [
        button(
          attributes: {
            'type': 'button',
            'aria-label': 'Decrease quantity',
            if (locked || state.quantity <= kStage4GenerationRequestMinimum)
              'disabled': 'true',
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
            'min': '$kStage4GenerationRequestMinimum',
            'max': '$kStage4GenerationRequestMaximum',
            'step': '1',
            'value': '${state.quantity}',
            'aria-label': 'Number of questions',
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
            if (locked || state.quantity >= kStage4GenerationRequestMaximum)
              'disabled': 'true',
          },
          events: events(
            onClick: () => _notifier.setQuantity(state.quantity + 1),
          ),
          [Component.text('+')],
        ),
      ]),
    ]);
  }

  Component _preparationActivity(Stage4DevelopmentState state) => div([
    loadingState(
      state.generating
          ? 'Preparing your questionnaire…'
          : 'Checking preparation status…',
      detail: state.generating ? _activeRoundDetail(state) : null,
      mode: LoadingMode.inline,
      classes: 's4d-v2__activity',
    ),
    if (state.consentRequired != null)
      _consentPanel(state, state.consentRequired!),
    if (state.consentError != null && state.consentRequired == null)
      p(classes: 'status-text error', [Component.text(state.consentError!)]),
    if (state.error != null)
      p(classes: 'status-text error', [Component.text(state.error!)]),
    if (state.questionsError != null)
      p(classes: 'status-text error', [Component.text(state.questionsError!)]),
  ]);

  Component _preparationFailureDetails(
    Stage4DevelopmentState state,
    ({int requested, int generated, int remaining, int? percent}) counts,
  ) {
    // When neither a campaign report nor a batch result exists, the server
    // holds no counts for this attempt: generation never initialized. Zeroes
    // here would fabricate an authoritative-looking result, so the metrics
    // say "unavailable" and the sentence states why instead.
    final initialized = state.recovery != null || state.batch != null;
    return div([
      if (state.generationMessage != null)
        p([Component.text(state.generationMessage!)]),
      div(classes: 's4d-v2__metrics', [
        if (initialized) ...[
          _preparationMetric('Requested', '${counts.requested}'),
          _preparationMetric('Saved', '${counts.generated}'),
          _preparationMetric('Unresolved', '${counts.remaining}'),
        ] else ...[
          _preparationMetric('Requested', '—'),
          _preparationMetric('Saved', '—'),
          _preparationMetric('Unresolved', '—'),
        ],
      ]),
      if (!initialized)
        p(classes: 'muted', [
          Component.text(
            'Generation did not initialize, so the server holds no campaign '
            'counts for this attempt. These values are unavailable rather '
            'than zero.',
          ),
        ]),
    ]);
  }

  Component _preparationValidatedSummary(Stage4DevelopmentState state) =>
      div(classes: 's4d-v2__metrics', [
        _preparationMetric('Questions', '${state.questions.length}'),
        _preparationMetric('Selected', '${state.selectedQuestionIds.length}'),
        _preparationMetric(
          'Review required',
          '${state.questions.length - state.selectedQuestionIds.length}',
        ),
      ]);

  Component _preparationMetric(String label, String value) =>
      div(classes: 's4d-v2__metric', [
        strong([Component.text(value)]),
        span([Component.text(label)]),
      ]);

  String _questionCount(int count) => switch (count) {
    0 => 'No question',
    1 => '1 question',
    _ => '$count questions',
  };

  ({int requested, int generated, int remaining, int? percent})
  _generationCounts(Stage4DevelopmentState state) {
    // The cumulative scope is the only account that does not reset when a
    // manual retry creates a new campaign. Never add a retry to the original
    // here: both numbers already live in the backend's single scope.
    final scope = state.generationScope;
    if (scope != null) {
      return (
        requested: scope.originalRequested,
        generated: scope.persistedUnique,
        remaining: scope.outstanding,
        percent: scope.percent,
      );
    }
    final report = state.recovery;
    if (report != null) {
      return (
        requested: report.requested,
        generated: report.persisted,
        remaining: report.remaining,
        percent: report.percent,
      );
    }
    final batch = state.batch;
    final requested = batch?.questionsRequested ?? 0;
    final generated = batch?.questionsReturned ?? 0;
    final accountingPercent = batch?.accounting['execution_percent'];
    return (
      requested: requested,
      generated: generated,
      remaining: batch?.shortfall ?? 0,
      // The percentage is only used if the server supplied one. It is never
      // recomputed here from two independently rounded numbers.
      percent: accountingPercent is num ? accountingPercent.toInt() : null,
    );
  }

  String _activeRoundDetail(Stage4DevelopmentState state) {
    final active = state.activeExecution;
    if (active?.isManual == true) {
      return 'Manual recovery of ${active!.quantity} eligible question'
          '${active.quantity == 1 ? '' : 's'} is running.';
    }
    final int? round = active?.kind == Stage4ExecutionKind.automaticRecovery
        ? active!.round
        : state.recovery?.currentRound?.round;
    if (round == null) return 'Preparing the generation campaign.';
    return round > 0
        ? 'Automatic recovery round $round is running.'
        : 'The initial generation round is running.';
  }

  /// How many outstanding measurement slots the server allows for a retry.
  ///
  /// A slot is objective + purpose + ordinal. The cumulative scope is the
  /// authority; the campaign-verdict calculation is only a fallback for older
  /// servers that do not emit that scope. The rule itself lives in
  /// `qg_recovery_policy.dart` so it can be exercised without a browser.
  int _recoveryEligibleQuantity(Stage4DevelopmentState state) =>
      qgRecoveryEligibleQuantity(
        scope: state.generationScope,
        report: state.recovery,
      );

  bool _canStartRecovery(Stage4DevelopmentState state) =>
      !state.generating && !state.consentBusy && state.consentRequired == null;

  String _recoveryOutcomeIdentity(Stage4DevelopmentState state) =>
      qgRecoveryOutcomeIdentity(
        blockingUnknownDispatchIds: state.blockingUnknownDispatchIds,
        campaignId: state.batch?.campaignId ?? '',
        report: state.recovery,
      );

  /// The owner's decision about dispatches whose outcome never arrived.
  ///
  /// Deliberately separate from the shortfall dialog. A shortfall is work that
  /// did not happen; this is work that may have happened and cannot be proven.
  /// The two need different words, because only one of them costs the owner
  /// authority they cannot get back.
  Component _abandonmentDialog(Stage4DevelopmentState state) {
    final count = state.blockingUnknownDispatchIds.length;
    return SitewiseDialog(
      title: 'An earlier request was not confirmed',
      ariaLabel: 'Unconfirmed provider outcome',
      panelClass: 's4d-recovery-dialog',
      onClose: _closeRecoveryPopup,
      body: div(classes: 's4d-recovery', [
        div(classes: 's4d-recovery__header', [
          div(classes: 's4d-recovery__heading', [
            h3([Component.text('An earlier request was not confirmed')]),
            span(classes: 's4d-recovery__status', [
              Component.text('$count unconfirmed'),
            ]),
          ]),
          button(
            classes: 'btn btn--ghost s4d-recovery__close',
            attributes: const {
              'type': 'button',
              'aria-label': 'Close dialog',
            },
            events: events(onClick: _closeRecoveryPopup),
            [const Icon('close', label: 'Close dialog')],
          ),
        ]),
        p(classes: 's4d-recovery__description', [
          Component.text(
            '$count provider request${count == 1 ? '' : 's'} ended without a '
            'confirmed outcome. The provider may have produced — and charged '
            'for — a response that never reached us.',
          ),
        ]),
        p([
          Component.text(
            'That output cannot be claimed, so it is not counted as a question, '
            'and the dispatch authority those requests consumed is not '
            'refunded. Generation cannot continue until you decide what happens '
            'to them.',
          ),
        ]),
        p([
          Component.text(
            'Acknowledging them records that decision, keeps every receipt and '
            'every consumed dispatch on the record, and prepares a replacement '
            'request. Nothing is sent until you review and authorize that '
            'replacement.',
          ),
        ]),
        div(classes: 's4d-recovery__actions', [
          button(
            classes: 'btn btn--ghost',
            attributes: const {'type': 'button'},
            events: events(onClick: _closeRecoveryPopup),
            [Component.text('Decide later')],
          ),
          button(
            classes: 'primary',
            attributes: const {'type': 'button'},
            events: events(
              onClick: () {
                _closeRecoveryPopup();
                _notifier.abandonUnavailableDispatches();
              },
            ),
            [
              // "Abandon" read as "throw the work away". What the control
              // actually does is acknowledge an unconfirmed outcome and keep
              // every receipt and consumed dispatch, so the label now says so.
              Component.text(
                'Acknowledge unresolved attempts',
              ),
            ],
          ),
        ]),
      ]),
    );
  }

  Component _recoveryDialog(Stage4DevelopmentState state) {
    if (state.hasBlockingUnknownDispatches) return _abandonmentDialog(state);
    final report = state.recovery;
    if (report == null) {
      // No campaign exists: this failure happened before generation
      // initialized, so question recovery is neither possible nor honest to
      // offer. The previous branch here rendered an empty div, which read to
      // the owner as a dead Fix button. Offer the initialization retry
      // instead: the refusal happened before any provider dispatch, so there
      // is no unknown provider outcome to reconcile and no budget was spent.
      return SitewiseDialog(
        title: 'Generation did not start',
        ariaLabel: 'Adaptive generation initialization failure',
        panelClass: 's4d-recovery-dialog',
        onClose: _closeRecoveryPopup,
        body: div(classes: 's4d-recovery', [
          div(classes: 's4d-recovery__header', [
            div(classes: 's4d-recovery__heading', [
              h3([Component.text('Generation did not start')]),
              span(classes: 's4d-recovery__status', [
                Component.text('Nothing was generated'),
              ]),
            ]),
            button(
              classes: 'btn btn--ghost s4d-recovery__close',
              attributes: const {
                'type': 'button',
                'aria-label': 'Close dialog',
              },
              events: events(onClick: _closeRecoveryPopup),
              [const Icon('close', label: 'Close dialog')],
            ),
          ]),
          p(classes: 's4d-recovery__description', [
            Component.text(
              state.generationMessage ??
                  'The generation request was refused by the server before a '
                      'campaign was created.',
            ),
          ]),
          p([
            Component.text(
              'No provider dispatch was made for this attempt and no budget '
              'was consumed, so there is no shortfall to recover. Retrying '
              'initializes a new generation campaign for the same selection.',
            ),
          ]),
          div(classes: 's4d-recovery__actions', [
            button(
              classes: 'btn btn--ghost',
              attributes: const {'type': 'button'},
              events: events(onClick: _closeRecoveryPopup),
              [Component.text('Close')],
            ),
            button(
              classes: 'primary',
              attributes: const {'type': 'button'},
              events: events(
                onClick: () {
                  _closeRecoveryPopup();
                  _notifier.generate();
                },
              ),
              [Component.text('Retry generation')],
            ),
          ]),
        ]),
      );
    }
    final eligible = _recoveryEligibleQuantity(state);
    final counts = _generationCounts(state);
    final generated = counts.generated;
    final outstanding = counts.remaining;
    final requested = counts.requested;
    // With nothing eligible, promising that "retrying will target the remaining
    // eligible questions" would describe an action that does not exist.
    final savedSentence = qgRecoverySavedSentence(
      eligible: eligible,
      generated: generated,
    );
    // The dialog is its own component so its rendered output can be asserted
    // without a live backend. Every decision stays here: the component receives
    // values, never the notifier state, so it cannot form a second opinion.
    return Stage4RecoveryShortfallDialog(
      requested: requested,
      generated: generated,
      outstanding: outstanding,
      eligible: eligible,
      scopeBacked: state.generationScope != null,
      savedSentence: savedSentence,
      hasReviewableQuestions: report.persisted > 0 || state.questions.isNotEmpty,
      onRetry: _retryRecovery,
      onClose: _closeRecoveryPopup,
    );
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
            '${state.consentQuantity ?? body['requested_question_count'] ?? state.quantity}',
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
    final expectedCompleted = state.selectedQuestions
        .where((question) => question.hasIntendedAnswer)
        .length;
    final withinMaximum = selected <= kStage4ConfirmedQuestionnaireMaximum;
    final canConfirm =
        selected > 0 &&
        withinMaximum &&
        !state.confirming &&
        state.selectionReady &&
        state.questionsError == null;
    final confirmBlock = state.confirmBlockReason;
    // The confirmed count is the pool readback's own verdict per question, not
    // the number currently ticked: the reference's "confirmed" figure names
    // what the server holds, so a local tick cannot inflate it.
    final confirmedCount = state.questions
        .where((question) => question.alreadySelected)
        .length;
    return div(
      classes: 'subpanel',
      attributes: const {'id': 's4d-generated-questions'},
      [
        // Reference section-body header: the selection's name and verdict, the
        // current revision with the questionnaire ceiling, then the note that
        // explains why the list below is grouped.
        div(classes: 'row', [
          h3([Component.text('Confirmed question selection')]),
          Stage4SectionStatusChip(
            questionsSectionIndicator(
              confirmed: state.confirmed,
              saved: total,
              selected: selected,
            ),
            asChip: true,
          ),
        ]),
        div(classes: 'row meta', [
          span([
            Component.text('Current confirmed revision: '),
            strong([
              Component.text('${state.binding?.expectedRevision ?? '—'}'),
            ]),
          ]),
          span([
            Component.text(
              '$confirmedCount confirmed / '
              '$kStage4ConfirmedQuestionnaireMaximum maximum',
            ),
          ]),
        ]),
        p(classes: 'hint', [
          Component.text(
            'Questions are grouped by research objective. Original source '
            'information remains in the existing question details.',
          ),
        ]),
        div(
          classes: 'qsummary',
          attributes: const {'aria-live': 'polite'},
          [
            p([Component.text('Saved question count: $total')]),
            p([
              Component.text(
                'Selected questions: $selected / '
                '$kStage4ConfirmedQuestionnaireMaximum',
              ),
            ]),
            p([
              Component.text(
                'Expected responses completed: $expectedCompleted / $selected',
              ),
            ]),
          ],
        ),
        if (state.questionsError != null)
          div(
            classes: 'status-text error',
            attributes: const {'role': 'alert'},
            [
              Component.text(
                'Saved questions could not be refreshed. ${state.questionsError!}',
              ),
              button(
                attributes: const {'type': 'button'},
                events: events(onClick: () => _notifier.refreshQuestions()),
                [Component.text('Retry')],
              ),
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
          if (state.confirmed)
            button(
              attributes: {'type': 'button'},
              events: events(onClick: _notifier.editConfirmedSelection),
              [Component.text('Edit confirmed selection')],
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
                  : 'Choose research objectives and click Generate questions.',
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
          events: events(
            onClick: () async {
              await _notifier.confirmSelected();
              if (!mounted) return;
              // CP19: the confirmation (or its refusal) changed persisted state.
              // Refresh the authoritative readiness so 'Questionnaire preparation
              // completed' and the shared stepper cannot go stale.
              await component.onStage4StateChanged?.call();
            },
          ),
          [Component.text('Confirm questions')],
        ),
        // Only a real blocker is named. An empty draft selection is a normal
        // starting state, and the disabled button already explains it on hover.
        if (!canConfirm &&
            confirmBlock.isNotEmpty &&
            (selected > 0 || state.confirming))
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
      ],
    );
  }

  /// The cards, grouped by objective.
  ///
  /// Grouping is the reference's own layout, and it is also the only arrangement
  /// that keeps a question under the objective it was generated for: a flat list
  /// loses that association the moment two objectives are in one batch.
  List<Component> _questionGroups(Stage4DevelopmentState state) {
    // CP-F05: one list per research objective, across every source pool.
    //
    // Grouping by the pool a question was originally generated under split a
    // single objective into as many sections as it had generation runs, and
    // left the owner to reconcile revisions between them. The objective is the
    // stable identity; the pool, the generation revision and the source
    // fingerprint are provenance, so they move into each card's More details
    // instead of organising the page.
    final byObjective = <String, List<Stage4Question>>{};
    for (final question in state.questions) {
      byObjective.putIfAbsent(question.objectiveId, () => []).add(question);
    }
    final objectiveIds = byObjective.keys.toList()..sort();
    return [
      for (final objectiveId in objectiveIds)
        div(classes: 'objective qobjective', [
          // Reference shape: the objective and its question count on one line.
          // The revision is no longer repeated per objective — it is a property
          // of the whole selection and is stated once in the section header.
          h4(classes: 'qobjective-title', [
            Component.text(_groupTitle(state, objectiveId)),
            span(classes: 'muted', [
              Component.text(
                ' · ${byObjective[objectiveId]!.length} '
                'question${byObjective[objectiveId]!.length == 1 ? '' : 's'}',
              ),
            ]),
          ]),
          for (final question in byObjective[objectiveId]!)
            _questionCard(state, question),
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
      // The reference names this card `.question-card`; retain the existing
      // `.question` class so every Stage 4 rule and test that targets it keeps
      // working while the approved visual treatment is applied as well.
      classes: 'question question-card${checked ? ' checked' : ''}',
      attributes: {'aria-label': 'Question $number'},
      [
        div(classes: 'qtop', [
          strong(classes: 'qnumber', [Component.text('Question $number')]),
          span(classes: 'qformat', [
            Component.text(_formatLabel(candidate.responseFormat)),
          ]),
          span(
            classes:
                'qreview-status status-chip ${status == "Approved"
                    ? "approved is-done"
                    : status == "Rejected"
                    ? "rejected is-fail"
                    : "pending is-warn"}',
            attributes: {'role': 'status'},
            [Component.text(status)],
          ),
        ]),
        div(classes: 'qbody', [
          // Reference `.question-label`: the stem is the card's primary text.
          h4(classes: 'question-label', [Component.text(candidate.question)]),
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
              multiple
                  ? '${question.intendedAnswer.length} selected'
                  : question.hasIntendedAnswer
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
              summary([Component.text('Expected Customer Answers')]),
              p(classes: 'hint', [
                Component.text(
                  'Select the answers you expect customers to choose.',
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
                        'aria-label': option.label,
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
                        span(classes: 'choice-label', [
                          Component.text(option.label),
                        ]),
                      ],
                    ),
                ],
              ),
              p(classes: 'hint qoptions-note', [
                Component.text(
                  'These answers represent your expectations, not actual customer responses or research evidence.',
                ),
              ]),
            ],
          ),
        // One technical block per card, as the reference draws it. The
        // provenance that used to be a second "More details" disclosure lives
        // here as the first grid, so a card has exactly one place to look.
        details(classes: 'technical qdetails qprovenance', [
          summary([Component.text('More details')]),
          div(classes: 'qprov-grid', [
            span([Component.text('Generated at revision')]),
            strong([Component.text('${candidate.assessmentRevision}')]),
            span([Component.text('Source fingerprint')]),
            strong([
              Component.text(
                candidate.contextPacketHash?.isNotEmpty == true
                    ? _shortId(candidate.contextPacketHash!)
                    : 'Not recorded',
              ),
            ]),
            span([Component.text('Candidate record')]),
            strong([Component.text(_shortId(candidate.candidateId))]),
          ]),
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
    if (candidate.manualRevision.isNotEmpty) {
      return 'Owner-revised version of an AI-generated question';
    }
    if (candidate.executionMode == 'DETERMINISTIC' ||
        candidate.modelRequested == 'deterministic-fixture') {
      return 'Deterministic test question';
    }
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
    if (data == null || data['verified'] != true) {
      return [
        p(classes: 'hint', [
          Component.text(
            data?['message'] as String? ?? 'Checking required inputs…',
          ),
        ]),
      ];
    }
    final rows = (data['missing_inputs'] as List? ?? [])
        .whereType<Map>()
        .toList();
    if (rows.isEmpty) {
      return [
        p(classes: 'required-inputs-complete', [
          Component.text('✓ All required inputs completed'),
        ]),
      ];
    }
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
    // Reference wording: a row is verified or it is not. "In progress" is kept
    // for the one case the reference does not model — a read or an owner action
    // is literally in flight — because claiming "not verified" mid-request
    // would be a different, and wrong, statement.
    final status = complete
        ? 'Verified'
        : active
        ? 'In progress'
        : 'Not verified';
    return div(
      // Reference `.checkitem` alongside the existing row class: the approved
      // treatment is applied without removing the stage's own semantics.
      classes:
          'checklist-row checkitem ${complete
              ? "complete done"
              : active
              ? "active"
              : "pending"}',
      attributes: {'role': 'listitem', 'aria-label': '$label: $status'},
      [
        span(
          classes: 'completion-indicator mark',
          attributes: {'aria-hidden': 'true'},
          [
            Component.text(
              complete
                  ? '✓'
                  : active
                  ? '…'
                  : '–',
            ),
          ],
        ),
        span(classes: 'checklist-label', [Component.text(label)]),
        small(classes: 'check-state', [Component.text(status)]),
      ],
    );
  }

  /// The rail before anything has been read: shell, heading and skeletons.
  ///
  /// Same containers and class names as the loaded rail, so the swap keeps the
  /// column's width, padding and gap instead of collapsing the layout.
  Component _railLoading() => aside(classes: 'panel sticky', [
    h3([Component.text('Stage 4 completion')]),
    p(classes: 'hint', [
      Component.text(
        'Current server readiness, not the presence of generated data.',
      ),
    ]),
    loadingState(
      'Loading your objectives and saved questions…',
      mode: LoadingMode.skeleton,
      skeletonVariant: 'row',
      skeletonCount: 4,
      classes: 's4d-loading',
    ),
  ]);

  Component _rail(
    Stage4DevelopmentState state,
    Stage4AdaptiveRoutingState routing,
  ) {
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
    // The server's Stage 4 verdict is still shown — as a progress tick, not as
    // a gate (CP21). The standalone "Authoritative Stage 4 readiness"
    // requirement was removed, so nothing below consults this value to decide
    // whether an operation may run. The individual QG, Adaptive Design, EGD-CS,
    // composition and publication verdicts keep their own controls and their own
    // server-side gates.
    final stageFourProgress =
        (component.workflowReadiness?['stage_4'] as Map?)?['complete'] == true;
    final selected = state.selectedQuestions;
    // A recorded grant for this selection, or a batch that genuinely dispatched
    // to a model, is evidence that authorization exists. A campaign id is not:
    // it identifies a run, and an old run says nothing about whether a current
    // authorization is still valid. Ticking this row from an identifier alone
    // would claim consent the owner may no longer hold.
    final consent =
        state.consentRequired == null &&
        (state.consentGrantedFor != null || batch?.dispatchesModel == true);
    // Rows 7 and 8 read the same section indicators the section headers do, so
    // the checklist cannot claim a section is done while its own header says
    // otherwise. Nothing here re-derives completion.
    final readiness = _readiness(routing);
    final adaptive = adaptiveSectionIndicator(
      designValidated: _designValidated(state),
      confirmed: state.confirmed,
      readiness: readiness,
      poolPolicy: routing.poolPolicy,
    );
    final policy = policySectionIndicator(
      designValidated: _designValidated(state),
      confirmed: state.confirmed,
      readiness: readiness,
      poolPolicy: routing.poolPolicy,
      contractReadError: routing.sourceErrors['contract'],
      executionContract: routing.executionContract,
      policyAdopted: routing.policyAdopted,
    );
    // "Saved and reviewed" means every saved question carries a recorded
    // review, whatever its decision. A rejected question is reviewed; requiring
    // approval would leave the row permanently unticked once anything is
    // rejected.
    final questionsReviewed =
        state.questions.isNotEmpty &&
        state.questions.every((question) => question.candidate.review.reviewed);
    return aside(classes: 'panel sticky', [
      h3([Component.text('Stage 4 completion')]),
      p(classes: 'hint', [
        Component.text(
          // The server's Stage 4 verdict, stated as progress. It is not a gate:
          // the standalone readiness requirement was removed (CP21), so every
          // operation below is refused or accepted by its own server check.
          stageFourProgress
              ? 'Stage 4 progress: question development is on the record. '
                'Each operation below is gated by its own server check.'
              : 'Stage 4 progress: no question development on the record yet. '
                'Each operation below is gated by its own server check.',
        ),
      ]),
      div(
        classes: 'checklist workflow-checklist',
        attributes: {'role': 'list'},
        [
          _checklistRow(
            'Business context confirmed',
            state.binding != null && !state.loading,
            active: state.loading,
          ),
          _checklistRow(
            'Research objectives confirmed',
            state.selectedObjectiveIds.isNotEmpty,
          ),
          _checklistRow(
            'AI execution authorization satisfied',
            consent,
            active: state.consentBusy,
          ),
          _checklistRow('Questions saved and reviewed', questionsReviewed),
          _checklistRow(
            'Expected responses recorded',
            selected.isNotEmpty && state.selectionReady,
          ),
          _checklistRow(
            'Question selection confirmed',
            state.confirmed && selected.isNotEmpty,
            active: state.confirming,
          ),
          _checklistRow(
            'Adaptive Design completed',
            adaptive.isCompleted,
            active: routing.busy != null,
          ),
          _checklistRow(
            'EGD-CS execution policy adopted',
            policy.isCompleted,
            active: routing.busy != null,
          ),
          // The standalone "Authoritative Stage 4 readiness" row is removed
          // (CP21). It was a second, aggregate validator standing in front of
          // operations that already gate themselves, and it reported its own
          // status and error messages. No replacement row is added: the tick
          // above is the visual indicator, and the individual operations state
          // their own state where they are performed.
        ],
      ),
      button(
        classes: 'primary full',
        attributes: {
          'type': 'button',
          // `confirmed` is the pool readback's verdict for the current ticked
          // set, so this is the server's answer, not this page's claim. An
          // empty selection cannot enable it: nothing has been confirmed.
          //
          // Stage 4 readiness is no longer part of this condition (CP21). The
          // continuation depends on the confirmed pool — which is what Stage 5
          // actually composes from — and on nothing else this page can invent.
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
        classes: 'hint nav-note demo',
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
      // Everything below is measurement and provenance. The reference draws the
      // rail as a checklist and one continuation control, so these values keep
      // their exact wording behind the same disclosure the rest of the stage
      // uses instead of competing with the checklist.
      details(classes: 'technical technical-details', [
        summary([Component.text('More details')]),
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
        if (state.generating) ...[
          // The single generation progress bar lives in the integrated panel.
          // Repeating it here produced two blue bars for one campaign.
          loadingState(
            'Generation activity is running…',
            detail: _activeRoundDetail(state),
            classes: 's4d-loading s4d-loading--quiet',
          ),
          _railRow(
            'Completed executable requests',
            planned == null
                ? 'Awaiting campaign status'
                : '$terminal / $planned',
          ),
          _railRow(
            'Newly persisted questions',
            '${state.recovery?.persisted ?? batch?.questionsReturned ?? 0}',
          ),
        ] else ...[
          _railRow('Generated questions', '${state.questions.length}'),
          _railRow('Selected questions', '${state.selectedQuestionIds.length}'),
          _railRow(
            'Confirmed questions',
            '${state.questions.where((q) => q.alreadySelected).length}',
          ),
        ],
        if (state.generationMessage != null)
          p(classes: 'hint', [Component.text(state.generationMessage!)]),

        if (batch != null) ...[
          _railRow('Campaign', batch.campaignId ?? 'Identity unavailable'),
          _railRow(
            'Campaign requested questions',
            '${batch.questionsRequested}',
          ),
          _railRow(
            'Generation yield',
            state.recovery == null
                ? 'Awaiting server status'
                : '${state.recovery!.percent}%',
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
