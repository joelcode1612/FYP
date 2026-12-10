/// The Stage 4 "Complete your question generation" dialog.
///
/// Extracted from the question-development page so it can be rendered and
/// asserted directly (CP-B08E): the questions that matter here are "does a retry
/// control exist, and what does it say", and both are answered by the rendered
/// DOM rather than by a screenshot of a page that needs a live backend.
///
/// The component takes plain values, not the notifier state, so the caller keeps
/// a single decision site and this file cannot re-derive a second opinion about
/// eligibility. In particular it never decides whether a retry exists: it is
/// handed `retryLabel`, which the shared policy returns as `null` when no slot
/// can be dispatched.
library;

import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/shared/presentation/components/dashboard_kit.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

class Stage4RecoveryShortfallDialog extends StatelessComponent {
  const Stage4RecoveryShortfallDialog({
    required this.requested,
    required this.generated,
    required this.outstanding,
    required this.eligible,
    required this.scopeBacked,
    required this.savedSentence,
    required this.hasReviewableQuestions,
    required this.onRetry,
    required this.onClose,
    super.key,
  });

  final int requested;
  final int generated;
  final int outstanding;

  /// Slots the server says may be asked for again.
  final int eligible;

  /// Whether [eligible] came from the cumulative scope rather than per-objective
  /// verdicts. It changes the wording of the description, not the decision.
  final bool scopeBacked;

  /// What a retry would and would not touch, from `qgRecoverySavedSentence`.
  final String savedSentence;

  /// Whether there is anything for the owner to review.
  final bool hasReviewableQuestions;

  final void Function() onRetry;
  final void Function() onClose;

  /// The retry control's label, or null when no retry can be dispatched.
  String? get retryLabel => eligible > 0
      ? 'Retry $eligible ${scopeBacked ? 'eligible ' : ''}missing '
            'question${eligible == 1 ? '' : 's'}'
      : null;

  @override
  Component build(BuildContext context) {
    final ineligible = outstanding - eligible;
    // A partial scope is only worth stating when some — but not all — of the
    // missing slots can be retried. With none, the saved sentence already says
    // so; with all, there is nothing partial to explain.
    final partialScope = eligible > 0 && eligible < outstanding
        ? div(classes: 's4d-recovery__scope', [
            p([
              Component.text(
                '$eligible question${eligible == 1 ? '' : 's'} available '
                'for retry.',
              ),
            ]),
            p([
              Component.text(
                'The other $ineligible missing '
                'question${ineligible == 1 ? '' : 's'} '
                '${ineligible == 1 ? 'is' : 'are'} not currently eligible '
                'for recovery.',
              ),
            ]),
          ])
        : null;
    return SitewiseDialog(
      title: 'Complete your question generation',
      ariaLabel: 'Question generation shortfall',
      panelClass: 's4d-recovery-dialog',
      onClose: onClose,
      body: div(classes: 's4d-recovery', [
        div(classes: 's4d-recovery__header', [
          div(classes: 's4d-recovery__heading', [
            h3([Component.text('Complete your question generation')]),
            span(classes: 's4d-recovery__status', [
              Component.text('Recovery available'),
            ]),
          ]),
          button(
            classes: 'btn btn--ghost s4d-recovery__close',
            attributes: const {
              'type': 'button',
              'aria-label': 'Close recovery dialog',
            },
            events: events(onClick: onClose),
            [const Icon('close', label: 'Close recovery dialog')],
          ),
        ]),
        p(classes: 's4d-recovery__description', [
          Component.text(
            scopeBacked
                ? 'You requested $requested questions. Across every campaign so '
                      'far, $generated questions have been successfully '
                      'generated and saved.'
                : 'You requested $requested questions. After automatic '
                      'recovery, $generated questions have been successfully '
                      'generated and saved.',
          ),
        ]),
        div(classes: 's4d-recovery__metrics', [
          _metric('Requested', '$requested'),
          _metric('Generated', '$generated'),
          _metric('Missing', '$outstanding'),
        ]),
        p(classes: 's4d-recovery__support', [Component.text(savedSentence)]),
        ?partialScope,
      ]),
      actions: [
        // Offered only when at least one slot can actually be dispatched. The
        // label is the guard, so there is no second place to forget it.
        if (retryLabel case final String label)
          ActionButton(label, onClick: onRetry, variant: 'accent'),
        // The review link is only offered when there is something to review:
        // with zero saved questions the anchor target does not exist and the
        // action would silently do nothing, which is exactly the dead-control
        // pattern this dialog was corrected for.
        if (hasReviewableQuestions)
          a(
            href: '#s4d-generated-questions',
            classes: 'btn btn--secondary s4d-recovery__review',
            events: events(onClick: onClose),
            [Component.text('Review generated questions')],
          ),
        // "Decide later" removed (CP07): it duplicated the dialog's own close
        // control and did nothing else. Closing always preserved saved
        // questions and the unresolved-generation information, so no separate
        // deferral act existed to keep.
      ],
    );
  }

  Component _metric(String label, String value) =>
      div(classes: 's4d-gen__metric', [
        strong([Component.text(value)]),
        span([Component.text(label)]),
      ]);
}
