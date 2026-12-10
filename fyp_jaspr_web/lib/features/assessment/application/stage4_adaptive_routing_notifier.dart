/// Stage 4 state for the Adaptive Routing preparation workflow.
///
/// The generation notifier owns questions. This notifier owns the separate,
/// owner-authorized chain that starts from the confirmed question pool:
/// prepare → disclose → consent → execute → review → adopt → EGD-CS policy.
/// Nothing here adopts a design silently, calls a cloud model before an explicit
/// grant, or treats a failed read as an empty result.
library;

import 'package:jaspr_riverpod/jaspr_riverpod.dart';

import 'package:sitewise_jaspr_web/core/utils/web_api_client.dart';
import 'package:sitewise_jaspr_web/features/assessment/application/stage4_development_notifier.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';
import 'package:sitewise_jaspr_web/features/assessment/data/stage4_adaptive_routing_api.dart';

final stage4AdaptiveRoutingPortsProvider =
    Provider<Stage4AdaptiveRoutingPort>(
  (ref) => const ApiStage4AdaptiveRoutingRepository(WebApiClient()),
);

/// What the owner can do about the Adaptive Routing dispatch right now.
///
/// These are the backend's own authorization states, named once for the
/// interface. They are deliberately not collapsed: "a consent was recorded" and
/// "a call is running" were the same value before, which is why recording a
/// consent made the panel report an execution already in progress.
enum Stage4ExecutionStatus {
  /// Nothing has been granted for this pool.
  consentRequired('Consent required'),

  /// A grant exists, describes this exact pool, and has not been spent.
  consentRecorded('Consent recorded — ready to execute'),

  /// An attempt was spent and has not been accounted for, inside its timeout.
  processing('Processing'),

  /// A usable design was recorded for this pool.
  completed('Completed'),

  /// A call completed and produced nothing usable. The grant is spent.
  failed('Failed — no usable design'),

  /// An attempt was spent and no answer was recorded. Never re-dispatch blind.
  reconciliationRequired('Reconciliation required'),

  /// The grant was not spent and its window has closed. Nothing was sent.
  expired('Consent expired'),

  /// The grant no longer describes this pool, prompt or context.
  outdated('Consent outdated');

  const Stage4ExecutionStatus(this.label);

  final String label;

  /// True when a new dispatch must not start in this state.
  bool get blocksDispatch =>
      this == processing ||
      this == completed ||
      this == reconciliationRequired ||
      this == consentRecorded;

  /// True when a fresh consent is the correct next action.
  bool get acceptsNewConsent =>
      this == consentRequired || this == expired || this == outdated ||
      this == failed;
}

/// Maps the backend's `consent_state` onto the interface's vocabulary.
///
/// An unrecognised state is reported as [Stage4ExecutionStatus.consentRequired]
/// only when the backend also says a consent may be recorded. Anything else is
/// reported as reconciliation, because offering a consent the server would
/// refuse is worse than asking the owner to wait.
Stage4ExecutionStatus stage4ExecutionStatusOf(
  String? consentState, {
  required bool consentAllowed,
  required bool hasAuthorization,
}) {
  switch (consentState) {
    case 'AUTHORIZED':
      return Stage4ExecutionStatus.consentRecorded;
    case 'PROCESSING':
      return Stage4ExecutionStatus.processing;
    case 'COMPLETED':
      return Stage4ExecutionStatus.completed;
    case 'FAILED':
      return Stage4ExecutionStatus.failed;
    case 'UNKNOWN_OUTCOME':
      return Stage4ExecutionStatus.reconciliationRequired;
    case 'EXPIRED':
      return Stage4ExecutionStatus.expired;
    case 'OUTDATED':
      return Stage4ExecutionStatus.outdated;
    case 'CONSENT_REQUIRED':
      return Stage4ExecutionStatus.consentRequired;
    default:
      return consentAllowed && !hasAuthorization
          ? Stage4ExecutionStatus.consentRequired
          : Stage4ExecutionStatus.reconciliationRequired;
  }
}

final class Stage4AdaptiveRoutingState {
  const Stage4AdaptiveRoutingState({
    this.binding,
    this.loading = false,
    this.busy,
    this.poolInput,
    this.executionPreview,
    this.authorizationId,
    this.executionResult,
    this.authorizationRecovery,
    this.candidates = const [],
    this.designs = const [],
    this.poolPolicy,
    this.executionContract,
    this.policyDraft,
    this.preparedPolicy,
    this.sourceErrors = const {},
    this.consentAcknowledged = false,
    this.executeAcknowledged = false,
    this.policyAcknowledged = false,
    this.busyCandidates = const {},
    this.message,
    this.actionFailed = false,
  });

  static const initial = Stage4AdaptiveRoutingState();

  final Stage4DevelopmentArgs? binding;
  final bool loading;

  /// Human-readable label for the single running owner action, when any.
  final String? busy;

  final Map<String, dynamic>? poolInput;
  final Map<String, dynamic>? executionPreview;

  /// The durable authorization returned by an explicit owner consent grant.
  /// It is never set by preparation, preview, page load or readback.
  final String? authorizationId;
  final Map<String, dynamic>? executionResult;

  /// The server's answer to "does this owner still hold a usable grant?".
  ///
  /// Populated by [Stage4AdaptiveRoutingNotifier.recoverAuthorization] and used
  /// only to report state when the fuller preview could not be read. It is
  /// never treated as permission: [authorizationId] stays the only handle, and
  /// the server re-verifies it on execute.
  final Map<String, dynamic>? authorizationRecovery;

  final List<Map<String, dynamic>> candidates;
  final List<AdaptiveDesign> designs;
  final Map<String, dynamic>? poolPolicy;
  final Map<String, dynamic>? executionContract;
  final Map<String, dynamic>? policyDraft;
  final Map<String, dynamic>? preparedPolicy;

  /// Per-source read failures. A failed design read must not erase a good
  /// execution-contract read, so the panel renders each source separately.
  final Map<String, String> sourceErrors;

  final bool consentAcknowledged;
  final bool executeAcknowledged;
  final bool policyAcknowledged;
  final Set<String> busyCandidates;
  final String? message;
  final bool actionFailed;

  bool get hasBinding => binding != null;

  bool get confirmedPoolReady {
    final count = poolInput?['confirmed_question_count'];
    return count is int && count > 0;
  }

  bool get consentReady => executionPreview?['ready_for_consent'] == true;

  /// The server's authorization verdict, from whichever authoritative read
  /// succeeded most recently.
  ///
  /// Never derived from `authorizationId != null`: an expired or pool-mismatched
  /// grant still has an id, and reading that as "ready to execute" is exactly
  /// the confusion this state exists to remove.
  String get executionConsentState =>
      _consentStateOf(executionPreview) ??
      _consentStateOf(authorizationRecovery) ??
      'CONSENT_REQUIRED';

  static String? _consentStateOf(Map<String, dynamic>? payload) {
    final raw = payload?['consent_state'];
    return raw is String && raw.isNotEmpty ? raw : null;
  }

  /// The authorization record the server says is still executable, if any.
  Map<String, dynamic>? get recoverableAuthorization {
    for (final payload in [executionPreview, authorizationRecovery]) {
      final raw = payload?['authorization'];
      if (raw is Map) return Map<String, dynamic>.from(raw);
    }
    return null;
  }

  /// True when the previous grant cannot be reused and a fresh one is required.
  bool get renewalRequired =>
      executionPreview?['renewal_required'] == true ||
      authorizationRecovery?['renewal_required'] == true;

  /// The refusal code that retired the previous grant, if one did.
  String? get renewalReason {
    final fromPreview = executionPreview?['renewal_reason'];
    if (fromPreview is String && fromPreview.isNotEmpty) return fromPreview;
    final fromRecovery = authorizationRecovery?['renewal_reason'];
    if (fromRecovery is String && fromRecovery.isNotEmpty) return fromRecovery;
    return null;
  }

  /// When the recorded grant stops being executable.
  DateTime? get authorizationExpiresAt {
    final raw = recoverableAuthorization?['expires_at'];
    if (raw is! String || raw.isEmpty) return null;
    return DateTime.tryParse(raw)?.toLocal();
  }

  /// Whole seconds left before the recorded grant expires.
  int? get authorizationSecondsRemaining {
    final raw = recoverableAuthorization?['seconds_remaining'];
    if (raw is int) return raw;
    if (raw is num) return raw.toInt();
    final expiry = authorizationExpiresAt;
    if (expiry == null) return null;
    final left = expiry.difference(DateTime.now()).inSeconds;
    return left < 0 ? 0 : left;
  }

  /// What the owner can do about the dispatch, in the interface's vocabulary.
  Stage4ExecutionStatus get executionStatus => stage4ExecutionStatusOf(
    executionConsentState,
    consentAllowed: consentReady,
    hasAuthorization: authorizationId != null,
  );

  bool get wholePoolReady => poolPolicy?['ready'] == true;

  /// The server's verdict that this exact pool already has valid routing
  /// results, so another generation is not offered.
  ///
  /// `prepare()` computes it from `adaptive_execution_state()`, and
  /// `execution_preview()` turns it into `RD_ADAPTIVE_RESULTS_ALREADY_CURRENT`,
  /// which clears `ready_for_consent`. The client only reads it: re-deriving
  /// "this pool is unchanged" here would be a second answer to a question the
  /// server already answers against the exact question versions and context
  /// digest.
  bool get reuseExistingResults => poolInput?['reuse_existing_results'] == true;

  /// Results recorded for a different pool, question version or research
  /// context. They are preserved for reference and are never authority for
  /// this revision.
  int get outdatedResultCount {
    final value = poolInput?['outdated_result_count'];
    return value is int ? value : 0;
  }

  /// The exact refusal codes the execution disclosure reported.
  ///
  /// Consent cannot be granted while any of them stands, so the panel explains
  /// these rather than leaving a disabled control unexplained.
  List<String> get consentBlockers => [
    for (final raw in (executionPreview?['blockers'] as List?) ?? const [])
      if (raw is String) raw,
  ];

  bool get policyAdopted =>
      executionContract?['ready_set_policy_adopted'] == true;

  /// Row UUIDs whose independence the backend already reports as applied.
  ///
  /// The design cards are the only payload that carries both an identifier and
  /// the applied verdict for an independent question, so the review queue reads
  /// them from here rather than assuming a confirmation happened.
  ///
  /// **The value is the database row UUID, not the logical candidate label.**
  /// The card composer emits `provenance['candidate_id'] = str(row['id'])`, so
  /// despite the key's name this is the `id` column. The review queue must test
  /// membership with [stage4CandidateRowId] — the row's own `id` — or every
  /// confirmed question would be offered confirmation again after a readback.
  Set<String> get confirmedIndependentCandidates => {
    for (final design in designs)
      if (design.independent && design.applied)
        if (design.provenance['candidate_id'] case final String id)
          if (id.trim().isNotEmpty) id.trim(),
  };

  List<Map<String, dynamic>> get reviewCandidates => [
    for (final row in candidates)
      if (row['status'] == 'CANDIDATE' || row['status'] == 'UNDER_REVIEW') row,
  ];

  /// Requirements are grouped by the operation each one actually gates.
  ///
  /// Four different reads report requirements, and they are not
  /// interchangeable. A restriction on *regenerating* the pool says nothing
  /// about whether the routing dispositions already recorded can be adopted,
  /// and a consent code for a *new* cloud dispatch is not evidence that
  /// whole-pool routing is incomplete. Concatenating them into one list made
  /// every one of them read as a completion blocker.
  ///
  /// Each scope is therefore kept separate, and completion is derived from
  /// [routingBlockers] and [contractBlockers] only.
  List<Map<String, dynamic>> _stringsOf(Object? payload) => [
    for (final raw in (payload as List?) ?? const [])
      if (raw is String) {'reason': raw},
  ];

  /// Requirements that gate preparing or regenerating the confirmed pool.
  ///
  /// `confirmed-pool-input` reports the execution-scope codes too, so this list
  /// filters them out. They describe the *dispatch* operation, and leaving them
  /// here is precisely what made a current, fully resolved pool look like it
  /// was blocking its own adoption.
  List<Map<String, dynamic>> get preparationBlockers => [
    for (final row in _stringsOf(poolInput?['blockers']))
      if (!isExecutionScopeCode('${row['reason']}')) row,
  ];

  /// Requirements that gate one *new* cloud execution, wherever the server
  /// reported them.
  ///
  /// `RD_FRESH_EXECUTION_CONSENT_REQUIRED` and
  /// `RD_ADAPTIVE_RESULTS_ALREADY_CURRENT` live here. When the pool already has
  /// current results there is nothing left to authorise, so these are stated as
  /// execution facts and never as completion blockers.
  List<Map<String, dynamic>> get executionBlockers => [
    for (final row in _stringsOf(poolInput?['blockers']))
      if (isExecutionScopeCode('${row['reason']}')) row,
    ..._stringsOf(executionPreview?['blockers']),
  ];

  /// Requirements that gate whole-pool routing adoption. This is the only
  /// preparation-scope list that decides Section 2 completion.
  List<Map<String, dynamic>> get routingBlockers => [
    for (final raw in (poolPolicy?['blockers'] as List?) ?? const [])
      if (raw is Map)
        Map<String, dynamic>.from(raw)
      else if (raw is String)
        {'reason': raw},
  ];

  /// Requirements that gate EGD-CS policy adoption. The only list that decides
  /// Section 3 completion alongside the adoption verdict itself.
  List<Map<String, dynamic>> get contractBlockers =>
      _stringsOf(executionContract?['blockers']);

  /// Every requirement the server reported, for the technical details view
  /// only. Completion never reads this union.
  List<Map<String, dynamic>> get blockers => [
    ...preparationBlockers,
    ...executionBlockers,
    ...routingBlockers,
    ...contractBlockers,
  ];

  /// Whether a code belongs to the execution scope rather than completion.
  ///
  /// The two codes below are the ones the acceptance report saw presented as
  /// completion blockers. They are classified here once so the panel and the
  /// details view cannot disagree.
  ///
  /// The authorization-state codes are execution scope for the same reason: an
  /// expired consent, an unknown outcome or a spent grant each describe whether
  /// *another dispatch* may start. They say nothing about whether the routing
  /// already recorded is complete, and leaving them in the preparation list is
  /// what once made a finished pool look like it was blocking its own adoption.
  static bool isExecutionScopeCode(String code) =>
      code == 'RD_FRESH_EXECUTION_CONSENT_REQUIRED' ||
      code == 'RD_ADAPTIVE_RESULTS_ALREADY_CURRENT' ||
      code == 'RD_ADAPTIVE_EXECUTION_IN_PROGRESS' ||
      code == 'RD_ADAPTIVE_OUTCOME_UNKNOWN' ||
      code == 'RD_ADAPTIVE_EXECUTION_FAILED' ||
      code == 'RD_POOL_AUTHORIZATION_EXPIRED' ||
      code == 'RD_POOL_AUTHORIZATION_OUTDATED' ||
      code == 'RD_POOL_AUTHORIZATION_SUPERSEDED';

  Stage4AdaptiveRoutingState copyWith({
    Stage4DevelopmentArgs? binding,
    bool? loading,
    String? busy,
    bool clearBusy = false,
    Map<String, dynamic>? poolInput,
    bool clearPoolInput = false,
    Map<String, dynamic>? executionPreview,
    bool clearExecutionPreview = false,
    String? authorizationId,
    bool clearAuthorizationId = false,
    Map<String, dynamic>? executionResult,
    bool clearExecutionResult = false,
    Map<String, dynamic>? authorizationRecovery,
    List<Map<String, dynamic>>? candidates,
    List<AdaptiveDesign>? designs,
    Map<String, dynamic>? poolPolicy,
    bool clearPoolPolicy = false,
    Map<String, dynamic>? executionContract,
    bool clearExecutionContract = false,
    Map<String, dynamic>? policyDraft,
    bool clearPolicyDraft = false,
    Map<String, dynamic>? preparedPolicy,
    bool clearPreparedPolicy = false,
    Map<String, String>? sourceErrors,
    bool clearSourceErrors = false,
    bool? consentAcknowledged,
    bool? executeAcknowledged,
    bool? policyAcknowledged,
    Set<String>? busyCandidates,
    String? message,
    bool clearMessage = false,
    bool? actionFailed,
  }) => Stage4AdaptiveRoutingState(
    binding: binding ?? this.binding,
    loading: loading ?? this.loading,
    busy: clearBusy ? null : (busy ?? this.busy),
    poolInput: clearPoolInput ? null : (poolInput ?? this.poolInput),
    executionPreview: clearExecutionPreview
        ? null
        : (executionPreview ?? this.executionPreview),
    authorizationId: clearAuthorizationId
        ? null
        : (authorizationId ?? this.authorizationId),
    executionResult: clearExecutionResult
        ? null
        : (executionResult ?? this.executionResult),
    authorizationRecovery:
        authorizationRecovery ?? this.authorizationRecovery,
    candidates: candidates ?? this.candidates,
    designs: designs ?? this.designs,
    poolPolicy: clearPoolPolicy ? null : (poolPolicy ?? this.poolPolicy),
    executionContract: clearExecutionContract
        ? null
        : (executionContract ?? this.executionContract),
    policyDraft: clearPolicyDraft ? null : (policyDraft ?? this.policyDraft),
    preparedPolicy: clearPreparedPolicy
        ? null
        : (preparedPolicy ?? this.preparedPolicy),
    sourceErrors: clearSourceErrors
        ? const {}
        : (sourceErrors ?? this.sourceErrors),
    consentAcknowledged: consentAcknowledged ?? this.consentAcknowledged,
    executeAcknowledged: executeAcknowledged ?? this.executeAcknowledged,
    policyAcknowledged: policyAcknowledged ?? this.policyAcknowledged,
    busyCandidates: busyCandidates ?? this.busyCandidates,
    message: clearMessage ? null : (message ?? this.message),
    actionFailed: actionFailed ?? this.actionFailed,
  );
}

/// The database row UUID of a routing candidate — the only identifier the
/// lifecycle endpoints accept.
///
/// `GET …/candidates` returns two identifiers per row, and they are not
/// interchangeable:
///
/// - `id` — the `project1.routing_design_candidates` primary key, a UUID.
/// - `candidate_id` — a logical label the model assigns for traceability. It is
///   a `text` column and is frequently **not** a UUID (`cand-17`, `C03`, …).
///
/// Every review, adopt, reject, withdraw, supersede, stale and
/// confirm-independent route declares `candidate_id: UUID` and resolves the row
/// by primary key, so a logical label is rejected as malformed before any
/// handler runs. There is deliberately no fallback: falling back to
/// `candidate_id` would produce a request the server must refuse, and the two
/// identifiers must not be allowed to drift apart per call site.
///
/// Returns an empty string when the row carries no `id`; callers must then
/// offer no lifecycle control rather than address the row by label.
String stage4CandidateRowId(Map<String, dynamic> candidate) {
  final id = candidate['id'];
  return id is String ? id.trim() : '';
}

/// Why a candidate is offered a particular decision control.
///
/// [confirmedIndependent] carries the row UUIDs whose independence the backend
/// already reports as applied. Confirming independence writes an event and
/// leaves the candidate at `UNDER_REVIEW`, so the row stays in the review queue
/// for ever; without this set the queue would keep offering an act that has
/// already been performed.
///
/// Membership is tested with [stage4CandidateRowId] because the design cards
/// publish the row UUID under `provenance['candidate_id']`. Testing the row's
/// logical label here would never match, and the confirmation control would be
/// offered again after every readback.
String stage4RoutingCandidateAction(
  Map<String, dynamic> candidate, {
  Set<String> confirmedIndependent = const {},
}) {
  final status = candidate['status'];
  if (status == 'CANDIDATE') return 'review';
  if (status != 'UNDER_REVIEW') return '';
  if (candidate['decision'] == 'PROPOSE') return 'adopt';
  if (candidate['abstention_code'] == 'INDEPENDENT_QUESTION') {
    final rowId = stage4CandidateRowId(candidate);
    if (rowId.isEmpty) return '';
    if (confirmedIndependent.contains(rowId)) return '';
    return 'independent';
  }
  return '';
}

class Stage4AdaptiveRoutingNotifier
    extends Notifier<Stage4AdaptiveRoutingState> {
  Stage4AdaptiveRoutingPort get _ports =>
      ref.read(stage4AdaptiveRoutingPortsProvider);

  @override
  Stage4AdaptiveRoutingState build() => Stage4AdaptiveRoutingState.initial;

  /// Binds one confirmed Stage 4 pool. A different revision is a different
  /// authority set, so all prior grants, drafts and results are discarded.
  Future<void> bind(
    Stage4DevelopmentArgs args, {
    bool refresh = false,
  }) async {
    if (state.binding == args && !refresh && !state.loading) return;
    state = Stage4AdaptiveRoutingState(binding: args, loading: true);
    await _readAll();
    if (ref.mounted) state = state.copyWith(loading: false);
  }

  Future<void> refresh() async {
    final args = state.binding;
    if (args == null) return;
    await _readAll();
  }

  Future<void> _readAll() async {
    await _readPool();
    await _readPreview();
    await _readCandidates();
    await _readDesigns();
    await _readPolicy();
    await _readContract();
  }

  Future<void> _readPool() async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.preparePool(
        args.assessmentId,
        expectedRevision: args.expectedRevision,
      );
      if (ref.mounted) {
        state = state.copyWith(
          poolInput: value,
          sourceErrors: _without('pool'),
        );
      }
    } catch (error) {
      _sourceError('pool', error);
    }
  }

  Future<void> _readPreview() async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.executionPreview(
        args.assessmentId,
        args.expectedRevision,
      );
      if (!ref.mounted) return;
      final grant = _grantIdOf(value);
      state = state.copyWith(
        executionPreview: value,
        // The server is the record. A read that names a grant restores it —
        // this is what makes a consent survive a reload that dropped the
        // in-memory handle — and a read that names none clears a stale one.
        authorizationId: grant,
        clearAuthorizationId: grant == null,
        sourceErrors: _without('consent'),
      );
    } catch (error) {
      _sourceError('consent', error);
    }
  }

  /// The executable authorization id a payload names, if any.
  ///
  /// Two payloads can answer this — the full preview nests the record under
  /// `authorization`, the recovery route also names it at the top level — so the
  /// extraction lives in one place rather than at each call site.
  static String? _grantIdOf(Map<String, dynamic> payload) {
    final nested = payload['authorization'];
    if (nested is Map) {
      final id = nested['authorization_id'];
      if (id is String && id.trim().isNotEmpty) return id.trim();
    }
    final flat = payload['authorization_id'];
    if (flat is String && flat.trim().isNotEmpty) return flat.trim();
    return null;
  }

  /// Re-read the preview after an action that already succeeded.
  ///
  /// Unlike [_readPreview], a failed read here keeps the previous payload. The
  /// action's own receipt is already authoritative — the server validated the
  /// grant before returning it — so a transient read error must not make a
  /// consent the owner just recorded look absent.
  Future<void> _refreshPreviewAfterAction() async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.executionPreview(
        args.assessmentId,
        args.expectedRevision,
      );
      if (!ref.mounted) return;
      final grant = _grantIdOf(value);
      state = state.copyWith(
        executionPreview: value,
        authorizationId: grant,
        clearAuthorizationId: grant == null,
        sourceErrors: _without('consent'),
      );
    } catch (_) {
      // Keep what the action already established.
    }
  }

  Future<void> _readCandidates() async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.candidates(args.assessmentId);
      final rows = [
        for (final raw in (value['candidates'] as List?) ?? const [])
          if (raw is Map) Map<String, dynamic>.from(raw),
      ];
      if (ref.mounted) {
        state = state.copyWith(
          candidates: rows,
          sourceErrors: _without('candidates'),
        );
      }
    } catch (error) {
      _sourceError('candidates', error);
    }
  }

  Future<void> _readDesigns() async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.designs(args.assessmentId);
      if (ref.mounted) {
        state = state.copyWith(
          designs: value,
          sourceErrors: _without('designs'),
        );
      }
    } catch (error) {
      _sourceError('designs', error);
    }
  }

  Future<void> _readPolicy({bool loadDraft = false}) async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.poolPolicy(
        args.assessmentId,
        args.expectedRevision,
      );
      if (ref.mounted) {
        state = state.copyWith(
          poolPolicy: value,
          sourceErrors: _without('policy'),
        );
      }
    } catch (error) {
      _sourceError('policy', error);
    }
    if (!loadDraft || !state.wholePoolReady) return;
    await previewPolicy();
  }

  Future<void> _readContract() async {
    final args = state.binding;
    if (args == null) return;
    try {
      final value = await _ports.executionContract(
        args.assessmentId,
        args.expectedRevision,
      );
      if (ref.mounted) {
        state = state.copyWith(
          executionContract: value,
          sourceErrors: _without('contract'),
        );
      }
    } catch (error) {
      _sourceError('contract', error);
    }
  }

  /// Records a failed read *and drops the payload it failed to refresh*.
  ///
  /// A read that threw is not evidence for the verdict the last successful read
  /// produced. Keeping the previous payload would let a cached
  /// `ready_set_policy_adopted: true`, a cached `ready: true` or a cached
  /// `reuse_existing_results` keep asserting a current result after the server
  /// stopped confirming it — including when the contract read fails because the
  /// revision has moved on.
  ///
  /// Only the four verdict payloads are dropped. `candidates` and `designs` are
  /// historical records the owner is entitled to keep reading, and they already
  /// report their own read failure inline.
  void _sourceError(String key, Object error) {
    if (!ref.mounted) return;
    state = state.copyWith(
      sourceErrors: {...state.sourceErrors, key: '$error'},
      clearPoolInput: key == 'pool',
      clearExecutionPreview: key == 'consent',
      clearPoolPolicy: key == 'policy',
      clearExecutionContract: key == 'contract',
    );
  }

  Map<String, String> _without(String key) {
    final next = Map<String, String>.from(state.sourceErrors)..remove(key);
    return next;
  }

  void setConsentAcknowledged(bool value) {
    state = state.copyWith(consentAcknowledged: value);
  }

  void setExecuteAcknowledged(bool value) {
    state = state.copyWith(executeAcknowledged: value);
  }

  void setPolicyAcknowledged(bool value) {
    state = state.copyWith(policyAcknowledged: value);
  }

  Future<void> previewExecution() async {
    final args = state.binding;
    if (args == null) return;
    await _act('Reading the exact execution disclosure', () async {
      final value = await _ports.executionPreview(
        args.assessmentId,
        args.expectedRevision,
      );
      final grant = _grantIdOf(value);
      state = state.copyWith(
        executionPreview: value,
        consentAcknowledged: false,
        executeAcknowledged: false,
        // Reading the disclosure is not a decision. It used to clear the
        // authorization id, so the owner's "Re-read disclosure" click silently
        // discarded a grant the backend still held and the panel then reported
        // a consent that had withdrawn itself. The read now adopts whatever the
        // server says, which is either the same grant or a stated reason it is
        // gone — never a client-side deletion.
        authorizationId: grant,
        clearAuthorizationId: grant == null,
        sourceErrors: _without('consent'),
        message: grant != null
            ? 'The exact execution disclosure was re-read. Your recorded '
                  'consent for this manifest is still valid.'
            : 'The exact execution disclosure was read. No consent was granted.',
      );
    });
  }

  /// Ask the server whether a valid grant already exists for this pool.
  ///
  /// This is the recovery path for a client that lost its in-memory handle: a
  /// page refresh, a stage change, a notifier re-initialisation or a restarted
  /// app. The answer is authoritative — ownership, assessment binding, pool
  /// compatibility, manifest identity, expiry and consumption are all re-checked
  /// server-side — so a grant is only restored when it could actually be
  /// executed. Local storage is deliberately not the record.
  Future<void> recoverAuthorization() async {
    final args = state.binding;
    if (args == null) return;
    await _act('Checking for a recorded execution consent', () async {
      final value = await _ports.executionAuthorization(
        args.assessmentId,
        expectedRevision: args.expectedRevision,
      );
      final grant = _grantIdOf(value);
      final state0 =
          Stage4AdaptiveRoutingState._consentStateOf(value) ??
              'CONSENT_REQUIRED';
      state = state.copyWith(
        authorizationRecovery: value,
        authorizationId: grant,
        clearAuthorizationId: grant == null,
        sourceErrors: _without('consent'),
        message: grant != null
            ? 'A recorded consent for this exact pool is still valid. It can be '
                  'executed now, and it covers one call.'
            : _recoveryMessage(state0, value),
      );
    });
  }

  String _recoveryMessage(String consentState, Map<String, dynamic> payload) {
    final reason = payload['renewal_reason'];
    if (consentState == 'PROCESSING') {
      return 'A consented call is still within its timeout. Wait for it to '
          'finish before recording another consent.';
    }
    if (consentState == 'UNKNOWN_OUTCOME') {
      return 'A consented call was spent and no answer was recorded. It must be '
          'reconciled before another dispatch is authorised.';
    }
    if (consentState == 'COMPLETED') {
      return 'A usable design is already recorded for this pool. Review and '
          'adopt it; a further generation is not offered.';
    }
    if (reason is String && reason.isNotEmpty) {
      return 'No executable consent is on file. The previous one was retired '
          '($reason), so a fresh consent is required.';
    }
    return 'No consent is on file for this pool. Re-read the disclosure to '
        'record one.';
  }

  /// Records an owner decision. It never calls the cloud provider.
  Future<void> grantConsent() async {
    final args = state.binding;
    final preview = state.executionPreview;
    if (args == null || preview == null) return;
    if (preview['ready_for_consent'] != true) {
      state = state.copyWith(
        actionFailed: true,
        message: 'The server has not marked this execution ready for consent.',
      );
      return;
    }
    if (!state.consentAcknowledged) {
      state = state.copyWith(
        actionFailed: true,
        message: 'Review and acknowledge the exact disclosure before granting consent.',
      );
      return;
    }
    final hash = preview['manifest_sha256'];
    if (hash is! String || hash.isEmpty) return;
    await _act('Recording your execution consent', () async {
      final result = await _ports.grantExecution(
        args.assessmentId,
        args.expectedRevision,
        hash,
        newAdaptiveRoutingRequestId(),
      );
      final authorization = result['authorization_id'];
      if (authorization is! String || authorization.isEmpty) {
        throw StateError('The consent response did not name an authorization.');
      }
      state = state.copyWith(
        authorizationId: authorization,
        consentAcknowledged: false,
        executeAcknowledged: false,
        message: result['already_recorded'] == true
            ? 'The earlier consent for this exact manifest is still valid.'
            : 'Execution consent recorded for this exact manifest. No provider call has been made.',
      );
      // Adopt the server's own verdict so the panel can say "consent recorded —
      // ready to execute" rather than re-deriving it from the id alone.
      await _refreshPreviewAfterAction();
    });
  }

  /// The one and only Stage 4 control that starts a genuine AR cloud call.
  Future<void> executeCloudDesign() async {
    final args = state.binding;
    final authorization = state.authorizationId;
    if (args == null || authorization == null) return;
    if (!state.executeAcknowledged) {
      state = state.copyWith(
        actionFailed: true,
        message: 'Confirm that the recorded consent is the one you want to execute.',
      );
      return;
    }
    await _act('Running Adaptive Routing design', () async {
      final execution = await _ports.execute(
        args.assessmentId,
        authorization,
      );
      Map<String, dynamic>? result;
      try {
        result = await _ports.executionResult(
          args.assessmentId,
          authorization,
        );
      } catch (_) {
        // The synchronous execute response is still authoritative; readback is
        // a recovery path, not a second execution.
        result = execution;
      }
      state = state.copyWith(
        executionResult: result,
        executeAcknowledged: false,
        // The grant is single-use. The dispatcher writes `consumed` and fsyncs
        // it *before* the socket, so this authorization can never dispatch
        // again; keeping it would re-offer an execute control whose only
        // possible outcome is RD_CALL_ALREADY_CONSUMED. A further run needs a
        // fresh disclosure and consent, which "Re-read disclosure" provides.
        clearAuthorizationId: true,
        message:
            'Adaptive Routing execution finished. The single-use consent is '
            'spent. Review and adopt the recorded designs; a further run needs '
            'a fresh disclosure and consent.',
      );
      // Re-read the disclosure so the panel shows the server's own current
      // verdict — after a successful run this is
      // RD_ADAPTIVE_RESULTS_ALREADY_CURRENT, not a stale "ready for consent".
      await _refreshPreviewAfterAction();
      await _readCandidates();
      await _readDesigns();
      await _readPolicy();
      await _readContract();
    });
  }

  /// [rowId] is the candidate row's `id` — see [stage4CandidateRowId]. Every
  /// one of these three routes is typed `candidate_id: UUID` server-side.
  Future<void> reviewCandidate(String rowId) => _candidateAction(rowId, 'review');

  Future<void> adoptCandidate(String rowId) => _candidateAction(rowId, 'adopt');

  Future<void> confirmIndependentCandidate(String rowId) =>
      _candidateAction(rowId, 'independent');

  Future<void> _candidateAction(String rowId, String action) async {
    final args = state.binding;
    if (args == null) return;
    final label = switch (action) {
      'review' => 'Opening routing candidate for review',
      'adopt' => 'Adopting this routing rule',
      _ => 'Confirming independent question applicability',
    };
    await _act(
      label,
      () async {
        switch (action) {
          case 'review':
            await _ports.reviewCandidate(
              args.assessmentId,
              rowId,
              'Stage 4 owner reviewed routing candidate $rowId.',
            );
          case 'adopt':
            await _ports.adoptCandidate(
              args.assessmentId,
              rowId,
              args.expectedRevision,
              'Stage 4 owner adopted routing rule $rowId.',
            );
          default:
            await _ports.confirmIndependent(
              args.assessmentId,
              rowId,
              args.expectedRevision,
              'Stage 4 owner confirmed independent question $rowId.',
            );
        }
        state = state.copyWith(
          // The row UUID is a receipt, not a name. Naming the act keeps the
          // message readable now that the identifier is no longer a label.
          message: switch (action) {
            'review' => 'The routing candidate is now under review.',
            'adopt' => 'The routing rule was adopted for the current revision.',
            _ => 'Independent applicability was confirmed for this question.',
          },
        );
        await _readCandidates();
        await _readDesigns();
        await _readPolicy();
        await _readContract();
      },
      rowId: rowId,
    );
  }

  Future<void> previewPolicy() async {
    final args = state.binding;
    if (args == null) return;
    if (!state.wholePoolReady) {
      state = state.copyWith(
        actionFailed: true,
        message: 'Every confirmed question needs exactly one current owner routing disposition first.',
      );
      return;
    }
    await _act('Reading the exact EGD-CS evidence catalogue', () async {
      final draft = await _ports.policyDraft(
        args.assessmentId,
        args.expectedRevision,
      );
      state = state.copyWith(
        policyDraft: draft,
        preparedPolicy: null,
        policyAcknowledged: false,
        sourceErrors: _without('draft'),
        message: 'The exact evidence catalogue is open for review. Nothing has been adopted.',
      );
    });
  }

  Future<void> preparePolicy() async {
    final args = state.binding;
    final draft = state.policyDraft;
    if (args == null || draft == null) return;
    if (!state.policyAcknowledged) {
      state = state.copyWith(
        actionFailed: true,
        message: 'Review and acknowledge the exact evidence catalogue before preparing it.',
      );
      return;
    }
    final policy = draft['policy'];
    final terminals = draft['terminal_policies'];
    if (policy is! Map<String, dynamic> || terminals is! List) return;
    await _act('Preparing the exact EGD-CS policy', () async {
      final prepared = await _ports.preparePolicy(
        args.assessmentId,
        args.expectedRevision,
        policy,
        terminals,
        'Stage 4 owner prepared the exact EGD-CS policy for revision ${args.expectedRevision}.',
      );
      state = state.copyWith(
        preparedPolicy: prepared,
        policyAcknowledged: false,
        message: 'The exact policy manifest is prepared. Adoption is still a separate act.',
      );
    });
  }

  Future<void> adoptPolicy() async {
    final args = state.binding;
    final prepared = state.preparedPolicy;
    if (args == null || prepared == null) return;
    if (!state.policyAcknowledged) {
      state = state.copyWith(
        actionFailed: true,
        message: 'Explicitly approve the prepared evidence catalogue and execution policy.',
      );
      return;
    }
    final hash = prepared['manifest_sha256'];
    if (hash is! String || hash.isEmpty) return;
    await _act('Adopting the EGD-CS execution policy', () async {
      await _ports.adoptPolicy(
        args.assessmentId,
        args.expectedRevision,
        hash,
        'Stage 4 owner explicitly approved the exact evidence catalogue and EGD-CS execution policy.',
      );
      state = state.copyWith(
        policyAcknowledged: false,
        message: 'The EGD-CS execution policy was adopted for this confirmed pool.',
      );
      await _readPolicy();
      await _readContract();
    });
  }

  Future<void> _act(
    String label,
    Future<void> Function() body, {
    String? rowId,
  }) async {
    if (state.busy != null) return;
    state = state.copyWith(
      busy: label,
      clearMessage: true,
      actionFailed: false,
      busyCandidates: rowId == null
          ? state.busyCandidates
          : {...state.busyCandidates, rowId},
    );
    try {
      await body();
    } catch (error) {
      if (ref.mounted) {
        state = state.copyWith(
          actionFailed: true,
          message: '$label failed: $error',
        );
      }
    } finally {
      if (ref.mounted) {
        final next = Set<String>.from(state.busyCandidates);
        if (rowId != null) next.remove(rowId);
        state = state.copyWith(
          clearBusy: true,
          busyCandidates: next,
        );
      }
    }
  }
}

/// Page-scoped: one binding, one consent chain, one EGD-CS decision set.
final stage4AdaptiveRoutingProvider =
    NotifierProvider.autoDispose<
      Stage4AdaptiveRoutingNotifier,
      Stage4AdaptiveRoutingState
    >(Stage4AdaptiveRoutingNotifier.new);
