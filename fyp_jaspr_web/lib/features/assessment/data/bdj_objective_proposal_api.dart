/// Authenticated client for the governed BDJ objective-proposal endpoints.
///
/// Verified against Gate B/C evidence (`BDJ_GATEBC_HTTP_E2E_FRESH_20261122.json`):
///
/// * `POST /assessments/{id}/objective-proposals/evaluate` — governed run;
///   returns the persisted proposals plus the execution receipt.
/// * `GET  /assessments/{id}/objective-proposals` — persisted readback.
/// * `GET  /assessments/{id}/objective-proposals/{pid}` — single readback.
/// * `GET  /assessments/{id}/objective-proposals/{pid}/decision` — decision
///   plus the separately computed admission state.
/// * `POST /assessments/{id}/objective-proposals/{pid}/decision` — APPROVED or
///   REJECTED, append-only and idempotent for a repeated identical decision.
///
/// Every read requires `expected_revision` and `context_id` because the server
/// re-verifies that the M2 confirmation and the persisted business context are
/// still current. A stale pair is refused with 409 rather than served, so the
/// client cannot show proposals that no longer match the source.
///
/// Failures are returned as [ApiResult] values, matching the rest of the
/// assessment feature: the panel must distinguish "no proposals" from "the
/// source moved" from "the service is down", and Dart cannot read a status off
/// a thrown error.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/bdj_objective_proposal.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

const String _base = '/api/v1/project1-workflow/assessments';

/// Refusal codes this client surfaces verbatim. The panel renders the server's
/// own sentence, so these are only used for branching, never for wording.
abstract final class BdjObjectiveCodes {
  static const sourceNotCurrent = 'BDJ_OBJECTIVE_SOURCE_NOT_CURRENT';
  static const contextNotCurrent = 'BDJ_OBJECTIVE_CONTEXT_NOT_CURRENT';
  static const contextNotFound = 'BDJ_OBJECTIVE_CONTEXT_NOT_FOUND';
  static const assessmentNotFound = 'BDJ_OBJECTIVE_ASSESSMENT_NOT_FOUND';
  static const proposalNotFound = 'BDJ_OBJECTIVE_PROPOSAL_NOT_FOUND';
  static const decisionNotFound = 'BDJ_OBJECTIVE_DECISION_NOT_FOUND';
  static const candidateRejected = 'BDJ_OBJECTIVE_CANDIDATE_REJECTED';
  static const executionHeld = 'BDJ_OBJECTIVE_EXECUTION_HELD';
  static const contractDisabled = 'BDJ_OBJECTIVE_CONTRACT_NOT_ENABLED';

  /// The persisted context and the confirmed source disagree about *which*
  /// confirmation they describe, or about one of its binding fields. The server
  /// names the failing check in `reason` and the two values in `conflicts`; the
  /// page's part is to stop showing objectives and re-read, because the pair is
  /// only repairable by resolving the current confirmation and context again.
  static const contextSourceMismatch =
      'BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH';

  /// The stored packet could not be read as a context at all.
  static const contextInvalid = 'BDJ_OBJECTIVE_CONTEXT_INVALID';

  /// The context rebuild no longer reproduces the recorded packet. Named by the
  /// business-context service, not by this route, so it arrives as the code
  /// itself rather than under the `BDJ_OBJECTIVE_` prefix.
  static const bcbContextSourceChanged = 'BCB_CONTEXT_SOURCE_CHANGED';
  static const bcbContextHistoricalIncompatible =
      'BCB_CONTEXT_HISTORICAL_INCOMPATIBLE';
  static const bcbUncertaintySuperseded =
      'BCB_CONTEXT_UNCERTAINTY_SUPERSEDED';
  static const bcbUncertaintyAbsent = 'BCB_CONTEXT_UNCERTAINTY_ABSENT';
}

/// The stale-source family: the M2 revision, the confirmation binding or the
/// business context moved, so the client must re-read rather than retry blindly.
///
/// `BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH` belongs here rather than in the
/// generic failure path: the server's own message for it says to reload the
/// stage, and reloading re-resolves the authoritative confirmation and context.
/// Before it was registered here the panel showed a bare error with no reload
/// control, which made a repairable state look like a dead end.
bool isStaleSourceCode(String? code) =>
    code == BdjObjectiveCodes.sourceNotCurrent ||
    code == BdjObjectiveCodes.contextNotCurrent ||
    code == BdjObjectiveCodes.contextSourceMismatch ||
    code == BdjObjectiveCodes.bcbContextSourceChanged ||
    code == BdjObjectiveCodes.bcbContextHistoricalIncompatible ||
    code == BdjObjectiveCodes.bcbUncertaintySuperseded ||
    code == BdjObjectiveCodes.bcbUncertaintyAbsent;

/// Transport port for the five governed objective-proposal operations.
///
/// This exists so the Stage 3 panel can be rendered against a recorded payload
/// in a component test. [BdjObjectiveProposalApi] is `final` and reaches the
/// network through the `WebAuth` static bridge, which only resolves in a web
/// build; the port lets a test substitute a fixed result without weakening the
/// production path. It adds no operations and changes no contract: every method
/// here is already implemented by [BdjObjectiveProposalApi].
abstract interface class BdjObjectiveProposalPort {
  Future<ApiResult<BdjObjectiveEvaluation>> evaluate({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  });

  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  });

  Future<ApiResult<BdjProposalReadback>> read({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
  });

  Future<ApiResult<BdjObjectiveDecision>> decide({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
    required String decision,
  });

  Future<ApiResult<BdjObjectiveDecision>> readDecision({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
  });

  /// Records the owner's admission that the cited gap is worth researching.
  ///
  /// A second, separate act from approval. Approval says "this objective is one
  /// I want"; admission says "the gap it cites is worth spending research on".
  /// Without the second record Stage 3's `T3-05` predicate reports
  /// `APPROVED_NOT_ADMITTED` and no downstream stage can open, so the control
  /// this method backs is what makes the objective operative.
  ///
  /// [objectiveId] names the fixed objective the owner admits this gap under
  /// (O1–O6). The server's policy accepts an explicit objective only when
  /// nothing it derives itself contradicts it, so sending one is a declaration,
  /// never an override; a contradiction comes back as
  /// `ADMISSION_OBJECTIVE_CONFLICT` and is reported verbatim. Omitted (null)
  /// the policy derives the objective from the cited declarations — which for
  /// most proposals derives nothing, leaving the admission admissible but never
  /// QG-eligible. Before 2026-11-29 the client could not send this field at
  /// all, so no UI admission could ever bind a fixed objective.
  ///
  /// The response is the server's admission envelope. The caller re-reads the
  /// decision afterwards rather than reconstructing state from it, because the
  /// admission block is derived from the persisted record.
  Future<ApiResult<Map<String, dynamic>>> admit({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
    String? objectiveId,
  });
}

final class BdjObjectiveProposalApi implements BdjObjectiveProposalPort {
  const BdjObjectiveProposalApi();

  String _query(int expectedRevision, String contextId) =>
      '?expected_revision=$expectedRevision'
      '&context_id=${Uri.encodeQueryComponent(contextId)}';

  /// Runs the governed BDJ objective pass for the current confirmation.
  ///
  /// Repeat calls are safe: the append-only ledger refuses a second attempt on
  /// the same work identity and the server answers with the already-persisted
  /// proposals (`execution.reused == true`) instead of dispatching again.
  @override
  Future<ApiResult<BdjObjectiveEvaluation>> evaluate({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) => _call(
    '$_base/${Uri.encodeComponent(assessmentId)}/objective-proposals/evaluate',
    method: 'POST',
    body: {'expected_revision': expectedRevision, 'context_id': contextId},
    parse: BdjObjectiveEvaluation.fromJson,
  );

  /// Persisted proposals for this assessment/context/revision.
  @override
  Future<ApiResult<BdjObjectiveProposalList>> list({
    required String assessmentId,
    required int expectedRevision,
    required String contextId,
  }) => _call(
    '$_base/${Uri.encodeComponent(assessmentId)}/objective-proposals'
    '${_query(expectedRevision, contextId)}',
    parse: BdjObjectiveProposalList.fromJson,
  );

  @override
  Future<ApiResult<BdjProposalReadback>> read({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
  }) => _call(
    '$_base/${Uri.encodeComponent(assessmentId)}/objective-proposals/'
    '${Uri.encodeComponent(proposalId)}'
    '${_query(expectedRevision, contextId)}',
    parse: BdjProposalReadback.fromJson,
  );

  /// Records APPROVED or REJECTED. Repeating the same decision returns the
  /// existing row with `decisionCreated == false`; the opposite decision is
  /// refused by the server, which is why the panel disables the buttons once a
  /// decision exists.
  @override
  Future<ApiResult<BdjObjectiveDecision>> decide({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
    required String decision,
    String? note,
  }) {
    assert(
      decision == 'APPROVED' || decision == 'REJECTED',
      'decision must be APPROVED or REJECTED',
    );
    return _call(
      '$_base/${Uri.encodeComponent(assessmentId)}/objective-proposals/'
      '${Uri.encodeComponent(proposalId)}/decision',
      method: 'POST',
      body: {
        'expected_revision': expectedRevision,
        'context_id': contextId,
        'decision': decision,
        if (note != null && note.isNotEmpty) 'note': note,
      },
      parse: BdjObjectiveDecision.fromJson,
    );
  }

  /// Records the owner's admission for an approved objective.
  ///
  /// Idempotent on the server: a repeat returns the existing record with
  /// `admission_created == false` instead of writing a second one, so a double
  /// click cannot create two admissions. The server also re-checks that the
  /// proposal is still approved and still bound to the current source, and
  /// refuses with `PROPOSAL_SOURCE_STALE` rather than admitting a stale gap.
  ///
  /// [objectiveId] is the owner's explicit fixed-objective declaration
  /// (O1–O6), carried in the body as `objective_id`. Null omits the field so
  /// the request is byte-identical to the pre-selector behaviour.
  @override
  Future<ApiResult<Map<String, dynamic>>> admit({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
    String? objectiveId,
  }) => _call<Map<String, dynamic>>(
    '$_base/${Uri.encodeComponent(assessmentId)}/objective-proposals/'
    '${Uri.encodeComponent(proposalId)}/admission',
    method: 'POST',
    body: {
      'expected_revision': expectedRevision,
      'context_id': contextId,
      if (objectiveId != null && objectiveId.isNotEmpty)
        'objective_id': objectiveId,
    },
    parse: (json) => json,
  );

  /// Decision plus admission. A 404 here is the normal state for a proposal the
  /// entrepreneur has not reviewed yet, not an error.
  @override
  Future<ApiResult<BdjObjectiveDecision>> readDecision({
    required String assessmentId,
    required String proposalId,
    required int expectedRevision,
    required String contextId,
  }) => _call(
    '$_base/${Uri.encodeComponent(assessmentId)}/objective-proposals/'
    '${Uri.encodeComponent(proposalId)}/decision'
    '${_query(expectedRevision, contextId)}',
    parse: BdjObjectiveDecision.fromJson,
  );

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
              'The objective-proposal service could not complete this request.',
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
    } on Object catch (error) {
      // A malformed proposal payload is reported, never rendered as if it were
      // a real proposal.
      return ApiResult<T>.error(
        AssessmentFailure(
          code: 'unexpected_response',
          message: 'The proposal response could not be read: $error',
        ),
      );
    }
  }
}
