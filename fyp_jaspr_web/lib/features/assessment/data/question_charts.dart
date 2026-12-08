/// The released-question chart register for the report's questionnaire section:
/// `question-charts/1`.
///
/// Why this is not [ChartPreviewBundle]
/// -----------------------------------
/// `chart-preview/1` answers "which measured slots can a developer inspect",
/// so it carries only the questions that were measured. That is the wrong shape
/// for a report section representing every released item: a question
/// that was never measured has to appear as a row that says so, because a
/// section that silently shrank reads as "nothing to report here" rather than
/// "this was not measured".
///
/// The inventory follows the actual release in published order, and each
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

/// Why a fixed question does or does not carry an explanation.
///
/// The register prints one line per question. These states are the difference
/// between "the module is switched off", "nothing was ever generated" and "a
/// result exists but is stale" — three facts a single "not available" sentence
/// would collapse into one, and the reader would then read a governance hold as
/// a measurement that produced nothing.
enum QuestionExplanationState {
  /// A current, validated result was read back and bound to this chart.
  bound('BOUND'),

  /// The explanation module is not activated for this environment.
  heldModule('HELD_MODULE'),

  /// No frozen measurement exists for this question on this campaign.
  noMeasurement('NO_MEASUREMENT'),

  /// The measurement exists; no candidate has ever been generated for it.
  noResult('NO_RESULT'),

  /// A result exists but its source fingerprint or registry no longer matches.
  stale('STALE'),

  /// A result exists but failed governed validation.
  invalid('INVALID'),

  /// The narrative and the chart were built from different evidence hashes.
  bindingMismatch('BINDING_MISMATCH'),

  /// The store or the readback could not be reached.
  unavailable('UNAVAILABLE'),

  /// A named refusal this build does not recognise; [reasonCode] carries it.
  refused('REFUSED'),

  unknown('UNKNOWN');

  const QuestionExplanationState(this.wire);

  final String wire;

  /// A state that carries prose the report may print.
  bool get hasProse => this == QuestionExplanationState.bound;

  static QuestionExplanationState fromWire(String? value) {
    for (final state in values) {
      if (state.wire == value) return state;
    }
    return QuestionExplanationState.unknown;
  }
}

/// The explanation slot for one fixed question, exactly as the server answered.
///
/// [contextHash] is the EE-01 readback hash the narrative was built from — the
/// same value `chart-spec/1` carries as `evidenceContextHash`. The report
/// asserts the two are equal before printing prose under a chart; without that
/// check "this narrative describes this chart" would be an assumption.
class QuestionChartExplanation {
  const QuestionChartExplanation({
    required this.state,
    required this.reasonCode,
    required this.message,
    required this.contextHash,
    required this.resultId,
    required this.registryVersion,
    required this.validationStatus,
    required this.headline,
    required this.observation,
    required this.research,
    required this.planning,
    required this.limitations,
    required this.summary,
    required this.insufficientEvidence,
    required this.missingEvidenceReferences,
    this.modelReturned,
    this.executionKind,
    this.interpretationScope,
  });

  final QuestionExplanationState state;
  final String? reasonCode;
  final String? message;
  final String? contextHash;
  final String? resultId;
  final String? registryVersion;
  final String? validationStatus;
  final String? modelReturned;
  final String? executionKind;
  final String? interpretationScope;

  final String? headline;
  final String? observation;
  final String? research;
  final String? planning;
  final String? limitations;
  final String? summary;
  final bool insufficientEvidence;
  final List<String> missingEvidenceReferences;

  /// Whether this narrative may be printed beneath [chartHash].
  ///
  /// Both sides must name the same EE-01 readback. A missing hash on either
  /// side is a refusal, not a pass: an unbound narrative is exactly what this
  /// check exists to catch.
  bool boundToChart(String? chartHash) =>
      state.hasProse &&
      validationStatus == 'valid' &&
      resultId != null && resultId!.isNotEmpty &&
      contextHash != null &&
      chartHash != null &&
      contextHash == chartHash;

  static QuestionChartExplanation? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final candidate = raw['candidate'];
    String? text(Object? value) {
      if (value == null) return null;
      final s = value.toString();
      return s.isEmpty ? null : s;
    }

    List<String> strings(Object? value) =>
        value is List ? value.map((item) => '$item').toList(growable: false) : const [];

    return QuestionChartExplanation(
      state: QuestionExplanationState.fromWire(raw['state']?.toString()),
      reasonCode: text(raw['reason_code']),
      message: text(raw['message']),
      contextHash: text(raw['context_hash']),
      resultId: text(raw['result_id']),
      registryVersion: text(raw['registry_version']),
      validationStatus: text(raw['validation_status']),
      modelReturned: text(raw['model_returned']),
      executionKind: text(raw['execution_kind']),
      interpretationScope: text(raw['interpretation_scope']),
      headline: candidate is Map ? text(candidate['headline']) : null,
      observation:
          candidate is Map ? text(candidate['observation_interpretation']) : null,
      research: candidate is Map ? text(candidate['research_interpretation']) : null,
      planning: candidate is Map ? text(candidate['planning_implication']) : null,
      limitations: candidate is Map ? text(candidate['limitations']) : null,
      summary: candidate is Map ? text(candidate['summary']) : null,
      insufficientEvidence:
          candidate is Map && candidate['insufficient_evidence'] == true,
      missingEvidenceReferences: candidate is Map
          ? strings(candidate['missing_evidence_references'])
          : const [],
    );
  }
}

/// Typed, server-produced expectation comparison and structured explanation.
/// It is accepted by this report only for the exact synthetic chart binding;
/// report admission remains false by contract.
class ContextAwareDemonstration {
  const ContextAwareDemonstration({
    required this.contractVersion,
    required this.sourceLabel,
    required this.llmExecution,
    required this.admitted,
    required this.realReportable,
    required this.contextHash,
    required this.contextVersion,
    required this.bindings,
    required this.comparison,
    required this.sections,
    this.execution = const {},
  });

  final String contractVersion;
  final String sourceLabel;
  final String llmExecution;
  final bool admitted;
  final bool realReportable;
  final String contextHash;
  final String contextVersion;
  final Map<String, dynamic> bindings;
  final Map<String, dynamic> comparison;
  final Map<String, dynamic> sections;
  final Map<String, dynamic> execution;

  bool get isGenuineLlm => llmExecution == 'RETURNED_VALIDATED' &&
      execution['execution_kind'] == 'AI_ATTEMPTED' &&
      execution['outcome'] == 'AI_VALIDATED' &&
      execution['validation_status'] == 'valid' &&
      execution['prompt_version'] == 'EE01-CONTEXT-AWARE-1-CAND' &&
      execution['model_requested'] == 'deepseek-v4.1-flash-1017' &&
      execution['model_returned'] == execution['model_requested'] &&
      '${execution['result_id'] ?? ''}'.isNotEmpty &&
      '${execution['run_id'] ?? ''}'.isNotEmpty &&
      execution['attempt_no'] is int && (execution['attempt_no'] as int) > 0 &&
      RegExp(r'^[a-f0-9]{64}$').hasMatch('${execution['request_sha256'] ?? ''}');

  bool get hasExpectationComparison =>
      comparison['expected_codes'] is List &&
      (comparison['expected_codes'] as List).isNotEmpty &&
      comparison['state'] != 'EXPECTATION_UNAVAILABLE' &&
      comparison['state'] != 'EXPECTATION_BINDING_INVALID';

  bool boundTo(QuestionChartRow row) {
    final chart = row.spec;
    if (chart == null || !chart.isSyntheticPreview || !row.isDrawable) return false;
    final measurement = comparison['measurement'];
    final rawItems = comparison['items'];
    final expectedCodes = comparison['expected_codes'];
    if (measurement is! Map || rawItems is! List ||
        expectedCodes is! List || rawItems.length != expectedCodes.length ||
        measurement['Q'] != chart.measurement.qualified ||
        measurement['S'] != chart.measurement.shown ||
        measurement['A'] != chart.measurement.answered ||
        measurement['V'] != chart.measurement.substantive) {
      return false;
    }
    final observedCodes = <String>{};
    for (final rawItem in rawItems) {
      if (rawItem is! Map) {
        return false;
      }
      final code = rawItem['code']?.toString();
      if (code == null || !expectedCodes.map((v) => '$v').contains(code) ||
          !observedCodes.add(code)) {
        return false;
      }
      ChartOptionModel? option;
      for (final candidate in chart.options) {
        if (candidate.code == code) option = candidate;
      }
      if (option == null || rawItem['count'] != option.count ||
          rawItem['denominator'] != chart.measurement.substantive ||
          rawItem['percentage']?.toString() != option.percentageText) {
        return false;
      }
    }
    if (observedCodes.length != expectedCodes.length) return false;
    return sourceLabel == 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION' &&
        contractVersion == 'ee01-context-explanation/1' &&
        contextVersion == 'EE01-CONTEXT-AWARE/1' &&
        (llmExecution == 'NOT_ATTEMPTED' || isGenuineLlm) && !admitted && !realReportable &&
        bindings['question_id'] == row.questionId &&
        bindings['assessment_id'] == row.reportAssessmentId &&
        bindings['release_id'] == row.reportReleaseId &&
        bindings['release_manifest_hash'] == row.reportManifestHash &&
        bindings['campaign_id'] == chart.campaignId &&
        bindings['question_version'] == chart.questionVersion &&
        bindings['snapshot_id'] == row.snapshot?.snapshotId &&
        bindings['evidence_context_hash'] == chart.evidenceContextHash &&
        contextHash.isNotEmpty && comparison['measurement'] is Map &&
        comparison['items'] is List;
  }

  static ContextAwareDemonstration? tryParse(Object? raw) {
    if (raw is! Map || raw['state'] == 'UNAVAILABLE' ||
        raw['contract_version'] != 'ee01-context-explanation/1' ||
        raw['source_label'] != 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION' ||
        !const ['NOT_ATTEMPTED', 'RETURNED_VALIDATED'].contains(raw['llm_execution']) || raw['admitted'] != false ||
        raw['real_reportable'] != false || raw['bindings'] is! Map ||
        raw['comparison'] is! Map || raw['sections'] is! Map) {
      return null;
    }
    final contextHash = raw['context_hash']?.toString() ?? '';
    final contextVersion = raw['context_version']?.toString() ?? '';
    if (contextHash.isEmpty || contextVersion != 'EE01-CONTEXT-AWARE/1') return null;
    return ContextAwareDemonstration(
      contractVersion: raw['contract_version'].toString(),
      sourceLabel: raw['source_label'].toString(),
      llmExecution: raw['llm_execution'].toString(),
      admitted: raw['admitted'] == true,
      realReportable: raw['real_reportable'] == true,
      contextHash: contextHash,
      contextVersion: contextVersion,
      bindings: Map<String, dynamic>.from(raw['bindings'] as Map),
      comparison: Map<String, dynamic>.from(raw['comparison'] as Map),
      sections: Map<String, dynamic>.from(raw['sections'] as Map),
      execution: raw['execution'] is Map ? Map<String, dynamic>.from(raw['execution'] as Map) : const {},
    );
  }
}

/// The reader-facing narrative for one measured question.
///
/// Produced by the additive `EE01-ENTREPRENEUR-REPORT-1` prompt and returned by
/// the server only for a live, validated, context-bound result. The sections
/// are the model's own sentences; this client formats them and never rewrites
/// them. Report admission stays false: the narrative interprets a synthetic
/// measurement and cannot license a customer-demand finding.
class EntrepreneurNarrative {
  const EntrepreneurNarrative({
    required this.contractVersion,
    required this.sourceLabel,
    required this.llmExecution,
    required this.admitted,
    required this.realReportable,
    required this.contextHash,
    required this.bindings,
    required this.comparison,
    required this.sections,
    this.concept = const {},
    this.objective = const {},
    this.execution = const {},
  });

  final String contractVersion;
  final String sourceLabel;
  final String llmExecution;
  final bool admitted;
  final bool realReportable;
  final String contextHash;
  final Map<String, dynamic> bindings;
  final Map<String, dynamic> comparison;
  final Map<String, dynamic> sections;
  final Map<String, dynamic> concept;
  final Map<String, dynamic> objective;
  final Map<String, dynamic> execution;

  static const String promptVersion = 'EE01-ENTREPRENEUR-REPORT-1';

  /// Reader-facing prompt versions this client can render.
  ///
  /// Version 2 corrects the disclosure, multi-select and segment defects of
  /// version 1; version 1 rows stay readable because their text is still
  /// genuine model output for the same measurement. Anything not listed here is
  /// not printed under a chart, because the client cannot vouch for its
  /// contract.
  static const Set<String> supportedPromptVersions = {
    'EE01-ENTREPRENEUR-REPORT-1',
    'EE01-ENTREPRENEUR-REPORT-2',
  };
  static const String contractVersionId = 'ee01-entrepreneur-explanation/1';
  static const String sourceLabelId = 'SYNTHETIC_ENTREPRENEUR_REPORT';

  /// A validated live model call, not a template and not a mock.
  bool get isGenuineLlm => llmExecution == 'RETURNED_VALIDATED' &&
      execution['execution_kind'] == 'AI_ATTEMPTED' &&
      execution['outcome'] == 'AI_VALIDATED' &&
      execution['validation_status'] == 'valid' &&
      execution['prompt_version'] is String &&
      supportedPromptVersions.contains(execution['prompt_version']) &&
      execution['model_requested'] == 'deepseek-v4.1-flash-1017' &&
      execution['model_returned'] == execution['model_requested'] &&
      '${execution['result_id'] ?? ''}'.isNotEmpty &&
      '${execution['run_id'] ?? ''}'.isNotEmpty &&
      execution['attempt_no'] is int && (execution['attempt_no'] as int) > 0 &&
      RegExp(r'^[a-f0-9]{64}$').hasMatch('${execution['request_sha256'] ?? ''}');

  String get finding => '${sections['finding'] ?? ''}'.trim();
  String get observation => '${sections['observation'] ?? ''}'.trim();
  String get expectation => '${sections['expectation'] ?? ''}'.trim();
  String get implication => '${sections['implication'] ?? ''}'.trim();
  String get summary => '${sections['summary'] ?? ''}'.trim();
  List<String> get limitations => sections['limitations'] is List
      ? (sections['limitations'] as List)
          .map((v) => '$v'.trim())
          .where((v) => v.isNotEmpty)
          .toList(growable: false)
      : const [];

  /// The narrative is shown only when it names this exact measurement.
  ///
  /// Every check here is an equality against server-held identity: the same
  /// snapshot, question version, campaign, release and evidence hash the drawn
  /// chart uses, plus the measured counts. A narrative that fails one of them is
  /// not printed under this chart.
  bool boundTo(QuestionChartRow row) {
    final chart = row.spec;
    if (chart == null || !chart.isSyntheticPreview || !row.isDrawable) return false;
    final measurement = comparison['measurement'];
    final rawItems = comparison['items'];
    if (measurement is! Map || rawItems is! List ||
        measurement['Q'] != chart.measurement.qualified ||
        measurement['S'] != chart.measurement.shown ||
        measurement['A'] != chart.measurement.answered ||
        measurement['V'] != chart.measurement.substantive) {
      return false;
    }
    final seen = <String>{};
    for (final rawItem in rawItems) {
      if (rawItem is! Map) return false;
      final code = rawItem['code']?.toString();
      if (code == null || !seen.add(code)) return false;
      ChartOptionModel? option;
      for (final candidate in chart.options) {
        if (candidate.code == code) option = candidate;
      }
      if (option == null || rawItem['count'] != option.count ||
          rawItem['denominator'] != chart.measurement.substantive ||
          rawItem['percentage']?.toString() != option.percentageText) {
        return false;
      }
    }
    return sourceLabel == sourceLabelId &&
        contractVersion == contractVersionId &&
        (llmExecution == 'NOT_ATTEMPTED' || isGenuineLlm) &&
        !admitted && !realReportable &&
        bindings['question_id'] == row.questionId &&
        bindings['assessment_id'] == row.reportAssessmentId &&
        bindings['release_id'] == row.reportReleaseId &&
        bindings['release_manifest_hash'] == row.reportManifestHash &&
        bindings['campaign_id'] == chart.campaignId &&
        bindings['question_version'] == chart.questionVersion &&
        bindings['snapshot_id'] == row.snapshot?.snapshotId &&
        bindings['evidence_context_hash'] == chart.evidenceContextHash &&
        contextHash.isNotEmpty;
  }

  static EntrepreneurNarrative? tryParse(Object? raw) {
    if (raw is! Map || raw['state'] == 'UNAVAILABLE' ||
        raw['contract_version'] != contractVersionId ||
        raw['source_label'] != sourceLabelId ||
        !const ['NOT_ATTEMPTED', 'RETURNED_VALIDATED'].contains(raw['llm_execution']) ||
        raw['admitted'] != false || raw['real_reportable'] != false ||
        raw['bindings'] is! Map || raw['comparison'] is! Map || raw['sections'] is! Map) {
      return null;
    }
    final contextHash = raw['context_hash']?.toString() ?? '';
    if (contextHash.isEmpty) return null;
    return EntrepreneurNarrative(
      contractVersion: raw['contract_version'].toString(),
      sourceLabel: raw['source_label'].toString(),
      llmExecution: raw['llm_execution'].toString(),
      admitted: raw['admitted'] == true,
      realReportable: raw['real_reportable'] == true,
      contextHash: contextHash,
      bindings: Map<String, dynamic>.from(raw['bindings'] as Map),
      comparison: Map<String, dynamic>.from(raw['comparison'] as Map),
      sections: Map<String, dynamic>.from(raw['sections'] as Map),
      concept: raw['concept'] is Map
          ? Map<String, dynamic>.from(raw['concept'] as Map)
          : const {},
      objective: raw['objective'] is Map
          ? Map<String, dynamic>.from(raw['objective'] as Map)
          : const {},
      execution: raw['execution'] is Map
          ? Map<String, dynamic>.from(raw['execution'] as Map)
          : const {},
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
    required this.explanation,
    this.offlineExplanation=const {},
    this.contextAwareExplanation,
    this.entrepreneurExplanation,
    this.objectiveId,
    this.measurementIntentId,
    this.questionPurpose,
    this.questionVersion,
    this.reportAssessmentId,
    this.reportReleaseId,
    this.reportManifestHash,
  });

  final String questionId;
  final String? objectiveId;
  final String? measurementIntentId;
  final String? questionPurpose;
  final String? questionVersion;
  final String? reportAssessmentId;
  final String? reportReleaseId;
  final String? reportManifestHash;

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

  /// The explanation slot for this question, or null when the server did not
  /// send one (an older payload). Null is rendered as "not reported by the
  /// server" rather than as "no explanation exists".
  final QuestionChartExplanation? explanation;
  final Map<String,dynamic> offlineExplanation;
  final ContextAwareDemonstration? contextAwareExplanation;

  /// The reader-facing narrative for this question, when the server holds a
  /// live validated result bound to this exact measurement.
  final EntrepreneurNarrative? entrepreneurExplanation;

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

  /// The narrative this row may print, or null when there is none to print.
  ///
  /// Null covers two different situations — "no result" and "a result that is
  /// not bound to the chart this row draws" — and [explanationLine] names which
  /// one applies. Prose is returned only when the binding holds, because a
  /// narrative printed under a chart it was not built from would attach one
  /// measurement's interpretation to another's bars.
  String? get explanationProse {
    final slot = explanation;
    if (slot == null) return null;
    if (!slot.boundToChart(spec?.evidenceContextHash)) return null;
    final body = <String?>[slot.headline, slot.observation]
        .whereType<String>()
        .where((line) => line.trim().isNotEmpty)
        .join(' ');
    return body.isEmpty ? null : body;
  }

  /// The one sentence the report prints in this question's Explanation slot.
  ///
  /// Every state gets its own sentence. A single "not available" would report a
  /// switched-off module, a measurement nobody explained, and a stale result as
  /// the same fact — and only one of those is a governance decision.
  String get explanationLine {
    final slot = explanation;
    if (slot == null) {
      return 'The server did not report an explanation state for this question, '
          'so nothing is asserted about one.';
    }
    if (slot.boundToChart(spec?.evidenceContextHash)) {
      return explanationProse ??
          'An explanation is bound to this chart but carried no printable text.';
    }
    if (slot.state == QuestionExplanationState.bound && slot.validationStatus != 'valid') {
      return 'Explanation withheld: the stored result is not validated.';
    }
    if (slot.state == QuestionExplanationState.bound && (slot.resultId == null || slot.resultId!.isEmpty)) {
      return 'Explanation withheld: no persisted result identity was supplied.';
    }
    switch (slot.state) {
      case QuestionExplanationState.bound:
        return spec == null
            ? 'An explanation exists for this measurement, but no chart was '
                  'drawn, so it cannot be bound to a figure and is not printed.'
            : 'An explanation exists but was built from different evidence than '
                  'this chart, so it is not printed.';
      case QuestionExplanationState.heldModule:
        return 'Explanation withheld. '
            '${slot.message ?? 'The explanation module is not activated for this assessment.'}';
      case QuestionExplanationState.noMeasurement:
        return 'No explanation: this question has no frozen measurement on this '
            'campaign, so there is nothing to explain.';
      case QuestionExplanationState.noResult:
        if (state == QuestionChartState.notShown) {
          return 'No explanation: this question was not shown, so no response '
              'distribution was collected. This is not zero demand.';
        }
        return 'Measured, but no explanation has been generated for it.';
      case QuestionExplanationState.stale:
        return 'Explanation withheld: the stored result no longer matches this '
            'measurement (${slot.reasonCode ?? 'stale'}).';
      case QuestionExplanationState.invalid:
        return 'Explanation withheld: the stored result failed governed validation.';
      case QuestionExplanationState.bindingMismatch:
        return 'Explanation withheld: the stored narrative is bound to a different '
            'measurement than this chart.';
      case QuestionExplanationState.unavailable:
        return 'Explanation unavailable: the explanation store could not be read.';
      case QuestionExplanationState.refused:
        return 'Explanation withheld (${slot.reasonCode ?? 'refused'}).';
      case QuestionExplanationState.unknown:
        return 'Explanation state not recognised by this build, so nothing is '
            'asserted about it.';
    }
  }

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

  static QuestionChartRow? tryParse(Object? raw, {
    String? assessmentId, String? releaseId, String? manifestHash,
  }) {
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
      objectiveId: raw['objective_id']?.toString(),
      measurementIntentId: raw['measurement_intent_id']?.toString(),
      questionPurpose: raw['question_purpose']?.toString(),
      questionVersion: raw['question_version']?.toString(),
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
      explanation: QuestionChartExplanation.tryParse(raw['explanation']),
      offlineExplanation:raw['offline_explanation'] is Map ? Map<String,dynamic>.from(raw['offline_explanation'] as Map) : const {},
      contextAwareExplanation: ContextAwareDemonstration.tryParse(raw['context_aware_explanation']),
      entrepreneurExplanation: EntrepreneurNarrative.tryParse(raw['entrepreneur_explanation']),
      reportAssessmentId: assessmentId,
      reportReleaseId: releaseId,
      reportManifestHash: manifestHash,
    );
  }
}

/// The whole answer: released permanent and additional questions in published order.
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
    required this.explanationModuleEnabled,
    required this.explanationMessage,
    required this.questions,
    this.researchLimitations = const [],
    this.objectiveExplanations = const {},
    this.technicalSummary=const {},
    this.releaseId,
    this.manifestHash,
    this.releasedQuestionCount,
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

  /// Whether the explanation module is activated for this environment. Stated
  /// once at the envelope so a section of thirteen withheld rows can say why
  /// they are withheld instead of repeating one sentence thirteen times.
  final bool explanationModuleEnabled;
  final String? explanationMessage;

  final List<QuestionChartRow> questions;
  final String? releaseId;
  final String? manifestHash;
  final int? releasedQuestionCount;
  final Map<String,dynamic> objectiveExplanations;
  final Map<String,dynamic> technicalSummary;
  final List<String> researchLimitations;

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

  /// Legacy baseline size only; never used as the report's released count.
  static const int fixedQuestionCount = 13;

  /// Parses the envelope, refusing a payload that is not this contract or that
  /// describes a different assessment. Duplicate or unreadable identities
  /// refuse the inventory instead of silently dropping a released question.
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
    final explanation = raw['explanation'];
    final release = raw['dynamic_question_binding'];
    final rows = <QuestionChartRow>[];
    final identities = <String>{};
    final releaseId = release is Map ? release['release_id']?.toString() : null;
    final manifestHash = release is Map ? release['manifest_hash']?.toString() : null;
    // The outer assessment is the marketplace record; released evidence binds
    // to its owner-verified M2 assessment. Preserve both identity checks.
    final evidenceAssessmentId = release is Map
        ? release['assessment_id']?.toString() ?? described : described;
    for (final entry in rawQuestions) {
      final row = QuestionChartRow.tryParse(entry, assessmentId: evidenceAssessmentId,
          releaseId: releaseId, manifestHash: manifestHash);
      if (row == null || !identities.add(row.questionId)) return null;
      rows.add(row);
    }
    if (release is Map && release['status'] == 'READ' &&
        (release['released_question_count'] is! int ||
         (release['released_question_count'] as int) < 0)) {
      return null;
    }
    final expectedCount = release is Map && release['status'] == 'READ'
        ? release['released_question_count'] as int?
        : null;
    if (expectedCount != null && expectedCount != rows.length) return null;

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
      // An absent block is read as *enabled* so an older payload never gains a
      // hold sentence it did not declare; the per-row state is the authority
      // either way.
      explanationModuleEnabled:
          explanation is Map && explanation['module_enabled'] == false
              ? false
              : true,
      explanationMessage:
          explanation is Map ? explanation['message']?.toString() : null,
      questions: rows,
      releaseId: release is Map ? release['release_id']?.toString() : null,
      manifestHash: release is Map ? release['manifest_hash']?.toString() : null,
      releasedQuestionCount: expectedCount,
      researchLimitations: [
        for (final item in raw['research_limitations'] as List? ?? const []) '$item',
      ],
      objectiveExplanations: raw['objective_explanations'] is Map
          ? Map<String,dynamic>.from(raw['objective_explanations'] as Map) : const {},
      technicalSummary:raw['technical_summary'] is Map ? Map<String,dynamic>.from(raw['technical_summary'] as Map) : const {},
    );
  }
}
