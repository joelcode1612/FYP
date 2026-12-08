import 'dart:convert';
import 'package:crypto/crypto.dart';

// Matches the existing Python CUST03 digest (sorted keys, compact JSON,
// ensure_ascii). UTF-16 escaping preserves supplementary Unicode characters.
String cqDigest(Object? value) {
  String encode(Object? x) {
    if (x is Map) {
      final keys = x.keys.cast<String>().toList()..sort();
      return '{${keys.map((k) => '${encode(k)}:${encode(x[k])}').join(',')}}';
    }
    if (x is List) return '[${x.map(encode).join(',')}]';
    final json = jsonEncode(x);
    return String.fromCharCodes(
      json.codeUnits.expand(
        (c) => c >= 127
            ? ('\\u${c.toRadixString(16).padLeft(4, '0')}').codeUnits
            : [c],
      ),
    );
  }

  return sha256.convert(utf8.encode(encode(value))).toString();
}

dynamic _freeze(Object? value) => value is Map<String, dynamic>
    ? Map<String, dynamic>.unmodifiable(
        value.map((k, v) => MapEntry(k, _freeze(v))),
      )
    : value is List
    ? List<dynamic>.unmodifiable(value.map(_freeze))
    : value;

/// Versioned CQ wire contract. Eligibility and next-question decisions belong
/// exclusively to FastAPI. Isolated test authority is rejected by default.
class CqSession {
  /// Read-only navigation through server delivery order and effective answers.
  /// Does not choose the next question or confer answer/routing authority.
  static String? previousDeliveredQuestion(List delivered,List<Map<String,dynamic>> routing,String current){
    final effective={for(final row in routing) if(row['verdict']=='SHOWN' && row['event_id']!=null) row['slot_id']};
    final order=delivered.whereType<String>().where(effective.contains).toSet().toList();
    final index=order.indexOf(current);
    if(index==0)return null;
    return index>0 ? order[index-1] : order.lastOrNull;
  }
  final Map<String, dynamic> data;
  CqSession._(this.data);
  static final _uuid = RegExp(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
  );
  static final _hash = RegExp(r'^[0-9a-f]{64}$');
  static bool humanDevelopmentPretest(Map<String, dynamic> d) =>
      d['execution_scope'] == 'ISOLATED_TEST' &&
      d['production_fielding_authorized'] == false &&
      d['participant_kind'] == 'HUMAN_DEVELOPMENT_PRETEST' &&
      d['research_mode'] == 'COGNITIVE_PRETEST' &&
      d['development_only'] == true &&
      _uuid.hasMatch(d['development_authority_receipt'] as String? ?? '');
  static void authority(Map<String, dynamic> data, bool allowIsolatedTesting) {
    final scope = data['execution_scope'];
    if (!(scope == 'PRODUCTION' &&
            data['production_fielding_authorized'] == true) &&
        !(scope == 'ISOLATED_TEST' &&
            (allowIsolatedTesting || humanDevelopmentPretest(data)) &&
            data['production_fielding_authorized'] == false)) {
      throw const FormatException(
        'Customer participation is held pending authorization.',
      );
    }
  }

  factory CqSession.fromJson(
    Map<String, dynamic> source, {
    bool allowIsolatedTesting = false,
  }) {
    final d = _freeze(source) as Map<String, dynamic>;
    authority(d, allowIsolatedTesting);
    if (d['contract_version'] != 'cq-session/1' ||
        ![
          'session_id',
          'campaign_id',
          'release_id',
        ].every((k) => _uuid.hasMatch(d[k] as String? ?? '')) ||
        !_hash.hasMatch(d['manifest_hash'] as String? ?? '') ||
        d['revision'] is! int ||
        (d['revision'] as int) < 0 ||
        !['ACTIVE', 'PAUSED', 'SUBMITTED', 'WITHDRAWN'].contains(d['status']) ||
        d['consented'] is! bool ||
        d['can_submit'] is! bool ||
        !['EN', 'BM'].contains(d['locale'])) {
      throw const FormatException('Invalid CQ session binding.');
    }
    final m = d['manifest'] as Map<String, dynamic>;
    if (cqDigest(m) != d['manifest_hash'])
      throw const FormatException('Questionnaire manifest integrity failed.');
    // Both lanes the server accepts. `cq_runtime.verify_release` pins
    // `lane in {BASELINE, ENTREPRENEUR_SPECIFIC}` and `cq_release_builder`
    // emits `ENTREPRENEUR_SPECIFIC`, so a decoder that accepted only
    // `BASELINE` could never parse a release the server had just verified --
    // every entrepreneur-specific questionnaire failed here as a
    // FormatException before a single question was shown.
    final dynamicPool = m['contract_version'] == 'cq-dynamic-manifest/1';
    final syntheticBinding = m['synthetic_test'];
    final humanPretest = humanDevelopmentPretest(d);
    if (humanPretest) {
      final notice = d['consent_notice'];
      if (notice is! Map || notice['human_development_pretest'] != true ||
          notice['approved_for_scope'] != true || notice['approval_state'] != 'APPROVED' ||
          syntheticBinding is! Map ||
          syntheticBinding['run_id'] != d['development_instrument_run_id']) {
        throw const FormatException('Human development pretest binding failed.');
      }
      final body = Map<String, dynamic>.from(notice)..remove('notice_hash');
      if (cqDigest(body) != notice['notice_hash']) {
        throw const FormatException('Human test notice integrity failed.');
      }
    }
    final authorizedSyntheticDynamic =
        allowIsolatedTesting &&
        d['execution_scope'] == 'ISOLATED_TEST' &&
        d['production_fielding_authorized'] == false &&
        d['synthetic_execution'] == true &&
        d['origin'] == 'SYNTHETIC_TEST' &&
        d['real_reportable'] == false &&
        _uuid.hasMatch(d['synthetic_run_id'] as String? ?? '') &&
        syntheticBinding is Map &&
        syntheticBinding['run_id'] == d['synthetic_run_id'];
    if ((!dynamicPool && m['contract_version'] != 'cq-manifest/1') ||
        !['BASELINE', 'ENTREPRENEUR_SPECIFIC'].contains(m['lane']) ||
        !['C0', 'C1'].contains(m['mode']) ||
        [
          'version',
          'bank_version',
          'policy_version',
          'consent_version',
        ].any((k) => m[k] is! String || (m[k] as String).isEmpty)) {
      throw const FormatException('Unsupported CQ manifest.');
    }
    final questions = (m['questions'] as List).cast<Map<String, dynamic>>();
    final policy = m['test_placement'];
    final extended =
        allowIsolatedTesting &&
        d['execution_scope'] == 'ISOLATED_TEST' &&
        policy == 'isolated-last/1' &&
        questions.length == 14 &&
        questions.last['id'] == 'Q14' &&
        _uuid.hasMatch(questions.last['version'] as String? ?? '') &&
        questions.last['required_for_answer'] == false &&
        questions.last['stimulus_text'] is String;
    // The governed fixed core is exactly 13. A release may also carry Section B
    // additional questions appended after it (`cq_release_builder` puts them
    // last so every dependency index still points backwards), and an isolated
    // test release may carry one Q14. Everything after position 13 must
    // therefore be validated as one of those two shapes -- never accepted
    // merely because the list is longer.
    if (policy != null && !extended ||
        (!dynamicPool && questions.length < 13) ||
        (dynamicPool &&
            (questions.isEmpty ||
                (d['execution_scope'] != 'PRODUCTION' &&
                    !authorizedSyntheticDynamic && !humanPretest) ||
                m['lane'] != 'ENTREPRENEUR_SPECIFIC')) ||
        (extended && questions.length != 14))
      throw const FormatException('Incomplete CQ instrument.');
    final slots = <String>{};
    final fixedCount = dynamicPool
        ? 0
        : extended
        ? questions.length
        : 13;
    for (var i = 0; i < fixedCount; i++) {
      final q = questions[i], id = 'Q${(i + 1).toString().padLeft(2, '0')}';
      if (q['id'] != id ||
          q['version'] is! String ||
          q['required_for_answer'] is! bool ||
          q['required_for_presentation'] is! bool ||
          (q['wording'] as Map)[d['locale']] is! String) {
        throw const FormatException('Invalid CQ question version.');
      }
      final codes = (q['codes'] as List).cast<String>();
      final labels = ((q['labels'] as Map)[d['locale']] as Map);
      if (codes.isEmpty ||
          codes.toSet().length != codes.length ||
          labels.length != codes.length ||
          codes.any((c) => labels[c] is! String)) {
        throw const FormatException('Invalid CQ codebook.');
      }
      if (extended &&
          i == 13 &&
          (q['option_version'] !=
                  cqDigest([
                    for (final code in codes) [code, labels[code]],
                  ]) ||
              (q['stimulus_text'] as String).trim().isEmpty ||
              q['type'] != 'single_select' ||
              q['required_for_presentation'] != true)) {
        throw const FormatException(
          'Invalid isolated question or option version.',
        );
      }
      final features = (q['feature_ids'] as List).cast<String>();
      if (features.isEmpty) {
        slots.add(id);
      } else {
        slots.addAll(features.map((f) => '$id:$f'));
      }
    }
    // Section B: additional questions approved by the owner and released with
    // an adopted routing gate. Each one must prove its own identity, its own
    // codebook, and that the runtime is authorized to route it -- an extra
    // question is not admitted by position alone.
    if (!extended) {
      for (var i = dynamicPool ? 0 : 13; i < questions.length; i++) {
        final q = questions[i];
        final id = q['id'];
        final wording = (q['wording'] as Map)[d['locale']];
        final gate = q['gate_token'];
        final deps = q['dependencies'];
        final features = q['feature_ids'];
        if (q['section'] != 'B_ADDITIONAL' ||
            id is! String ||
            !(dynamicPool
                ? id.startsWith('v7:') && _uuid.hasMatch(id.substring(3))
                : _uuid.hasMatch(id)) ||
            slots.contains(id) ||
            q['version'] is! String ||
            (q['version'] as String).isEmpty ||
            (dynamicPool &&
                (!_hash.hasMatch(q['version'] as String) ||
                    q['measurement_specification'] is! Map)) ||
            q['required_for_answer'] is! bool ||
            q['required_for_presentation'] is! bool ||
            wording is! String ||
            wording.isEmpty) {
          throw const FormatException('Invalid additional question.');
        }
        final codes = (q['codes'] as List).cast<String>();
        final labels = ((q['labels'] as Map)[d['locale']] as Map);
        if (codes.isEmpty ||
            codes.toSet().length != codes.length ||
            labels.length != codes.length ||
            codes.any((c) => labels[c] is! String)) {
          throw const FormatException('Invalid additional CQ codebook.');
        }
        // The gate token is what makes the routing decision server-authorized:
        // without it the question would be shown unconditionally, which is the
        // behaviour the adopted rule exists to replace. The declared dependency
        // is pinned to the governed screen, and an additional question may not
        // claim a governed feature bank it cannot have.
        if (deps is! List ||
            (dynamicPool
                ? deps.isNotEmpty
                : deps.length != 1 || deps.first != 'Q01') ||
            (dynamicPool && gate != 'ADOPTED_TRANSITION_DESIGN') ||
            gate is! String ||
            gate.isEmpty ||
            features is! List ||
            features.isNotEmpty) {
          throw const FormatException(
            'Additional question routing is not authorized.',
          );
        }
        slots.add(id);
      }
    }
    final rows = (d['routing'] as List).cast<Map<String, dynamic>>();
    if (rows.length != slots.length ||
        rows.map((r) => r['slot_id']).toSet().length != slots.length ||
        rows.any(
          (r) =>
              !slots.contains(r['slot_id']) ||
              !['SHOWN', 'NOT_SHOWN'].contains(r['verdict']) ||
              ![
                'PENDING',
                'NOT_SHOWN',
                'SKIPPED',
                'REFUSED',
                'ANSWERED_SUBSTANTIVE',
                'ANSWERED_NON_SUBSTANTIVE',
              ].contains(r['state']) ||
              !_hash.hasMatch(r['context_digest'] as String? ?? ''),
        )) {
      throw const FormatException('Invalid server routing decision.');
    }
    final next = d['next_slot_id'];
    final adaptive = d['adaptive_execution'];
    if (adaptive != null &&
        (adaptive is! Map ||
            adaptive['execution_mode'] != 'EGD_CS_READY_SET/1' ||
            adaptive['version'] != 'ar-transition-egd/1' ||
            ![
              'AWAITING_ANSWER',
              'HOLD_BLOCKED',
              'EVIDENCE_INSUFFICIENT',
              'POLICY_INCOMPLETE',
              'NORMAL_COMPLETE',
              'EARLY_COMPLETE',
              'SCREEN_OUT',
            ].contains(adaptive['status']) ||
            adaptive['can_submit'] is! bool ||
            (d['can_submit'] == true && adaptive['can_submit'] != true) ||
            (next != null && adaptive['next_question_id'] != next))) {
      throw const FormatException('Invalid server adaptive execution outcome.');
    }
    if (next != null &&
        !rows.any(
          (r) =>
              r['slot_id'] == next &&
              r['verdict'] == 'SHOWN' &&
              r['state'] == 'PENDING',
        )) {
      throw const FormatException('Invalid next presentation.');
    }
    final presentation = d['presentation'] as Map<String, dynamic>?;
    if (presentation != null &&
        (!slots.contains(presentation['slot_id']) ||
            !_uuid.hasMatch(presentation['display_id'] as String? ?? '') ||
            !rows.any(
              (r) =>
                  r['slot_id'] == presentation['slot_id'] &&
                  r['verdict'] == 'SHOWN' &&
                  r['context_digest'] == presentation['context_digest'],
            ) ||
            !questions.any(
              (q) =>
                  q['id'] == presentation['question_id'] &&
                  q['version'] == presentation['question_version'],
            ))) {
      throw const FormatException('Presentation does not match the manifest.');
    }
    final receipt = d['receipt'] as Map<String, dynamic>?;
    if (receipt != null) {
      final body = Map<String, dynamic>.from(receipt)..remove('receipt_hash');
      if (cqDigest(body) != receipt['receipt_hash'] ||
          receipt['execution_scope'] != d['execution_scope'] ||
          receipt['production_fielding_authorized'] !=
              d['production_fielding_authorized']) {
        throw const FormatException('Submission receipt integrity failed.');
      }
    }
    if (receipt != null &&
        (receipt['contract_version'] != 'cq-submission-receipt/1' ||
            receipt['session_id'] != d['session_id'] ||
            receipt['campaign_id'] != d['campaign_id'] ||
            receipt['manifest_hash'] != d['manifest_hash'] ||
            !_hash.hasMatch(receipt['receipt_hash'] as String? ?? ''))) {
      throw const FormatException('Receipt does not match the session.');
    }
    if (d['status'] == 'SUBMITTED' && receipt == null)
      throw const FormatException('Missing submission receipt.');
    if (d['status'] == 'SUBMITTED' &&
        (cqDigest(receipt!['effective_answers']) != cqDigest(rows) ||
            receipt['decision_hash'] != cqDigest(rows))) {
      throw const FormatException(
        'Receipt does not match the effective answer snapshot.',
      );
    }
    return CqSession._(d);
  }
  String get id => data['session_id'] as String;
  int get revision => data['revision'] as int;
  String get manifestHash => data['manifest_hash'] as String;
  Map<String, dynamic> get manifest => data['manifest'] as Map<String, dynamic>;
  Map<String, dynamic>? get presentation =>
      data['presentation'] as Map<String, dynamic>?;
  List<Map<String, dynamic>> get routing =>
      (data['routing'] as List).cast<Map<String, dynamic>>();
  Map<String, dynamic> question(String slot) => (manifest['questions'] as List)
      .cast<Map<String, dynamic>>()
      .firstWhere((q) => q['id'] == (slot.startsWith('Q10:') ? 'Q10' : slot));
  Map<String, dynamic> get version => {
    'expected_revision': revision,
    'manifest_hash': manifestHash,
  };
}

/// Respondent-facing outcome. These are presentation classifications of an
/// authoritative server view; none of them grants a lifecycle transition.
enum CqCompletionOutcome {
  pending,
  completed,
  evidenceInsufficient,
  screenedOut,
  withdrawn,
}

CqCompletionOutcome cqCompletionOutcome(CqSession session) {
  final d = session.data;
  final status = d['status'];
  final lifecycle = d['lifecycle_status'];
  final adaptive = d['adaptive_execution'];
  final adaptiveStatus = adaptive is Map ? adaptive['status'] : null;
  if (status == 'WITHDRAWN' || lifecycle == 'WITHDRAWN') {
    return CqCompletionOutcome.withdrawn;
  }
  if (lifecycle == 'SCREENED_OUT' ||
      lifecycle == 'SCREEN_OUT' ||
      adaptiveStatus == 'SCREEN_OUT') {
    return CqCompletionOutcome.screenedOut;
  }
  if (status == 'SUBMITTED') {
    // A receipt makes the submission real; the outcome label decides what it
    // is honest to call it. Incomplete research evidence is not full completion.
    if (lifecycle == 'EVIDENCE_INSUFFICIENT' ||
        adaptiveStatus == 'EVIDENCE_INSUFFICIENT') {
      return CqCompletionOutcome.evidenceInsufficient;
    }
    return CqCompletionOutcome.completed;
  }
  return CqCompletionOutcome.pending;
}

/// Counts persisted effective answers, not attempts, skips without an event,
/// or the number of questions in the instrument.
int cqSavedAnswerCount(CqSession session) {
  final receipt = session.data['receipt'];
  final rows = receipt is Map && receipt['effective_answers'] is List
      ? (receipt['effective_answers'] as List).cast<Object?>()
      : session.routing;
  return rows
      .where(
        (row) =>
            row is Map &&
            row['verdict'] == 'SHOWN' &&
            row['event_id'] != null,
      )
      .length;
}

enum CqInvitationState {
  notStarted,
  inProgress,
  paused,
  submitted,
  screenedOut,
  withdrawn,
  unavailable,
}

/// The minimum additive session summary carried by an authenticated invitation.
/// A non-null session id alone is never enough to claim a saved or terminal
/// state; when the server does not supply this summary the card is UNAVAILABLE.
class CqSessionSummary {
  final CqInvitationState state;
  final int savedAnswerCount;
  final String? lifecycleStatus;
  final String serverStatus;

  const CqSessionSummary({
    required this.state,
    required this.savedAnswerCount,
    required this.lifecycleStatus,
    required this.serverStatus,
  });

  static const notStarted = CqSessionSummary(
    state: CqInvitationState.notStarted,
    savedAnswerCount: 0,
    lifecycleStatus: null,
    serverStatus: 'NOT_STARTED',
  );

  factory CqSessionSummary.unavailable([String? code]) => CqSessionSummary(
    state: CqInvitationState.unavailable,
    savedAnswerCount: 0,
    lifecycleStatus: code,
    serverStatus: 'UNAVAILABLE',
  );

  factory CqSessionSummary.fromJson(Map<String, dynamic> d) {
    final status = d['status'] as String?;
    final count = d['saved_answer_count'];
    if (status == null || status.isEmpty || count is! int || count < 0) {
      throw const FormatException('Invalid CQ invitation session summary.');
    }
    final lifecycle = d['lifecycle_status'] as String?;
    CqInvitationState state;
    if (lifecycle == 'SCREENED_OUT' || lifecycle == 'SCREEN_OUT') {
      state = CqInvitationState.screenedOut;
    } else {
      state = switch (status) {
        'PAUSED' => CqInvitationState.paused,
        'SUBMITTED' => CqInvitationState.submitted,
        'WITHDRAWN' => CqInvitationState.withdrawn,
        'ACTIVE' => CqInvitationState.inProgress,
        _ => CqInvitationState.unavailable,
      };
    }
    return CqSessionSummary(
      state: state,
      savedAnswerCount: count,
      lifecycleStatus: lifecycle,
      serverStatus: status,
    );
  }
}

class CqInvitation {
  final String campaignId, releaseId, manifestHash, title;
  final String? sessionId;
  final CqSessionSummary sessionSummary;
  const CqInvitation(
    this.campaignId,
    this.releaseId,
    this.manifestHash,
    this.title,
    this.sessionId,
    this.sessionSummary,
  );
  factory CqInvitation.fromJson(
    Map<String, dynamic> d, {
    bool allowIsolatedTesting = false,
  }) {
    CqSession.authority(d, allowIsolatedTesting);
    if (!CqSession._uuid.hasMatch(d['campaign_id'] as String? ?? '') ||
        !CqSession._uuid.hasMatch(d['release_id'] as String? ?? '') ||
        !CqSession._hash.hasMatch(d['manifest_hash'] as String? ?? '') ||
        (d['session_id'] != null &&
            !CqSession._uuid.hasMatch(d['session_id'] as String))) {
      throw const FormatException('Invalid CQ invitation.');
    }
    final sessionId = d['session_id'] as String?;
    final summary = sessionId == null
        ? CqSessionSummary.notStarted
        : d['session_summary'] is Map
        ? CqSessionSummary.fromJson(
            (d['session_summary'] as Map).cast<String, dynamic>(),
          )
        : CqSessionSummary.unavailable();
    return CqInvitation(
      d['campaign_id'] as String,
      d['release_id'] as String,
      d['manifest_hash'] as String,
      d['title'] as String,
      sessionId,
      summary,
    );
  }
}
