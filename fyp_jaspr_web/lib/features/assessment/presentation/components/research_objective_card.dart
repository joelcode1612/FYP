import 'package:jaspr/dom.dart';
import 'package:jaspr/jaspr.dart';

import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/shared/presentation/components/ui.dart';

/// One research objective, rendered from persisted records only.
///
/// Why this is a component and not a method
/// ----------------------------------------
/// The objective review surface previously existed twice: a thin card on Stage 3
/// that only pointed at a review panel living under the business-declaration
/// step, and the panel itself. They read different payloads, so they disagreed
/// about the same objective. This is the single card both now use.
///
/// What it renders, and what it deliberately does not
/// --------------------------------------------------
/// It renders exactly the data the governed endpoints return for a proposal:
/// the objective text, the recorded uncertainty, the research justification,
/// the cited questionnaire items, and — once a decision exists — the stored
/// decision with its admission block. Approval and admission are kept apart: an
/// `APPROVED` record is the entrepreneur's own decision, while `HELD` /
/// `NOT_ADMISSIBLE` is the separate research-policy outcome, and the two are
/// never merged into a single "approved" badge.
///
/// An earlier revision of this card also rendered per-objective declarations,
/// the owner's recorded intention, a measurement-approach block, expected
/// evidence and interpretation limitations. Those blocks depended on a review
/// projection (`BdjObjectiveReview`) that the data layer does not provide, so
/// they could only have been filled with invented text — which is precisely
/// what this card exists to avoid. A field with no record says so, and a block
/// with no record is not shown.
class ResearchObjectiveCard extends StatelessComponent {
  const ResearchObjectiveCard({
    super.key,
    required this.proposal,
    this.decision,
    this.onApprove,
    this.onReject,
    this.busy = false,
    this.showActions = true,
    this.rejected = false,
  });

  final BdjObjectiveProposal proposal;

  /// The stored decision and its admission block, when one has been read back.
  final BdjObjectiveDecision? decision;

  final void Function()? onApprove;
  final void Function()? onReject;
  final bool busy;

  /// False for the collapsed rejected list, which is a record rather than a
  /// place to act.
  final bool showActions;

  /// Renders the muted treatment used inside the rejected section.
  final bool rejected;

  @override
  Component build(BuildContext context) {
    final recommendation = proposal.recommendation;
    final decided = proposal.reviewState.hasDecision;

    return section(
      classes: 'p1-objective s3-objective${rejected ? ' s3-objective--rejected' : ''}',
      [
        div(classes: 'p1-objective__body stack stack--sm', [
          _heading(decided),
          p(classes: 'p1-objective__text', [
            Component.text(recommendation.researchObjective),
          ]),
          _uncertainty(recommendation),
          _sources(recommendation),
          _justification(recommendation),
          _status(decided),
          if (showActions) _actions(decided),
        ]),
      ],
    );
  }

  // -- header ------------------------------------------------------------
  Component _heading(bool decided) {
    return div(classes: 'p1-card__head', [
      div([
        h3(classes: 'p1-card__title', [
          Component.text('Research objective'),
        ]),
        p(classes: 'p1-muted', [
          Component.text('Proposal ${proposal.proposalId}'),
        ]),
      ]),
      div(classes: 'p1-objective__meta', [
        StatusBadge(
          switch (proposal.reviewState) {
            BdjReviewState.approved => 'Approved by you',
            BdjReviewState.rejected => 'Rejected by you',
            BdjReviewState.pending => 'Awaiting your decision',
            BdjReviewState.unrecognised => 'Decision unreadable',
          },
          tone: switch (proposal.reviewState) {
            BdjReviewState.approved => 'success',
            BdjReviewState.rejected => 'danger',
            BdjReviewState.pending => 'warning',
            BdjReviewState.unrecognised => 'neutral',
          },
          dot: true,
        ),
        if (decided && decision != null) _admissionBadge(),
      ]),
    ]);
  }

  Component _admissionBadge() {
    final admission = decision!.admission;
    return StatusBadge(
      switch (admission.state) {
        BdjAdmissionState.admitted => 'Admitted for research',
        BdjAdmissionState.held => 'Held for question generation',
        // The server refused the gap; it did not assess whether customers
        // could answer the question. "Not answerable by customer research"
        // asserted a research conclusion the backend never reached, and for a
        // keyword-anchor miss it was simply wrong.
        BdjAdmissionState.notAdmissible => 'Not admitted for research',
        BdjAdmissionState.unrecognised => 'Research status unreadable',
      },
      tone: switch (admission.state) {
        BdjAdmissionState.admitted => 'success',
        BdjAdmissionState.held => 'neutral',
        BdjAdmissionState.notAdmissible => 'danger',
        BdjAdmissionState.unrecognised => 'neutral',
      },
    );
  }

  // -- recorded content --------------------------------------------------
  Component _uncertainty(BdjRecommendation recommendation) => _field(
    'Identified business uncertainty',
    recommendation.problem ??
        'No specific gap is claimed for this objective; it is an exploratory '
            'research need rather than a confirmed information gap.',
  );

  Component _justification(BdjRecommendation recommendation) => _field(
    'Research justification',
    recommendation.reason.isEmpty
        ? 'No justification was recorded for this objective.'
        : recommendation.reason,
  );

  /// Which confirmed declaration the objective rests on.
  ///
  /// Named by the questionnaire item the owner answered, not by the answer's
  /// revision identifier: the item key is what the owner recognises from their
  /// own questionnaire, and the revision hash is an audit detail that belongs
  /// in the provenance record rather than on a review card. An exploratory
  /// objective has no source, and says so rather than leaving a blank field.
  Component _sources(BdjRecommendation recommendation) {
    if (recommendation.sourceRefs.isEmpty) {
      return _field(
        'Supporting answer',
        'No source reference: this is an exploratory objective, not a '
            'source-confirmed gap.',
      );
    }
    final keys = recommendation.sourceRefs
        .map((ref) => ref.itemKey)
        .where((key) => key.isNotEmpty)
        .toList();
    return _field(
      'Supporting answer',
      keys.isEmpty
          ? 'A source is recorded for this objective, but its item could not be '
                'named.'
          : 'The answer to ${keys.join(', ')}.',
    );
  }

  // -- status and actions ------------------------------------------------
  Component _status(bool decided) {
    if (decided) {
      final admission = decision?.admission;
      // The server's own sentence about *what is still outstanding*, not its
      // reason code. `admission_reason` is an identifier such as
      // `M2_UNCERTAINTY_LINK_REQUIRED`: it belongs in the audit trail, and
      // printing it here would name an internal gate instead of the fact the
      // owner needs. Without the pending requirement a held objective is
      // indistinguishable from an admitted one.
      final pending = (admission?.pendingRequirement ?? '').trim();
      final refusalBasis = admission == null
          ? null
          : _refusalExplanation(admission.reason);
      // A refusal used to print two paragraphs saying the same thing: the
      // mapped explanation, then the server's `pending_requirement` — which for
      // this state is another sentence about the same refusal and carries
      // internal codes (`disposition BUSINESS_DECISION_REQUIRED`). One statement
      // is enough, and the mapped one is the one written in the owner's terms.
      final refusalText = refusalBasis ??
          (admission?.state == BdjAdmissionState.notAdmissible && pending.isNotEmpty
              ? pending
              : null);
      return div(classes: 'stack stack--xs', [
        p(classes: 'p1-muted', [
          Component.text(
            admission == null
                ? 'Your decision is recorded. Its research status could not be '
                      'read back, so nothing further is claimed here.'
                : switch (admission.state) {
                    BdjAdmissionState.admitted =>
                      'Recorded. This objective is admitted for research. '
                          'Admission is not a fielding or publication '
                          'permission.',
                    BdjAdmissionState.held =>
                      'Recorded. Question generation is not authorised for this '
                          'objective yet.',
                    BdjAdmissionState.notAdmissible =>
                      'Recorded, but the research policy did not admit this '
                          'objective, so no question will be generated from '
                          'it. Your approval stands; admission is a separate '
                          'decision.',
                    BdjAdmissionState.unrecognised =>
                      'Recorded. Its research status could not be read back.',
                  },
          ),
        ]),
        if (refusalText != null)
          p(classes: 'p1-muted', [Component.text(refusalText)]),
        if (admission?.state != BdjAdmissionState.notAdmissible &&
            pending.isNotEmpty)
          p(classes: 'p1-muted', [Component.text(pending)]),
        if (admission != null)
          p(classes: 'p1-muted', [
            Component.text(
              'Question generation: '
              '${admission.qgExecution ? 'authorised' : 'not authorised'} · '
              'Fielding: '
              '${admission.fieldingAuthorized ? 'authorised' : 'not authorised'}',
            ),
          ]),
      ]);
    }
    return p(classes: 'p1-muted', [
      Component.text(
        'Approving records that you want this question researched. It does not '
        'authorise contacting a model or asking customers; those are separate '
        'permissions later in the workflow.',
      ),
    ]);
  }

  Component _actions(bool decided) {
    // A decided objective shows the recorded decision instead of the controls.
    // Reconsideration is a separate, authorised act and is not offered here.
    if (decided) return const Component.empty();
    return div(classes: 'p1-toolbar', [
      ActionButton(
        busy ? 'Recording…' : 'Approve',
        variant: 'primary',
        onClick: busy ? null : onApprove,
      ),
      ActionButton('Reject', variant: 'ghost', onClick: busy ? null : onReject),
    ]);
  }

  // -- small helpers -----------------------------------------------------
  Component _label(String text) =>
      p(classes: 's3-field__label', [Component.text(text)]);

  Component _field(String label, String value) => div(classes: 's3-field', [
    _label(label),
    p([Component.text(value)]),
  ]);

  /// Why the policy refused this objective, in the owner's terms.
  ///
  /// The server reports a stable suffix on `admission_reason`; the code itself
  /// belongs in the audit trail, not on the card. A miss on the business-anchor
  /// test is a *linkage* fact — the objective is not tied to a recorded
  /// declaration — not a verdict that customers could not answer the question.
  /// Presenting the second as the first is what made a foot-traffic objective
  /// look unanswerable by research.
  static String? _refusalExplanation(String? reason) {
    final code = (reason ?? '').toUpperCase();
    if (code.isEmpty) return null;
    if (code.endsWith('NO_VERIFIED_BUSINESS_ANCHOR')) {
      return 'Reason: this objective is not tied to anything you have recorded '
          'about the business, so it is not treated as a research gap yet. '
          'That is a missing link to your declarations, not a finding that '
          'customers could not answer it.';
    }
    if (code.endsWith('UNRELATED_BUSINESS_DOMAIN')) {
      return 'Reason: this objective concerns a different business domain, so '
          'a questionnaire about this business cannot address it.';
    }
    if (code.endsWith('EMPTY_CANDIDATE')) {
      return 'Reason: the proposal carried no objective text.';
    }
    // The three disposition-level refusals. These are the cases where a
    // questionnaire really is the wrong instrument, and they used to render no
    // explanation at all — the badge said "not admitted" and the card left the
    // owner to guess why.
    if (code.endsWith('BUSINESS_DECISION_REQUIRED')) {
      return 'Reason: this rests on a business decision you have not settled '
          'yet. There is nothing for customers to answer until it is decided, '
          'so it is not a questionnaire item.';
    }
    if (code.endsWith('HOLD_REVIEW')) {
      return 'Reason: this objective was held for review rather than admitted, '
          'so no question is generated from it.';
    }
    if (code.endsWith('NO_ACTION')) {
      return 'Reason: no research gap was identified for this objective, so '
          'there is nothing to ask customers.';
    }
    return null;
  }
}
