/// The fixed-question chart register for the report's questionnaire section:
/// `question-charts/1`.
///
/// Why this is not [ChartPreviewBundle]
/// -----------------------------------
/// `chart-preview/1` answers "which measured slots can a developer inspect",
/// so it carries only the questions that were measured. That is the wrong shape
/// for a report section whose structure is fixed at thirteen items: a question
/// that was never measured has to appear as a row that says so, because a
/// section that silently shrank reads as "nothing to report here" rather than
/// "this was not measured".
///
/// So this contract always answers thirteen rows in instrument order, and each
/// row carries its own state. A row is one of:
///
/// * `MEASURED` — a validated spec is attached and may be drawn;
/// * `MEASURED_HELD` — evidence exists, disclosure is withheld; no counts;
/// * `NOT_MEASURED` — no frozen snapshot for this campaign;
/// * `NOT_CHARTABLE` — the frozen response type has no chart contract;
/// * `NOT_SHOWN` — routing never presented the question, so V is zero and the
///   absence is a routing fact, not a measured zero;
/// * `UNAVAILABLE_MISSING_APPROVED_STIMULUS` / `UNAUTHORIZED_CLAIM` — the
///   instrument gate blocks interpretation of any counts that exist;
/// * `CONTRACT_UNAVAILABLE` — the frozen item itself could not be read.
///
/// Nothing here is admitted. Every row's admission block is `HELD` with
/// `real_reportable: false`, and a row that gains a spec keeps that block, so a
/// chart drawn from it is a demonstration and never a finding.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/chart_spec.dart';

const questionChartsContract = 'question-charts/1';

/// The measurement state of one fixed question, as the backend decided it.
///
/// The client never derives this: a state is copied from the wire and an
/// unrecognised token becomes [unknown] rather than being guessed at, so a
/// backend that grows a new state cannot be silently mislabelled here.
enum QuestionChartState {
  measured('MEASURED'),
  measuredHeld('MEASURED_HELD'),
  notMeasured('NOT_MEASURED'),
  notChartable('NOT_CHARTABLE'),
  notShown('NOT_SHOWN'),
  withheldNotAuthorized('WITHHELD_NOT_AUTHORIZED'),
  unavailableMissingApprovedStimulus('UNAVAILABLE_MISSING_APPROVED_STIMULUS'),
  unauthorizedClaim('UNAUTHORIZED_CLAIM'),
  contractUnavailable('CONTRACT_UNAVAILABLE'),
  unknown('UNKNOWN');

  const QuestionChartState(this.wire);

  final String wire;

  /// A state that carries a drawable spec. Only [measured] does: every other
  /// state is a refusal to disclose, and drawing an axis for one of them would
  /// read as a measured zero.
  bool get isDrawn => this == QuestionChartState.measured;

  /// A state where a frozen measurement exists but may not be disclosed.
  bool get isHeldEvidence =>
      this == QuestionChartState.measuredHeld ||
      this == QuestionChartState.withheldNotAuthorized ||
      this == QuestionChartState.unavailableMissingApprovedStimulus ||
      this == QuestionChartState.unauthorizedClaim;

  /// A state where no evidence was ever collected for this campaign.
  bool get isNoEvidence =>
      this == QuestionChartState.notMeasured ||
      this == QuestionChartState.notShown ||
      this == QuestionChartState.contractUnavailable;

  static QuestionChartState fromWire(String? value) {
    for (final state in values) {
      if (state.wire == value) return state;
    }
    return QuestionChartState.unknown;
  }
}

/// The frozen snapshot a row's state was decided from.
class QuestionChartSnapshot {
  const QuestionChartSnapshot({
    required this.snapshotId,
    required this.cutoff,
    required this.questionVersion,
    required this.admissionState,
    required this.candidates,
    required this.selection,
  });

  final String? snapshotId;
  final String? cutoff;
  final String? questionVersion;
  final String? admissionState;

  /// How many frozen revisions of this slot the campaign holds. More than one
  /// means the shown evidence was *selected*, not unique.
  final int candidates;
  final String? selection;

  bool get isMultiRevision => candidates > 1;

  static QuestionChartSnapshot? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final candidates = raw['candidates'];
    return QuestionChartSnapshot(
      snapshotId: raw['snapshot_id']?.toString(),
      cutoff: raw['cutoff']?.toString(),
      questionVersion: raw['question_version']?.toString(),
      admissionState: raw['admission_state']?.toString(),
      candidates: candidates is num ? candidates.toInt() : 1,
      selection: raw['selection']?.toString(),
    );
  }
}

/// The EE-01 funnel for one question. `v` is the only denominator.
class QuestionChartDenominator {
  const QuestionChartDenominator({this.q, this.s, this.a, this.v});

  final int? q;
  final int? s;
  final int? a;
  final int? v;

  /// `V` when the backend sent it. Null is "the response did not say", which is
  /// rendered as such — never as zero.
  bool get hasDenominator => v != null;

  static QuestionChartDenominator? tryParse(Object? raw) {
    if (raw is! Map) return null;
    int? whole(Object? value) => value is num ? value.toInt() : null;
    return QuestionChartDenominator(
      q: whole(raw['q']),
      s: whole(raw['s']),
      a: whole(raw['a']),
      v: whole(raw['v']),
    );
  }
}

/// One fixed question and everything the report may say about it.
class QuestionChartRow {
  const QuestionChartRow({
    required this.questionId,
    required this.title,
    required this.constructId,
    required this.responseKind,
    required this.reportSections,
    required this.instrumentGate,
    required this.chartSupported,
    required this.researchObjective,
    required this.permittedClaim,
    required this.prohibitedInference,
    required this.coverageLimitation,
    required this.state,
    required this.reasonCode,
    required this.snapshot,
    required this.denominator,
    required this.spec,
    required this.specRefusalCode,
  });

  final String questionId;

  /// The frozen item's own stem. Empty when the contract carried none.
  final String title;
  final String constructId;

  /// The frozen response type token, e.g. `multi_select_with_exclusive_terminals`.
  final String responseKind;
  final List<String> reportSections;

  /// The instrument gate this item is frozen behind, or null when it has none.
  final String? instrumentGate;

  /// Whether the frozen response type has a chart contract at all.
  final bool chartSupported;

  /// The research objective the frozen instrument declares for this item.
  final String researchObjective;
  final String permittedClaim;
  final String prohibitedInference;
  final String coverageLimitation;

  final QuestionChartState state;

  /// The backend's machine-readable reason for [state].
  final String? reasonCode;

  final QuestionChartSnapshot? snapshot;
  final QuestionChartDenominator? denominator;

  /// A validated `chart-spec/1`, or null. Present only for [measured] rows.
  final ChartSpecModel? spec;

  /// Why a spec that the state said should exist failed to parse.
  final String? specRefusalCode;

  /// Whether this row may be drawn as a chart.
  ///
  /// Three conditions, all of which must hold: the backend said `MEASURED`, a
  /// spec arrived, and that spec parses. A spec whose render state withholds
  /// counts is still refused here — the state is the authority, and a
  /// `WITHHELD_NOT_AUTHORIZED` spec drawn under a `MEASURED` label would be the
  /// exact disclosure the admission block forbids.
  bool get isDrawable =>
      state.isDrawn && spec != null && spec!.renderState.disclosesCounts;

  /// True only when the row was measured but cannot be drawn, for any reason.
  bool get isMeasuredNotDrawn => state.isDrawn && !isDrawable;

  /// The one line a reader gets instead of a chart. Business language, not the
  /// wire enum — the code stays available in [reasonCode] for diagnostics.
  String get stateLine {
    switch (state) {
      case QuestionChartState.measured:
        if (isDrawable) return '';
        if (spec == null) {
          return 'Measured, but the chart could not be converted '
              '(${specRefusalCode ?? reasonCode ?? 'no reason returned'}).';
        }
        return 'Measured, but the chart withholds its counts.';
      case QuestionChartState.measuredHeld:
        return 'Measured and withheld: the responses exist and may not be '
            'disclosed, so no count or share is shown. This is not a zero.';
      case QuestionChartState.notMeasured:
        return 'Not measured: no frozen response snapshot exists for this '
            'question on this campaign.';
      case QuestionChartState.notShown:
        return 'Not shown: the routing rules never presented this question, so '
            'there is no distribution to draw. This is not a zero result.';
      case QuestionChartState.notChartable:
        return 'Not chartable: this response type has no chart contract, so no '
            'distribution can be drawn for it.';
      case QuestionChartState.withheldNotAuthorized:
        return 'Withheld: the frozen instrument does not authorise a claim '
            'from this item, so any counts that exist cannot be interpreted.';
      case QuestionChartState.unavailableMissingApprovedStimulus:
        return 'Unavailable: the frozen contract requires an approved stimulus '
            'that does not exist, so the counts cannot be interpreted.';
      case QuestionChartState.unauthorizedClaim:
        return 'Withheld: the claim this item would support is not authorised.';
      case QuestionChartState.contractUnavailable:
        return 'Contract unavailable: the frozen item could not be read, so '
            'nothing can be said about this question.';
      case QuestionChartState.unknown:
        return 'State not recognised by this build, so nothing is asserted '
            'about this question.';
    }
  }

  static QuestionChartRow? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final questionId = raw['question_id']?.toString();
    if (questionId == null || questionId.isEmpty) return null;

    ChartSpecModel? spec;
    String? refusal;
    final rawSpec = raw['spec'];
    if (rawSpec is Map) {
      try {
        spec = ChartSpecModel.fromJson(Map<String, dynamic>.from(rawSpec));
      } on Object catch (error) {
        // A spec that will not validate is not drawn and not repaired. The
        // refusal is recorded so the row can say why instead of showing an
        // empty axis.
        refusal = error is ChartSpecException ? error.code : 'CHART_SPEC_INVALID';
        spec = null;
      }
    }

    List<String> strings(Object? value) =>
        value is List ? value.map((item) => '$item').toList(growable: false) : const [];

    return QuestionChartRow(
      questionId: questionId,
      title: raw['title']?.toString() ?? '',
      constructId: raw['construct_id']?.toString() ?? '',
      responseKind: raw['response_kind']?.toString() ?? '',
      reportSections: strings(raw['report_sections']),
      instrumentGate: raw['instrument_gate']?.toString(),
      chartSupported: raw['chart_supported'] == true,
      researchObjective: raw['research_objective']?.toString() ?? '',
      permittedClaim: raw['permitted_claim']?.toString() ?? '',
      prohibitedInference: raw['prohibited_inference']?.toString() ?? '',
      coverageLimitation: raw['coverage_limitation']?.toString() ?? '',
      state: QuestionChartState.fromWire(raw['state']?.toString()),
      reasonCode: raw['reason_code']?.toString(),
      snapshot: QuestionChartSnapshot.tryParse(raw['snapshot']),
      denominator: QuestionChartDenominator.tryParse(raw['denominator']),
      spec: spec,
      specRefusalCode: refusal,
    );
  }
}

/// The whole answer: thirteen fixed questions in instrument order.
class QuestionCharts {
  const QuestionCharts({
    required this.contractVersion,
    required this.assessmentId,
    required this.campaignId,
    required this.bindingStatus,
    required this.bindingReason,
    required this.previewEnabled,
    required this.previewReason,
    required this.selectionPolicy,
    required this.questions,
  });

  final String contractVersion;
  final String assessmentId;
  final String? campaignId;

  /// `READ` when the marketplace → M2 → campaign → snapshot chain resolved.
  final String bindingStatus;
  final String? bindingReason;

  /// Whether the server's synthetic-preview switch is on. When false, no row
  /// can carry a spec no matter what this client asks for.
  final bool previewEnabled;
  final String? previewReason;
  final String? selectionPolicy;

  final List<QuestionChartRow> questions;

  List<QuestionChartRow> get drawable =>
      questions.where((row) => row.isDrawable).toList(growable: false);

  int get heldCount => questions.where((row) => row.state.isHeldEvidence).length;
  int get notMeasuredCount =>
      questions.where((row) => row.state.isNoEvidence).length;

  /// A question the instrument asks but whose contract has no question-level
  /// distribution — Q10 arrives only as per-feature slots, so it can never be
  /// drawn or counted as "not measured". It needs its own bucket: without one
  /// the coverage sentence silently dropped it, so the parts summed to twelve
  /// against a thirteen-question instrument.
  int get notChartableCount => questions
      .where((row) => row.state == QuestionChartState.notChartable)
      .length;

  /// A row carrying a state this client does not recognise. Counted rather
  /// than absorbed into "no evidence", which would be a claim about the
  /// evidence instead of about the reader.
  int get unknownStateCount =>
      questions.where((row) => row.state == QuestionChartState.unknown).length;

  /// Every fixed question the report shows a panel for.
  static const int fixedQuestionCount = 13;

  /// Parses the envelope, refusing a payload that is not this contract or that
  /// describes a different assessment. A row that cannot be read is dropped
  /// rather than repaired, so a malformed question never becomes a blank panel
  /// pretending to be a measured one.
  static QuestionCharts? tryParse(Object? raw, {required String assessmentId}) {
    if (raw is! Map) return null;
    if (raw['contract_version'] != questionChartsContract) return null;
    final described = raw['assessment_id']?.toString();
    if (described == null || described.isEmpty) return null;
    // The section attributes a cohort and a hold to the assessment above it, so
    // another assessment's register is refused outright rather than relabelled.
    if (described != assessmentId) return null;
    final rawQuestions = raw['questions'];
    if (rawQuestions is! List) return null;

    final binding = raw['binding'];
    final preview = raw['preview'];

    return QuestionCharts(
      contractVersion: questionChartsContract,
      assessmentId: described,
      campaignId: raw['campaign_id']?.toString(),
      bindingStatus:
          (binding is Map ? binding['status']?.toString() : null) ?? 'UNAVAILABLE',
      bindingReason: binding is Map ? binding['reason_code']?.toString() : null,
      previewEnabled: preview is Map && preview['enabled'] == true,
      previewReason: preview is Map ? preview['reason_code']?.toString() : null,
      selectionPolicy: raw['selection_policy']?.toString(),
      questions: [
        for (final entry in rawQuestions) ?QuestionChartRow.tryParse(entry),
      ],
    );
  }
}
