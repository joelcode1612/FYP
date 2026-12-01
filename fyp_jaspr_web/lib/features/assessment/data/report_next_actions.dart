/// What the reader should do next, derived deterministically from the report's
/// own states.
///
/// The report previously ended at its limitations. That is an evidence
/// inventory, not decision support: a reader who has just been told that four
/// of nine sections are empty is left to work out which of them they can fix
/// and which are outside their control.
///
/// **Nothing here is generated.** No model is called, no prose is invented and
/// no threshold is guessed. Each action is a pure function of one observed
/// report state, and each carries [NextAction.basis] — the fact that produced
/// it — so a reader (or an auditor) can trace the sentence back to the state
/// that justified it. A state that is absent produces no action at all rather
/// than a speculative one.
///
/// Two rules constrain the wording:
///
///  * **A missing input is not a business finding.** "No analysed location
///    evidence exists yet" is a statement about the report's inputs. It must
///    never be phrased as, or read as, "your location is unsuitable" — the
///    application has not measured that and cannot say it.
///  * **An action the application cannot support is not offered.** No action
///    here carries a link, because the routes that would complete them live in
///    other steps of the workspace and are not addressable from the report.
library;

/// Whether the reader *must* do this before the report can advance, or whether
/// it is the next useful thing to do.
enum NextActionKind {
  /// The report is blocked on this. Nothing else will change until it is done.
  required,

  /// The report is valid as it stands; this is what would make it more useful.
  recommended,
}

/// One action, with the report state that justifies it.
final class NextAction {
  const NextAction({
    required this.title,
    required this.detail,
    required this.basis,
    required this.kind,
  });

  /// The imperative: what to do.
  final String title;

  /// Why it matters, in the reader's terms.
  final String detail;

  /// The observed state that produced this action. Shown so the advice is
  /// auditable rather than authoritative-sounding.
  final String basis;

  final NextActionKind kind;

  bool get isRequired => kind == NextActionKind.required;
}

/// The report states the derivation reads.
///
/// Passed explicitly rather than reached for, so the mapping can be exercised
/// without constructing a report, and so adding a rule is visibly a change to
/// this contract rather than a hidden read of view state.
final class NextActionFacts {
  const NextActionFacts({
    required this.businessConfirmed,
    required this.businessHeld,
    required this.businessMissing,
    required this.propertyAvailable,
    required this.measurementStatus,
    required this.locationEvidenceAvailable,
    required this.explanationPresent,
    required this.reportReleased,
  });

  /// A confirmed business review or a readable business description exists.
  final bool businessConfirmed;

  /// The business-description source was placed on hold, so it cannot be read.
  final bool businessHeld;

  /// No confirmed review and no description: nothing was ever recorded.
  final bool businessMissing;

  /// The property listing behind this report is readable.
  final bool propertyAvailable;

  /// `report-measurement/1` status: `HELD`, `NO_CAMPAIGN`, `NO_M2_LINK`,
  /// `UNAVAILABLE`, `NOT_RESOLVED`, or null when the server sent no section.
  final String? measurementStatus;

  /// At least one evidence group carries a measured value.
  final bool locationEvidenceAvailable;

  /// A persisted explanation was produced for this record.
  final bool explanationPresent;

  /// Both report authorities authorize release. Anything less is a draft.
  final bool reportReleased;
}

/// The derivation. Stateless and pure.
abstract final class ReportNextActions {
  /// The most useful actions, in priority order, capped at [limit].
  ///
  /// Ordered so the earliest blocker is first: an entrepreneur who fixes the
  /// top item and reopens the report should see the list shorten, not reshuffle.
  static List<NextAction> derive(NextActionFacts facts, {int limit = 5}) {
    final actions = <NextAction>[];

    // 1. Nothing was recorded. Every other section is downstream of this.
    if (facts.businessMissing) {
      actions.add(const NextAction(
        title: 'Confirm your business information',
        detail:
            'The report describes the business you confirmed. Until a business '
            'review is confirmed, the description, the findings and the '
            'questions the research should answer cannot be established.',
        basis: 'No confirmed business review is linked to this assessment.',
        kind: NextActionKind.required,
      ));
    }

    // 2. Something was recorded but is not readable. Different fix from 1.
    if (facts.businessHeld) {
      actions.add(const NextAction(
        title: 'Resolve the held business description',
        detail:
            'A business description exists but its source was placed on hold, '
            'so this report cannot read it. The hold has to be cleared at the '
            'source before the description can be shown here.',
        basis: 'Business description status is held or unavailable.',
        kind: NextActionKind.required,
      ));
    }

    // 3. No subject to report on.
    if (!facts.propertyAvailable) {
      actions.add(const NextAction(
        title: 'Select the property this report should assess',
        detail:
            'Location evidence, requirement checks and the model output all '
            'belong to one property. With no property selected there is '
            'nothing for those sections to describe.',
        basis: 'The property listing for this assessment could not be read.',
        kind: NextActionKind.required,
      ));
    }

    // 4. A measurement exists but cannot be shown.
    if (facts.measurementStatus == 'HELD') {
      actions.add(const NextAction(
        title: 'Understand why the measurement is withheld',
        detail:
            'Customer responses have been measured, but no admission decision '
            'authorises disclosing them. This is a governance state, not a '
            'data problem: the answers exist and are being withheld on purpose.',
        basis: 'Measurement status is HELD.',
        kind: NextActionKind.required,
      ));
    }

    // 5. A campaign is the only way to obtain customer evidence.
    if (facts.measurementStatus == 'NO_CAMPAIGN') {
      actions.add(const NextAction(
        title: 'Prepare an authorised customer research campaign',
        detail:
            'This assessment has no customer campaign, so no customer evidence '
            'can exist for it yet. Customer preferences in this report can only '
            'come from a fielded, authorised campaign.',
        basis: 'Measurement status is NO_CAMPAIGN.',
        kind: NextActionKind.recommended,
      ));
    }

    // 6. The link between the two halves of the record is missing.
    if (facts.measurementStatus == 'NO_M2_LINK') {
      actions.add(const NextAction(
        title: 'Link this assessment to a confirmed business review',
        detail:
            'The questionnaire measurement is keyed to a confirmed business '
            'review. Without that link the report cannot attribute a '
            'measurement to this business.',
        basis: 'Measurement status is NO_M2_LINK.',
        kind: NextActionKind.required,
      ));
    }

    // 7. Neither of the above: the prerequisites were never met.
    if (facts.measurementStatus == 'NOT_RESOLVED' ||
        facts.measurementStatus == 'UNAVAILABLE') {
      actions.add(NextAction(
        title: 'Establish the measurement prerequisites',
        detail:
            'No customer measurement is available for this record. A '
            'measurement needs a confirmed business review, a published '
            'questionnaire and a fielded campaign before it can exist.',
        basis: 'Measurement status is ${facts.measurementStatus}.',
        kind: NextActionKind.recommended,
      ));
    }

    // 8. Location evidence. Worded strictly as an input gap.
    if (facts.propertyAvailable && !facts.locationEvidenceAvailable) {
      actions.add(const NextAction(
        title: 'Obtain analysed location evidence for this property',
        detail:
            'Catchment, access and competitor evidence has not been analysed '
            'for this property. This report therefore cannot judge whether the '
            'location suits the business — it is not reporting that the '
            'location is unsuitable.',
        basis: 'No evidence group carries a measured value.',
        kind: NextActionKind.recommended,
      ));
    }

    // 9. The report cannot be cited yet, whatever else is true.
    if (!facts.reportReleased) {
      actions.add(const NextAction(
        title: 'Record an admission decision before citing this report',
        detail:
            'This is a composed draft. A finding becomes citable only after an '
            'admission decision authorises it; until then the report states '
            'sources and states rather than results.',
        basis: 'No report release is authorised by either report authority.',
        kind: NextActionKind.required,
      ));
    }

    return actions.length <= limit ? actions : actions.sublist(0, limit);
  }
}
