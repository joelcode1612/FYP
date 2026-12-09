/// Authenticated client for the CQ publication routes (DD-096).
///
/// Verified routes (`api/v1/customer_questionnaire.py`):
///
/// * `GET  /api/v1/cq/publication/{m2_assessment_id}` — preview, writes nothing
/// * `POST /api/v1/cq/publication/{m2_assessment_id}` — publish
///
/// Two facts this client encodes, because getting either wrong produced a
/// control that looked broken:
///
/// * the path parameter is the **M2** assessment id, the same id the composed
///   questionnaire route takes — not the marketplace assessment id;
/// * publication is **not** gated on `CQ_RUNTIME_ENABLED`. Fielding and
///   publication are separate decisions held by separate principals, so a
///   successful publish does not mean respondents can start. [PublicationReport]
///   therefore carries `runtimeActivated` and `productionFieldingAuthorized`
///   and the screen renders both, rather than letting "published" imply
///   "fielding".
///
/// Failures are [ApiResult] values, not thrown errors: the screen must tell
/// "this questionnaire is not publishable" (a state of the document) apart from
/// "the publication service is unavailable" (a state of the deployment).
library;

import 'package:sitewise_jaspr_web/features/assessment/data/assessment_api.dart';
import 'package:sitewise_jaspr_web/features/authentication/data/auth_service.dart';

const String _base = '/api/v1/cq/publication';

/// Refusal codes this client branches on. Wording always comes from the server.
abstract final class Stage5PublicationCodes {
  /// The caller does not own the assessment, or it does not exist. The server
  /// deliberately does not distinguish the two.
  static const assessmentNotFound = 'CQ_PUBLICATION_ASSESSMENT_NOT_FOUND';

  /// A governed stem still has an unresolved slot, so nothing can be rendered.
  /// The server's `message` names *which* declaration is undecided.
  static const slotsUnresolved = 'CQ_PUBLICATION_SLOTS_UNRESOLVED';

  /// The confirmed revision moved, or the business context is stale.
  static const revisionUnconfirmed = 'CQ_PUBLICATION_REVISION_UNCONFIRMED';
  static const contextStale = 'CQ_PUBLICATION_CONTEXT_STALE';
  static const contextUnavailable = 'CQ_PUBLICATION_CONTEXT_UNAVAILABLE';
  static const boundContextUnavailable =
      'CQ_PUBLICATION_BOUND_CONTEXT_UNAVAILABLE';

  /// The questionnaire changed between the preview and the publish. Nothing was
  /// written; reloading the preview is the remedy.
  static const stalePreview = 'CQ_PUBLICATION_STALE_PREVIEW';

  /// No question survived authorisation, so the release would be empty.
  static const noAuthorizedQuestions = 'CQ_PUBLICATION_NO_AUTHORIZED_QUESTIONS';

  /// An adopted routing design could not be applied, so publishing would show
  /// questions the design withholds.
  static const routingDesignStale = 'CQ_PUBLICATION_ROUTING_DESIGN_STALE';

  /// A confirmed question has no current owner routing disposition. Publication
  /// is refused per question until each is reviewed and adopted, or its
  /// independence confirmed.
  static const wholePoolRoutingRequired =
      'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED';

  /// The assessment is already bound to a different release. Rebinding it is a
  /// supersession decision, not something pressing Publish may do (DD-095).
  static const releaseSuperseded = 'CQ_PUBLICATION_RELEASE_SUPERSEDED';

  /// The publisher principal is not configured for this deployment.
  static const targetUnverified = 'CQ_PUBLICATION_TARGET_UNVERIFIED';
  static const disabled = 'CQ_PUBLICATION_DISABLED';

  /// No authenticated actor reached the route.
  static const actorRequired = 'CQ_ACTOR_REQUIRED';
}

/// Why a publication could not proceed, at the granularity the screen renders.
///
/// The server already distinguishes these — `category` is `DOCUMENT` when the
/// owner can fix the cause and `INFRASTRUCTURE` when the deployment cannot
/// publish — but the distinction has to survive the trip through the transport,
/// which carries only `status` and `code`. Classifying on the code keeps one
/// source of truth: the screen never decides *whether* something is wrong, only
/// how to say it.
enum PublicationBlock {
  /// No answer yet, or the request is still in flight.
  unknown,

  /// The questionnaire is not ready: a declaration is undecided, the revision
  /// moved, the composition is empty, or the routing design is stale.
  document,

  /// The revision moved between the preview and the publish.
  stalePreview,

  /// The caller is not signed in, or the credential has expired.
  unauthenticated,

  /// The caller is signed in but does not own this assessment.
  ownership,

  /// This deployment cannot publish at all: no principal, or publication is
  /// switched off.
  unavailable,
}

PublicationBlock publicationBlockFor({int? status, String? code}) {
  if (code == Stage5PublicationCodes.stalePreview) {
    return PublicationBlock.stalePreview;
  }
  if (code == Stage5PublicationCodes.assessmentNotFound) {
    return PublicationBlock.ownership;
  }
  if (code == Stage5PublicationCodes.actorRequired ||
      code == 'api_unavailable' ||
      status == 401 ||
      status == 403) {
    // 403 is also what an ownership failure can answer with, but the server
    // answers ownership with 404 precisely so the two do not collide.
    return PublicationBlock.unauthenticated;
  }
  if (code == Stage5PublicationCodes.targetUnverified ||
      code == Stage5PublicationCodes.disabled ||
      code == Stage5PublicationCodes.releaseSuperseded ||
      (status != null && status >= 500)) {
    return PublicationBlock.unavailable;
  }
  return PublicationBlock.document;
}

/// True when retrying the same request cannot succeed; the reader has to act.
bool isPublicationBlocked(String? code) =>
    code == Stage5PublicationCodes.assessmentNotFound ||
    code == Stage5PublicationCodes.slotsUnresolved ||
    code == Stage5PublicationCodes.noAuthorizedQuestions ||
    code == Stage5PublicationCodes.routingDesignStale ||
    code == Stage5PublicationCodes.wholePoolRoutingRequired ||
    code == Stage5PublicationCodes.stalePreview ||
    code == Stage5PublicationCodes.releaseSuperseded ||
    code == Stage5PublicationCodes.targetUnverified ||
    code == Stage5PublicationCodes.disabled;

/// One item inside a publication blocker — a question, or a routing design.
///
/// The server puts these on `publication_blockers[].blockers`, and they are what
/// makes a refusal actionable: `QUESTION_NOT_AUTHORIZED` names the question and
/// the declarations it needs, `ROUTING_DESIGN_NOT_APPLIED` names the design.
class PublicationBlockerItem {
  const PublicationBlockerItem({
    required this.code,
    this.questionId,
    this.action,
    this.reasons = const <String>[],
  });

  final String code;
  final String? questionId;

  /// The sentence that says what clears this item, when the server sends one.
  final String? action;

  /// The machine reasons, e.g. `STIMULUS_ABSENT`.
  final List<String> reasons;

  factory PublicationBlockerItem.fromJson(Map<String, dynamic> json) {
    final reasons = json['reasons'];
    return PublicationBlockerItem(
      code: json['code'] as String? ?? 'UNKNOWN',
      questionId: json['question_id'] as String?,
      action: json['action'] as String?,
      reasons: reasons is List
          ? reasons.whereType<String>().toList(growable: false)
          : const <String>[],
    );
  }
}

/// One reason this questionnaire may not be written, as the server states it.
///
/// Read from `publication_blockers`, which the preview and the publish derive
/// from the *same* list — so a refusal shown here is the refusal the write would
/// actually raise, not a local guess about it.
class PublicationBlocker {
  const PublicationBlocker({
    required this.code,
    this.message,
    this.items = const <PublicationBlockerItem>[],
    this.requirement,
  });

  final String code;

  /// The PUB-V2 requirement this refusal belongs to, when the server says.
  ///
  /// Publication used to return a flat blocker list with no attribution, so the
  /// panel could not say *which* of the seven requirements a code came from and
  /// fell back to guessing from the code itself.
  final String? requirement;

  /// The actionable sentence, when the server sends one.
  final String? message;

  final List<PublicationBlockerItem> items;

  factory PublicationBlocker.fromJson(Map<String, dynamic> json) {
    final items = json['blockers'];
    return PublicationBlocker(
      code: json['code'] as String? ?? 'UNKNOWN',
      message: json['message'] as String?,
      requirement: json['requirement'] as String?,
      items: items is List
          ? items
                .whereType<Map<String, dynamic>>()
                .map(PublicationBlockerItem.fromJson)
                .toList(growable: false)
          : const <PublicationBlockerItem>[],
    );
  }
}

/// One of the seven PUB-V2 publication requirements, as the server states it.
///
/// Every field is the server's own: the status, the reason codes, the expected
/// condition, the observed condition and the corrective action. This class
/// parses and formats; it never decides whether a requirement is met. That
/// matters because the panel previously re-derived "is this publishable" from a
/// question count, and a count cannot see a refusal whose cause is not a count.
class PublicationRequirement {
  const PublicationRequirement({
    required this.id,
    required this.name,
    required this.status,
    this.reasonCodes = const <String>[],
    this.explanation = '',
    this.expected = '',
    this.observed = '',
    this.correctiveAction = '',
    this.ownerAction = '',
    this.affectedQuestionIds = const <String>[],
    this.policyIds = const <String>[],
  });

  /// `PUB-V2-01` … `PUB-V2-07`.
  final String id;

  /// `Valid assessment`, `Valid confirmed questionnaire`, …
  final String name;

  /// `SATISFIED`, `NOT_SATISFIED`, `UNAVAILABLE` or `NOT_VERIFIED`.
  final String status;
  final List<String> reasonCodes;
  final String explanation;
  final String expected;
  final String observed;
  final String correctiveAction;

  /// `OWNER`, `AUTOMATIC`, `SERVICE` or `NONE`.
  final String ownerAction;
  final List<String> affectedQuestionIds;
  final List<String> policyIds;

  bool get isSatisfied => status == 'SATISFIED';

  /// Infrastructure, not a document defect. Rendered differently because the
  /// remedy is "investigate the service", not "fix the questionnaire".
  bool get isUnavailable => status == 'UNAVAILABLE';

  /// Depends on evidence an earlier requirement has not produced yet.
  bool get isNotVerified => status == 'NOT_VERIFIED';

  /// The number in `PUB-V2-03`, for a compact row label.
  String get ordinal => id.replaceFirst('PUB-V2-', '');

  String get statusLabel => switch (status) {
    'SATISFIED' => 'Satisfied',
    'NOT_SATISFIED' => 'Not satisfied',
    'UNAVAILABLE' => 'Unavailable',
    'NOT_VERIFIED' => 'Not verified',
    _ => status,
  };

  String get ownerActionLabel => switch (ownerAction) {
    'OWNER' => 'Owner action required',
    'AUTOMATIC' => 'Automatic once the earlier requirement clears',
    'SERVICE' => 'Service investigation required',
    _ => 'No action required',
  };

  factory PublicationRequirement.fromJson(Map<String, dynamic> json) =>
      PublicationRequirement(
        id: json['id'] as String? ?? '',
        name: json['name'] as String? ?? '',
        status: json['status'] as String? ?? 'NOT_VERIFIED',
        reasonCodes: _strings(json['reason_codes']),
        explanation: json['explanation'] as String? ?? '',
        expected: json['expected'] as String? ?? '',
        observed: json['observed'] as String? ?? '',
        correctiveAction: json['corrective_action'] as String? ?? '',
        ownerAction: json['owner_action'] as String? ?? '',
        affectedQuestionIds: _strings(json['affected_question_ids']),
        policyIds: _strings(json['policy_ids']),
      );

  static List<String> _strings(Object? raw) => raw is List
      ? raw.whereType<String>().toList(growable: false)
      : const <String>[];
}

/// The server's answer to "what would publishing do", and to "publish".
///
/// One model for both, because the publish response is the preview plus what it
/// wrote: the same fields, the same meaning, plus `releaseState` and
/// `assignments` when a write happened.
class Stage5FieldingApi {
  const Stage5FieldingApi();
  Future<ApiResult<Map<String, dynamic>>> read(
    String assessmentId,
    String campaignId,
  ) => _send(assessmentId, campaignId);
  /// CP-01: the same owner-scoped authority ledger covers three decisions.
  /// FIELDING admits respondents; MEASUREMENT pins the measurement policy;
  /// REPORT_MAPPING binds questions to canonical report sections. None of them
  /// grants report admission, and all require an explicit owner receipt.
  Future<ApiResult<Map<String, dynamic>>> decide(
    String assessmentId,
    String campaignId, {
    String thisScope = 'FIELDING',
    required String manifestHash,
    required bool authorize,
    String? noticeHash,
    Map<String, List<String>>? reportMappings,
  }) => _send(
    assessmentId,
    campaignId,
    body: {
      'scope': thisScope,
      'action': authorize ? 'AUTHORIZE' : 'REVOKE',
      'expected_manifest_hash': manifestHash,
      if (authorize && noticeHash != null) 'expected_notice_hash': noticeHash,
      if (reportMappings != null) 'report_mappings': reportMappings,
      'receipt': authorize
          ? 'Owner explicitly approved $thisScope for this published assessment version in Stage 5.'
          : 'Owner explicitly revoked $thisScope in Stage 5.',
    },
  );
  Future<ApiResult<Map<String, dynamic>>> _send(
    String assessmentId,
    String campaignId, {
    Map<String, dynamic>? body,
  }) async {
    final r = await WebAuth.requestDetailed(
      '/api/v1/cq/assessments/$assessmentId/campaigns/$campaignId/authority',
      method: body == null ? 'GET' : 'POST',
      body: body,
    );
    if (r['ok'] == true && r['body'] is Map<String, dynamic>)
      return ApiResult.success(r['body'] as Map<String, dynamic>);
    return ApiResult.error(
      AssessmentFailure(
        status: r['status'] as int?,
        code: r['code'] as String?,
        message:
            r['message'] as String? ??
            'Customer participation authority could not be read.',
      ),
    );
  }

  /// CP-02: the release-bound privacy terms the consent notice is built from.
  ///
  /// Without a configured draft the server cannot build a notice, so it refuses
  /// even to read the authority state. Saving terms here is what makes an
  /// owner fielding decision possible at all.
  ///
  /// [terms] is typed `dynamic` because the server validates `retention_period`
  /// as an integer: sending the text-field value as a string is refused with
  /// `CQ_PRIVACY_POLICY_TERMS_INVALID`, so the caller converts it.
  Future<ApiResult<Map<String, dynamic>>> savePrivacyTerms(
    String assessmentId,
    String campaignId,
    Map<String, dynamic> terms,
  ) => _sendTo(
    '/api/v1/cq/assessments/$assessmentId/campaigns/$campaignId/privacy-draft',
    body: {'terms': terms},
  );

  /// CP-02: invite a customer by the address the entrepreneur actually knows.
  Future<ApiResult<Map<String, dynamic>>> inviteByEmail(
    String campaignId,
    String email,
  ) => _sendTo(
    '/api/v1/cq/campaigns/$campaignId/participants/by-email',
    body: {'email': email},
  );

  /// CP08: publication, distribution and respondent counts, from committed
  /// records rather than client-side totals.
  Future<ApiResult<Map<String, dynamic>>> readDistribution(
    String assessmentId,
    String campaignId,
  ) => _sendTo(
    '/api/v1/cq/assessments/$assessmentId/campaigns/$campaignId/distribution',
  );

  /// CP08: Retry Distribution. Idempotent on the server -- a retry adds only
  /// the participants that are still missing and never writes a second FIELDING
  /// event.
  Future<ApiResult<Map<String, dynamic>>> retryDistribution(
    String assessmentId,
    String campaignId,
  ) => _sendTo(
    '/api/v1/cq/assessments/$assessmentId/campaigns/$campaignId/distribution/retry',
    body: const <String, dynamic>{},
  );

  Future<ApiResult<Map<String, dynamic>>> _sendTo(
    String path, {
    Map<String, dynamic>? body,
  }) async {
    final r = await WebAuth.requestDetailed(
      path,
      method: body == null ? 'GET' : 'POST',
      body: body,
    );
    if (r['ok'] == true && r['body'] is Map<String, dynamic>)
      return ApiResult.success(r['body'] as Map<String, dynamic>);
    return ApiResult.error(
      AssessmentFailure(
        status: r['status'] as int?,
        code: r['code'] as String?,
        message: r['message'] as String? ?? 'The request was refused.',
      ),
    );
  }
}

class PublicationReport {
  const PublicationReport({
    required this.state,
    required this.releaseId,
    required this.manifestHash,
    required this.questionCount,
    required this.authorizedCount,
    required this.excludedCount,
    required this.alreadyPublished,
    required this.authorizedQuestionIds,
    required this.sourceClass,
    required this.principal,
    required this.productionFieldingAuthorized,
    required this.runtimeActivated,
    this.releaseState,
    this.assignments,
    this.campaignId,
    this.campaignReleaseMatches,
    this.bindingRevision,
    this.bindingConfirmationId,
    this.publicationEligible,
    this.publicationBlockers = const <PublicationBlocker>[],
    this.requirements = const <PublicationRequirement>[],
    this.requirementVerdict,
    this.outstanding = const <String>[],
    this.verifiedAt,
    this.correlationId,
  });

  /// `PREVIEW`, `PUBLISHED` or `ALREADY_PUBLISHED`.
  final String state;
  final String releaseId;
  final String manifestHash;
  final int questionCount;
  final int authorizedCount;
  final int excludedCount;
  final bool alreadyPublished;
  final List<String> authorizedQuestionIds;
  final String sourceClass;

  /// The database principal that performed the operation. Rendered because it
  /// is the separation this route exists to provide.
  final String principal;

  /// Both false by construction while customer fielding is disabled. They are
  /// fields rather than assumptions so the screen cannot imply otherwise.
  final bool productionFieldingAuthorized;
  final bool runtimeActivated;

  final String? releaseState;
  final int? assignments;
  final String? campaignId;
  final bool? campaignReleaseMatches;

  /// The confirmed revision this report describes, from `binding`.
  ///
  /// Read from the server rather than from the page, so the value the publish is
  /// bound to is the revision the *release* was built from — the two are the same
  /// number only while the confirmation has not moved.
  final int? bindingRevision;

  /// The confirmation the release was built from, from `binding`.
  final String? bindingConfirmationId;

  /// The server's own verdict on whether this document may be written.
  ///
  /// `null` means the server did not send one (an older build), which is treated
  /// as "not established" rather than as permission.
  final bool? publicationEligible;

  /// Every reason the write would be refused, in the server's own words.
  ///
  /// The preview and the publish compute this from one list, so what is rendered
  /// here is what the next request would raise — including refusals that are
  /// invisible in the counts, such as an adopted routing design that could not
  /// be applied.
  final List<PublicationBlocker> publicationBlockers;

  /// The seven PUB-V2 requirements, in contract order, as the server verified
  /// them. This is the panel's only source for the checklist.
  final List<PublicationRequirement> requirements;

  /// `ELIGIBLE`, `NOT_ELIGIBLE` or `SERVICE_UNAVAILABLE`.
  final String? requirementVerdict;

  /// The identifiers of the requirements that are not satisfied.
  final List<String> outstanding;

  /// When the backend performed this verification, and the request correlation
  /// id it can be traced by.
  final String? verifiedAt;
  final String? correlationId;

  int get requirementsSatisfied =>
      requirements.where((requirement) => requirement.isSatisfied).length;

  int get requirementsTotal => requirements.isEmpty ? 7 : requirements.length;

  /// The unsatisfied rows, in contract order.
  List<PublicationRequirement> get outstandingRequirements => requirements
      .where((requirement) => !requirement.isSatisfied)
      .toList(growable: false);

  bool get isPublished => state == 'PUBLISHED';

  /// True only when the *persisted* receipt is present, not merely when the
  /// request was accepted.
  ///
  /// A `200` with `state: PUBLISHED` but no release id, no manifest digest or no
  /// assignment count is not evidence that anything was written: the release id
  /// and the manifest digest are the receipt, and `assignments` is the count the
  /// publication transaction actually committed. The screen claims success on
  /// this getter and on nothing else (Stage 5 §9).
  bool get receiptVerified =>
      isPublished &&
      releaseId.isNotEmpty &&
      manifestHash.isNotEmpty &&
      (assignments ?? 0) > 0;

  /// A `GET` preview reports `state: 'PREVIEW'` with `already_published: true`;
  /// only a `POST` answers `state: 'ALREADY_PUBLISHED'`. Reading the state alone
  /// therefore never recognised a published document on read, so the row said
  /// "Available" for a release that already exists.
  bool get isAlreadyPublished =>
      alreadyPublished || state == 'ALREADY_PUBLISHED';

  /// True when this questionnaire can be published now.
  ///
  /// Read from the server's [publicationEligible], which is derived from the
  /// same list `publish` raises on. It is deliberately **not** re-derived here:
  /// the previous rule was `authorizedCount > 0`, and a count cannot see a
  /// refusal whose cause is not a count. An adopted routing design that could
  /// not be applied is exactly that case — every question authorized, the write
  /// refused, and the button enabled to offer it.
  ///
  /// Fail-closed where the server said nothing: `null` is not permission.
  ///
  /// `already_published` must **not** close this gate. Publishing is idempotent
  /// by `manifest_hash`: publishing an already-published document returns
  /// `ALREADY_PUBLISHED` and writes nothing. Excluding it made a published
  /// questionnaire render as "Not publishable" with the button disabled, which
  /// is the opposite of the truth. Fielding is a separate axis, reported by
  /// [productionFieldingAuthorized] and [runtimeActivated].
  bool get isPublishable =>
      publicationEligible == true &&
      (state == 'PREVIEW' || state == 'ALREADY_PUBLISHED');

  factory PublicationReport.fromJson(Map<String, dynamic> json) {
    final campaign = json['campaign'];
    final binding = json['binding'];
    final ids = json['authorized_question_ids'];
    final requirements = json['publication_requirements'];
    final summary = json['publication_requirement_summary'];
    final verification = json['publication_verification'];
    return PublicationReport(
      state: json['state'] as String? ?? 'UNKNOWN',
      releaseId: json['release_id'] as String? ?? '',
      manifestHash: json['manifest_hash'] as String? ?? '',
      questionCount: (json['question_count'] as num?)?.toInt() ?? 0,
      authorizedCount: (json['authorized_count'] as num?)?.toInt() ?? 0,
      excludedCount: (json['excluded_count'] as num?)?.toInt() ?? 0,
      alreadyPublished: json['already_published'] == true,
      authorizedQuestionIds: ids is List
          ? ids.whereType<String>().toList(growable: false)
          : const <String>[],
      sourceClass: json['source_class'] as String? ?? '',
      principal: json['principal'] as String? ?? '',
      productionFieldingAuthorized:
          json['production_fielding_authorized'] == true,
      runtimeActivated: json['runtime_activated'] == true,
      releaseState: json['release_state'] as String?,
      assignments: (json['assignments'] as num?)?.toInt(),
      campaignId: campaign is Map<String, dynamic>
          ? campaign['campaign_id'] as String?
          : null,
      campaignReleaseMatches: campaign is Map<String, dynamic>
          ? campaign['release_matches'] == true
          : null,
      bindingRevision: binding is Map<String, dynamic>
          ? (binding['assessment_revision'] as num?)?.toInt()
          : null,
      bindingConfirmationId: binding is Map<String, dynamic>
          ? binding['confirmation_id'] as String?
          : null,
      publicationEligible: json['publication_eligible'] is bool
          ? json['publication_eligible'] as bool
          : null,
      publicationBlockers: _blockers(json['publication_blockers']),
      requirements: requirements is List
          ? requirements
                .whereType<Map<String, dynamic>>()
                .map(PublicationRequirement.fromJson)
                .toList(growable: false)
          : const <PublicationRequirement>[],
      requirementVerdict: summary is Map<String, dynamic>
          ? summary['verdict'] as String?
          : null,
      outstanding: summary is Map<String, dynamic> && summary['outstanding'] is List
          ? (summary['outstanding'] as List).whereType<String>().toList(
              growable: false,
            )
          : const <String>[],
      verifiedAt: verification is Map<String, dynamic>
          ? verification['verified_at'] as String?
          : null,
      correlationId: verification is Map<String, dynamic>
          ? verification['correlation_id'] as String?
          : null,
    );
  }

  static List<PublicationBlocker> _blockers(Object? raw) {
    if (raw is! List) return const <PublicationBlocker>[];
    return raw
        .whereType<Map<String, dynamic>>()
        .map(PublicationBlocker.fromJson)
        .toList(growable: false);
  }
}

/// Transport port, so a component test can render a recorded report without
/// reaching the network.
abstract interface class Stage5PublicationPort {
  Future<ApiResult<PublicationReport>> preview({required String assessmentId});

  /// Publishes, optionally binding the request to what was previewed.
  ///
  /// The two expected values are the caller's statement of *which* instrument it
  /// is publishing. They are optional because the server treats an absent
  /// binding as "no binding requested", so a caller that omits them keeps the
  /// behaviour it had; this screen always passes them, so a confirmation made in
  /// another tab is refused instead of silently publishing a different
  /// questionnaire than the one on screen.
  Future<ApiResult<PublicationReport>> publish({
    required String assessmentId,
    int? expectedRevision,
    String? expectedManifestHash,
  });
}

final class Stage5PublicationApi implements Stage5PublicationPort {
  const Stage5PublicationApi();

  /// The respondent target configured **before** publication (PUB-V2-07).
  ///
  /// The post-publication control is campaign-scoped, and a campaign only exists
  /// once a release has been written. Verifying the target through it would make
  /// publication depend on a successful publication, so the same number has a
  /// pre-publication home and this client reads it. One control, one number.
  Future<ApiResult<Map<String, dynamic>>> readTarget(String assessmentId) =>
      _target('/api/v1/cq/assessments/$assessmentId/publication/target');

  /// [requestId] makes the save idempotent: a retried request returns the stored
  /// row instead of writing the same figure twice.
  Future<ApiResult<Map<String, dynamic>>> saveTarget(
    String assessmentId,
    int quantity, {
    required String requestId,
  }) => _target(
    '/api/v1/cq/assessments/$assessmentId/publication/target',
    body: {'respondent_target': quantity, 'request_id': requestId},
  );

  Future<ApiResult<Map<String, dynamic>>> _target(
    String path, {
    Map<String, dynamic>? body,
  }) async {
    final response = await WebAuth.requestDetailed(
      path,
      method: body == null ? 'GET' : 'PUT',
      body: body,
    );
    if (response['ok'] == true && response['body'] is Map<String, dynamic>) {
      return ApiResult<Map<String, dynamic>>.success(
        response['body'] as Map<String, dynamic>,
      );
    }
    return ApiResult<Map<String, dynamic>>.error(
      AssessmentFailure(
        status: response['status'] as int?,
        code: response['code'] as String?,
        message:
            response['message'] as String? ??
            'The respondent target could not be read or saved.',
      ),
    );
  }

  @override
  Future<ApiResult<PublicationReport>> preview({
    required String assessmentId,
  }) => _send(assessmentId, 'GET');

  @override
  Future<ApiResult<PublicationReport>> publish({
    required String assessmentId,
    int? expectedRevision,
    String? expectedManifestHash,
  }) => _send(
    assessmentId,
    'POST',
    body: <String, dynamic>{
      // An empty object is still sent when nothing is bound: the route declares
      // a body model with `extra='forbid'`, so the client states "no options"
      // explicitly and a future attempt to pass one is refused by the server
      // rather than silently ignored.
      // Null-aware entry: an unbound preview sends no key at all, which is what
      // the server reads as "no binding requested".
      'expected_revision': ?expectedRevision,
      if (expectedManifestHash != null && expectedManifestHash.isNotEmpty)
        'expected_manifest_hash': expectedManifestHash,
    },
  );

  Future<ApiResult<PublicationReport>> _send(
    String assessmentId,
    String method, {
    Map<String, dynamic>? body,
  }) async {
    final path = '$_base/${Uri.encodeComponent(assessmentId)}';
    final response = await WebAuth.requestDetailed(
      path,
      method: method,
      body: method == 'POST' ? (body ?? const <String, dynamic>{}) : null,
    );
    if (response['ok'] != true) {
      return ApiResult<PublicationReport>.error(
        AssessmentFailure(
          status: response['status'] as int?,
          code: response['code'] as String?,
          message:
              response['message'] as String? ??
              'The publication request could not be completed.',
        ),
      );
    }
    final payload = response['body'];
    if (payload is! Map<String, dynamic>) {
      return ApiResult<PublicationReport>.error(
        const AssessmentFailure(
          code: 'unexpected_response',
          message:
              'The server returned a publication report this page cannot '
              'read.',
        ),
      );
    }
    try {
      return ApiResult<PublicationReport>.success(
        PublicationReport.fromJson(payload),
      );
    } on Object catch (error) {
      return ApiResult<PublicationReport>.error(
        AssessmentFailure(
          code: 'unexpected_response',
          message: 'The publication report could not be read: $error',
        ),
      );
    }
  }
}
