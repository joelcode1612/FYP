/// P01–P05 status rows for the Stage 4 adaptive routing panel.
///
/// Extracted from `stage4_adaptive_routing_panel.dart` so that a render test can
/// drive the exact composition the UI uses — `_patternStatus` is private and
/// otherwise unreachable from a test.
///
/// **Presentation reads the semantic state, never the sentence.** The class is
/// chosen by [adaptivePatternTone], which switches exhaustively over
/// [AdaptivePatternState]; no consumer compares the description to a phrase.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/application/adaptive_pattern_status.dart';

/// Maps a tone onto the class names the Stage 4 stylesheet already defines.
///
/// `is-warn` is the existing amber "cannot claim this" treatment
/// (`sitewise_stage4_question_development.css`), so this correction adds no new
/// visual vocabulary.
String adaptivePatternRowClass(AdaptivePatternState state) =>
    switch (adaptivePatternTone(state)) {
      AdaptivePatternTone.done => 'is-done',
      AdaptivePatternTone.attention => 'is-warn',
      AdaptivePatternTone.muted => 'is-muted',
    };

/// Renders the five pattern statuses plus the two supporting rows.
class AdaptivePatternStatusRows extends StatelessComponent {
  const AdaptivePatternStatusRows({required this.status, super.key});

  final AdaptivePatternStatus status;

  @override
  Component build(BuildContext context) {
    Component row(
      String label,
      AdaptivePatternStateView view,
      String detail,
    ) => div(
      classes: 'pattern-row',
      attributes: {'title': detail},
      [
        span([Component.text(label)]),
        span(
          classes: adaptivePatternRowClass(view.state),
          [Component.text(view.description)],
        ),
      ],
    );
    return div(classes: 'flow-block', [
      div([
        row(
          'P01 — Screen-out',
          status.p01ScreenOut,
          'SCREEN_OUT adopted in the execution contract ledger; a prepared '
              'manifest alone never counts as adopted.',
        ),
        row(
          'P02 — Conditional branching',
          status.p02ConditionalBranching,
          'Answer-option branch points from applied rules\' structured '
              'transition evidence.',
        ),
        row(
          'P03 — Skip logic',
          status.p03SkipLogic,
          'Applied question-exclusion gates (routing effect ADMIT) from the '
              'same structured evidence, reported separately from P02.',
        ),
        row(
          'P04 — Early completion',
          status.p04EarlyCompletion,
          'EARLY_COMPLETE adopted in the execution contract ledger.',
        ),
        row(
          'P05 — Normal completion',
          status.p05NormalCompletion,
          'NORMAL_COMPLETE completion authority comes from the adopted '
              'ready-set policy, not pool readiness alone.',
        ),
        if (status.independentConfirmedCount > 0)
          row(
            'Confirmed independent questions',
            AdaptivePatternStateView(
              AdaptivePatternState.applied,
              '${status.independentConfirmedCount}',
            ),
            'Independent applicability is confirmed separately; never counted '
                'as conditional rules.',
          ),
        if (status.branchPointParents.isNotEmpty)
          row(
            'Branch parents',
            AdaptivePatternStateView(
              AdaptivePatternState.applied,
              status.branchPointParents.join(', '),
            ),
            'Parent questions whose answer options gate different downstream '
                'questions.',
          ),
      ]),
    ]);
  }
}
