/// Owner-approved V2 presentation shell for Stage 4 adaptive preparation.
///
/// This is presentation only. Every number and every action is supplied by the
/// mounted parent from the existing backend-bound notifier; nothing here
/// invents a question, a validation result, an adoption or a consent grant.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

enum AdaptivePreparationViewV2 {
  idle,
  busy,
  failed,
  dropped,
  validated,
  unavailable,
}

class AdaptivePreparationPanelV2 extends StatelessComponent {
  const AdaptivePreparationPanelV2({
    super.key,
    required this.view,
    required this.statusLabel,
    this.quantityControl,
    this.generateControl,
    this.moreControl,
    this.resumeControl,
    this.fixControl,
    this.dropControl,
    this.activity,
    this.failureDetails,
    this.validatedSummary,
  });

  final AdaptivePreparationViewV2 view;
  final String statusLabel;
  final Component? quantityControl;
  final Component? generateControl;

  /// Offered once a validated design exists: a subsequent generation pass
  /// against the same revision. The backend still owns the pass ceiling,
  /// consent, duplicate detection and per-revision budget; this control only
  /// makes the supported action reachable. Distinct from recovery, which
  /// retries the *missing* scope of the current campaign.
  final Component? moreControl;
  final Component? resumeControl;
  final Component? fixControl;
  final Component? dropControl;
  final Component? activity;
  final Component? failureDetails;
  final Component? validatedSummary;

  String get _viewClass => switch (view) {
    AdaptivePreparationViewV2.idle => 'idle',
    AdaptivePreparationViewV2.busy => 'busy',
    AdaptivePreparationViewV2.failed => 'failed',
    AdaptivePreparationViewV2.dropped => 'dropped',
    AdaptivePreparationViewV2.validated => 'validated',
    AdaptivePreparationViewV2.unavailable => 'unavailable',
  };

  @override
  Component build(BuildContext context) {
    final isEntry = view == AdaptivePreparationViewV2.idle ||
        view == AdaptivePreparationViewV2.dropped;
    final isBusy = view == AdaptivePreparationViewV2.busy ||
        view == AdaptivePreparationViewV2.unavailable;

    return section(
      classes: 'subpanel s4d-v2 s4d-v2--$_viewClass',
      attributes: const {'aria-label': 'Adaptive Questionnaire preparation'},
      [
        div(classes: 'section-title', [
          h3([Component.text('Adaptive Questionnaire')]),
          span(classes: 's4d-v2__status', [Component.text(statusLabel)]),
        ]),
        if (view == AdaptivePreparationViewV2.dropped)
          div(classes: 's4d-v2__notice s4d-v2__notice--warn', [
            strong([Component.text('Preparation incomplete')]),
            p([Component.text('Saved work is preserved. Publication is unavailable.')]),
          ]),
        if (view == AdaptivePreparationViewV2.failed)
          div(classes: 's4d-v2__notice s4d-v2__notice--error', [
            // Honest naming (approved 2026-12-09): this card is the question
            // generation card. "Adaptive Design unsuccessful" mislabeled a QG
            // shortfall as a routing failure; the adaptive design sections
            // report their own state in their dashboard summaries.
            strong([Component.text('Question generation incomplete')]),
            ?failureDetails,
          ]),
        if (view == AdaptivePreparationViewV2.validated &&
            validatedSummary != null)
          div(classes: 's4d-v2__validated', [validatedSummary!]),
        if (isEntry) ...[
          ?quantityControl,
          p(classes: 's4d-v2__hint', [
            Component.text('Maximum 15 questions per questionnaire.'),
          ]),
          div(classes: 's4d-v2__actions', [
            if (view == AdaptivePreparationViewV2.idle && generateControl != null)
              generateControl!,
            if (view == AdaptivePreparationViewV2.dropped && resumeControl != null)
              resumeControl!,
          ]),
        ],
        if (isBusy) ...[
          if (activity != null)
            activity!
          else
            p(classes: 's4d-v2__hint', [
              Component.text('Checking preparation status.'),
            ]),
        ],
        if (view == AdaptivePreparationViewV2.failed)
          div(classes: 's4d-v2__actions s4d-v2__actions--split', [
            ?fixControl,
            ?dropControl,
          ]),
        if (view == AdaptivePreparationViewV2.validated)
          div(classes: 's4d-v2__success', [
            Component.text('Provisional design validated against the current question versions.'),
          ]),
        // A validated design can still be extended: the quantity input stays
        // adjustable for the next pass, bounded by the same 1–20 request
        // ceiling the backend enforces.
        if (view == AdaptivePreparationViewV2.validated && moreControl != null)
          div(classes: 's4d-v2__actions s4d-v2__actions--split', [
            ?quantityControl,
            moreControl!,
          ]),
      ],
    );
  }
}
