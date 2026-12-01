/// The server-composed report: which sections exist and what state each is in.
///
/// Before this model existed the view decided section availability itself, from
/// three separate responses. That made the rendered page the only place the
/// composition existed, so an export or an audit read could not obtain the same
/// answer, and the A10 section contract was never consulted.
///
/// The payload is deliberately small: it carries states, reason codes and
/// source identities. It carries a count only when a slot's own admission
/// decision is `ADMITTED` — `countsDisclosed` is computed by the server, not
/// assumed here, and it is false for every response in this deployment.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/decision_register.dart';

/// The availability vocabulary, mirrored from `services/report_composition.py`.
///
/// Kept as strings rather than an enum so an unknown state from a newer server
/// degrades to "unrecognised" instead of failing to parse the document.
class SectionAvailability {
  static const available = 'AVAILABLE';
  static const administrative = 'ADMINISTRATIVE';
  static const partial = 'PARTIAL';
  static const pending = 'PENDING_MEASUREMENT';
  static const unavailable = 'UNAVAILABLE';
  static const withheld = 'WITHHELD';
  static const notApplicable = 'NOT_APPLICABLE';
}

/// One traceable claim: what it rests on and whether it may be shown.
class ComposedEvidence {
  const ComposedEvidence({
    required this.claimId,
    required this.sourceType,
    required this.evidenceStatus,
    required this.admissionStatus,
    required this.sourceRef,
    required this.limitations,
    this.questionId,
    this.snapshotId,
  });

  final String claimId;
  final String sourceType;
  final String evidenceStatus;
  final String admissionStatus;
  final Map<String, dynamic> sourceRef;
  final List<String> limitations;
  final String? questionId;
  final String? snapshotId;

  static ComposedEvidence fromJson(Map<String, dynamic> json) => ComposedEvidence(
    claimId: '${json['claim_id'] ?? ''}',
    sourceType: '${json['source_type'] ?? ''}',
    evidenceStatus: '${json['evidence_status'] ?? ''}',
    admissionStatus: '${json['admission_status'] ?? ''}',
    sourceRef: Map<String, dynamic>.from(
      (json['source_ref'] as Map?) ?? const <String, dynamic>{},
    ),
    limitations: [
      for (final value in (json['limitations'] as List?) ?? const <dynamic>[])
        '$value',
    ],
    questionId: json['question_id'] as String?,
    snapshotId: json['measurement_snapshot_id'] as String?,
  );
}

/// One additional-research item (Section B). `admissionStage` is the stage the
/// item actually reached: a candidate *submitted for review* is not an admitted
/// research question, and an abstained candidate is not a question at all.
class AdditionalResearchItem {
  const AdditionalResearchItem({
    required this.candidateId,
    required this.stem,
    required this.measurementState,
    required this.reviewDecision,
    required this.options,
    required this.ownerIntendedOptions,
    required this.limitations,
    this.objectiveId,
    this.measurementLevel,
    this.denominator,
    this.admissionStage,
  });

  final String candidateId;
  final String stem;
  final String measurementState;
  final String? reviewDecision;
  final List<String> options;
  final List<String> ownerIntendedOptions;
  final List<String> limitations;
  final String? objectiveId;
  final String? measurementLevel;
  final String? denominator;
  final String? admissionStage;

  /// True only when a measurement for this item is admitted.
  bool get isMeasured => measurementState == 'MEASURED';

  static AdditionalResearchItem fromJson(Map<String, dynamic> json) {
    final options = <String>[];
    for (final option in (json['options'] as List?) ?? const <dynamic>[]) {
      if (option is Map) {
        options.add('${option['label'] ?? option['code'] ?? ''}');
      } else {
        options.add('$option');
      }
    }
    return AdditionalResearchItem(
      candidateId: '${json['candidate_id'] ?? ''}',
      stem: '${json['stem'] ?? ''}',
      measurementState: '${json['measurement_state'] ?? 'UNMEASURED'}',
      reviewDecision: json['review_decision'] as String?,
      options: options,
      ownerIntendedOptions: [
        for (final value
            in (json['owner_intended_options'] as List?) ?? const <dynamic>[])
          '$value',
      ],
      limitations: [
        for (final value in (json['limitations'] as List?) ?? const <dynamic>[])
          '$value',
      ],
      objectiveId: json['objective_id'] as String?,
      measurementLevel: json['measurement_level'] as String?,
      denominator: json['denominator'] as String?,
      admissionStage: json['admission_stage'] as String?,
    );
  }
}

/// One report section as the server composes it.
class ComposedSection {
  const ComposedSection({
    required this.index,
    required this.domId,
    required this.title,
    required this.purpose,
    required this.availability,
    required this.reasonCode,
    required this.detail,
    required this.evidence,
    required this.items,
    required this.a10States,
    this.measurementState,
    this.chartStatus,
    this.chartReason,
    this.findingState,
    this.coverage,
    this.additionalCounts,
    this.admittedSlots,
    this.withheldSlots,
    this.decisionRegister,
  });

  final String index;
  final String domId;
  final String title;
  final String purpose;
  final String availability;
  final String reasonCode;
  final String detail;
  final List<ComposedEvidence> evidence;
  final List<AdditionalResearchItem> items;
  final List<Map<String, dynamic>> a10States;
  final String? measurementState;
  final String? chartStatus;
  final String? chartReason;

  /// Section 03's finding state. `null` outside section 03.
  final String? findingState;

  /// Section 08's own tally of the nine sections.
  final Map<String, dynamic>? coverage;

  /// Section 06's per-stage counts.
  final Map<String, dynamic>? additionalCounts;

  final int? admittedSlots;
  final int? withheldSlots;

  /// Section 04's decision register, read from the M2 decision chain.
  ///
  /// `null` outside section 04, and `null` for a section composed before the
  /// register contract existed. The view keeps its older presentation in that
  /// case instead of claiming to have read a register it never received.
  final DecisionRegister? decisionRegister;

  /// True when the section carries evidence the reader may see.
  bool get hasEvidence =>
      availability == SectionAvailability.available ||
      availability == SectionAvailability.partial;

  /// True when evidence exists and the report is not authorized to show it.
  bool get isWithheld => availability == SectionAvailability.withheld;

  static ComposedSection fromJson(Map<String, dynamic> json) {
    final chart = json['chart'] as Map?;
    return ComposedSection(
      index: '${json['index'] ?? ''}',
      domId: '${json['dom_id'] ?? ''}',
      title: '${json['title'] ?? ''}',
      purpose: '${json['purpose'] ?? ''}',
      availability: '${json['availability'] ?? SectionAvailability.unavailable}',
      reasonCode: '${json['reason_code'] ?? ''}',
      detail: '${json['detail'] ?? ''}',
      evidence: [
        for (final entry in (json['evidence'] as List?) ?? const <dynamic>[])
          if (entry is Map)
            ComposedEvidence.fromJson(Map<String, dynamic>.from(entry)),
      ],
      items: [
        for (final entry in (json['items'] as List?) ?? const <dynamic>[])
          if (entry is Map)
            AdditionalResearchItem.fromJson(Map<String, dynamic>.from(entry)),
      ],
      a10States: [
        for (final entry in (json['a10'] as List?) ?? const <dynamic>[])
          if (entry is Map) Map<String, dynamic>.from(entry),
      ],
      measurementState: json['measurement_state'] as String?,
      chartStatus: chart == null ? null : '${chart['status'] ?? ''}',
      chartReason: chart == null ? null : chart['reason'] as String?,
      findingState: json['finding_state'] as String?,
      coverage: json['coverage'] is Map
          ? Map<String, dynamic>.from(json['coverage'] as Map)
          : null,
      additionalCounts: json['additional_counts'] is Map
          ? Map<String, dynamic>.from(json['additional_counts'] as Map)
          : null,
      admittedSlots: (json['admitted_slots'] as num?)?.toInt(),
      withheldSlots: (json['withheld_slots'] as num?)?.toInt(),
      decisionRegister: DecisionRegister.fromSectionJson(
        json['decision_register'] is Map
            ? Map<String, dynamic>.from(json['decision_register'] as Map)
            : null,
        (json['items'] as List?) ?? const <dynamic>[],
      ),
    );
  }
}

/// What authority this document carries — read from the backend, never decided
/// here.
///
/// The report is rebuilt on every read and is *always* a composition of current
/// states. That makes it look finished while carrying no scientific authority
/// at all, which is precisely the misreading this type exists to prevent: an
/// entrepreneur who sees nine polished sections must be able to tell, without
/// scrolling to section 08, that no measurement has been admitted.
///
/// Two backend facts answer the question and they are not interchangeable:
///
///   * `admission.report_release_authorized` — the report-composition
///     authority on whether the *document* may be released;
///   * `report_access.release_authorized` — the assessment payload's own copy.
///
/// Neither is inferred from a rendered page, a persisted snapshot or a
/// successful composition. When they disagree the answer is [contradictory] and
/// the document is treated as a draft, because a release claim that the backend
/// cannot make consistently is not a release claim.
enum ReportAuthorityState {
  /// The report subject was never selected, so there is nothing to compose.
  unavailable,

  /// Composed from current records. No measurement admitted, so the document
  /// reports states and sources only.
  draftWithheld,

  /// Composed from current records with some measurements individually
  /// admitted. The report as a whole is still not released.
  draftPartialDisclosure,

  /// Authorized for release by both backend authorities.
  released,

  /// The composition was not readable, so the admission facts are unknown.
  /// Treated as a draft: absence of evidence is not permission.
  unverified,

  /// The two backend authorities disagree. Treated as a draft.
  contradictory,
}

/// The authority a report carries, with the backend's own reason attached.
final class ReportAuthority {
  const ReportAuthority({
    required this.state,
    required this.label,
    required this.summary,
    required this.tone,
    this.reasonCode,
    this.disclosureScope,
    this.admittedSlots,
    this.technical = const <String, String>{},
  });

  final ReportAuthorityState state;

  /// The short pill: "Draft report", "Released report" …
  final String label;

  /// One sentence a non-technical reader can act on.
  final String summary;

  /// `neutral` | `warning` | `success` | `danger`
  final String tone;

  final String? reasonCode;
  final String? disclosureScope;
  final int? admittedSlots;

  /// Governing facts, for the expandable "how this status is decided" block.
  final Map<String, String> technical;

  bool get isReleased => state == ReportAuthorityState.released;

  /// True when the reader may not treat the document as a scientific finding.
  bool get isDraft => !isReleased;

  /// Derive the authority from the backend's facts.
  ///
  /// [pageAccessible] is `report_access.page_accessible`; [payloadReleaseAuthorized]
  /// is `report_access.release_authorized`; [composition] carries the
  /// composition's own `admission` block. A null [composition] means the
  /// admission contract could not be read at all.
  static ReportAuthority derive({
    required bool pageAccessible,
    required bool payloadReleaseAuthorized,
    ReportComposition? composition,
  }) {
    if (!pageAccessible) {
      return const ReportAuthority(
        state: ReportAuthorityState.unavailable,
        label: 'Report unavailable',
        summary:
            'This assessment has no report subject yet, so no report can be '
            'composed for it.',
        tone: 'warning',
        technical: {'page_accessible': 'false'},
      );
    }

    if (composition == null) {
      return const ReportAuthority(
        state: ReportAuthorityState.unverified,
        label: 'Draft report · status unverified',
        summary:
            'The report was composed, but its admission state could not be '
            'read. Treat everything here as a draft, not as a released finding.',
        tone: 'warning',
        technical: {'composition': 'not readable'},
      );
    }

    final admission = composition.admission;
    final compositionRelease = admission['report_release_authorized'] == true;
    final scope = admission['disclosure_scope']?.toString();
    final reasonCode = admission['reason_code']?.toString();
    final admittedSlots = (admission['admitted_measurement_slots'] as num?)
        ?.toInt();

    final technical = <String, String>{
      'report_composition.report_release_authorized': '$compositionRelease',
      'report_access.release_authorized': '$payloadReleaseAuthorized',
      if (scope != null && scope.isNotEmpty) 'disclosure_scope': scope,
      if (reasonCode != null && reasonCode.isNotEmpty) 'reason_code': reasonCode,
      if (admittedSlots != null)
        'admitted_measurement_slots': '$admittedSlots',
      'contract_version': composition.contractVersion,
    };

    // A release claim both authorities must make. One of them alone is not a
    // release; disagreement is reported rather than resolved in the reader's
    // favour.
    if (compositionRelease != payloadReleaseAuthorized) {
      return ReportAuthority(
        state: ReportAuthorityState.contradictory,
        label: 'Draft report · status contradictory',
        summary:
            'The report authorities disagree about whether this document is '
            'released. It is shown as a draft until that is resolved.',
        tone: 'danger',
        reasonCode: reasonCode,
        disclosureScope: scope,
        admittedSlots: admittedSlots,
        technical: technical,
      );
    }

    if (compositionRelease) {
      return ReportAuthority(
        state: ReportAuthorityState.released,
        label: 'Released report',
        summary:
            'Both report authorities authorize release of this document under '
            'the research-admission rules.',
        tone: 'success',
        reasonCode: reasonCode,
        disclosureScope: scope,
        admittedSlots: admittedSlots,
        technical: technical,
      );
    }

    if (composition.countsDisclosed) {
      return ReportAuthority(
        state: ReportAuthorityState.draftPartialDisclosure,
        label: 'Draft report · partial disclosure',
        summary:
            '${admittedSlots ?? 0} measurement'
            '${(admittedSlots ?? 0) == 1 ? '' : 's'} admitted for disclosure. '
            'The report as a whole is not released, so this is not a published '
            'finding.',
        tone: 'neutral',
        reasonCode: reasonCode,
        disclosureScope: scope,
        admittedSlots: admittedSlots,
        technical: technical,
      );
    }

    return ReportAuthority(
      state: ReportAuthorityState.draftWithheld,
      label: 'Draft report · evidence withheld',
      summary:
          'No measurement is admitted for this assessment, so this document '
          'reports states and sources only. It does not publish a finding.',
      tone: 'neutral',
      reasonCode: reasonCode,
      disclosureScope: scope,
      admittedSlots: admittedSlots,
      technical: technical,
    );
  }
}

/// The whole composed document.
class ReportComposition {
  const ReportComposition({
    required this.contractVersion,
    required this.sections,
    required this.instrument,
    required this.admission,
    required this.countsDisclosed,
    required this.counts,
    required this.revisions,
    this.assessmentRevision,
    this.reportPayload,
  });

  final String contractVersion;
  final List<ComposedSection> sections;
  final Map<String, dynamic> instrument;
  final Map<String, dynamic> admission;
  final bool countsDisclosed;

  /// How many of the nine sections are in each state. The server counts all
  /// nine, including the coverage section itself.
  final Map<String, dynamic> counts;

  /// Every revision-like number in the document, named for what it is. In
  /// particular `marketplace_requirements_form_version` is a form-schema
  /// generation marker, not a revision counter.
  final Map<String, dynamic> revisions;

  final int? assessmentRevision;

  /// The report body the composition describes, when the server embedded it.
  /// Present so one request answers both questions; `null` when it was not
  /// embedded, in which case the caller falls back to `/report`.
  final Map<String, dynamic>? reportPayload;

  ComposedSection? byIndex(String index) {
    for (final section in sections) {
      if (section.index == index) return section;
    }
    return null;
  }

  /// Never true while no admission adapter is adopted. Exposed so a renderer
  /// asks rather than assumes.
  bool get releaseAuthorized => admission['report_release_authorized'] == true;

  static ReportComposition? tryParse(dynamic json) {
    if (json is! Map) return null;
    final rawSections = json['sections'];
    if (rawSections is! List) return null;
    final sections = <ComposedSection>[];
    for (final entry in rawSections) {
      if (entry is! Map) return null;
      sections.add(ComposedSection.fromJson(Map<String, dynamic>.from(entry)));
    }
    if (sections.isEmpty) return null;
    return ReportComposition(
      contractVersion: '${json['contract_version'] ?? ''}',
      sections: sections,
      instrument: Map<String, dynamic>.from(
        (json['instrument'] as Map?) ?? const <String, dynamic>{},
      ),
      admission: Map<String, dynamic>.from(
        (json['admission'] as Map?) ?? const <String, dynamic>{},
      ),
      countsDisclosed: json['counts_disclosed'] == true,
      counts: Map<String, dynamic>.from(
        (json['counts'] as Map?) ?? const <String, dynamic>{},
      ),
      revisions: Map<String, dynamic>.from(
        (json['revisions'] as Map?) ?? const <String, dynamic>{},
      ),
      assessmentRevision: (json['assessment_revision'] as num?)?.toInt(),
      reportPayload: json['report'] is Map
          ? Map<String, dynamic>.from(json['report'] as Map)
          : null,
    );
  }
}
