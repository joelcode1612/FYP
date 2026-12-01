import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/stage_labels.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';

/// Navigation only; these capabilities never authorize writes or completion.
bool canViewAssessmentStage(String key, Map<String, dynamic>? readiness) =>
    switch (key) {
      'select_property' || 'business_requirements' => true,
      'location_evidence' =>
        (readiness?['stage_3'] as Map?)?['enterable'] == true,
      'ai_explanation' => (readiness?['stage_4'] as Map?)?['enterable'] == true,
      'assessment_report' =>
        (readiness?['stage_5'] as Map?)?['preview_enterable'] == true,
      _ => false,
    };

/// Five-stage assessment timeline, based on the SiteWise location-assessment
/// reference image. It does not compute or change assessment progress:
/// every stage, status and percentage comes from the backend's persisted
/// [AssessmentRecord].
///
/// Every stage opens its own checkpoint view in the workspace via
/// [onOpenStage] — the five checkpoints are independent, one visible at a
/// time. No shortcut grants completion or bypasses server validation.
class AssessmentJourneyStepper extends StatelessComponent {
  final AssessmentRecord record;
  final bool busy;

  /// Versioned readiness returned by FastAPI, not legacy timestamps.
  final Map<String, dynamic>? workflowReadiness;
  final bool governedWorkflow;

  /// The stage whose checkpoint is on screen. Null falls back to the
  /// record's own current stage.
  final String? selectedStageKey;
  final void Function(String stageKey) onOpenStage;

  const AssessmentJourneyStepper({
    super.key,
    required this.record,
    required this.busy,
    this.workflowReadiness,
    this.governedWorkflow = false,
    this.selectedStageKey,
    required this.onOpenStage,
  });

  @override
  Component build(BuildContext context) {
    final progress = record.progressPercent.clamp(0, 100);
    final reviewNote = _reviewNote();
    return section(
      classes: 'sw-assessment-journey',
      attributes: const {'aria-label': 'Location assessment stages'},
      [
        div(classes: 'sw-assessment-journey__heading', [
          div(classes: 'sw-assessment-journey__heading-text', [
            div(classes: 'sw-assessment-journey__heading-copy', [
              span(classes: 'sw-assessment-journey__eyebrow', [
                Component.text('Assessment progress'),
              ]),
              span(classes: 'sw-assessment-journey__sub', [
                Component.text('Track your progress through the 5 steps.'),
              ]),
            ]),
          ]),
          div(classes: 'sw-assessment-journey__count', [
            // One number, from one place: the persisted record. This used to
            // sum stage_1 and stage_2 out of workflowReadiness for governed
            // workflows, which capped the count at 2 for every assessment and
            // disagreed with the dashboard the moment stage 2 completed.
            strong([
              Component.text(
                '${record.completedStages} / ${record.totalStages}',
              ),
            ]),
            span([
              Component.text(
                record.stagesRemaining == 0
                    ? ' completed'
                    : ' completed · ${record.stagesRemaining} remaining',
              ),
            ]),
          ]),
        ]),
        div(classes: 'sw-assessment-journey__scroll', [
          ol(classes: 'sw-assessment-journey__steps', [
            for (final stage in record.stages) _stage(stage),
          ]),
        ]),
        // Accessibility stated on its own line, never inside a step button:
        // "you may open this" is a different fact from "this is complete", and
        // a control that carries both ends up naming neither.
        if (reviewNote != null)
          p(classes: 'sw-assessment-journey__sub', [
            Component.text(reviewNote),
          ]),
        // The bar and the percentage are part of the same tracker as the
        // count. They read the server's `progress_percent`, exactly as the
        // dashboard does; neither surface derives its own percentage from the
        // stage list.
        div(classes: 'sw-assessment-journey__footer', [
          span(classes: 'sw-assessment-journey__hint', [
            Component.text('Overall progress'),
          ]),
          strong(classes: 'sw-assessment-journey__percentage', [
            Component.text('$progress%'),
          ]),
        ]),
        div(
          classes: 'sw-assessment-journey__progress',
          attributes: {
            'role': 'progressbar',
            'aria-label': 'Assessment completion',
            'aria-valuenow': '$progress',
            'aria-valuemin': '0',
            'aria-valuemax': '100',
            'aria-valuetext':
                '${record.completedStages} of ${record.totalStages} stages '
                'complete, ${record.stagesRemaining} remaining',
          },
          [
            div(
              classes: 'sw-assessment-journey__progress-fill',
              styles: Styles(raw: {'width': '$progress%'}),
              [],
            ),
          ],
        ),
      ],
    );
  }

  /// A one-line explanation when the stage on screen may be opened for review
  /// even though it is not complete.
  ///
  /// Returns null when there is nothing to explain: the stage is complete, or
  /// the server does not mark it enterable at all. The sentence names the stage
  /// and states only what is true of it — it says nothing about which
  /// requirements are unmet, because the stage's own panel reports the blocker
  /// from the backend's verdict.
  String? _reviewNote() {
    final key = selectedStageKey ?? record.currentStageKey;
    AssessmentStage? selected;
    for (final stage in record.stages) {
      if (stage.key == key) {
        selected = stage;
        break;
      }
    }
    if (selected == null || selected.isComplete) return null;
    final enterable = !governedWorkflow ||
        canViewAssessmentStage(selected.key, workflowReadiness);
    if (!enterable) return null;
    return '${displayLabel(selected.key, selected.title)} can be opened for '
        'review. It is not complete yet.';
  }

  Component _stage(AssessmentStage stage) {
    final label = displayLabel(stage.key, stage.title);
    final selectedKey = selectedStageKey ?? record.currentStageKey;
    final isSelected = stage.key == selectedKey;
    // Completeness comes from the persisted record -- the same value the count
    // above, the dashboard and the report read. workflowReadiness decides
    // *enterability* only (see canViewAssessmentStage). Deriving the ticks from
    // readiness was what pinned stages 3, 4 and 5 to "not complete" forever:
    // only stage_1 and stage_2 were ever consulted.
    final governedComplete = stage.isComplete;
    final available =
        !governedWorkflow ||
        canViewAssessmentStage(stage.key, workflowReadiness);
    // CP-TEMP-02: "completion verdict is BLOCKED" and "the reader cannot open
    // this stage" are two different facts, and this widget used to collapse
    // them. Any BLOCKED stage rendered as `unavailable` — styled amber, labelled
    // "Blocked" — while the same element was a live button that opened the stage
    // on one click, so the control announced itself as closed and then worked.
    //
    // The two facts are now reported separately and in their own places: the
    // status word states completion from the backend's own state, and
    // [_reviewNote] states, in a line of its own, that a stage may be opened
    // for review while its completion checks are unmet. Neither is folded into
    // the button label, which names the destination and nothing else.
    final blocked =
        stage.state == 'BLOCKED' || stage.state == 'NOT_AVAILABLE';
    final state = governedWorkflow
        ? blocked && !available
              ? 'unavailable'
              : governedComplete
              ? 'complete'
              : stage.state == 'IN_PROGRESS'
              ? 'current'
              // The checkpoint on screen is always the current one, even
              // when the server has not marked it enterable: its panel
              // states the block.
              : isSelected
              ? 'current'
              : !available
              ? 'unavailable'
              : 'upcoming'
        : stage.isComplete
        ? 'complete'
        : stage.isUnavailable
        ? 'unavailable'
        : isSelected
        ? 'current'
        : 'upcoming';
    // Status words come from the backend's own stage state, one per value:
    // COMPLETE -> Completed, NOT_AVAILABLE -> Blocked, IN_PROGRESS -> In
    // progress, anything not reached -> Not started. The previous form printed
    // "Open for review — completion not enforced" into the button label, which
    // mixed three different facts (you may open it / it is not complete / the
    // rule is suspended) into one phrase that named none of them precisely.
    final statusLabel = switch (state) {
      'complete' => 'Completed',
      'unavailable' => 'Blocked',
      'current' => blocked ? 'Blocked' : 'In progress',
      _ => 'Not started',
    };

    final contents = <Component>[
      span(classes: 'sw-assessment-journey__circle', [
        Component.text(state == 'complete' ? '✓' : '${stage.number}'),
      ]),
      span(classes: 'sw-assessment-journey__step-title', [
        Component.text(label),
      ]),
      // No per-step blocker sentence. It printed the same "Complete the … stage
      // first" line under the step, under a page banner and again in the panel
      // on screen, and on this assessment it named the stage the reader was
      // already looking at. The step's own state still comes from the server.
    ];

    final attrs = <String, String>{
      'aria-label': 'Step ${stage.number}: $label — $statusLabel',
      if (isSelected) 'aria-current': 'step',
    };

    final classes = 'sw-assessment-journey__control';
    // Every stage opens its own checkpoint view in the workspace; the
    // deep-link hand-offs to the property, explanation and report pages live
    // inside those checkpoints instead of leaving the workspace from here.
    Component control;
    if (!busy && (governedWorkflow ? available : !stage.isUnavailable)) {
      control = button(
        classes: classes,
        attributes: {...attrs, 'type': 'button'},
        events: events(onClick: () => onOpenStage(stage.key)),
        contents,
      );
    } else {
      control = div(classes: classes, attributes: attrs, contents);
    }

    return li(
      classes:
          'sw-assessment-journey__step sw-assessment-journey__step--$state',
      [control],
    );
  }

  /// Client-side step labels. The backend keys are the contract; the names
  /// here are the owner's (2026-11-30) and describe what each checkpoint is
  /// about, so the stepper, the breadcrumb, the step heading and every
  /// "complete X first" sentence agree.
  ///
  /// The maps themselves live in `application/stage_labels.dart`, because the
  /// blocker sentences have to name the same step the same way.
  static String displayLabel(String key, String serverLabel) =>
      stageDisplayLabel(key, serverLabel);
}
