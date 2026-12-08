/// Context-sensitive report action for the Assessment List.
///
/// The action is derived ONLY from authoritative backend facts. The browser
/// never computes eligibility, admits evidence, grants authorization or starts
/// a paid generation. `Check Status` and `Retry Status` re-read the existing
/// report-eligibility endpoint; they have no side effect beyond that read.
///
/// There is currently no owner-accessible, non-paid "prepare report" operation
/// in this application: the only candidate-generation endpoint is the EE-01
/// explanation POST, which is a paid cloud call and explicitly withholds report
/// admission. Therefore [ReportAction.prepareReport] and [ReportAction.retryReport]
/// are representable for forward compatibility but the derivation returns
/// [ReportAction.checkStatus] whenever preparation would be required. This is a
/// deliberate, documented limitation rather than an invented operation.
enum ReportAction {
  viewDisabled,
  setTarget,
  viewReport,
  preparing,
  prepareReport,
  retryReport,
  checkStatus,
  retryStatus,
}

/// Authoritative facts from the backend, passed in unchanged.
final class ReportActionFacts {
  /// Whether this assessment has a published questionnaire at all.
  final bool published;

  /// True when the eligibility read could not be completed (service failure).
  final bool eligibilityUnavailable;

  /// `COLLECTION_TARGET_NOT_SET` from the eligibility service.
  final bool targetNotConfigured;

  /// `COLLECTION_TARGET_NOT_REACHED` from the eligibility service.
  final bool targetNotReached;

  /// All eligibility requirements satisfied (`view_report_available == true`).
  final bool allRequirementsSatisfied;

  /// Evidence admission or report authorization still pending.
  final bool authorizationOrAdmissionPending;

  /// A report preparation job is running. No such job exists in this build;
  /// the field is kept so a future governed operation can set it truthfully.
  final bool preparationRunning;

  /// A governed preparation job failed and retry is authorized. Unreachable in
  /// this build for the same reason; kept for contract completeness.
  final bool preparationFailedRetryAuthorized;

  const ReportActionFacts({
    required this.published,
    this.eligibilityUnavailable = false,
    this.targetNotConfigured = false,
    this.targetNotReached = false,
    this.allRequirementsSatisfied = false,
    this.authorizationOrAdmissionPending = false,
    this.preparationRunning = false,
    this.preparationFailedRetryAuthorized = false,
  });
}

ReportAction deriveReportAction(ReportActionFacts f) {
  if (!f.published) return ReportAction.viewDisabled;
  if (f.eligibilityUnavailable) return ReportAction.retryStatus;
  if (f.allRequirementsSatisfied) return ReportAction.viewReport;
  if (f.targetNotConfigured) return ReportAction.setTarget;
  if (f.targetNotReached) return ReportAction.viewDisabled;
  // A real preparation job does not exist in this build. Never surface an
  // action that cannot be performed; refresh authoritative status instead.
  if (f.preparationRunning) return ReportAction.preparing;
  if (f.preparationFailedRetryAuthorized) return ReportAction.checkStatus;
  if (f.authorizationOrAdmissionPending) return ReportAction.checkStatus;
  return ReportAction.checkStatus;
}

const Set<String> _targetNotConfiguredReasons = {
  'COLLECTION_TARGET_NOT_SET',
};

const Set<String> _targetNotReachedReasons = {
  'COLLECTION_TARGET_NOT_REACHED',
};

/// Gates that remain after the respondent target passes. They are reported by
/// the same authoritative eligibility endpoint; none can be satisfied by a
/// client-side action in this build.
const Set<String> _authorizationOrAdmissionReasons = {
  'MEASUREMENT_NOT_COMPUTED',
  'SCIENTIFIC_AUTHORITY_UNVERIFIED',
  'REPORT_CONTEXT_UNAVAILABLE',
  'DEVELOPER_PREVIEW_EVIDENCE_NOT_REPORTABLE',
  'CQ_REPORT_NOT_ELIGIBLE',
};

/// Maps the raw `cq-report-eligibility/2` body to facts for the state machine.
///
/// Only the server's own booleans and reason codes are read. A successful read
/// proves a published campaign exists, because the endpoint returns
/// `CQ_COLLECTION_CAMPAIGN_NOT_FOUND` when no campaign is present.
ReportActionFacts reportActionFactsFromEligibilityPayload(
  Map<String, dynamic> raw,
) {
  final reasonsValue = raw['reasons'];
  final reasons = reasonsValue is List
      ? reasonsValue.whereType<String>().toList()
      : <String>[];
  final available = raw['view_report_available'] == true;
  return ReportActionFacts(
    published: true,
    allRequirementsSatisfied: available,
    targetNotConfigured: reasons.any(_targetNotConfiguredReasons.contains),
    targetNotReached: reasons.any(_targetNotReachedReasons.contains),
    authorizationOrAdmissionPending:
        !available && reasons.any(_authorizationOrAdmissionReasons.contains),
  );
}

/// Presentational view of one action. A tiny immutable value keeps the page
/// free of duplicated label/enabled branching.
final class ReportActionView {
  final String label;
  final bool enabled;

  const ReportActionView(this.label, this.enabled);
}

ReportActionView reportActionView(ReportAction action) => switch (action) {
  ReportAction.viewDisabled => const ReportActionView('View Report', false),
  ReportAction.setTarget => const ReportActionView('Set Respondent Target', true),
  ReportAction.viewReport => const ReportActionView('View Report', true),
  ReportAction.preparing => const ReportActionView('Preparing Report…', false),
  ReportAction.prepareReport => const ReportActionView('Prepare Report', true),
  ReportAction.retryReport => const ReportActionView('Retry Report', true),
  ReportAction.checkStatus => const ReportActionView('Check Status', true),
  ReportAction.retryStatus => const ReportActionView('Retry Status', true),
};

/// A concise, action-specific explanation for the details panel.
///
/// The copy never promises preparation or admission: `Check Status` only
/// re-reads the server's existing decision.
String? reportActionNote(ReportAction action) => switch (action) {
  ReportAction.viewDisabled =>
    'Publish the questionnaire to begin collection and report access.',
  ReportAction.setTarget =>
    'Set a respondent target to begin tracking collection progress.',
  ReportAction.viewReport => null,
  ReportAction.preparing => 'Report preparation is still running.',
  ReportAction.prepareReport =>
    'This build has no authorized preparation operation.',
  ReportAction.retryReport =>
    'This build has no authorized preparation retry operation.',
  ReportAction.checkStatus =>
    'Other report requirements are still pending. Check Status refreshes the '
        'server decision without changing it.',
  ReportAction.retryStatus =>
    'The report status could not be read. Retry Status re-reads the server '
        'decision without changing it.',
};
