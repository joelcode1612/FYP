/// Typed client for the web Location Assessment Workspace.
///
/// Two backend surfaces feed it:
///
/// * `/api/v1/assessments` — the persisted web assessment record (stage
///   timestamps, saved business requirements, capability verdicts).
/// * `/api/v1/preferences/me` — the entrepreneur's stored recommendation
///   criteria, which use the same vocabulary as an assessment's requirements.
/// * `/api/v1/catalog/properties/{id}` and `.../evidence` — single-record
///   reads added for the workspace, so "this id does not exist" is a 404
///   rather than "the list happened to be paginated past it".
///
/// Every call goes through [WebAuth.requestDetailed] rather than
/// `WebAuth.request`. The workspace has to render four different failures —
/// invalid property id, unauthorized, refused stage transition and service
/// failure — and Dart cannot read `.status` off a thrown JS error, so the
/// bridge returns the outcome as data instead.
///
/// The Flutter mobile app does not use this file. Mobile assessment is a
/// data-collection workflow with its own session store; these routes are the
/// web decision-support workflow's persistence.
library;

// Hide the shared ApiPropertyRepository: this workspace decodes catalogue rows
// through the web repository's fromJson forwarder below.
import 'package:shared_logic/shared_logic.dart' hide ApiPropertyRepository;

import 'package:sitewise_jaspr_web/features/listing/data/api_property_repository.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/assessment_report.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/business_description.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/chart_preview.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/question_charts.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_composition.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/report_measurement.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

/// Why a call failed, reduced to the states the workspace must render.
enum AssessmentFailureKind {
  /// Not signed in, or signed in as a role the backend refuses. The route
  /// guard's answer is respected — no retry is offered.
  unauthorized,

  /// The id is well-formed but there is no such record.
  notFound,

  /// The record exists but the requested transition or payload is refused
  /// (409) or invalid (422). The message is the backend's own sentence.
  refused,

  /// The service did not answer. Retry is meaningful.
  serviceFailure,
}

/// A failure carried as a value, not thrown, so a caller can branch on the
/// HTTP status without parsing an error message.
final class AssessmentFailure {
  /// The real HTTP status, or null when the request never completed.
  final int? status;

  /// The backend's machine-readable `detail.code`, when it sent one.
  final String? code;

  /// Client-facing text. Always the backend's own message where one exists.
  final String message;

  const AssessmentFailure({this.status, this.code, required this.message});

  AssessmentFailureKind get kind => switch (status) {
    401 || 403 => AssessmentFailureKind.unauthorized,
    404 => AssessmentFailureKind.notFound,
    409 || 422 => AssessmentFailureKind.refused,
    // Null means the request never reached the server; a 5xx means it did and
    // the server could not answer. Both are retryable.
    _ => AssessmentFailureKind.serviceFailure,
  };

  /// User-safe translation that keeps deliberate business feedback for
  /// rejected transitions and invalid fields.
  String get userMessage => apiOperationFailure(
    status: status,
    code: code,
    message: message,
  ).userMessage;

  bool get isRetryable => kind == AssessmentFailureKind.serviceFailure;
}

/// Either a parsed value or a failure. Never both, never neither.
final class ApiResult<T> {
  final T? value;
  final AssessmentFailure? failure;

  const ApiResult.success(this.value) : failure = null;
  const ApiResult.error(this.failure) : value = null;

  bool get ok => failure == null;
}

/// One workflow stage as the backend stores it.
///
/// Status is derived server-side from the persisted stage timestamp plus the
/// runtime capability probe — the client never computes it, so a stage cannot
/// be shown as complete unless a row confirms it.
final class AssessmentStage {
  /// `select_property` | `business_requirements` | `location_evidence` |
  /// `ai_explanation` | `assessment_report`.
  final String key;

  final int number;
  final String title;

  /// `complete` | `current` | `incomplete` | `unavailable`.
  final String status;

  /// The backend's finer verdict: `COMPLETE` | `IN_PROGRESS` | `BLOCKED` |
  /// `NOT_AVAILABLE`. Null for a backend that predates the field, in which case
  /// the stepper falls back to [status] alone.
  final String? state;

  /// ISO timestamp, null until the stage is complete.
  final String? completedAt;

  /// Why an `unavailable` stage cannot be completed — the model artifact,
  /// SHAP or the evidence row is missing.
  final String? unavailableReason;

  /// The server's machine-readable blocker for this stage, for every state.
  ///
  /// This is the field the progress contract is written in
  /// (`sitewise-assessment-progress/1`), and it is **not** the same thing as
  /// [unavailableReason]: the server only copies a reason into
  /// `unavailable_reason` when the legacy `status` is `unavailable`, so a stage
  /// that is `BLOCKED` or `IN_PROGRESS` while still being the current
  /// checkpoint carried its reason in `reason` alone. Dropping that field is
  /// why a blocked stage could only be described as "Blocked" with no
  /// explanation.
  ///
  /// Never rendered raw; `stage_reason_copy.dart` turns the token into a
  /// sentence and says whether it is the reader's next action or a system hold.
  final String? reason;

  const AssessmentStage({
    required this.key,
    required this.number,
    required this.title,
    required this.status,
    this.state,
    this.completedAt,
    this.unavailableReason,
    this.reason,
  });

  bool get isComplete => status == 'complete';
  bool get isCurrent => status == 'current';
  bool get isUnavailable => status == 'unavailable';

  /// Blocked by a missing contract or a governance hold, not by the user.
  bool get isBlocked => state == 'BLOCKED' || state == 'NOT_AVAILABLE';

  /// The blocker to explain, from either channel.
  ///
  /// `reason` is authoritative for every state; `unavailableReason` is kept as
  /// the fallback for a backend that only ever populated the legacy field.
  String? get blockerReason {
    final explicit = reason?.trim();
    if (explicit != null && explicit.isNotEmpty) return explicit;
    final legacy = unavailableReason?.trim();
    return legacy == null || legacy.isEmpty ? null : legacy;
  }

  factory AssessmentStage.fromJson(Map<String, dynamic> json) =>
      AssessmentStage(
        key: json['key'] as String,
        number: (json['number'] as num).toInt(),
        title: json['title'] as String,
        status: json['status'] as String,
        state: json['state'] as String?,
        completedAt: json['completed_at'] as String?,
        unavailableReason: json['unavailable_reason'] as String?,
        reason: json['reason'] as String?,
      );
}

/// Whether one decision-support capability can actually run right now.
final class AssessmentCapability {
  final bool available;
  final String? reason;
  final String? modelVersion;

  const AssessmentCapability({
    required this.available,
    this.reason,
    this.modelVersion,
  });

  factory AssessmentCapability.fromJson(Map<String, dynamic> json) =>
      AssessmentCapability(
        available: json['available'] == true,
        reason: json['reason'] as String?,
        modelVersion: json['model_version'] as String?,
      );
}

/// The three probes the backend runs per request: the trained artifact, the
/// explanation (artifact **and** SHAP) and the report generator.
final class AssessmentCapabilities {
  final AssessmentCapability model;
  final AssessmentCapability explanation;
  final AssessmentCapability report;

  const AssessmentCapabilities({
    required this.model,
    required this.explanation,
    required this.report,
  });

  factory AssessmentCapabilities.fromJson(Map<String, dynamic> json) =>
      AssessmentCapabilities(
        model: AssessmentCapability.fromJson(
          (json['model'] as Map?)?.cast<String, dynamic>() ?? const {},
        ),
        explanation: AssessmentCapability.fromJson(
          (json['explanation'] as Map?)?.cast<String, dynamic>() ?? const {},
        ),
        report: AssessmentCapability.fromJson(
          (json['report'] as Map?)?.cast<String, dynamic>() ?? const {},
        ),
      );
}

/// What the entrepreneur should do next, as the backend derived it.
final class AssessmentNextAction {
  /// `continue` | `blocked` | `view_report`.
  final String kind;

  final String stageKey;
  final String label;

  /// Set when [kind] is `blocked`: the capability or evidence that is missing.
  final String? reason;

  const AssessmentNextAction({
    required this.kind,
    required this.stageKey,
    required this.label,
    this.reason,
  });

  bool get isBlocked => kind == 'blocked';
  bool get isReport => kind == 'view_report';

  factory AssessmentNextAction.fromJson(Map<String, dynamic> json) =>
      AssessmentNextAction(
        kind: json['kind'] as String? ?? 'continue',
        stageKey: json['stage_key'] as String? ?? '',
        label: json['label'] as String? ?? '',
        reason: json['reason'] as String?,
      );
}

/// The four report facts the server distinguishes, decoded.
///
/// They used to be one boolean, `report_available`, which meant only "a
/// persisted snapshot exists". Every surface read it as "the report can be
/// opened", so once the report-page workflow stopped writing
/// `report_generated_at` — it composes the nine sections on read instead of
/// freezing a snapshot — no record could reach its own report. The flags
/// answer different questions and are kept apart here so a caller cannot
/// accidentally substitute one for another:
///
///   * [pageAccessible] — the report route can render this record. Its only
///     precondition is that the record has a report subject (the property),
///     which stage 1 writes.
///   * [composable] — the nine-section composition can be built. It tracks
///     the same precondition and never implies that evidence exists: each
///     section degrades a missing source to a named state.
///   * [snapshotPersisted] — a frozen report document was written. This is
///     what `report_available` has always meant.
///   * [releaseAuthorized] — the report was authorized for release under the
///     research-admission rules. This is a governance fact, not a rendering
///     fact, and is never inferred from the other three.
final class ReportAccessFacts {
  final bool pageAccessible;
  final bool composable;
  final bool snapshotPersisted;
  final bool releaseAuthorized;

  /// Which authority answers [releaseAuthorized]. Reported so the UI can say
  /// where the verdict came from instead of implying it was derived locally.
  final String? releaseAuthorizationSource;

  const ReportAccessFacts({
    required this.pageAccessible,
    required this.composable,
    required this.snapshotPersisted,
    required this.releaseAuthorized,
    this.releaseAuthorizationSource,
  });

  /// A backend that predates `report_access` only knows the snapshot fact.
  /// Everything else stays conservative rather than optimistic.
  factory ReportAccessFacts.legacy({required bool snapshotPersisted}) =>
      ReportAccessFacts(
        pageAccessible: snapshotPersisted,
        composable: snapshotPersisted,
        snapshotPersisted: snapshotPersisted,
        releaseAuthorized: false,
      );

  factory ReportAccessFacts.fromJson(Map<String, dynamic> json) {
    final persisted = json['snapshot_persisted'] == true;
    return ReportAccessFacts(
      // A missing key falls back to the snapshot fact rather than to `true`:
      // an incomplete block must not widen access.
      pageAccessible: json.containsKey('page_accessible')
          ? json['page_accessible'] == true
          : persisted,
      composable: json.containsKey('composable')
          ? json['composable'] == true
          : persisted,
      snapshotPersisted: persisted,
      releaseAuthorized: json['release_authorized'] == true,
      releaseAuthorizationSource: json['release_authorization_source'] as String?,
    );
  }
}

/// The persisted assessment record, decoded.
final class AssessmentRecord {
  final String assessmentId;
  final String propertyId;

  /// The M2 assessment this workspace record is bound to, when the backend
  /// provided one. Explanation, campaign and EE-01 snapshot routes operate on
  /// the M2 identity, so this field is the bridge between the workspace record
  /// and the scientific chain.
  final String? m2AssessmentId;

  /// `in_progress` | `completed`.
  final String status;

  /// 1-based index of the stage the entrepreneur is on.
  final int currentStage;
  final String currentStageKey;
  final int completedStages;

  /// Stages still outstanding. Supplied by the backend so the card can say
  /// "3 remaining" instead of leaving the reader to subtract; falls back to
  /// `totalStages - completedStages` for a backend that predates the field.
  final int? remainingStages;

  /// Always renderable: never negative, never above the total.
  int get stagesRemaining =>
      (remainingStages ?? (totalStages - completedStages)).clamp(
        0,
        totalStages,
      );

  /// True when every stage is complete.
  ///
  /// Derived from [completedStages] / [totalStages], not from the server's
  /// percentage, because "finished" is a stage-list fact. The percentage shown
  /// beside it comes from [progressPercent] alone.
  bool get allStagesComplete =>
      totalStages > 0 && completedStages >= totalStages;

  final int totalStages;

  /// The server's authoritative `progress_percent`.
  ///
  /// This is the only percentage the UI renders. The dashboard, the assessment
  /// card, the workspace detail panel and the journey stepper all read this
  /// field; none of them recompute `completedStages / totalStages` locally. The
  /// server owns the progress rule, so a rule change cannot leave one surface
  /// showing an old arithmetic result.
  final int progressPercent;

  /// True only once `report_generated_at` is set — that is, a frozen report
  /// snapshot exists. Kept because deployed consumers still read it; new code
  /// should prefer [reportAccess] / [reportPageAccessible], which separate
  /// "a snapshot exists" from "the report can be opened".
  final bool reportAvailable;

  /// The server's `report_access` block, or null when the response predates
  /// it. Never synthesised from progress: a client guess here would be the
  /// same defect this block was added to remove.
  final ReportAccessFacts? reportAccess;

  /// The report route can render this record. Falls back to the legacy
  /// snapshot flag when the backend does not send `report_access`.
  bool get reportPageAccessible =>
      reportAccess?.pageAccessible ?? reportAvailable;

  /// A frozen report document exists.
  bool get reportSnapshotPersisted =>
      reportAccess?.snapshotPersisted ?? reportAvailable;

  /// The report was authorized for release under the research-admission
  /// rules. False when the backend does not say — absence is not permission.
  bool get reportReleaseAuthorized => reportAccess?.releaseAuthorized ?? false;

  /// Optional participation counts. The history endpoint did not carry these
  /// for a long time, and a deployed backend may still omit them — every
  /// parser default is null and the UI renders "—" for null, never 0. A null
  /// means "this response does not say", which keeps the honest-empty
  /// contract intact while a backend that does know can surface real figures:
  ///
  ///   * `respondent_count` — distinct respondents registered across the
  ///     assessment's questionnaire campaigns (`cq_participants`);
  ///   * `response_count` — sessions that actually submitted
  ///     (`cq_submission_receipts`);
  ///   * `external_source_count` — external evidence sources attached to the
  ///     assessment, when the backend can compute them.
  final int? respondentCount;
  final int? responseCount;
  final int? externalSourceCount;

  /// The saved business requirements, or null when stage 2 has not been saved.
  final Map<String, dynamic>? requirements;

  /// 0 = nothing saved, 1 = legacy criteria form, 2 = eight-question form.
  ///
  /// The workspace now uses this only to gate Stage 2's "Complete" action:
  /// the M2 questionnaire is a UI-only preview that persists nothing, so a
  /// record without a saved V1 requirements payload must not offer an action
  /// the backend would refuse.
  final int requirementsVersion;

  final List<AssessmentStage> stages;
  final AssessmentCapabilities capabilities;
  final AssessmentNextAction nextAction;

  /// The catalogue listing, decoded through the same mapper Explore uses.
  final CommercialProperty? property;

  final String? createdAt;
  final String? updatedAt;

  const AssessmentRecord({
    required this.assessmentId,
    required this.propertyId,
    this.m2AssessmentId,
    required this.status,
    required this.currentStage,
    required this.currentStageKey,
    required this.completedStages,
    this.remainingStages,
    required this.totalStages,
    required this.progressPercent,
    required this.reportAvailable,
    this.reportAccess,
    this.respondentCount,
    this.responseCount,
    this.externalSourceCount,
    required this.requirements,
    required this.requirementsVersion,
    required this.stages,
    required this.capabilities,
    required this.nextAction,
    required this.property,
    this.createdAt,
    this.updatedAt,
  });

  bool get isCompleted => status == 'completed';

  AssessmentStage? stageByKey(String key) {
    for (final stage in stages) {
      if (stage.key == key) return stage;
    }
    return null;
  }

  factory AssessmentRecord.fromJson(Map<String, dynamic> json) {
    final property = (json['property'] as Map?)?.cast<String, dynamic>();
    // Catalogue decoration is optional: a property that left the catalogue, or
    // a row with an incomplete projection, must not make the whole assessment
    // unreadable. The record still carries its own property_id, and the UI
    // already renders "Property <id>" when the catalogue side is absent.
    CommercialProperty? decodedProperty;
    if (property != null) {
      try {
        decodedProperty = ApiPropertyRepository.fromJson(property);
      } on Object {
        decodedProperty = null;
      }
    }
    return AssessmentRecord(
      assessmentId: json['assessment_id'] as String,
      propertyId: json['property_id'] as String,
      m2AssessmentId: ((json['m2_confirmation'] as Map?)?['m2_assessment_id'])
          ?.toString(),
      status: json['status'] as String,
      currentStage: (json['current_stage'] as num).toInt(),
      currentStageKey: json['current_stage_key'] as String,
      completedStages: (json['completed_stages'] as num).toInt(),
      remainingStages: (json['remaining_stages'] as num?)?.toInt(),
      totalStages: (json['total_stages'] as num).toInt(),
      progressPercent: (json['progress_percent'] as num).toInt(),
      reportAvailable: json['report_available'] == true,
      reportAccess: json['report_access'] is Map
          ? ReportAccessFacts.fromJson(
              (json['report_access'] as Map).cast<String, dynamic>(),
            )
          : (json['report_available'] is bool
                ? ReportAccessFacts.legacy(
                    snapshotPersisted: json['report_available'] == true,
                  )
                : null),
      respondentCount: (json['respondent_count'] as num?)?.toInt(),
      responseCount: (json['response_count'] as num?)?.toInt(),
      externalSourceCount: (json['external_source_count'] as num?)?.toInt(),
      requirements: (json['requirements'] as Map?)?.cast<String, dynamic>(),
      requirementsVersion: (json['requirements_version'] as num?)?.toInt() ?? 0,
      stages: [
        for (final stage in (json['stages'] as List? ?? const []))
          AssessmentStage.fromJson((stage as Map).cast<String, dynamic>()),
      ],
      capabilities: AssessmentCapabilities.fromJson(
        (json['capabilities'] as Map?)?.cast<String, dynamic>() ?? const {},
      ),
      nextAction: AssessmentNextAction.fromJson(
        (json['next_action'] as Map?)?.cast<String, dynamic>() ?? const {},
      ),
      // A null or undecodable property means the catalogue could not decorate
      // this row; the page shows the identifier rather than dropping the
      // persisted assessment from the list.
      property: decodedProperty,
      createdAt: json['created_at'] as String?,
      updatedAt: json['updated_at'] as String?,
    );
  }
}

/// One measured location-evidence figure.
final class EvidenceMetric {
  final String key;
  final String label;
  final String unit;

  /// Null exactly when [status] is `unavailable`. A mapped zero is evidence;
  /// a NULL is missing evidence, and the two are never collapsed.
  final num? value;

  /// `available` | `unavailable`.
  final String status;

  /// Coverage or nearest-competitor context from the analysis row.
  final String? note;

  const EvidenceMetric({
    required this.key,
    required this.label,
    required this.unit,
    required this.value,
    required this.status,
    this.note,
  });

  bool get isAvailable => status == 'available';

  factory EvidenceMetric.fromJson(Map<String, dynamic> json) => EvidenceMetric(
    key: json['key'] as String,
    label: json['label'] as String,
    unit: json['unit'] as String? ?? '',
    value: json['value'] as num?,
    status: json['status'] as String? ?? 'unavailable',
    note: json['note'] as String?,
  );
}

/// A themed block of metrics — competitor pressure, accessibility, catchment
/// demand, built environment.
final class EvidenceGroup {
  final String key;
  final String label;
  final List<EvidenceMetric> metrics;

  const EvidenceGroup({
    required this.key,
    required this.label,
    required this.metrics,
  });

  /// Counted from the real metric list, so a section header can say
  /// "3 of 7 measured" without guessing.
  int get availableCount => metrics.where((m) => m.isAvailable).length;
  int get missingCount => metrics.length - availableCount;

  factory EvidenceGroup.fromJson(Map<String, dynamic> json) => EvidenceGroup(
    key: json['key'] as String,
    label: json['label'] as String,
    metrics: [
      for (final metric in (json['metrics'] as List? ?? const []))
        EvidenceMetric.fromJson((metric as Map).cast<String, dynamic>()),
    ],
  );
}

/// The Stage 3 evidence payload.
final class EvidencePayload {
  final String propertyId;

  /// False when the analysis pipeline has no row for this listing at all.
  /// Distinct from a true payload whose metrics are individually unavailable.
  final bool available;

  /// The backend's own explanation when [available] is false.
  final String? reason;

  final String? analysisStatus;
  final String? referenceCoverage;
  final String? featureSnapshotAt;
  final String? inventorySnapshotAt;
  final num? dataCompletenessPct;
  final String? selfExclusionStatus;
  final String? district;
  final String? stateDosm;
  final String? coordinateQuality;

  /// `property` / `demand` / `accessibility` / `district_income` join verdicts.
  final Map<String, String?> joinStatus;

  final List<EvidenceGroup> groups;

  const EvidencePayload({
    required this.propertyId,
    required this.available,
    this.reason,
    this.analysisStatus,
    this.referenceCoverage,
    this.featureSnapshotAt,
    this.inventorySnapshotAt,
    this.dataCompletenessPct,
    this.selfExclusionStatus,
    this.district,
    this.stateDosm,
    this.coordinateQuality,
    this.joinStatus = const {},
    this.groups = const [],
  });

  /// True when the analysis row exists but every metric in it is NULL — the
  /// "zero matching records" case, as opposed to "evidence unavailable".
  bool get hasAnyMetric =>
      groups.any((group) => group.metrics.any((metric) => metric.isAvailable));

  factory EvidencePayload.fromJson(Map<String, dynamic> json) =>
      EvidencePayload(
        propertyId: json['property_id'] as String? ?? '',
        available: json['available'] == true,
        reason: json['reason'] as String?,
        analysisStatus: json['analysis_status'] as String?,
        referenceCoverage: json['reference_coverage'] as String?,
        featureSnapshotAt: json['feature_snapshot_at'] as String?,
        inventorySnapshotAt: json['inventory_snapshot_at'] as String?,
        dataCompletenessPct: json['data_completeness_pct'] as num?,
        selfExclusionStatus: json['self_exclusion_status'] as String?,
        district: json['district'] as String?,
        stateDosm: json['state_dosm'] as String?,
        coordinateQuality: json['coordinate_quality'] as String?,
        joinStatus: {
          for (final entry
              in ((json['join_status'] as Map?)?.cast<String, dynamic>() ??
                      const {})
                  .entries)
            entry.key: entry.value as String?,
        },
        groups: [
          for (final group in (json['groups'] as List? ?? const []))
            EvidenceGroup.fromJson((group as Map).cast<String, dynamic>()),
        ],
      );
}

/// History page: the rows plus the server's paging metadata.
///
/// The backend returns the full record per row, so the list reuses
/// [AssessmentRecord] rather than a second, drifting summary shape.
final class AssessmentHistory {
  final List<AssessmentRecord> items;
  final int total;

  /// Number of assessments whose report was frozen into a persisted snapshot,
  /// across all assessments and not just this page. This is the original
  /// meaning of the field and is kept for compatibility; it is 0 whenever the
  /// report page composes on read instead of freezing a document.
  final int reportsTotal;

  /// Number of assessments whose report page can render, across all
  /// assessments. A rendering count — it does not claim the evidence is
  /// present, authorized or disclosed; the composed report states that per
  /// section.
  final int reportsOpenableTotal;

  const AssessmentHistory({
    required this.items,
    required this.total,
    this.reportsTotal = 0,
    this.reportsOpenableTotal = 0,
  });

  factory AssessmentHistory.fromJson(Map<String, dynamic> json) {
    // An absent `data` list is a malformed history response, not an empty
    // account. Throwing here makes `_call` report a retrieval failure, so the
    // UI can offer Retry instead of claiming the owner has no assessments.
    final raw = json['data'];
    if (raw is! List) {
      throw const FormatException('Assessment history has no data array');
    }
    final data = raw;
    bool flagOf(Object? row, String key) =>
        row is Map && row[key] == true;
    return AssessmentHistory(
      items: [
        for (final row in data)
          AssessmentRecord.fromJson((row as Map).cast<String, dynamic>()),
      ],
      total: ((json['meta'] as Map?)?['total'] as num?)?.toInt() ?? 0,
      reportsTotal:
          ((json['meta'] as Map?)?['reports_total'] as num?)?.toInt() ??
          data.where((row) => flagOf(row, 'report_available')).length,
      reportsOpenableTotal:
          ((json['meta'] as Map?)?['reports_openable_total'] as num?)?.toInt() ??
          data
              .where(
                (row) =>
                    flagOf(row, 'report_available') ||
                    (row is Map &&
                        row['report_access'] is Map &&
                        (row['report_access'] as Map)['page_accessible'] ==
                            true),
              )
              .length,
    );
  }
}

/// Maps a stored criteria payload onto the [BusinessPreferences] the ranking
/// engine reads.
///
/// One function for both surfaces on purpose: an assessment's `requirements`
/// column and `entrepreneur_preferences.preferences` hold the same vocabulary,
/// so a second copy of this mapping would be a second preference system in all
/// but name. Returns null when nothing is stored, so the caller keeps its own
/// defaults instead of being handed criteria the server never held.
BusinessPreferences? businessPreferencesFrom(Map<String, dynamic>? stored) {
  if (stored == null) return null;
  final propertyType = stored['property_type'] as String? ?? '';
  List<String> textList(String key) => [
    for (final item in (stored[key] as List? ?? const [])) '$item',
  ];
  return BusinessPreferences(
    businessType: stored['business_type'] as String? ?? '',
    // The ranking treats an empty property type as "no constraint", but 'Any'
    // is the value the form's radio group can actually show as selected.
    propertyType: propertyType.isEmpty ? 'Any' : propertyType,
    minBudgetRm: (stored['min_budget_rm'] as num?)?.toDouble() ?? 0,
    maxBudgetRm: (stored['max_budget_rm'] as num?)?.toDouble() ?? 0,
    minSizeSqft: (stored['min_size_sqft'] as num?)?.toDouble() ?? 0,
    maxSizeSqft: (stored['max_size_sqft'] as num?)?.toDouble() ?? 0,
    requirements: textList('requirements'),
    preferredAreas: textList('preferred_areas'),
    seatingModel: stored['seating_model'] as String? ?? '',
  );
}

/// The server's answer to "what criteria does this account hold".
final class StoredPreferences {
  /// The normalised payload, or null when nothing has ever been saved.
  final Map<String, dynamic>? preferences;

  /// False only when the account has no stored record at all.
  final bool saved;

  /// ISO timestamp of the last successful save, null when never saved.
  final String? updatedAt;

  const StoredPreferences({
    this.preferences,
    required this.saved,
    this.updatedAt,
  });

  factory StoredPreferences.fromJson(Map<String, dynamic> json) =>
      StoredPreferences(
        preferences: (json['preferences'] as Map?)?.cast<String, dynamic>(),
        saved: json['saved'] == true,
        updatedAt: json['updated_at'] as String?,
      );

  /// The stored criteria as the shared object the ranking reads, or null when
  /// the account has none.
  BusinessPreferences? asBusinessPreferences() =>
      businessPreferencesFrom(preferences);
}

/// One saved catalogue property as the server stores it.
final class SavedPropertyRow {
  /// The stored row's id — not used by the UI, which removes by property ref.
  final String favoriteId;

  /// The catalogue id (`EP-01051`), the same string the catalogue serves.
  final String propertyRef;

  /// ISO timestamp of when the property was saved, null if the server sent none.
  final String? createdAt;

  const SavedPropertyRow({
    required this.favoriteId,
    required this.propertyRef,
    this.createdAt,
  });

  factory SavedPropertyRow.fromJson(Map<String, dynamic> json) =>
      SavedPropertyRow(
        favoriteId: '${json['favorite_id']}',
        propertyRef: '${json['property_ref']}',
        createdAt: json['created_at'] as String?,
      );
}

/// The account's saved list, split by what still exists in the catalogue.
final class SavedProperties {
  /// Saved rows whose property ref is still in the catalogue — and, while the
  /// caller has not filtered, also the ones that are not. Check [unresolved].
  final List<SavedPropertyRow> saved;

  /// Saved ids that no longer match any catalogue row: properties delisted by
  /// a later import. Reported, never silently dropped.
  final List<String> unresolved;

  const SavedProperties({required this.saved, required this.unresolved});

  factory SavedProperties.fromJson(Map<String, dynamic> json) =>
      SavedProperties(
        saved: [
          for (final row in (json['saved'] as List? ?? const []))
            SavedPropertyRow.fromJson((row as Map).cast<String, dynamic>()),
        ],
        unresolved: [
          for (final ref in (json['unresolved'] as List? ?? const [])) '$ref',
        ],
      );

  /// The refs the UI can safely show and persist in state.
  Set<String> resolvedRefs() => {
    for (final row in saved)
      if (!unresolved.contains(row.propertyRef)) row.propertyRef,
  };
}

/// The entrepreneur's decision-support backend surface: the assessment
/// record, the stored recommendation criteria, the account's saved shortlist
/// and the catalogue reads all of them need.
///
/// Const and stateless: nothing is cached here, so a refresh always re-reads
/// the persisted record rather than a stale in-memory copy.
/// Owner-scoped preview source state. No candidate authority is inferred.
final class QuestionnairePreviewStatus {
  final String assessmentId;
  final String? m2AssessmentId, confirmationId;
  final int? revision;
  final String reason;
  const QuestionnairePreviewStatus(
    this.assessmentId,
    this.m2AssessmentId,
    this.confirmationId,
    this.revision,
    this.reason,
  );

  static QuestionnairePreviewStatus parse(
    Map<String, dynamic> json,
    String assessmentId,
  ) {
    if (json['contract_version'] != 'sitewise-questionnaire-preview/1' ||
        json['marketplace_assessment_id'] != assessmentId ||
        json['status'] != 'UNAVAILABLE' ||
        json['reason'] is! String ||
        json['question_items'] is! List ||
        (json['question_items'] as List).isNotEmpty ||
        json['fielding_authorized'] != false ||
        json['publication_authorized'] != false ||
        (json['m2_assessment_id'] != null &&
            json['m2_assessment_id'] is! String) ||
        (json['confirmation_id'] != null &&
            json['confirmation_id'] is! String) ||
        (json['assessment_revision'] != null &&
            json['assessment_revision'] is! int)) {
      throw const FormatException('Unrecognized questionnaire preview source.');
    }
    return QuestionnairePreviewStatus(
      assessmentId,
      json['m2_assessment_id'] as String?,
      json['confirmation_id'] as String?,
      json['assessment_revision'] as int?,
      json['reason'] as String,
    );
  }
}

final class AssessmentApi {
  const AssessmentApi();

  Future<ApiResult<QuestionnairePreviewStatus>> questionnairePreview(
    String assessmentId,
  ) => _call(
    '/api/v1/assessments/$assessmentId/questionnaire-preview',
    parse: (json) => QuestionnairePreviewStatus.parse(json, assessmentId),
  );

  /// A point-in-time, owner-scoped readiness check, independent of legacy
  /// marketplace timestamps. Errors must not be interpreted as permission.
  Future<ApiResult<Map<String, dynamic>>> workflowReadiness(
    String assessmentId,
  ) => _call(
    '/api/v1/assessments/$assessmentId/workflow-readiness',
    parse: (json) => parseWorkflowReadiness(json, assessmentId),
  );

  /// Whether the server has declared that Stage 3-5 completion enforcement is
  /// suspended (CP-TEMP-02).
  ///
  /// The server makes the same decision twice in one payload: as a policy
  /// report (`interim_testing.completion_enforced`) and as a per-stage echo
  /// (`stage_3.enforcement`). Both are read, and *both* must agree, because a
  /// payload carrying only one of them is not a shape this server emits. Trusting
  /// a single carrier would let a partially-formed response widen navigation.
  static bool _declaresDeferredEnforcement(Map<String, dynamic> json) {
    final interim = json['interim_testing'];
    final third = json['stage_3'];
    final byPolicy =
        interim is Map && interim['completion_enforced'] == false;
    final byStage = third is Map && third['enforcement'] == 'DEFERRED';
    return byPolicy && byStage;
  }

  /// Validates the versioned readiness payload.
  ///
  /// Navigation is the server's decision and is never re-derived here: the
  /// stage panels read `enterable` directly. What this parser still enforces is
  /// that the payload is *internally consistent*. A stage may be enterable with
  /// its prerequisites unmet only while completion enforcement is deferred, and
  /// only when the payload says so explicitly -- otherwise an enterable stage
  /// over an incomplete prerequisite is a malformed response, not a permission.
  static Map<String, dynamic> parseWorkflowReadiness(
    Map<String, dynamic> json,
    String assessmentId,
  ) {
    final first = json['stage_1'];
    final second = json['stage_2'];
    final third = json['stage_3'];
    final contractVersion = json['contract_version'];
    final supportedContract =
        contractVersion == 'sitewise-assessment-workflow/3' ||
        contractVersion == 'sitewise-assessment-workflow/4';
    if (!supportedContract ||
        json['assessment_id'] != assessmentId ||
        first is! Map ||
        second is! Map ||
        third is! Map ||
        first['complete'] is! bool ||
        second['complete'] is! bool ||
        third['enterable'] is! bool) {
      throw const FormatException(
        'Unrecognized assessment readiness response.',
      );
    }
    final enterable = third['enterable'] == true;
    final prerequisitesMet =
        first['complete'] == true && second['complete'] == true;
    if (enterable && !prerequisitesMet && !_declaresDeferredEnforcement(json)) {
      throw const FormatException(
        'Unrecognized assessment readiness response.',
      );
    }
    return json;
  }

  /// Opens the workspace for [propertyId]. The backend resumes the existing
  /// record when one is present (`created: false`), which is what makes the
  /// four entry points resume instead of duplicate.
  Future<ApiResult<({AssessmentRecord assessment, bool created})>> start(
    String propertyId,
  ) => _call(
    '/api/v1/assessments/',
    method: 'POST',
    body: {'property_id': propertyId},
    parse: (json) {
      final assessment = (json['assessment'] as Map).cast<String, dynamic>();
      return (
        assessment: AssessmentRecord.fromJson(assessment),
        created: json['created'] == true,
      );
    },
  );

  /// Re-reads the persisted record without creating one. Returns a null value
  /// (not a failure) when the entrepreneur has no assessment for the property.
  Future<ApiResult<AssessmentRecord?>> byProperty(String propertyId) => _call(
    '/api/v1/assessments/by-property/$propertyId',
    parse: (json) {
      final assessment = (json['assessment'] as Map?)?.cast<String, dynamic>();
      return assessment == null ? null : AssessmentRecord.fromJson(assessment);
    },
  );

  /// One owned assessment by its own id.
  ///
  /// Needed by the standalone report route, which is addressed by
  /// `?assessment=` and therefore cannot resolve the record through
  /// [byProperty] (a property may have no record, or several). The server
  /// answers `{"assessment": {...}}` and refuses another owner's id with 404,
  /// so the report can never be assembled from a record the caller does not
  /// own. A failure here is a failure, not a null: there is no "no such
  /// assessment" empty state on this route.
  Future<ApiResult<AssessmentRecord>> byId(String assessmentId) => _call(
    '/api/v1/assessments/$assessmentId',
    parse: parseAssessmentEnvelope,
  );

  /// The most recently updated assessment, for the dashboard's compact
  /// "Current Assessment" section. Null is the honest empty state.
  Future<ApiResult<AssessmentRecord?>> current() => _call(
    '/api/v1/assessments/me/current',
    parse: (json) {
      final assessment = (json['assessment'] as Map?)?.cast<String, dynamic>();
      return assessment == null ? null : AssessmentRecord.fromJson(assessment);
    },
  );

  Future<ApiResult<AssessmentHistory>> history({
    int limit = 50,
    int offset = 0,
  }) => _call(
    '/api/v1/assessments/me?limit=$limit&offset=$offset',
    parse: AssessmentHistory.fromJson,
  );

  /// Evidence-based progress for the same page, read after the list is shown.
  ///
  /// The initial `/me` read no longer waits for M2, CQ publication or the
  /// model capability probe. This endpoint carries exactly those deferred
  /// fields in the same row shape, so the page can merge by `assessment_id`
  /// without replacing the mounted cards or introducing a second list.
  Future<ApiResult<AssessmentHistory>> historyProgress({
    int limit = 50,
    int offset = 0,
  }) => _call(
    '/api/v1/assessments/me/progress?limit=$limit&offset=$offset',
    parse: AssessmentHistory.fromJson,
  );

  /// Parses the `{"assessment": {...}}` envelope the write endpoints answer
  /// with. DEF-01: saveRequirements()/completeStage() previously fed this
  /// wrapper straight into [AssessmentRecord.fromJson]; every non-nullable
  /// String cast then read null, the UI reported a false save failure after
  /// the server had already persisted, and the chained stage completion never
  /// ran. Kept as one visible helper so the envelope contract is testable.
  static AssessmentRecord parseAssessmentEnvelope(Map<String, dynamic> json) =>
      AssessmentRecord.fromJson(
        (json['assessment'] as Map).cast<String, dynamic>(),
      );

  /// Persists the Stage-2 business-requirements answers.
  ///
  /// `PATCH /api/v1/assessments/{id}` accepts `requirements` (and optionally
  /// `complete_stage` in the same round trip). The server re-validates the
  /// payload with `validate_requirements()` and returns 422 listing every
  /// field problem, so the caller must surface the failure instead of
  /// treating the answers as saved.
  ///
  /// This is required before Stage 2 can complete: the backend refuses
  /// `complete_stage='business_requirements'` with 409 `requirements_missing`
  /// when no requirements row has been stored.
  Future<ApiResult<AssessmentRecord>> saveRequirements(
    String assessmentId,
    Map<String, dynamic> requirements,
  ) => _call(
    '/api/v1/assessments/$assessmentId',
    method: 'PATCH',
    body: {'requirements': requirements},
    // The PATCH handler wraps the record: {"assessment": {...}} — the same
    // envelope start()/byProperty() unwrap. Parsing the wrapper directly
    // fails every non-nullable String cast and falsely reports a save
    // failure after the server has already persisted the row.
    parse: AssessmentApi.parseAssessmentEnvelope,
  );

  /// Marks a stage complete. The server refuses with 409 when the stage's own
  /// precondition is not met (evidence missing, model artifact absent, a prior
  /// stage incomplete), so the client cannot fake progress.
  Future<ApiResult<AssessmentRecord>> completeStage(
    String assessmentId,
    String stageKey,
  ) => _call(
    '/api/v1/assessments/$assessmentId',
    method: 'PATCH',
    body: {'complete_stage': stageKey},
    parse: AssessmentApi.parseAssessmentEnvelope,
  );

  /// Permanently deletes the caller's own assessment record. Ownership is
  /// enforced server-side (404 unknown, 403 foreign); a 204 with no body is
  /// the success answer.
  Future<ApiResult<void>> deleteAssessment(String assessmentId) =>
      _callVoid('/api/v1/assessments/$assessmentId');

  /// Stage 3's evidence read. `available: false` is a successful call — it
  /// means the analysis pipeline has no row, not that the request failed.
  Future<ApiResult<EvidencePayload>> evidence(String propertyId) => _call(
    '/api/v1/catalog/properties/$propertyId/evidence',
    parse: EvidencePayload.fromJson,
  );

  Future<ApiResult<CommercialProperty>> property(String propertyId) => _call(
    '/api/v1/catalog/properties/$propertyId',
    parse: ApiPropertyRepository.fromJson,
  );

  /// Reads the persisted validated SHAP explanation for an assessment. A null
  /// value (not a failure) means Stage 4 has not produced one yet. This never
  /// calls the POST, so loading the Full Analysis page neither computes SHAP
  /// nor confirms a stage.
  Future<ApiResult<ResearchExplanation?>> explanation(String assessmentId) =>
      _call(
        '/api/v1/assessments/$assessmentId/explanation',
        parse: (json) {
          final payload = (json['explanation'] as Map?)
              ?.cast<String, dynamic>();
          return payload == null ? null : ResearchExplanation.fromJson(payload);
        },
      );

  /// The read-only business-target evaluation for an assessment, taken from the
  /// report's deterministic `requirement_matching` section. The report endpoint
  /// assembles without advancing any stage, so this is safe on page load.
  Future<ApiResult<BusinessTargetEvaluation>> targetMatching(
    String assessmentId,
  ) => _call(
    '/api/v1/assessments/$assessmentId/report',
    parse: (json) => BusinessTargetEvaluation.fromJson(
      (json['requirement_matching'] as Map?)?.cast<String, dynamic>() ??
          const {},
    ),
  );

  /// The whole five-stage report document for an assessment.
  ///
  /// The same endpoint [targetMatching] reads, decoded in full instead of one
  /// section. It assembles from stored data and never advances a stage or runs
  /// SHAP, so the report step can load it on open. Sections the backend cannot
  /// back are returned unavailable with a reason — the page shows that reason
  /// rather than a zero.
  Future<ApiResult<AssessmentReportPayload>> report(String assessmentId) =>
      _call(
        '/api/v1/assessments/$assessmentId/report',
        parse: AssessmentReportPayload.fromJson,
      );

  /// The frozen EE-01 measurement for one snapshot.
  ///
  /// DD-RT-03: the report can describe a measurement association, but the
  /// numbers live behind this endpoint and its admission gate. The identifiers
  /// are the ones the server resolved and published in the report's
  /// `measurement` section — never a campaign or snapshot guessed here, which
  /// is why the convenience overload below takes the section itself.
  ///
  /// Failure codes this must survive, each surfacing as [AssessmentFailure]
  /// rather than as a fabricated snapshot:
  ///
  /// * `401` — the session is not authenticated; nothing is retried.
  /// * `403 SYNTHETIC_DATA_NOT_REPORTABLE` — evidence exists and may not be
  ///   disclosed. This is the *expected* answer today, not an error to hide.
  /// * `403 EE01_RESTRICTED_ROLE_REQUIRED` / `503` — the measurement principal
  ///   is not the one the engine demands.
  /// * `404 EE01_SNAPSHOT_NOT_FOUND` — the snapshot is not this assessment's.
  /// * `409` — the snapshot or readback contract moved under us.
  /// * `503 EE01_SNAPSHOT_INTEGRITY_INVALID` — the stored bytes no longer
  ///   reproduce their hashes. Never rendered as a zero.
  Future<ApiResult<MeasurementSnapshot>> measurementSnapshot({
    required String m2AssessmentId,
    required String campaignId,
    required String snapshotId,
  }) => _call(
    '/api/v1/cq/assessments/${Uri.encodeComponent(m2AssessmentId)}'
    '/campaigns/${Uri.encodeComponent(campaignId)}'
    '/measurements/${Uri.encodeComponent(snapshotId)}',
    parse: (json) {
      final snapshot = MeasurementSnapshot.tryParse(json);
      if (snapshot == null) {
        throw const FormatException('Unrecognized measurement response.');
      }
      return snapshot;
    },
  );

  /// Reads the measurement the report already named, if the server permits it.
  ///
  /// Returns `null` — without issuing a request — when the section says the
  /// detail is not readable. That is the current state: admission is held, so
  /// no measurement value may be fetched for the report at all, and the section
  /// renders the association instead.
  Future<ApiResult<MeasurementSnapshot>?> measurementFor(
    ReportMeasurement measurement,
  ) {
    if (!measurement.detailReadable) return Future.value(null);
    final identity = measurement.identity;
    final snapshotId = identity?.snapshotId;
    if (identity == null || snapshotId == null || snapshotId.isEmpty) {
      return Future.value(null);
    }
    return measurementSnapshot(
      m2AssessmentId: identity.m2AssessmentId,
      campaignId: identity.campaignId,
      snapshotId: snapshotId,
    );
  }

  /// Synthetic chart preview for every measured slot of one campaign.
  ///
  /// Developer diagnostic only. The server enforces three controls before it
  /// answers — the module switch, the per-run developer grant, and the frozen
  /// instrument gate — so this call is not an authorization of its own and a
  /// 403/503 here is the correct outcome for a caller without a grant. The
  /// response is marked `synthetic`/`reportable: false`, and nothing it carries
  /// can enter the ordinary report.
  Future<ApiResult<ChartPreviewBundle>> chartPreviews({
    required String m2AssessmentId,
    required String campaignId,
  }) => _call(
    '/api/v1/cq/assessments/${Uri.encodeComponent(m2AssessmentId)}'
    '/campaigns/${Uri.encodeComponent(campaignId)}/chart-previews',
    parse: (json) {
      final bundle = ChartPreviewBundle.tryParse(json);
      if (bundle == null) {
        throw const FormatException('Unrecognized chart preview response.');
      }
      return bundle;
    },
  );

  /// Every fixed question (Q01–Q13) with its own measurement state.
  ///
  /// The report's questionnaire section is a fixed structure, so this answers
  /// thirteen rows in instrument order whether or not anything was measured —
  /// a question that was never fielded is a row saying so, not a missing row.
  ///
  /// Two disclosure levels are separated by the server, not by this client: the
  /// inventory (wording, response kind, gate, assigned sections) is read through
  /// the ordinary service and names no count, while a drawable spec is converted
  /// only when the server's synthetic-preview switch is on. With the switch off
  /// this call can never produce a chart, and every row's admission stays `HELD`.
  ///
  /// A payload describing a different assessment is refused by the parser rather
  /// than relabelled, because section 05 attributes a cohort and a hold to the
  /// assessment above it.
  Future<ApiResult<QuestionCharts>> questionCharts(
    String assessmentId,
  ) => _call(
    '/api/v1/assessments/${Uri.encodeComponent(assessmentId)}/question-charts',
    parse: (json) {
      final charts = QuestionCharts.tryParse(json, assessmentId: assessmentId);
      if (charts == null) {
        throw const FormatException('Unrecognized question chart register.');
      }
      return charts;
    },
  );

  Future<ApiResult<Map<String,dynamic>>> objectiveExplanationPreview(String assessmentId) => _call(
    '/api/v1/assessments/${Uri.encodeComponent(assessmentId)}/objective-explanations/preview',
    parse: (json) => json,
  );

  /// RP-13: the confirmed business description bound to this assessment.
  ///
  /// Read-only and additive. The backend answers with an explicit state when
  /// there is nothing confirmed (or when the M2 stage is switched off), so a
  /// failure here is a real failure and is never treated as "no description" —
  /// the report would otherwise quietly lose a section it should have shown.
  Future<ApiResult<BusinessDescription>> businessDescription(
    String assessmentId,
  ) => _call(
    '/api/v1/assessments/$assessmentId/business-description',
    parse: BusinessDescription.fromJson,
  );

  /// The server-composed nine-section document for this assessment.
  ///
  /// Separate from [report] because it answers a different question: which
  /// sections exist for this record, in what state, from which sources. The
  /// server composes it from the same report body the view renders, so the
  /// coverage the page shows cannot disagree with the page itself.
  ///
  /// A failure here is not fatal — the view falls back to its own section
  /// list — but it is never treated as "no composition", because a section
  /// that silently loses its state is exactly the defect this replaced.
  Future<ApiResult<ReportComposition>> reportComposition(
    String assessmentId,
  ) => _call(
    '/api/v1/assessments/${Uri.encodeComponent(assessmentId)}/report-composition',
    parse: (json) {
      final composition = ReportComposition.tryParse(json);
      if (composition == null) {
        throw const FormatException('Unrecognized report composition.');
      }
      return composition;
    },
  );

  /// Whether the EE-01 explanation module will produce explanations at all.
  ///
  /// A module-level answer, not a per-item one. The endpoint is mounted
  /// unconditionally so the hold is discoverable (a 503 explains itself) rather
  /// than silently absent behind a flag, and it carries no measurement.
  Future<ApiResult<Map<String, dynamic>>> explanationAvailability() =>
      _call('/api/v1/cq/explanations/availability', parse: (json) => json);

  /// Server-resolved campaign → release → EE-01 snapshot chain for an
  /// assessment. The client never supplies these IDs; the backend derives and
  /// authorises them from the authenticated owner's records.
  Future<ApiResult<Map<String, dynamic>>> explanationBinding(
    String assessmentId,
  ) => _call(
    '/api/v1/cq/assessments/${Uri.encodeComponent(assessmentId)}/explanations/binding',
    parse: (json) => json,
  );

  /// Authenticated, store-backed read of one question's explanation result.
  Future<ApiResult<Map<String, dynamic>>> explanationReadback({
    required String assessmentId,
    required String campaignId,
    required String snapshotId,
    required String questionId,
    required String contextHash,
  }) => _call(
    '/api/v1/cq/assessments/${Uri.encodeComponent(assessmentId)}'
    '/campaigns/${Uri.encodeComponent(campaignId)}'
    '/measurements/${Uri.encodeComponent(snapshotId)}'
    '/explanations/${Uri.encodeComponent(questionId)}'
    '?context_hash=${Uri.encodeComponent(contextHash)}',
    parse: (json) => json,
  );

  /// The catalogue's real `property_type` vocabulary.
  ///
  /// The recommendation preferences form offers only these values, so the
  /// eligibility filter can never be set to a type that matches no listing.
  /// Read from the data rather than hardcoded in the UI.
  Future<ApiResult<List<String>>> propertyTypes() => _call(
    '/api/v1/catalog/property-types',
    parse: (json) => [
      for (final row in (json['data'] as List? ?? const []))
        (row as Map)['value'] as String,
    ],
  );

  /// The entrepreneur's stored recommendation criteria.
  ///
  /// `saved: false` with a null payload is a successful read, not a failure: it
  /// means nothing has been stored yet, so the form shows its own defaults
  /// rather than criteria the server invented.
  Future<ApiResult<StoredPreferences>> preferences() =>
      _call('/api/v1/preferences/me', parse: StoredPreferences.fromJson);

  /// Merges [changes] over the stored criteria and persists the result.
  ///
  /// The response is the normalised payload the server actually wrote, so a
  /// success notice is only ever shown against persisted values. A 422 carries
  /// every validation problem in one message and writes nothing.
  Future<ApiResult<StoredPreferences>> savePreferences(
    Map<String, dynamic> changes,
  ) => _call(
    '/api/v1/preferences/me',
    method: 'PATCH',
    body: {'preferences': changes},
    parse: StoredPreferences.fromJson,
  );

  /// The signed-in account's saved catalogue properties.
  ///
  /// `unresolved` reports saved ids the catalogue no longer contains
  /// (delisted by a later import) so the caller can exclude them from the
  /// shortlist rather than render dead entries.
  Future<ApiResult<SavedProperties>> savedProperties() =>
      _call('/api/v1/saved-properties/me', parse: SavedProperties.fromJson);

  /// Saves one catalogue property to the account. Idempotent server-side:
  /// saving an already-saved id returns the existing row instead of a
  /// duplicate.
  Future<ApiResult<SavedPropertyRow>> saveProperty(String propertyRef) => _call(
    '/api/v1/saved-properties/',
    method: 'POST',
    body: {'property_ref': propertyRef},
    parse: SavedPropertyRow.fromJson,
  );

  /// Removes one catalogue property from the account's saved list.
  Future<ApiResult<void>> unsaveProperty(String propertyRef) => _callVoid(
    '/api/v1/saved-properties/me/${Uri.encodeComponent(propertyRef)}',
  );

  /// Like [_call] for endpoints that answer 204 with no body (DELETE).
  static Future<ApiResult<void>> _callVoid(
    String path, {
    String method = 'DELETE',
  }) async {
    final response = await WebAuth.requestDetailed(path, method: method);
    if (response['ok'] != true) {
      return ApiResult<void>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The data service could not complete this request.',
        ),
      );
    }
    return const ApiResult<void>.success(null);
  }

  static Future<ApiResult<T>> _call<T>(
    String path, {
    required T Function(Map<String, dynamic>) parse,
    String method = 'GET',
    Map<String, dynamic>? body,
  }) async {
    final response = await WebAuth.requestDetailed(
      path,
      method: method,
      body: body,
    );
    if (response['ok'] != true) {
      return ApiResult<T>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The data service could not complete this request.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<T>.error(
        const AssessmentFailure(
          code: 'unexpected_response',
          message: 'The server returned a response this page cannot read.',
        ),
      );
    }
    try {
      return ApiResult<T>.success(parse(payload));
    } on Object {
      // A malformed payload is reported, not papered over: showing zeros here
      // would be exactly the fabrication the workspace must avoid.
      return ApiResult<T>.error(
        AssessmentFailure(
          code: 'unexpected_response',
          message: 'The server response could not be read.',
        ),
      );
    }
  }
}
