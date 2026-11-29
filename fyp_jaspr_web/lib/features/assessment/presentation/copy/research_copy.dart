/// Plain-language wording for the research workflow surfaces.
///
/// The server's reason codes are precise, auditable and deliberately stable —
/// `QG_OBJECTIVE_NOT_MEASURABLE` means exactly one thing and an operator can
/// search the logs for it. They are also unreadable to the person the screen is
/// for: an entrepreneur reading "Generation refused: QG_AUTHORIZATION_NOT_FOUND"
/// learns that something is missing but not what, and the code names an internal
/// gate rather than a business fact.
///
/// So every string here is a *translation* of a code the server actually emits.
/// Nothing is invented, softened into success, or turned into a promise: a
/// refusal stays a refusal, and a check the server could not answer stays
/// unconfirmed. The codes themselves are untouched in the API response, the
/// audit trail and the test suites — only the reading of them changes.
library;

/// How one requirement reads to the person who has to act on it.
String requirementStatus(String status) => switch (status) {
  'PASS' => 'Met',
  'FAIL' => 'Not met yet',
  _ => 'Cannot be confirmed',
};

/// How the overall generation state reads.
String generationHeadline(String status, {required bool hasBlockingReason}) {
  if (status == 'PASS') return 'Ready to generate questions';
  if (hasBlockingReason) return 'Question generation is not available yet';
  return 'Question generation cannot be confirmed yet';
}

/// A blocking reason, in the terms the owner can act on.
class BlockingReason {
  const BlockingReason({
    required this.headline,
    required this.detail,
    this.nextStep,
  });

  /// One sentence naming what is missing.
  final String headline;

  /// Why it matters, in business terms.
  final String detail;

  /// What the owner can do next. Null when the server named nothing the owner
  /// can change, so the interface never offers an action that would not help.
  final String? nextStep;
}

/// Business wording for a business-context field the measurement needs.
const Map<String, String> _parameterNames = {
  'product_name': 'the product name',
  'size_description': 'the product size',
  'price_myr': 'the price shown to customers',
  'service_modes': 'the service formats offered',
  'experience_features': 'the experience features offered',
  'reference_period': 'the trading period the answer refers to',
};

/// `['price_myr', 'product_name']` → `the price shown to customers and the
/// product name`. Unknown keys are passed through unchanged rather than
/// dropped: an unnamed requirement is still a requirement.
String describeParameters(List<String> names) {
  final words = [
    for (final name in names) _parameterNames[name] ?? name.replaceAll('_', ' '),
  ];
  if (words.isEmpty) return '';
  if (words.length == 1) return words.first;
  return '${words.take(words.length - 1).join(', ')} and ${words.last}';
}

/// What the owner is agreeing the model may be used for.
///
/// The server sends a constant because that constant is what it records and
/// verifies. It is not a sentence, so it is not shown as one. An unrecognised
/// purpose returns null and the caller omits the line rather than printing a
/// token the owner cannot read.
String? describeProcessingPurpose(String? purpose) => switch (purpose) {
  'SYNTHETIC_QG_RESEARCH_EVALUATION' =>
    'Writing one draft question for your research objective, for you to '
        'review. Nothing is sent to customers.',
  'QG_FIXED_OPTION_CANDIDATE' =>
    'Writing one draft question for your research objective, for you to '
        'review. Nothing is sent to customers.',
  _ => null,
};

/// Business wording for the categories of data a processing permission covers.
///
/// The server sends these as identifiers because they are the terms it checks.
/// They are still the terms the owner is agreeing to, so the interface has to
/// read them back as English rather than as column names.
const Map<String, String> _sharedDataNames = {
  'confirmed_facts': 'the business facts you confirmed',
  'objective': 'the research objective you approved',
  'measurement_specification': 'how the answer is to be measured',
  'source_refs': 'which of your answers the objective came from',
};

/// `['confirmed_facts', 'objective']` → `the business facts you confirmed and
/// the research objective you approved`.
String describeSharedData(List<String> names) {
  final words = [
    for (final name in names) _sharedDataNames[name] ?? name.replaceAll('_', ' '),
  ];
  if (words.isEmpty) return 'nothing is sent';
  if (words.length == 1) return words.first;
  return '${words.take(words.length - 1).join(', ')} and ${words.last}';
}

/// Translate one server reason code.
///
/// Returns null when the code is not one this surface knows how to explain. The
/// caller then falls back to the check's own title, which the server writes in
/// ordinary words — better than guessing at a meaning for a code we have never
/// seen.
BlockingReason? blockingReason(String code, {List<String> missing = const []}) {
  final needs = describeParameters(missing);
  switch (code) {
    // -- the objective ------------------------------------------------------
    case 'QG_OBJECTIVE_NOT_APPROVED':
    case 'QG_OBJECTIVE_DECISION_NOT_APPROVED':
      return const BlockingReason(
        headline: 'This research objective has not been approved.',
        detail:
            'Questions are generated from an objective you have approved, so '
            'that every question can be traced back to a decision you made.',
        nextStep: 'Approve or reject the objective first.',
      );
    case 'QG_OBJECTIVE_DECIDED_BY_OTHER':
      return const BlockingReason(
        headline: 'This objective was approved by a different account.',
        detail:
            'Only the owner who approved an objective can generate questions '
            'from it.',
        nextStep: 'Sign in as the owner who approved it.',
      );
    case 'QG_OBJECTIVE_DECISION_BINDING_DRIFT':
      return const BlockingReason(
        headline: 'The approved objective no longer matches your business '
            'information.',
        detail:
            'The approval was recorded against an earlier version of the '
            'proposal, so it does not authorise this text.',
        nextStep: 'Review the objective again and re-record your decision.',
      );
    case 'QG_OBJECTIVE_NOT_CONFIRMED':
      return const BlockingReason(
        headline: 'Your business information has not been confirmed.',
        detail:
            'Research objectives are generated from a confirmed description, '
            'so that a question can always be traced to facts you have agreed.',
        nextStep: 'Confirm your business description first.',
      );
    case 'QG_OBJECTIVE_REVISION_STALE':
      return const BlockingReason(
        headline: 'Your business information has changed since this objective '
            'was approved.',
        detail:
            'Generating now would attach a question to facts you have since '
            'changed.',
        nextStep: 'Review the objective against the current description.',
      );
    case 'QG_OBJECTIVE_CONTEXT_NOT_FOUND':
    case 'QG_OBJECTIVE_CONTEXT_NOT_CURRENT':
      return const BlockingReason(
        headline: 'The business context this objective was approved against is '
            'out of date.',
        detail:
            'A question is only meaningful against the business context it was '
            'written for.',
        nextStep: 'Refresh the business context, then review the objective.',
      );

    // -- measurability ------------------------------------------------------
    case 'QG_OBJECTIVE_NOT_MEASURABLE':
    case 'MEASUREMENT_NOT_RESOLVED_STIMULUS_MISSING':
    case 'REQUIRED_STIMULUS_MISSING':
    case 'REQUIRED_STIMULUS_NOT_INVENTED':
    case 'MEASUREMENT_PARAMETERS_MISSING':
      return BlockingReason(
        headline: needs.isEmpty
            ? 'This objective cannot be turned into a question yet.'
            : 'This objective needs facts your business description does not '
                  'record: $needs.',
        detail: needs.isEmpty
            ? 'A question can only ask about something the business '
                  'description states, and this objective depends on details '
                  'that are not recorded.'
            : 'A customer question for this objective would have to state '
                  '$needs. They are not recorded, and a question is never '
                  'written by filling them in with a guess.',
        nextStep:
            'Approve a research objective that does not depend on these '
            'facts, or record them in your business description and generate '
            'again.',
      );
    case 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE':
      return const BlockingReason(
        headline: 'This question cannot be answered by a customer survey.',
        detail:
            'The objective concerns a business decision rather than a customer '
            'experience, so asking customers would not answer it.',
        nextStep: 'Approve a different research objective.',
      );

    // -- permission ---------------------------------------------------------
    case 'QG_AUTHORIZATION_NOT_FOUND':
      return const BlockingReason(
        headline: 'Question generation needs your permission.',
        detail:
            'Generating a question sends the approved objective and the '
            'confirmed business facts to the language model provider. That is '
            'a separate permission from analysing your business description.',
        nextStep: 'Grant question-generation permission, then generate.',
      );
    case 'QG_AUTHORIZATION_NOT_CHECKED':
      return const BlockingReason(
        headline: 'Question-generation permission could not be checked.',
        detail:
            'The permission record could not be read, so nothing is claimed '
            'about whether generation is authorised.',
      );

    // -- measurement approval ----------------------------------------------
    case 'MEASUREMENT_NOT_FOUND':
    case 'NO_APPROVED_MEASUREMENT':
      return const BlockingReason(
        headline: 'No approved measurement has been set up for this objective.',
        detail:
            'A measurement defines what the answers would mean — the construct, '
            'the respondent group and how the result is read. Without one, a '
            'question can be written but its answers cannot be interpreted.',
      );
    case 'SYNTHETIC_TEST_APPROVAL_LAB_ONLY':
      return const BlockingReason(
        headline: 'The only measurement available for this objective is a '
            'testing one.',
        detail:
            'It was approved for laboratory use, so answers collected with it '
            'would not support a real business decision.',
        nextStep: 'Choose an objective with a measurement approved for real '
            'fielding.',
      );
    case 'MEASUREMENT_SCIENTIFIC_APPROVAL_ABSENT':
      return const BlockingReason(
        headline: 'The measurement for this objective is not approved.',
        detail:
            'Answers collected under an unapproved measurement cannot be '
            'reported as evidence.',
      );
    case 'MEASUREMENT_CONSTRUCT_UNAVAILABLE':
      return const BlockingReason(
        headline: 'It is not yet established that the measurement measures this '
            'objective.',
        detail:
            'The measurement must ask about the same thing the objective is '
            'about, or the answers would be about something else.',
      );
    case 'MEASUREMENT_POPULATION_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The group of customers to be asked is not defined.',
        detail:
            'An answer only means something relative to a stated group of '
            'respondents.',
      );
    case 'MEASUREMENT_FORMAT_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The answer format for this measurement is not set.',
        detail:
            'The measurement must state how customers answer — for example a '
            'fixed set of options — before a question can be written.',
      );
    case 'MEASUREMENT_SOURCE_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The source of this measurement is not recorded.',
        detail:
            'Every measurement is traceable to the reference it was taken '
            'from, so a reader can check it.',
      );
    case 'MEASUREMENT_PERIOD_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The period the answers refer to is not recorded.',
        detail:
            'Without a stated period, an answer about frequency or change '
            'cannot be interpreted.',
      );
    case 'MEASUREMENT_LIMITATIONS_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The limits of what this measurement can show are not '
            'recorded.',
        detail:
            'Every measurement has limits, and a result reported without them '
            'would be read as stronger evidence than it is.',
      );
    case 'MEASUREMENT_CONSTRAINTS_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The conditions for selecting respondents are not settled.',
        detail:
            'Who is eligible to answer has to be decided before answers can be '
            'counted.',
      );
    case 'MEASUREMENT_VERSION_UNAVAILABLE':
      return const BlockingReason(
        headline: 'The measurement version is not bound.',
        detail:
            'A result has to name the exact measurement it was collected '
            'under, so it can be reproduced.',
      );

    // -- admission (older objective pathway) --------------------------------
    case 'ADMISSION_NOT_FOUND':
    case 'M2_UNCERTAINTY_LINK_REQUIRED':
      return const BlockingReason(
        headline: 'This objective is not recorded as worth researching yet.',
        detail:
            'The objective has been proposed but not yet accepted as a gap '
            'worth spending research effort on.',
      );
    case 'ADMISSION_DECISION_NOT_WORTH_RESEARCHING':
      return const BlockingReason(
        headline: 'This gap was recorded as not worth researching.',
        detail:
            'That decision is why no question is generated for this '
            'objective.',
      );
    case 'ADMISSION_NOT_RESEARCH_SUITABLE_NO_VERIFIED_BUSINESS_ANCHOR':
      return const BlockingReason(
        headline: 'This objective is not linked to a verified business fact.',
        detail:
            'A research objective has to be grounded in something the business '
            'description actually states, so the answers can be acted on.',
      );
    default:
      return null;
  }
}

/// The reason to lead with, given the server's checks in order.
///
/// The first failing check is the one the server itself would report, and the
/// checks are ordered so that each one only makes sense once the ones before it
/// hold. Leading with any other would tell the owner to fix something that is
/// not yet the obstacle.
String? firstBlockingCode(Iterable<({String status, String reasonCode})> checks) {
  for (final check in checks) {
    if (check.status == 'FAIL' && check.reasonCode.isNotEmpty) {
      return check.reasonCode;
    }
  }
  return null;
}

/// Whether any requirement is still open.
bool hasOpenRequirement(Iterable<String> statuses) =>
    statuses.any((status) => status != 'PASS');

/// The descriptive label of the six fixed research objectives.
///
/// These names are the registry's own (`objective_registry.OBJECTIVES`) and are
/// fixed for every assessment — an objective cannot be renamed, added or
/// retired by a proposal. They are repeated here only as a fallback for a
/// surface that holds an objective identity but no label: the server's recorded
/// `descriptive_label` is always preferred, and this map never overrides it.
const Map<String, String> _fixedObjectiveLabels = {
  'O1': 'Concept Interest',
  'O2': 'Product Preference',
  'O3': 'Price Acceptability',
  'O4': 'Service Preference',
  'O5': 'Experience Preference',
  'O6': 'Segment Interest',
};

/// How an objective's descriptive label reads.
///
/// An objective is identified by an `O`-code or a derived `proposal:<id>`, and
/// an identifier is not a label: an owner choosing which objective to generate
/// a question for needs the thing named. Three sources are tried in order, and
/// none of them is invented:
///
/// 1. the label the server recorded with the objective (`descriptive_label`);
/// 2. the fixed registry name, for `O1`…`O6`;
/// 3. the plain-language name of the objective's kind — an additional objective
///    approved from a proposal has no registry name, and saying which kind it
///    is beats printing its identifier twice.
String objectiveDescriptiveLabel({
  String? recordedLabel,
  String objectiveId = '',
  String classification = '',
}) {
  final recorded = (recordedLabel ?? '').trim();
  if (recorded.isNotEmpty) return recorded;
  final fixed = _fixedObjectiveLabels[objectiveId.trim().toUpperCase()];
  if (fixed != null) return fixed;
  return switch (classification.trim().toUpperCase()) {
    'FIXED_O1_O6' || 'MANDATORY_REGISTRY_OBJECTIVE' =>
      'Mandatory research objective',
    'OPTIONAL_BDJ' || 'ADDITIONAL_ASSESSMENT_OBJECTIVE' =>
      'Additional research objective',
    _ => 'Research objective',
  };
}

/// How the objective behind an approved additional question reads when only its
/// identity is on hand.
///
/// A fixed registry objective keeps its name. Anything else — a proposal-derived
/// objective — has no name in the record, only an identifier, so it is described
/// as what it is rather than by that identifier.
String approvedObjectiveLabel(String? objectiveId) {
  final id = (objectiveId ?? '').trim();
  final fixed = _fixedObjectiveLabels[id.toUpperCase()];
  if (fixed != null) return fixed;
  return 'the approved objective';
}

/// How a question's response format reads as a short label.
///
/// §7 requires the card to state the response format, and §14 forbids printing
/// the governed token that encodes it. The five formats the contract admits are
/// the vocabulary; the sentence that explains what each permits is
/// `_readingNote`, so this label only has to name the format. An unrecognised
/// format is passed through unchanged rather than dropped: an unnamed format is
/// still a fact about the record.
String responseFormatLabel(String format) => switch (format.trim().toUpperCase()) {
  'SINGLE_CHOICE' => 'Single choice',
  'BINARY_CHOICE' => 'Two choices',
  'ORDERED_SCALE' => 'Ordered scale',
  'NUMERIC_RANGE_OPTIONS' => 'Numeric band',
  'MULTIPLE_CHOICE' || 'MULTI_CHOICE' => 'Multiple choice',
  '' => 'Format not recorded',
  _ => format.trim(),
};

/// How an objective's policy classification reads.
///
/// `FIXED_O1_O6` and `OPTIONAL_BDJ` are policy codes, not business facts, and
/// §14 forbids showing them. They are translated here rather than inlined so a
/// surface that shows a classification uses the same words. A code this module
/// has no wording for falls back to the server's recorded descriptive label —
/// never to the token — and only when even that is absent is the raw value kept,
/// so nothing is silently dropped.
String objectiveClassificationLabel(
  String classification, {
  String? descriptiveLabel,
}) {
  final key = classification.trim().toUpperCase();
  final known = switch (key) {
    'FIXED_O1_O6' || 'MANDATORY_REGISTRY_OBJECTIVE' =>
      'Mandatory research objective',
    'OPTIONAL_BDJ' || 'ADDITIONAL_ASSESSMENT_OBJECTIVE' =>
      'Additional objective you approved',
    _ => null,
  };
  if (known != null) return known;
  final recorded = (descriptiveLabel ?? '').trim();
  if (recorded.isNotEmpty) return recorded;
  return classification.trim();
}

/// How a candidate's lifecycle state reads.
///
/// The state is a validation token (`VALIDATED`, `ABSTAINED`, …), not a business
/// fact, so §14 forbids showing the token. This is a **display** translation
/// only: the model field and every comparison or predicate that keys on it are
/// untouched. An abstention is worded as a research answer — a decision not to
/// produce a question — rather than as a failure. An unrecognised state is passed
/// through unchanged rather than dropped.
String candidateStateLabel(String state) => switch (state.trim().toUpperCase()) {
  'VALIDATED' => 'Validated',
  'ABSTAINED' => 'No question produced',
  'PENDING' || 'PENDING_VALIDATION' => 'Awaiting validation',
  'REJECTED' => 'Failed validation',
  'SUPERSEDED' => 'Replaced by a later version',
  '' => 'Status not recorded',
  _ => state.trim(),
};

/// How a composed question's population status reads.
///
/// `COMPLETE`, `PARTIAL_UNRESOLVED` and their like are contract tokens; §14
/// forbids showing them. A status this module does not recognise is described
/// as "not recorded" rather than printed as a token — an unread status is still
/// a fact, but it is not a fact the owner can read.
String populationStatusLabel(String status) => switch (status.trim().toUpperCase()) {
  'COMPLETE' || 'POPULATION_DEFINED' || 'KNOWN' => 'Population defined',
  'PARTIAL_UNRESOLVED' => 'Population partly defined',
  'UNRESOLVED' || 'UNKNOWN' || 'NOT_DEFINED' => 'Population not defined',
  '' => 'Population not recorded',
  _ => 'Population status not recorded',
};

/// How an owner review decision reads.
///
/// The decision vocabulary (`APPROVE_FOR_REVIEW`, `REJECT`) is distinct from a
/// candidate's lifecycle state, so it gets its own translation rather than
/// being routed through [candidateStateLabel]. An unrecognised decision is
/// stated as recorded rather than printed as a token.
String reviewDecisionLabel(String decision) =>
    switch (decision.trim().toUpperCase()) {
      'APPROVE_FOR_REVIEW' => 'Approved for review',
      'REJECT' || 'REJECTED' => 'Rejected',
      'NOT_RECORDED' || '' => 'No review decision recorded',
      _ => 'Review decision recorded',
    };
