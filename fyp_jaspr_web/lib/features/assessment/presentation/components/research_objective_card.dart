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
/// It is not specialised to any objective. Everything that identifies the
/// objective — its code, its kind, whether it binds to a mandatory construct —
/// arrives in [BdjObjectiveReview], which the server projects from the registry
/// and the confirmed packet. There is no `O3` in this file.
///
/// What it deliberately does not do
/// --------------------------------
/// * It never presents the owner's recorded expectation as the expected customer
///   answer. [BdjOwnerIntention] is rendered under its own heading, with the
///   server's caption saying what it is.
/// * It never presents a proposed measurement as an approved specification. The
///   measurement block carries `approvedSpecification`, and the two read
///   differently on purpose.
/// * It never fills a missing field with a plausible sentence. A field with no
///   record says so.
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
    final review = proposal.review;
    final recommendation = proposal.recommendation;
    final decided = proposal.reviewState.hasDecision;

    // "Supporting business declarations" already states the citation, in all
    // three of its states. "Supporting answer" named the same keys again,
    // without the value, so a card with a readable record stated the same
    // source relationship twice. The row survives only when there is no
    // declarations block to carry the statement — that is, when the supporting
    // record could not be read at all.
    final hasSupportingRecord = review != null && !review.unavailable;

    return section(
      classes: 'p1-objective s3-objective${rejected ? ' s3-objective--rejected' : ''}',
      [
        div(classes: 'p1-objective__body stack stack--sm', [
          _heading(review, decided),
          p(classes: 'p1-objective__text', [
            Component.text(recommendation.researchObjective),
          ]),
          if (review == null || review.unavailable)
            p(classes: 'p1-notice p1-notice--warn', [
              Component.text(
                'The supporting record for this objective could not be read, so '
                'only the objective text is shown. Nothing is assumed about the '
                'rest.',
              ),
            ])
          else ...[
            _mandatoryBlock(review),
            _declarations(
              review,
              anySourceRef: recommendation.sourceRefs.isNotEmpty,
            ),
            _ownerIntention(review),
            _measurement(review),
            _expectedEvidence(review),
            _limitations(review),
          ],
          // These three come from the proposal itself rather than from the
          // supporting record, so they are readable even when that record is
          // not. Holding them behind the same guard hid the uncertainty the
          // objective exists to investigate.
          _uncertainty(recommendation),
          if (!hasSupportingRecord) _sources(recommendation),
          _justification(recommendation),
          _status(decided),
          if (showActions) _actions(decided),
        ]),
      ],
    );
  }

  // -- header ------------------------------------------------------------
  Component _heading(BdjObjectiveReview? review, bool decided) {
    final label = review?.descriptiveLabel;
    final isAdditional = review?.isAdditional ?? false;
    final title = isAdditional
        ? 'Your research objective'
        : (label == null || label.isEmpty
              ? 'Research objective'
              : label);

    return div(classes: 'p1-card__head', [
      div([
        h3(classes: 'p1-card__title', [Component.text(title)]),
        if (review != null && !review.unavailable && !isAdditional)
          p(classes: 'p1-muted', [
            Component.text(
              '${review.objectiveId} · mandatory research objective',
            ),
          ])
        // This line names the objective's kind, nothing else. It used to read
        // "An additional objective you approved", which was rendered for every
        // additional objective whatever its `review_state` — so a candidate
        // still awaiting a decision, and two objectives the owner had rejected,
        // each carried a claim of approval the record did not support. The
        // decision is stated once, by the badge beside it.
        else if (review != null && !review.unavailable)
          p(classes: 'p1-muted', [
            Component.text('Additional to the mandatory research objectives'),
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

  // -- the eleven fields -------------------------------------------------
  Component _mandatoryBlock(BdjObjectiveReview review) {
    final mandatory = review.mandatoryObjective;
    if (mandatory == null) {
      return _field(
        'Related mandatory objective',
        'None. This is an additional objective, so no fixed construct governs '
            'how it is measured.',
      );
    }
    return _field(
      'Related mandatory objective',
      '${mandatory.code} · ${mandatory.label}'
          '${review.mandatoryConstruct == null ? '' : ' — ${review.mandatoryConstruct}'}',
    );
  }

  /// The cited declarations, or a statement that there are none.
  ///
  /// Three states, not two. "No declaration is cited" is only true when the
  /// proposal records no source at all; a proposal can also record a source
  /// whose item key is absent from the row. Two approved proposals in the live
  /// data are in exactly that state, and the card used to report them as
  /// uncited while a second row reported the unnamed source — the two rows
  /// contradicted each other about the same record.
  Component _declarations(
    BdjObjectiveReview review, {
    required bool anySourceRef,
  }) {
    if (review.declarations.isEmpty) {
      return _field(
        'Supporting business declarations',
        anySourceRef
            ? 'A source is recorded for this objective, but the declaration it '
                  'names could not be read.'
            : 'No declaration is cited for this objective.',
      );
    }
    return div(classes: 'stack stack--xs', [
      _label('Supporting business declarations'),
      for (final declaration in review.declarations)
        div(classes: 's3-declaration', [
          span(classes: 's3-declaration__key', [
            Component.text(declaration.itemKey),
          ]),
          span(classes: 's3-declaration__value', [
            Component.text(
              declaration.valueText.isEmpty
                  ? 'Recorded, but the value could not be read.'
                  : declaration.valueText,
            ),
          ]),
        ]),
    ]);
  }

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

  /// Which confirmed declaration the objective rests on, when nothing else
  /// already says it.
  ///
  /// Named by the questionnaire item the owner answered, not by the answer's
  /// revision identifier: the item key is what the owner recognises from their
  /// own questionnaire, and the revision hash is an audit detail that belongs
  /// in the provenance record rather than on a review card. An exploratory
  /// objective has no source, and says so rather than leaving a blank field.
  ///
  /// Only rendered when [hasSupportingRecord] is false. With a readable record
  /// the declarations block has already stated the citation — including the
  /// case where the source is recorded but unnamed — and printing it a second
  /// time read as two independent findings about one source.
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

  /// The owner's declared research intentions, grouped by their citation.
  ///
  /// These are recorded once per assessment (M2V2-09/10/11/18/19), not per
  /// objective. Rendering them inside an objective card without saying so made
  /// a coffee-price hypothesis look like evidence for a foot-traffic objective:
  /// that objective cites no declaration at all, and the card still printed the
  /// expectation directly beneath it.
  ///
  /// The split below is not editorial. An item appears under "Cited by this
  /// objective" only when the proposal's own `source_refs` names it; everything
  /// else is background recorded for the whole assessment. An item with no
  /// citation is never promoted to support, because there would be nothing on
  /// the record to point at.
  Component _ownerIntention(BdjObjectiveReview review) {
    final intention = review.ownerIntention;
    if (!intention.recorded || !intention.hasAnything) {
      return _field(
        'Your recorded research intention',
        'No research intention is recorded for this assessment yet.',
      );
    }
    final specific = intention.objectiveSpecificRows;
    final background = intention.assessmentLevelRows;
    return div(classes: 's3-intention stack stack--xs', [
      _label('Your recorded research intention'),
      if (specific.isNotEmpty) ...[
        p(classes: 'p1-muted', [
          Component.text(
            'Cited by this objective: these declarations are named in the '
            'objective’s own sources.',
          ),
        ]),
        for (final row in specific) _intentionRow(row),
      ],
      if (background.isNotEmpty) ...[
        if (specific.isNotEmpty)
          p(classes: 's3-intention__group', [
            Component.text('Assessment-level context'),
          ]),
        // No caption here. This block used to carry its own sentence — "Recorded
        // once for the whole assessment. This objective cites none of it…" —
        // printed directly above `intention.note`, which says the same thing at
        // greater length. Two paragraphs for one fact, and the client's copy was
        // the less accurate of the two: it asserted "cites none of it" from the
        // absence of rows, which is false when the objective cites an item that
        // carries no value. The server owns this statement because it is the only
        // side that can read `source_refs`.
        for (final row in background) _intentionRow(row),
      ],
      if (intention.note.isNotEmpty)
        p(classes: 'p1-muted', [Component.text(intention.note)]),
    ]);
  }

  Component _intentionRow(BdjIntentionRow row) => row.emphasis
      ? div(classes: 's3-expectation', [
          span(classes: 's3-expectation__label', [
            Component.text(row.label),
          ]),
          p([Component.text(row.value)]),
        ])
      : div(
          classes: 'p1-row',
          [
            span(classes: 'p1-row__label', [Component.text(row.label)]),
            span(classes: 'p1-row__value', [Component.text(row.value)]),
          ],
        );

  Component _measurement(BdjObjectiveReview review) {
    final measurement = review.measurement;
    // The badge is a claim about a record, so it is read from the server's
    // ``basis`` rather than from the absence of an approved specification.
    // "No approved specification" covers three different situations — nothing
    // proposed, something proposed, and something drafted but not approved —
    // and reporting all of them as "Proposed, not approved" claimed a proposal
    // that might not exist while hiding one that does.
    // A payload written before `basis` existed carries only the older fields.
    // The fallback must read one of *those*, not guess a state: claiming
    // "Proposed, not approved" from the mere absence of an approved
    // specification is precisely DD-151, and defaulting an empty basis to it
    // would reintroduce the defect for every legacy payload. `construct` is the
    // only field in the old shape that can support the "proposed" claim, because
    // a fixed construct is a real preliminary measurement.
    final basis = measurement.basis.isNotEmpty
        ? measurement.basis
        : (measurement.approvedSpecification
              ? 'APPROVED_SPECIFICATION'
              : (measurement.construct != null
                    ? 'PROPOSED_NOT_APPROVED'
                    : 'NOT_YET_PROPOSED'));
    final (badge, tone) = switch (basis) {
      'APPROVED_SPECIFICATION' => ('Approved specification', 'success'),
      'SPECIFICATION_NOT_APPROVED' => ('Specification not approved', 'warning'),
      'PROPOSED_NOT_APPROVED' => ('Proposed, not approved', 'neutral'),
      'NOT_APPLICABLE_CUSTOMER_RESEARCH' => ('Not applicable', 'neutral'),
      _ => ('Not yet proposed', 'neutral'),
    };
    return div(classes: 'stack stack--xs', [
      div(classes: 'p1-row', [
        span(classes: 'p1-row__label', [
          Component.text('Preliminary measurement approach'),
        ]),
        span([StatusBadge(badge, tone: tone)]),
      ]),
      if (measurement.construct != null)
        p(classes: 'p1-muted', [
          Component.text('Construct: ${measurement.construct}'),
        ]),
      if (measurement.responseFormat != null)
        p(classes: 'p1-muted', [
          Component.text(
            'Response format: ${_formatLabel(measurement.responseFormat!)}',
          ),
        ]),
      if (measurement.statement.isNotEmpty) p([Component.text(measurement.statement)]),
    ]);
  }

  Component _expectedEvidence(BdjObjectiveReview review) => _field(
    'Expected evidence',
    review.expectedEvidence.isEmpty
        ? 'No expected evidence can be stated yet.'
        : review.expectedEvidence,
  );

  /// The boundary of what the proposed evidence can establish.
  ///
  /// Distinct from [ _justification ], which says why the research is worth
  /// conducting. When the proposal recorded one sentence for both, printing it
  /// twice would read as two independent findings, so the duplication is named
  /// instead of repeated.
  Component _limitations(BdjObjectiveReview review) {
    final duplicated = review.limitationsDuplicateJustification;
    return div(classes: 'stack stack--xs', [
      div(classes: 'p1-row', [
        span(classes: 'p1-row__label', [
          Component.text('Interpretation limitations'),
        ]),
        span([
          StatusBadge(
            duplicated
                ? 'Not stated separately'
                : (review.limitationsRecorded
                      ? 'Recorded'
                      : 'Standing limitation'),
            tone: 'neutral',
          ),
        ]),
      ]),
      if (duplicated)
        p([
          Component.text(
            'The proposal recorded the same sentence for its research '
            'justification, so no separate interpretation limitation was '
            'stated. It is shown once, under Research justification.',
          ),
        ])
      else if (review.limitations.isNotEmpty)
        p([Component.text(review.limitations)]),
    ]);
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
      // The server sentence is still used when nothing maps, and for HELD, where
      // it is the actionable requirement rather than a restatement.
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

  static String _formatLabel(String format) => switch (format) {
    'SINGLE_CHOICE' => 'One answer from a fixed list',
    'MULTIPLE_CHOICE' => 'Several answers from a fixed list',
    'BINARY_CHOICE' => 'Yes or no',
    'ORDERED_SCALE' => 'One point on an ordered scale',
    'NUMERIC_RANGE_OPTIONS' => 'One band from a fixed set of ranges',
    _ => format.replaceAll('_', ' ').toLowerCase(),
  };
}
