import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';

/// The adaptive-routing card on the questionnaire report.
///
/// **What it shows.** Six figures about adaptive routing for this assessment,
/// every one read from the server: designs in force, the questions they decide,
/// designs proposed but not adopted, designs under review, designs that exist and
/// are not applied, and stale rules.
///
/// **What it deliberately does not show.** Routing graphs, coverage matrices,
/// decision tables, raw model output, internal gate codes and adoption receipts.
/// Those are the working material of a review, not a result a reader of the report
/// needs — and several of them would be misread as findings.
///
/// **Three origins, kept apart.** The frozen Q01–Q13 routing is never affected by
/// anything here and is stated as unchanged. A model's proposal is a proposal. A
/// rule is in force only when a named principal adopted it *and* the backend still
/// reports it current. The card has no way to present the first two as the third:
/// the counts come from separate fields, and the only sentence that says a rule is
/// applied is gated on [RoutingDesignSummary.hasAdoptedRule].
///
/// **An abstention is not a rule.** A model that declined to propose is not counted
/// as a design and never appears as one; the card's proposal figure counts
/// proposals only.
class AdaptiveRoutingCard extends StatelessComponent {
  const AdaptiveRoutingCard({
    required this.summary,
    this.note,
    this.independentCount = 0,
    this.confirmedIndependentCount = 0,
    super.key,
  });

  final RoutingDesignSummary summary;
  final int independentCount, confirmedIndependentCount;

  /// The server's refusal or transport message when the reads failed. Shown
  /// instead of figures: a card that renders zeros after a failed read tells the
  /// reader that nothing exists, which is a different claim.
  final String? note;

  @override
  Component build(BuildContext context) {
    return section(
      classes: 'cqr-card cqr-adaptive',
      attributes: const {'aria-label': 'Adaptive routing'},
      [
        div(classes: 'cqr-card__head', [
          h3([Component.text('Adaptive routing')]),
          span(classes: 'cqr-card__state', [Component.text(_stateLabel())]),
        ]),
        if (note != null)
          p(classes: 'cqr-adaptive__note', [Component.text(note!)])
        else if (summary.unknown)
          p(classes: 'cqr-adaptive__note', [
            Component.text('Adaptive routing has not been read yet.'),
          ])
        else ...[
          if (independentCount > 0)
            p([
              Component.text(
                '$independentCount independent-question decisions; $confirmedIndependentCount adopted. Zero conditional dependencies is a valid design. The confirmed dynamic pool is used; Q01–Q13 is not substituted.',
              ),
            ]),
          _row(
            'In force',
            summary.adoptedInForce + confirmedIndependentCount == 0
                ? 'None'
                : '${summary.adoptedInForce + confirmedIndependentCount}',
            DesignOrigin.adoptedRule,
          ),
          _row(
            'Questions decided',
            summary.questionsAffected.isEmpty
                ? confirmedIndependentCount > 0
                      ? '$confirmedIndependentCount independently routed questions'
                      : independentCount > 0
                      ? 'Independent decisions await adoption'
                      : 'No adopted question decisions recorded'
                : summary.questionsAffected.join(', '),
            DesignOrigin.adoptedRule,
          ),
          _row(
            'Proposed, not adopted',
            '${summary.proposed}',
            DesignOrigin.llmCandidate,
          ),
          _row(
            'Under review',
            '${summary.underReview}',
            DesignOrigin.llmCandidate,
          ),
          _row(
            'Not applied',
            summary.notInForce == 0 ? 'None' : '${summary.notInForce}',
            DesignOrigin.llmCandidate,
          ),
          if (independentCount == 0)
            _row('Fixed core', 'Q01–Q13 unchanged', DesignOrigin.fixedCore),
        ],
        if (summary.staleRules > 0)
          // A stale rule is a defect to notice, not an ordinary non-application:
          // the assessment moved after adoption, so the rule no longer describes
          // what it was adopted for.
          p(classes: 'cqr-adaptive__warn', [
            Component.text(
              '${summary.staleRules} adopted '
              '${summary.staleRules == 1 ? 'rule is' : 'rules are'} no longer '
              'current and ${summary.staleRules == 1 ? 'is' : 'are'} not applied. '
              'The assessment has changed since adoption.',
            ),
          ]),
        p(classes: 'cqr-adaptive__foot', [Component.text(_footnote())]),
      ],
    );
  }

  String _stateLabel() {
    if (note != null) return 'Unreadable';
    if (summary.unknown) return 'Reading';
    if (confirmedIndependentCount > 0) return 'Independent design adopted';
    if (summary.adoptedInForce > 0) return 'Applied';
    if (independentCount > 0) return 'Awaiting adoption';
    return 'Fixed core only';
  }

  String _footnote() {
    if (summary.unknown || note != null) {
      return 'Adaptive routing could not be read. Nothing is claimed about it.';
    }
    if (confirmedIndependentCount > 0) {
      return 'Independent decisions are adopted. Publication and customer fielding remain separate decisions.';
    }
    if (independentCount > 0) {
      return 'Independent decisions are proposed; adoption is required before use.';
    }
    if (summary.testOnlyRules > 0) {
      // Stated because a test rule exists only so the runtime can be exercised.
      // It is never a scientific adoption, and the server does not return it to
      // the ordinary read — this count comes from the explicit one.
      return 'Includes ${summary.testOnlyRules} test-only '
          '${summary.testOnlyRules == 1 ? 'rule' : 'rules'} used to exercise the '
          'engine. Not a scientific adoption and not applied to respondents.';
    }
    if (!summary.hasAdoptedRule) {
      return 'No adaptive routing design has been adopted for this assessment. '
          'The questionnaire follows the fixed core, and the proposals above '
          'have no effect on it.';
    }
    return 'Adopted designs are applied on top of the fixed core, never instead '
        'of it. Publication and customer fielding remain separate decisions.';
  }

  Component _row(String label, String value, DesignOrigin origin) => div(
    classes: 'cqr-adaptive__row',
    [
      span(classes: 'cqr-adaptive__k', [Component.text(label)]),
      span(classes: 'cqr-adaptive__v', [Component.text(value)]),
      span(classes: 'cqr-adaptive__o', [Component.text(_originLabel(origin))]),
    ],
  );

  String _originLabel(DesignOrigin origin) => switch (origin) {
    DesignOrigin.fixedCore => 'fixed core',
    DesignOrigin.llmCandidate => 'proposal',
    DesignOrigin.adoptedRule => 'adopted',
  };
}
