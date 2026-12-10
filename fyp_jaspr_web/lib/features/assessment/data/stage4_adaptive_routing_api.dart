/// Stage 4's transport for the governed Adaptive Routing lifecycle.
///
/// This is intentionally a thin port over the existing `/routing-design` API.
/// It does not invent a status, a revision, a binding, a consent hash or an
/// adoption receipt. Every value that authorises an act comes from the owner's
/// explicit control and is re-checked by the server.
library;

import 'dart:math';

import 'package:sitewise_jaspr_web/core/utils/web_api_client.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';

/// The Stage 4 routing operations the UI is allowed to call.
///
/// Keeping this as an interface lets the notifier tests supply recorded server
/// payloads without touching the network or a live owner authorization.
abstract interface class Stage4AdaptiveRoutingPort {
  Future<Map<String, dynamic>> preparePool(
    String assessmentId, {
    int? expectedRevision,
  });
  Future<Map<String, dynamic>> executionPreview(
    String assessmentId,
    int expectedRevision,
  );
  Future<Map<String, dynamic>> grantExecution(
    String assessmentId,
    int expectedRevision,
    String manifestSha256,
    String requestId,
  );
  /// The grant this owner may still execute, or the state that replaced it.
  ///
  /// Read-only. It exists because the authorization's only client-side handle
  /// used to be an in-memory identifier: refreshing the page, changing stage or
  /// restarting the app silently discarded a permission the backend still held,
  /// and the pool then refused a replacement because that live grant made the
  /// execution look already in progress. Asking the server is the only way to
  /// tell "the owner has no grant" from "this browser forgot the grant".
  Future<Map<String, dynamic>> executionAuthorization(
    String assessmentId, {
    int? expectedRevision,
  });
  Future<Map<String, dynamic>> execute(
    String assessmentId,
    String authorizationId,
  );
  Future<Map<String, dynamic>> executionResult(
    String assessmentId,
    String authorizationId,
  );
  Future<Map<String, dynamic>> candidates(String assessmentId);
  Future<Map<String, dynamic>> reviewCandidate(
    String assessmentId,
    String candidateId,
    String receipt,
  );
  Future<Map<String, dynamic>> adoptCandidate(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  );
  Future<Map<String, dynamic>> confirmIndependent(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  );
  Future<Map<String, dynamic>> poolPolicy(
    String assessmentId,
    int expectedRevision,
  );
  Future<Map<String, dynamic>> executionContract(
    String assessmentId,
    int expectedRevision,
  );
  Future<Map<String, dynamic>> policyDraft(
    String assessmentId,
    int expectedRevision,
  );
  Future<Map<String, dynamic>> preparePolicy(
    String assessmentId,
    int expectedRevision,
    Map<String, dynamic> policy,
    List<dynamic> terminalPolicies,
    String receipt,
  );
  Future<Map<String, dynamic>> adoptPolicy(
    String assessmentId,
    int expectedRevision,
    String manifestSha256,
    String receipt,
  );
  Future<List<AdaptiveDesign>> designs(String assessmentId);
}

/// Live adapter over the existing FastAPI routes.
final class ApiStage4AdaptiveRoutingRepository
    implements Stage4AdaptiveRoutingPort {
  const ApiStage4AdaptiveRoutingRepository(this._client);

  final WebApiClient _client;
  static const String _base = '/api/v1/routing-design';

  @override
  Future<Map<String, dynamic>> preparePool(
    String assessmentId, {
    int? expectedRevision,
  }) => _client.get(
    '$_base/assessments/$assessmentId/confirmed-pool-input',
    query: expectedRevision == null
        ? null
        : {'expected_revision': '$expectedRevision'},
  );

  @override
  Future<Map<String, dynamic>> executionPreview(
    String assessmentId,
    int expectedRevision,
  ) => _client.get(
    '$_base/assessments/$assessmentId/confirmed-pool-execution',
    query: {'expected_revision': '$expectedRevision'},
  );

  @override
  Future<Map<String, dynamic>> grantExecution(
    String assessmentId,
    int expectedRevision,
    String manifestSha256,
    String requestId,
  ) => _client.post(
    '$_base/assessments/$assessmentId/confirmed-pool-execution/consent',
    {
      'expected_revision': expectedRevision,
      'manifest_sha256': manifestSha256,
      'granted': true,
      'request_id': requestId,
    },
  );

  @override
  Future<Map<String, dynamic>> executionAuthorization(
    String assessmentId, {
    int? expectedRevision,
  }) => _client.get(
    '$_base/assessments/$assessmentId/confirmed-pool-execution/authorization',
    query: expectedRevision == null
        ? null
        : {'expected_revision': '$expectedRevision'},
  );

  @override
  Future<Map<String, dynamic>> execute(
    String assessmentId,
    String authorizationId,
  ) => _client.post(
    '$_base/assessments/$assessmentId/confirmed-pool-execution/$authorizationId',
    const {},
  );

  @override
  Future<Map<String, dynamic>> executionResult(
    String assessmentId,
    String authorizationId,
  ) => _client.get(
    '$_base/assessments/$assessmentId/confirmed-pool-execution/$authorizationId',
  );

  @override
  Future<Map<String, dynamic>> candidates(String assessmentId) => _client.get(
    '$_base/assessments/$assessmentId/candidates',
  );

  @override
  Future<Map<String, dynamic>> reviewCandidate(
    String assessmentId,
    String candidateId,
    String receipt,
  ) => _client.post(
    '$_base/assessments/$assessmentId/candidates/$candidateId/review',
    {'receipt': receipt},
  );

  @override
  Future<Map<String, dynamic>> adoptCandidate(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  ) => _client.post(
    '$_base/assessments/$assessmentId/candidates/$candidateId/adopt',
    {
      'expected_revision': expectedRevision,
      'receipt': receipt,
      'test_only': false,
    },
  );

  /// CANDIDATE → UNDER_REVIEW, then record the independence confirmation.
  ///
  /// Both steps are required. `confirm-independent` refuses a row that is still
  /// `CANDIDATE` with `RD_INDEPENDENCE_CONFIRMATION_NOT_ELIGIBLE` (HTTP 409),
  /// and `assemble()` only counts a confirmation on an `UNDER_REVIEW` row — so
  /// skipping the review left the design permanently un-adoptable while the
  /// interface still showed a "confirm independence" action.
  ///
  /// The review is sent unconditionally rather than behind a status test: the
  /// candidate's own row status is the authority and the client cannot read it
  /// reliably from a display label. `begin_review` absorbs a repeat for a row
  /// that is already under review, so this is safe to call on either state.
  @override
  Future<Map<String, dynamic>> confirmIndependent(
    String assessmentId,
    String candidateId,
    int expectedRevision,
    String receipt,
  ) async {
    await reviewCandidate(
      assessmentId,
      candidateId,
      'Owner reviewed LIVE independent question in Stage 4.',
    );
    return _client.post(
      '$_base/assessments/$assessmentId/candidates/$candidateId/confirm-independent',
      {
        'expected_revision': expectedRevision,
        'receipt': receipt,
        'test_only': false,
      },
    );
  }

  @override
  Future<Map<String, dynamic>> poolPolicy(
    String assessmentId,
    int expectedRevision,
  ) => _client.get(
    '$_base/assessments/$assessmentId/confirmed-pool-policy',
    query: {'expected_revision': '$expectedRevision'},
  );

  @override
  Future<Map<String, dynamic>> executionContract(
    String assessmentId,
    int expectedRevision,
  ) => _client.get(
    '$_base/assessments/$assessmentId/execution-contract',
    query: {'expected_revision': '$expectedRevision'},
  );

  @override
  Future<Map<String, dynamic>> policyDraft(
    String assessmentId,
    int expectedRevision,
  ) => _client.get(
    '$_base/assessments/$assessmentId/execution-policy/draft',
    query: {'expected_revision': '$expectedRevision'},
  );

  @override
  Future<Map<String, dynamic>> preparePolicy(
    String assessmentId,
    int expectedRevision,
    Map<String, dynamic> policy,
    List<dynamic> terminalPolicies,
    String receipt,
  ) => _client.post(
    '$_base/assessments/$assessmentId/execution-policy/prepare',
    {
      'expected_revision': expectedRevision,
      'policy': policy,
      'terminal_policies': terminalPolicies,
      'receipt': receipt,
    },
  );

  @override
  Future<Map<String, dynamic>> adoptPolicy(
    String assessmentId,
    int expectedRevision,
    String manifestSha256,
    String receipt,
  ) => _client.post(
    '$_base/assessments/$assessmentId/execution-policy/adopt',
    {
      'expected_revision': expectedRevision,
      'manifest_sha256': manifestSha256,
      'approve_evidence_catalogue': true,
      'receipt': receipt,
    },
  );

  @override
  Future<List<AdaptiveDesign>> designs(String assessmentId) async {
    final payload = await _client.get(
      '$_base/assessments/$assessmentId/designs',
    );
    return [
      for (final raw in (payload['designs'] as List?) ?? const [])
        if (raw is Map) AdaptiveDesign.fromJson(raw.cast<String, dynamic>()),
    ];
  }
}

/// One fresh RFC 4122 v4 id per owner grant.
///
/// The server derives the durable authorization id from this request id, so a
/// second review of the same manifest must produce a new decision rather than
/// silently reusing the first one.
String newAdaptiveRoutingRequestId() {
  final random = Random.secure();
  final bytes = List<int>.generate(16, (_) => random.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}
