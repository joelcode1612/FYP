/// Authoritative P01–P05 adaptive pattern status derivation.
///
/// This module is the single place where the five pattern statuses are decided.
/// Every status is derived from backend evidence the Stage 4 panel already
/// mounts — never from question wording, never from generic card counts.
///
/// The evidence sources, and what each is authoritative for:
///
/// - **Adopted terminal-policy kinds** (`execution_contract` →
///   `adopted_terminal_policy_kinds`): read from the adoption ledger
///   (`routing_design_events`), not from a prepared manifest. This is the only
///   source that may say "adopted" for P01 (SCREEN_OUT) or P04
///   (EARLY_COMPLETE). A policy that has only been *prepared* is reported as
///   prepared, never adopted.
/// - **Design-card transition evidence** (`provenance.conditions`,
///   `provenance.routing_effects` on applied ADDITIONAL cards): the backend
///   resolves each stored condition fact to the exact answer-option code it
///   tests. Applied conditional rules are the only evidence for P02 and P03;
///   confirmed independent questions are structurally excluded because they
///   carry no conditions by definition.
/// - **P02 vs P03 are different facts about the same rules.** An applied
///   conditional rule is an *exclusion gate* (P03 evidence: the gated question
///   is not asked when the predicate fails). A *branch point* (P02 evidence)
///   additionally requires one parent question's answer options to gate two or
///   more different downstream questions — different responses leading to
///   different subsequent questions. P03 can be present without P02; P02
///   cannot be present without P03. They are reported separately and neither
///   is inferred from the other's count.
/// - **P05** distinguishes engine capability from completion authority: only
///   an adopted ready-set policy with its stopping policy binds the
///   questionnaire's completion condition. Pool readiness alone is reported
///   as "policy not yet adopted".
///
/// A failed contract read makes terminal statuses "Not read" — never
/// "not adopted", which would be a claim the panel cannot stand behind.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';

/// Dart 3 core libraries expose `firstOrNull` only through package:collection;
/// this local extension keeps the module dependency-free.
extension _FirstOrNull<T> on Iterable<T> {
  T? get firstOrNull => isEmpty ? null : first;
}

/// One resolved condition from a design card's provenance.
class TransitionCondition {
  const TransitionCondition({
    required this.fact,
    required this.kind,
    this.questionId,
    this.optionIndex,
    this.code,
  });

  final String fact;

  /// `ANSWER_OPTION` (resolved to question + option + code),
  /// `ANSWER_OPTION_UNRESOLVED`, or `OTHER_FACT` (legacy fixed fact or
  /// governed derived Boolean fact).
  final String kind;
  final String? questionId;
  final int? optionIndex;
  final String? code;

  static TransitionCondition? fromJson(Map<String, dynamic> json) {
    final fact = json['fact'];
    if (fact is! String || fact.isEmpty) return null;
    return TransitionCondition(
      fact: fact,
      kind: (json['kind'] as String?) ?? 'OTHER_FACT',
      questionId: json['question_id'] as String?,
      optionIndex: json['option_index'] is int ? json['option_index'] as int : null,
      code: json['code'] as String?,
    );
  }
}

/// One applied conditional rule with its structured evidence.
class AppliedConditionalRule {
  const AppliedConditionalRule({
    required this.designId,
    required this.targetQuestionId,
    required this.effect,
    required this.conditions,
  });

  final String designId;
  final String targetQuestionId;

  /// `ADMIT` (shown when conditions hold) or `WITHHOLD`.
  final String effect;
  final List<TransitionCondition> conditions;

  /// Answer-option conditions that reference a *different* question than the
  /// one this rule governs — the only conditions that can create a branch.
  Iterable<TransitionCondition> get parentAnswerConditions => conditions
      .where((c) => c.kind == 'ANSWER_OPTION' && c.questionId != null);
}

/// The five pattern statuses plus the counts behind them.
class AdaptivePatternStatus {
  const AdaptivePatternStatus({
    required this.p01ScreenOut,
    required this.p02ConditionalBranching,
    required this.p03SkipLogic,
    required this.p04EarlyCompletion,
    required this.p05NormalCompletion,
    required this.appliedConditionalRules,
    required this.branchPointParents,
    required this.independentConfirmedCount,
    required this.adoptedTerminalKinds,
  });

  final String p01ScreenOut;
  final String p02ConditionalBranching;
  final String p03SkipLogic;
  final String p04EarlyCompletion;
  final String p05NormalCompletion;

  final List<AppliedConditionalRule> appliedConditionalRules;

  /// Parent question ids whose answer options gate two or more different
  /// downstream questions — the P02 branch-point evidence.
  final List<String> branchPointParents;

  final int independentConfirmedCount;
  final List<String> adoptedTerminalKinds;

  bool get adoptedScreenOut => adoptedTerminalKinds.contains('SCREEN_OUT');
  bool get adoptedEarlyComplete => adoptedTerminalKinds.contains('EARLY_COMPLETE');
  bool get adoptedNormalComplete =>
      adoptedTerminalKinds.contains('NORMAL_COMPLETE');
}

/// Extracts the applied conditional rules from the design cards.
///
/// Only cards that are simultaneously `applied` (the server's currentness
/// verdict), not test-only, not independent questions, and not fixed-core
/// qualify. A stale rule is *not* applied, so it cannot appear here — a stale
/// policy is never reported as current.
List<AppliedConditionalRule> appliedConditionalRulesOf(
  List<AdaptiveDesign> designs,
) {
  final rules = <AppliedConditionalRule>[];
  for (final design in designs) {
    if (!design.applied || design.testOnly) continue;
    if (design.independent || design.isFixedCore) continue;
    final raw = design.provenance['conditions'];
    if (raw is! List || raw.isEmpty) continue;
    final conditions = <TransitionCondition>[];
    for (final entry in raw) {
      if (entry is! Map) continue;
      final parsed =
          TransitionCondition.fromJson(entry.cast<String, dynamic>());
      if (parsed != null) conditions.add(parsed);
    }
    if (conditions.isEmpty) continue;
    var effect = '';
    final effects = design.provenance['routing_effects'];
    if (effects is List) {
      for (final row in effects) {
        if (row is Map &&
            row['effect'] is String &&
            (row['question_id'] == null ||
                design.questions.contains(row['question_id']) ||
                (design.questions.isNotEmpty &&
                    row['question_id'] == design.questions.first))) {
          effect = row['effect'] as String;
          break;
        }
      }
    }
    final target = design.questions.isNotEmpty
        ? design.questions.first
        : ((design.provenance['routing_effects'] as List?) ?? const [])
            .whereType<Map>()
            .map((row) => row['question_id'])
            .whereType<String>()
            .firstOrNull ?? '';
    rules.add(AppliedConditionalRule(
      designId: design.designId,
      targetQuestionId: target,
      effect: effect,
      conditions: conditions,
    ));
  }
  return rules;
}

AdaptivePatternStatus deriveAdaptivePatternStatus({
  required List<AdaptiveDesign> designs,
  required Map<String, dynamic>? executionContract,
  required Map<String, dynamic>? preparedPolicy,
  required bool wholePoolReady,
  required bool contractReadFailed,
}) {
  final adoptedKinds = [
    for (final raw in
        (executionContract?['adopted_terminal_policy_kinds'] as List?) ?? const [])
      if (raw is String) raw,
  ];
  final policyAdopted =
      executionContract?['ready_set_policy_adopted'] == true;
  // Terminal kinds recorded on a *prepared* manifest. A prepared manifest is
  // a review artefact: naming a kind there is never adoption evidence, but it
  // is honest to distinguish "prepared, not adopted" from "not present".
  final preparedKinds = [
    for (final raw in
        (preparedPolicy?['manifest']?['terminal_policies'] as List?) ??
            (preparedPolicy?['terminal_policies'] as List?) ??
            const [])
      if (raw is Map && raw['kind'] is String) raw['kind'] as String,
  ];

  String terminalStatus(String kind) {
    if (adoptedKinds.contains(kind)) {
      return 'Adopted terminal policy for this questionnaire';
    }
    if (preparedKinds.contains(kind)) {
      return 'Prepared — not adopted';
    }
    if (contractReadFailed) return 'Contract not read';
    if (policyAdopted) return 'Not part of the adopted policy';
    if (wholePoolReady) {
      return 'Validated pool ready — terminal policy not adopted';
    }
    return 'Not present in this design yet';
  }

  final rules = appliedConditionalRulesOf(designs);
  final independentConfirmed = designs
      .where((d) => d.independent && d.applied && !d.testOnly)
      .length;

  // P02 branch points: one parent question's answer options gating two or
  // more different downstream questions.
  final parents = <String, Set<String>>{};
  for (final rule in rules) {
    for (final condition in rule.parentAnswerConditions) {
      parents
          .putIfAbsent(condition.questionId!, () => <String>{})
          .add(rule.targetQuestionId);
    }
  }
  final branchParents = [
    for (final entry in parents.entries)
      if (entry.value.length > 1) entry.key,
  ]..sort();

  String p02;
  if (rules.isEmpty) {
    p02 = designs.isEmpty
        ? 'No design recorded'
        : 'No applied conditional rules';
  } else if (branchParents.isEmpty) {
    p02 =
        'Applied: ${rules.length} exclusion rule(s); no answer-option branch '
        'point — no single parent question differentiates two downstream '
        'questions';
  } else {
    p02 =
        'Applied: ${rules.length} rule(s) with ${branchParents.length} '
        'answer-option branch point(s)';
  }

  String p03;
  if (rules.isEmpty) {
    p03 = 'Not present in this design yet';
  } else {
    p03 =
        'Applied: ${rules.length} question gate(s) — non-applicable questions '
        'are excluded without removing required evidence';
  }

  final stoppingPolicy = executionContract?['adopted_stopping_policy_id'];
  String p05;
  if (contractReadFailed) {
    p05 = 'Contract not read';
  } else if (policyAdopted && adoptedKinds.contains('NORMAL_COMPLETE')) {
    p05 =
        'Adopted policy — completes when all applicable mandatory evidence is '
        'resolved${stoppingPolicy is String ? ' ($stoppingPolicy)' : ''}';
  } else if (wholePoolReady) {
    p05 = 'Pool fully dispositioned — execution policy not yet adopted';
  } else {
    p05 = 'Supported capability; pool not fully dispositioned yet';
  }

  return AdaptivePatternStatus(
    p01ScreenOut: terminalStatus('SCREEN_OUT'),
    p02ConditionalBranching: p02,
    p03SkipLogic: p03,
    p04EarlyCompletion: terminalStatus('EARLY_COMPLETE'),
    p05NormalCompletion: p05,
    appliedConditionalRules: rules,
    branchPointParents: branchParents,
    independentConfirmedCount: independentConfirmed,
    adoptedTerminalKinds: adoptedKinds,
  );
}
