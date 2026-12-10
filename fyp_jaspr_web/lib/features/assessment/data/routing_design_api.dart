import 'package:sitewise_jaspr_web/core/utils/web_api_client.dart';

/// What kind of design a row describes.
///
/// The three origins are kept apart everywhere they are shown, because a reader
/// who cannot tell a model's proposal from an adopted rule will read the first as
/// if it were the second. The report card labels each count with its origin
/// rather than presenting one "adaptive routing" number.
enum DesignOrigin {
  /// The frozen Q01–Q13 routing. Never changed by anything on this page.
  fixedCore,

  /// A design a model proposed. Not in force, however good it looks.
  llmCandidate,

  /// A rule a named principal adopted, bound to an assessment revision.
  adoptedRule,
}

/// The six figures the adaptive-routing card shows.
///
/// Derived on the client from two read endpoints rather than from a bespoke
/// summary endpoint, because both endpoints already exist and both are
/// owner-scoped: a summary route would be a third place to get the ownership
/// check right. Nothing here is computed from a local default — an unread
/// response produces [unknown], not zeros, so the card can say "not read" instead
/// of "none".
class RoutingDesignSummary {
  const RoutingDesignSummary({
    required this.adoptedInForce,
    required this.questionsAffected,
    required this.proposed,
    required this.underReview,
    required this.notInForce,
    required this.staleRules,
    required this.testOnlyRules,
    required this.unknown,
  });

  /// Rules in force: ACTIVE, current, and not test-only.
  final int adoptedInForce;

  /// Questions those rules decide, sorted. Empty when nothing is in force.
  final List<String> questionsAffected;

  /// Model proposals that were recorded. None of these is in force.
  final int proposed;

  /// Candidates a reviewer has opened but not decided.
  final int underReview;

  /// Designs that exist and are not applied: rejected, withdrawn, superseded,
  /// stale, plus rules whose binding no longer matches.
  final int notInForce;

  /// Adopted rules whose assessment has moved on. Counted separately because a
  /// stale rule is a *defect to notice*, not an ordinary non-application.
  final int staleRules;

  /// TEST ONLY rules. Never counted as in force and never presented as an
  /// adopted adaptive rule.
  final int testOnlyRules;

  /// True when one of the two reads failed. The card then shows the reason
  /// instead of a figure it cannot stand behind.
  final bool unknown;

  static const RoutingDesignSummary unread = RoutingDesignSummary(
    adoptedInForce: 0,
    questionsAffected: <String>[],
    proposed: 0,
    underReview: 0,
    notInForce: 0,
    staleRules: 0,
    testOnlyRules: 0,
    unknown: true,
  );

  bool get hasAdoptedRule => adoptedInForce > 0;

  /// Builds the summary from the two owner-scoped reads.
  ///
  /// ``candidates`` is `GET …/candidates`; ``rules`` is `GET …/rules`. A rule the
  /// backend marks `current: false` is not in force — the server decides that,
  /// and this constructor must not second-guess it by comparing revisions.
  factory RoutingDesignSummary.from(
    Map<String, dynamic> candidates,
    Map<String, dynamic> rules,
  ) {
    final counts = (candidates['counts'] as Map?) ?? const {};
    int countOf(String status) => (counts[status] as int?) ?? 0;

    final ruleRows = (rules['rules'] as List?) ?? const [];
    var inForce = 0;
    var stale = 0;
    var testOnly = 0;
    final questions = <String>{};

    for (final row in ruleRows) {
      if (row is! Map) continue;
      if (row['is_test_only'] == true) {
        testOnly++;
        continue;
      }
      if (row['current'] != true) {
        stale++;
        continue;
      }
      inForce++;
      final questionId = row['question_id'];
      if (questionId is String && questionId.isNotEmpty) {
        questions.add(questionId);
      }
    }

    final notInForce =
        countOf('REJECTED') +
        countOf('WITHDRAWN') +
        countOf('SUPERSEDED') +
        countOf('STALE') +
        stale;

    final sorted = questions.toList()..sort();

    return RoutingDesignSummary(
      adoptedInForce: inForce,
      questionsAffected: List<String>.unmodifiable(sorted),
      proposed: countOf('CANDIDATE'),
      underReview: countOf('UNDER_REVIEW'),
      notInForce: notInForce,
      staleRules: stale,
      testOnlyRules: testOnly,
      unknown: false,
    );
  }
}

/// One Adaptive Questionnaire Design, as the report presents it.
///
/// Six fields, each read from a governed source rather than composed here: the
/// backend renders the rule from the policy's own predicate clauses and copies
/// the contribution and limitation from the contract or the stored record. This
/// class therefore does no interpretation — it carries what the server sent, so
/// a wrong figure would be a server fault rather than two places disagreeing.
///
/// [applied] is the server's verdict. It is never derived from [kind] or from the
/// presence of a rule, because a rule can exist and no longer be current.
class AdaptiveDesign {
  const AdaptiveDesign({
    required this.designId,
    required this.kind,
    required this.applied,
    required this.title,
    required this.objectives,
    required this.questions,
    required this.rule,
    required this.contribution,
    required this.limitation,
    required this.testOnly,
    required this.notAppliedReason,
    this.provenance = const {},
    this.questionDetails = const [],
  });

  /// `FIXED_CORE` or `ADDITIONAL`. The two are never merged in the UI: the first
  /// is the frozen baseline, the second is a design on top of it.
  final String kind;

  final String designId;
  final bool applied;
  final String title;

  /// `(id, name)` pairs. A name is empty when the id is not a fixed objective;
  /// the card then shows the id rather than inventing a label.
  final List<({String id, String name})> objectives;

  final List<String> questions;
  final String rule;
  final String contribution;
  final String limitation;

  /// A fixture that exercises the engine. Always labelled, never applied.
  final bool testOnly;

  /// Why this design is not in force. Empty when it is.
  final String notAppliedReason;
  final Map<String, dynamic> provenance;
  final List<Map<String, dynamic>> questionDetails;
  bool get independent => kind == 'INDEPENDENT_QUESTION';

  bool get isFixedCore => kind == 'FIXED_CORE';

  /// Tolerates a missing field rather than throwing: one malformed card must not
  /// blank the whole section, and an empty string is visibly empty to a reader.
  factory AdaptiveDesign.fromJson(Map<String, dynamic> json) {
    final objectives = <({String id, String name})>[];
    for (final raw in (json['objectives'] as List?) ?? const []) {
      if (raw is! Map) continue;
      objectives.add((
        id: (raw['objective_id'] as String?) ?? '',
        name: (raw['name'] as String?) ?? '',
      ));
    }
    return AdaptiveDesign(
      designId: (json['design_id'] as String?) ?? '',
      kind: (json['kind'] as String?) ?? '',
      applied: json['applied'] == true,
      title: (json['title'] as String?) ?? '',
      objectives: List.unmodifiable(objectives),
      questions: List.unmodifiable(
        ((json['questions'] as List?) ?? const []).whereType<String>(),
      ),
      rule: (json['rule'] as String?) ?? '',
      contribution: (json['contribution'] as String?) ?? '',
      limitation: (json['limitation'] as String?) ?? '',
      testOnly: json['test_only'] == true,
      notAppliedReason: (json['not_applied_reason'] as String?) ?? '',
      provenance:
          (json['provenance'] as Map?)?.cast<String, dynamic>() ?? const {},
      questionDetails: [
        for (final q in (json['question_details'] as List?) ?? [])
          if (q is Map) q.cast<String, dynamic>(),
      ],
    );
  }
}

/// Reads the routing-design surface for one assessment.
///
/// Both calls are GETs against the owner-scoped API; the assessment id in the
/// path is the M2 id the page already resolved, and the backend refuses anything
/// that is not the caller's.
class ApiRoutingDesignRepository {
  const ApiRoutingDesignRepository(this._client);

  final WebApiClient _client;

  static const String _base = '/api/v1/routing-design';
  Future<void> confirmIndependent(
    String assessmentId,
    AdaptiveDesign design,
    int revision,
  ) async {
    // Despite the key's name, the card composer fills this with the candidate
    // row's `id` — the UUID every lifecycle route is typed for. The logical
    // candidate label is not addressable, so there is nothing to fall back to:
    // without a row id the call is refused here rather than sent as
    // `/candidates/null/…`.
    final id = '${design.provenance['candidate_id'] ?? ''}'.trim();
    if (id.isEmpty) {
      throw StateError(
        'This design record carries no candidate row id, so its lifecycle '
        'cannot be addressed. Re-read the designs before confirming.',
      );
    }
    // Review first, unconditionally.
    //
    // This used to be gated on `candidate_status == 'CANDIDATE'`. The card
    // labels a live proposal "LIVE", so the condition never matched, the review
    // was silently skipped, and `confirm-independent` answered 409
    // `RD_INDEPENDENCE_CONFIRMATION_NOT_ELIGIBLE` — the design stayed
    // un-adoptable while the button kept offering the action. The row's own
    // status is the authority; `begin_review` absorbs a repeat for a row that is
    // already under review, so no client-side guess is needed.
    await _client.post(
      '$_base/assessments/$assessmentId/candidates/$id/review',
      {'receipt': 'Owner reviewed LIVE independent question in Stage 4.'},
    );
    await _client.post(
      '$_base/assessments/$assessmentId/candidates/$id/confirm-independent',
      {
        'expected_revision': revision,
        'receipt':
            'Owner adopted independent-question applicability in Stage 4.',
        'test_only': false,
      },
    );
  }

  Future<Map<String, dynamic>> candidates(String m2AssessmentId) =>
      _client.get('$_base/assessments/$m2AssessmentId/candidates');

  Future<Map<String, dynamic>> executionContract(
    String m2AssessmentId,
    int revision,
  ) => _client.get(
    '$_base/assessments/$m2AssessmentId/execution-contract',
    query: {'expected_revision': '$revision'},
  );

  Future<Map<String, dynamic>> adoptExecutionPolicy(
    String m2AssessmentId,
    int revision,
    String manifestHash,
  ) => _client.post('$_base/assessments/$m2AssessmentId/execution-policy/adopt', {
    'expected_revision': revision,
    'manifest_sha256': manifestHash,
    'approve_evidence_catalogue': true,
    'receipt':
        'Owner explicitly approved the exact evidence mappings and execution policy in Stage 5.',
  });

  Future<Map<String, dynamic>> rules(
    String m2AssessmentId, {
    bool includeTestOnly = false,
  }) => _client.get(
    '$_base/assessments/$m2AssessmentId/rules',
    query: includeTestOnly ? {'include_test_only': 'true'} : null,
  );

  /// The individual design cards. A separate read from the two summary reads
  /// because a card is a document, not a figure, and the report may show one
  /// while the other is unavailable.
  Future<List<AdaptiveDesign>> designs(String m2AssessmentId) async {
    final payload = await _client.get(
      '$_base/assessments/$m2AssessmentId/designs',
    );
    return [
      for (final raw in (payload['designs'] as List?) ?? const [])
        if (raw is Map) AdaptiveDesign.fromJson(raw.cast<String, dynamic>()),
    ];
  }

  /// Both reads, as one summary.
  ///
  /// Sequential rather than parallel: the card is one small panel, and two
  /// concurrent requests against a server that opens a connection per request
  /// would cost more than it saves.
  Future<RoutingDesignSummary> summary(String m2AssessmentId) async {
    final candidates = await this.candidates(m2AssessmentId);
    final rules = await this.rules(m2AssessmentId, includeTestOnly: true);
    return RoutingDesignSummary.from(candidates, rules);
  }
}
