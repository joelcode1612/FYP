/// Transport and model for the QG candidate explanation read.
///
/// The route behind this is a GET with no body and no parameters beyond the two
/// path segments: an explanation of a proposal is a pure function of the
/// persisted record, so there is nothing for the caller to ask for beyond *which*
/// candidate. That is why this client has one method and no writer.
///
/// Two things the model deliberately preserves rather than smooths over:
///
/// * ``state`` distinguishes `RENDERED` from `WITHHELD`. A withheld explanation
///   is a 200 with a `refusalCode`, not an error — the server answered, and the
///   answer was "this record does not contain enough to explain". Collapsing that
///   into a generic failure would hide the one state the UI most needs to show.
/// * ``authority`` is carried even though it is always `NONE`. It travels with
///   the payload so the interface reads it from the record instead of asserting
///   a constant, which is what makes "no scientific approval" a property of the
///   data rather than a caption someone typed.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

const String _base = '/api/v1/m2/assessments';

/// Refusal codes this client branches on. Wording always comes from the server.
abstract final class QgExplanationCodes {
  /// The candidate carries no bound business-context packet, so there are no
  /// confirmed facts to ground an explanation in. Withheld, never guessed.
  static const withheldNoPacket =
      'QG_EXPLANATION_WITHHELD_NO_CONTEXT_PACKET';

  /// The packet exists but yielded no confirmed facts.
  static const withheldNoFacts = 'QG_EXPLANATION_WITHHELD_NO_FACTS';

  /// Missing candidate, or a candidate owned by someone else. The server returns
  /// the same code for both so the route is not an existence oracle.
  static const notFound = 'QG_EXPLANATION_CANDIDATE_NOT_FOUND';

  /// Rendered, but a grounding rule rejected it. The findings come with it.
  static const notGrounded = 'QG_EXPLANATION_NOT_GROUNDED';

  /// The read itself failed — a database problem, not a problem with the record.
  static const readUnavailable = 'QG_EXPLANATION_READ_UNAVAILABLE';
}

/// One measurement requirement (MV-01 … MV-11) as the explanation reports it.
final class QgRequirementFinding {
  final String requirementId;
  final String title;

  /// `SATISFIED` | `FAILED` | `UNVERIFIED`. The third value is the important one:
  /// an unverified requirement is not a defect in the question, and the UI must
  /// not render it as one.
  final String status;
  final String? code;
  final String bearing;

  /// Where the finding came from: `PERSISTED_REPORT`, `PERSISTED_STATUS` or
  /// `DERIVED_FROM_PROPOSAL`. A derived finding is weaker evidence than a
  /// persisted one, and the panel says so.
  final String source;

  const QgRequirementFinding({
    required this.requirementId,
    required this.title,
    required this.status,
    required this.code,
    required this.bearing,
    required this.source,
  });

  bool get isUnverified => status == 'UNVERIFIED';
  bool get isFailed => status == 'FAILED';

  factory QgRequirementFinding.fromJson(Map<String, dynamic> json) {
    return QgRequirementFinding(
      requirementId: (json['requirement_id'] ?? '') as String,
      title: (json['title'] ?? '') as String,
      status: (json['status'] ?? 'UNVERIFIED') as String,
      code: json['code'] as String?,
      bearing: (json['bearing'] ?? '') as String,
      source: (json['source'] ?? '') as String,
    );
  }
}

/// One confirmed fact the item rests on.
final class QgSupportingFact {
  final String value;
  final String kind;
  final List<String> usedIn;

  const QgSupportingFact({
    required this.value,
    required this.kind,
    required this.usedIn,
  });

  factory QgSupportingFact.fromJson(Map<String, dynamic> json) {
    return QgSupportingFact(
      value: (json['value'] ?? '') as String,
      kind: (json['kind'] ?? '') as String,
      usedIn: [
        for (final entry in (json['used_in'] as List<dynamic>? ?? const []))
          entry as String,
      ],
    );
  }
}

/// The explanation of one QG candidate, or the reason there is none.
final class QgExplanation {
  final String contractVersion;
  final String candidateId;
  final String assessmentId;

  /// `RENDERED` | `WITHHELD` | `REFUSED`.
  final String state;
  final String? refusalCode;

  /// Always `NONE` in this release. Carried rather than assumed.
  final String authority;
  final bool grounded;

  final String responseFormat;
  final String decision;

  final String intendedConstruct;
  final String formatAdequacy;
  final String formatRationale;
  final String stemOptionAlignment;
  final String stemOptionRationale;
  final bool measurementRequirementsSatisfied;
  final List<QgRequirementFinding> requirementFindings;
  final List<QgSupportingFact> supportingFacts;
  final List<String> unverifiedAssumptions;
  final String recommendedAction;
  final String actionRationale;
  final List<String> corrections;
  final List<String> limitations;

  /// `DETERMINISTIC_TEMPLATE` in this release. The panel labels itself from this
  /// value, so a future model-produced explanation cannot be mislabelled as
  /// deterministic or the reverse.
  final String origin;

  /// The audit row this read produced, when the deployment records one.
  ///
  /// Null on a deployment whose audit tables are not installed, which is the
  /// current state: the secured migration is a review candidate. The panel uses
  /// this to confirm display, and does nothing when it is null — a missing audit
  /// trail must not stop an explanation from being shown.
  final String? auditId;

  const QgExplanation({
    required this.contractVersion,
    required this.candidateId,
    required this.assessmentId,
    required this.state,
    required this.refusalCode,
    required this.authority,
    required this.grounded,
    required this.responseFormat,
    required this.decision,
    required this.intendedConstruct,
    required this.formatAdequacy,
    required this.formatRationale,
    required this.stemOptionAlignment,
    required this.stemOptionRationale,
    required this.measurementRequirementsSatisfied,
    required this.requirementFindings,
    required this.supportingFacts,
    required this.unverifiedAssumptions,
    required this.recommendedAction,
    required this.actionRationale,
    required this.corrections,
    required this.limitations,
    required this.origin,
    this.auditId,
  });

  bool get isRendered => state == 'RENDERED';
  bool get isWithheld => state == 'WITHHELD';

  /// True when the explanation was produced by the deterministic renderer. The
  /// label in the UI is driven by this, not by a hard-coded string.
  bool get isDeterministic => origin == 'DETERMINISTIC_TEMPLATE';

  static List<String> _strings(Object? raw) => [
        for (final entry in (raw as List<dynamic>? ?? const [])) entry as String,
      ];

  factory QgExplanation.fromJson(Map<String, dynamic> json) {
    final explanation =
        (json['explanation'] as Map<String, dynamic>?) ?? const <String, dynamic>{};
    return QgExplanation(
      contractVersion: (json['contract_version'] ?? '') as String,
      candidateId: (json['candidate_id'] ?? '') as String,
      assessmentId: (json['assessment_id'] ?? '') as String,
      state: (json['explanation_state'] ?? 'WITHHELD') as String,
      refusalCode: json['refusal_code'] as String?,
      authority: (json['authority'] ?? 'NONE') as String,
      grounded: json['grounded'] == true,
      responseFormat: (explanation['response_format'] ?? '') as String,
      decision: (explanation['decision'] ?? '') as String,
      intendedConstruct: (explanation['intended_construct'] ?? '') as String,
      formatAdequacy: (explanation['format_adequacy'] ?? '') as String,
      formatRationale: (explanation['format_rationale'] ?? '') as String,
      stemOptionAlignment: (explanation['stem_option_alignment'] ?? '') as String,
      stemOptionRationale:
          (explanation['stem_option_rationale'] ?? '') as String,
      measurementRequirementsSatisfied:
          explanation['measurement_requirements_satisfied'] == true,
      requirementFindings: [
        for (final entry in (explanation['requirement_findings']
                as List<dynamic>? ??
            const []))
          QgRequirementFinding.fromJson(entry as Map<String, dynamic>),
      ],
      supportingFacts: [
        for (final entry
            in (explanation['supporting_facts'] as List<dynamic>? ?? const []))
          QgSupportingFact.fromJson(entry as Map<String, dynamic>),
      ],
      unverifiedAssumptions: _strings(explanation['unverified_assumptions']),
      recommendedAction: (explanation['recommended_action'] ?? '') as String,
      actionRationale: (explanation['action_rationale'] ?? '') as String,
      corrections: _strings(explanation['corrections']),
      limitations: _strings(explanation['limitations']),
      origin: (explanation['origin'] ?? '') as String,
      auditId: json['audit'] is Map<String, dynamic>
          ? (json['audit'] as Map<String, dynamic>)['audit_id'] as String?
          : null,
    );
  }
}

/// The read this panel depends on, stated as an interface.
///
/// The panel takes this rather than the concrete client so a test can present a
/// withheld payload, a 404 and a service failure without a server. That is not
/// only convenience: the states that matter most here are the ones a healthy
/// deployment never produces, so they would otherwise go unrendered until an
/// incident.
abstract interface class QgExplanationPort {
  Future<ApiResult<QgExplanation>> fetch({
    required String assessmentId,
    required String candidateId,
  });

  /// Tell the server the explanation was actually presented.
  ///
  /// This is the only evidence of display the system accepts. It is deliberately
  /// not inferred from [fetch] succeeding: a response that arrived and then
  /// failed to render is not a displayed explanation, and a server that treated
  /// delivery as display could not tell the two apart ever again.
  ///
  /// A deployment without the audit tables answers `recorded: false` and this
  /// returns normally. Display must never depend on the audit trail existing.
  Future<void> confirmDisplayed({
    required String assessmentId,
    required String candidateId,
    required String auditId,
  });
}

/// Read-only client for the QG explanation route.
final class QgExplanationApi implements QgExplanationPort {
  const QgExplanationApi();

  @override
  Future<ApiResult<QgExplanation>> fetch({
    required String assessmentId,
    required String candidateId,
  }) async {
    final response = await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}'
      '/qg-candidates/${Uri.encodeComponent(candidateId)}/explanation',
    );
    if (response['ok'] != true) {
      final status = response['status'] as int?;
      final code = response['code'] as String?;
      // The server's `detail.code` is the authoritative refusal. When the
      // bridge could not surface a body, fall back to the status so the panel
      // can still distinguish "not found" from "service failed".
      final resolved = code ??
          switch (status) {
            404 => QgExplanationCodes.notFound,
            401 || 403 => 'UNAUTHENTICATED',
            409 => QgExplanationCodes.notGrounded,
            503 => QgExplanationCodes.readUnavailable,
            _ => null,
          };
      return ApiResult<QgExplanation>.error(
        AssessmentFailure(
          status: status,
          code: resolved,
          message: (response['message'] as String?) ??
              'The explanation could not be read.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<QgExplanation>.error(
        const AssessmentFailure(
          code: 'unexpected_response',
          message: 'The server returned an explanation this page cannot read.',
        ),
      );
    }
    return ApiResult<QgExplanation>.success(QgExplanation.fromJson(payload));
  }

  @override
  Future<void> confirmDisplayed({
    required String assessmentId,
    required String candidateId,
    required String auditId,
  }) async {
    // Fire-and-forget on purpose: the explanation is already on screen, and a
    // failed audit confirmation must not blank it or raise an error the reader
    // cannot act on. The server records the absence; the UI does not pretend.
    await WebAuth.requestDetailed(
      '$_base/${Uri.encodeComponent(assessmentId)}'
      '/qg-candidates/${Uri.encodeComponent(candidateId)}/explanation/displayed',
      method: 'POST',
      body: {'audit_id': auditId},
    );
  }
}
