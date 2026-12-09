/// Authoritative P01–P05 adaptive pattern status derivation.
///
/// This module is the single place where the five pattern statuses are decided.
/// Every status is derived from backend evidence the Stage 4 panel already
/// mounts — never from question wording, never from generic card counts.
///
/// **Semantic state, not display text.** Each pattern resolves to an
/// [AdaptivePatternState] plus a human-readable [AdaptivePatternStateView.description].
/// Presentation reads the state; the description is for the reader only. No
/// consumer may decide a colour, a chip or an icon by comparing the description
/// to an English phrase — that is what made an earlier version paint
/// "Contract not read" with the same "done" treatment as "Adopted".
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
///   conditional rule is an *exclusion gate* only when its routing effect is
///   `ADMIT` (P03 evidence: the gated question is not asked when the predicate
///   fails). A *branch point* (P02 evidence) additionally requires one parent
///   question's answer options to gate two or more different downstream
///   questions — different responses leading to different subsequent questions.
///   P03 can be present without P02; P02 cannot be present without P03. They
///   are reported separately and neither is inferred from the other's count.
/// - **P05** distinguishes engine capability from completion authority: only
///   an adopted ready-set policy with its stopping policy binds the
///   questionnaire's completion condition. Pool readiness alone is reported
///   as "policy not yet adopted".
///
/// A failed contract read makes terminal statuses [AdaptivePatternState.unavailable]
/// — never "not adopted", which would be a claim the panel cannot stand behind.
library;

import 'package:sitewise_jaspr_web/features/assessment/data/routing_design_api.dart';

/// Dart 3 core libraries expose `firstOrNull` only through package:collection;
/// this local extension keeps the module dependency-free.
extension _FirstOrNull<T> on Iterable<T> {
  T? get firstOrNull => isEmpty ? null : first;
}

/// The routing effect vocabulary the backend contract defines
/// (`backend/src/sitewise/project1/routing_design_contract.py`: `EFFECTS`).
///
/// [unknown] covers a missing, empty or unrecognised value. It is never folded
/// into [admit]: an effect this build cannot read is not evidence of anything.
enum RoutingEffect { admit, withhold, unknown }

/// Parses the stored effect verbatim. No case folding, no guessing.
RoutingEffect routingEffectOf(String raw) => switch (raw) {
  'ADMIT' => RoutingEffect.admit,
  'WITHHOLD' => RoutingEffect.withhold,
  _ => RoutingEffect.unknown,
};

/// One resolved condition from a design card's provenance.
class TransitionCondition {
  const TransitionCondition({
    required this.fact,
    required this.kind,
    this.questionId,
    this.optionIndex,
    this.code,
    this.codes = const [],
    this.derivedFactId,
    this.operator,
  });

  final String fact;

  /// `ANSWER_OPTION` (resolved to question + option + code),
  /// `DERIVED_FACT` (a governed Boolean projection of one question's codebook),
  /// `ANSWER_OPTION_UNRESOLVED`, or `OTHER_FACT` (legacy fixed fact).
  final String kind;
  final String? questionId;
  final int? optionIndex;
  final String? code;

  /// The answer codes that satisfy a `DERIVED_FACT` condition. A derived fact
  /// is TRUE when any accepted answer code is in this set, so the set — not a
  /// single code — is its answer-condition semantics.
  final List<String> codes;

  /// The derived fact's own id, so two facts over the same question stay
  /// distinguishable.
  final String? derivedFactId;

  /// The stored operator, e.g. `IS_TRUE`. Only an affirmative test can be read
  /// as an admission condition; `IS_FALSE` and anything unrecognised are not.
  final String? operator;

  static TransitionCondition? fromJson(Map<String, dynamic> json) {
    final fact = json['fact'];
    if (fact is! String || fact.isEmpty) return null;
    final rawCodes = json['codes'];
    return TransitionCondition(
      fact: fact,
      kind: (json['kind'] as String?) ?? 'OTHER_FACT',
      questionId: json['question_id'] as String?,
      optionIndex: json['option_index'] is int ? json['option_index'] as int : null,
      code: json['code'] as String?,
      codes: rawCodes is List
          ? [
              for (final value in rawCodes)
                if (value is String && value.isNotEmpty) value,
            ]
          : const [],
      derivedFactId: json['derived_fact_id'] as String?,
      operator: json['operator'] as String?,
    );
  }

  /// Whether this condition is an affirmative answer condition on a known
  /// question — the only shape that can carry branch evidence.
  ///
  /// A derived fact is admitted only when it is affirmatively tested
  /// (`IS_TRUE`), because a `FALSE` state is itself unresolved-dominant: the
  /// fact is not "false" for a refusal or a cannot-judge answer, so reading it
  /// as a negative branch would invent a transition the runtime never makes.
  bool get isAffirmativeAnswerCondition {
    if (questionId == null || questionId!.isEmpty) return false;
    if (kind == 'ANSWER_OPTION') return code != null && code!.isNotEmpty;
    if (kind == 'DERIVED_FACT') {
      return (derivedFactId?.isNotEmpty ?? false) &&
          codes.isNotEmpty &&
          (operator == null || operator!.isEmpty || operator == 'IS_TRUE');
    }
    return false;
  }

  /// The identity of the *condition*, not of the fact that spells it.
  ///
  /// Two follow-ups gated by the same prerequisite answer share a signature and
  /// are therefore one condition, not two alternatives. That distinction is
  /// what stops an identical applicability condition from being read as a
  /// branch point.
  String get signature {
    if (kind == 'DERIVED_FACT') {
      return '${questionId!}|FACT:$derivedFactId';
    }
    return '${questionId!}|CODE:$code';
  }
}

/// One applied conditional rule with its structured evidence.
class AppliedConditionalRule {
  const AppliedConditionalRule({
    required this.designId,
    required this.targetQuestionId,
    required this.effect,
    required this.rawEffect,
    required this.conditions,
  });

  final String designId;
  final String targetQuestionId;

  /// The parsed routing effect. Only [RoutingEffect.admit] justifies an
  /// exclusion-gate claim; [RoutingEffect.withhold] inverts the gate and
  /// [RoutingEffect.unknown] carries no meaning this build can rely on.
  final RoutingEffect effect;

  /// The stored value, kept verbatim so an unrecognised effect can be reported
  /// rather than silently discarded.
  final String rawEffect;

  final List<TransitionCondition> conditions;

  /// Whether this rule excludes a question when its predicate fails — the only
  /// semantics P03 may claim. The confirmed-design validator currently pins
  /// `ADMIT`, but the derivation must not depend on that invariant holding.
  bool get isExclusionGate => effect == RoutingEffect.admit;

  /// Answer conditions that reference a *different* question than the one this
  /// rule governs — the only conditions that can create a branch.
  ///
  /// Derived applicability facts are included: they are projections of a real
  /// prerequisite question's codebook, so they carry the same branch evidence
  /// as a direct answer-option condition. Unattributable facts are excluded
  /// rather than asserted against a null question.
  Iterable<TransitionCondition> get parentAnswerConditions => conditions.where(
    (c) => c.isAffirmativeAnswerCondition && c.questionId != targetQuestionId,
  );
}

/// What a derived status actually asserts.
///
/// This is the authoritative basis for presentation. Adding a value here is a
/// deliberate act; nothing may be inferred from wording.
enum AdaptivePatternState {
  /// Adopted in the execution contract's adoption ledger.
  adopted,

  /// Applied and evidenced by the design cards (rules, gates, branch points).
  applied,

  /// Present in a prepared manifest that has not been adopted.
  prepared,

  /// A validated pool is ready, but no terminal policy has been adopted.
  validated,

  /// The pattern is absent from the current design.
  notPresent,

  /// A policy is adopted, but it does not include this pattern.
  notConfigured,

  /// The evidence could not be read, so no claim can be made.
  unavailable,

  /// The runtime supports the pattern; this questionnaire does not use it.
  supportedOnly,

  /// Evidence exists but this build cannot classify it.
  unknown,
}

/// A semantic state with the sentence the panel shows for it.
///
/// The description is *derived from* the state, never the other way round: a
/// consumer that needs a colour reads [state].
class AdaptivePatternStateView {
  const AdaptivePatternStateView(this.state, this.description);

  final AdaptivePatternState state;
  final String description;

  @override
  String toString() => '${state.name}: $description';
}

/// Visual weight a state warrants. Framework-free on purpose: the presentation
/// layer maps it to a CSS class, and no other layer needs to know the mapping.
enum AdaptivePatternTone {
  /// Adopted, or applied with evidence.
  done,

  /// A claim cannot be made, or a near-state is likely to be misread.
  attention,

  /// Nothing to report.
  muted,
}

/// Maps a semantic state to its tone. Exhaustive by construction, so a new
/// state cannot silently inherit a "done" treatment.
AdaptivePatternTone adaptivePatternTone(AdaptivePatternState state) =>
    switch (state) {
      AdaptivePatternState.adopted || AdaptivePatternState.applied =>
        AdaptivePatternTone.done,
      AdaptivePatternState.prepared ||
      AdaptivePatternState.unavailable ||
      AdaptivePatternState.unknown => AdaptivePatternTone.attention,
      AdaptivePatternState.validated ||
      AdaptivePatternState.notPresent ||
      AdaptivePatternState.notConfigured ||
      AdaptivePatternState.supportedOnly => AdaptivePatternTone.muted,
    };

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

  final AdaptivePatternStateView p01ScreenOut;
  final AdaptivePatternStateView p02ConditionalBranching;
  final AdaptivePatternStateView p03SkipLogic;
  final AdaptivePatternStateView p04EarlyCompletion;
  final AdaptivePatternStateView p05NormalCompletion;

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
    var rawEffect = '';
    final effects = design.provenance['routing_effects'];
    if (effects is List) {
      for (final row in effects) {
        if (row is Map &&
            row['effect'] is String &&
            (row['question_id'] == null ||
                design.questions.contains(row['question_id']) ||
                (design.questions.isNotEmpty &&
                    row['question_id'] == design.questions.first))) {
          rawEffect = row['effect'] as String;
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
      effect: routingEffectOf(rawEffect),
      rawEffect: rawEffect,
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

  AdaptivePatternStateView terminalStatus(String kind) {
    if (adoptedKinds.contains(kind)) {
      return const AdaptivePatternStateView(
        AdaptivePatternState.adopted,
        'Adopted terminal policy for this questionnaire',
      );
    }
    if (preparedKinds.contains(kind)) {
      return const AdaptivePatternStateView(
        AdaptivePatternState.prepared,
        'Prepared — not adopted',
      );
    }
    if (contractReadFailed) {
      return const AdaptivePatternStateView(
        AdaptivePatternState.unavailable,
        'Contract not read',
      );
    }
    if (policyAdopted) {
      return const AdaptivePatternStateView(
        AdaptivePatternState.notConfigured,
        'Not part of the adopted policy',
      );
    }
    if (wholePoolReady) {
      return const AdaptivePatternStateView(
        AdaptivePatternState.validated,
        'Validated pool ready — terminal policy not adopted',
      );
    }
    return const AdaptivePatternStateView(
      AdaptivePatternState.notPresent,
      'Not present in this design yet',
    );
  }

  final rules = appliedConditionalRulesOf(designs);
  final independentConfirmed = designs
      .where((d) => d.independent && d.applied && !d.testOnly)
      .length;

  // P02 branch points: one parent question whose *different* answer
  // conditions lead to different downstream questions.
  //
  // Keyed by the condition signature, not by the parent question alone. Two
  // follow-ups gated by the same prerequisite answer are one condition applied
  // twice — they are not alternative branches — so a parent only becomes a
  // branch point when at least two distinct condition signatures on it reach
  // different target questions. A direct answer-option condition and a derived
  // applicability fact over the same question are different signatures and can
  // therefore form a genuine branch.
  //
  // Branching is polarity-agnostic: a withholding rule still makes one answer
  // lead somewhere a different answer does not, so P02 counts every applied
  // rule. P03 is the claim that depends on the effect, and is computed below.
  final conditionsByParent = <String, Map<String, Set<String>>>{};
  for (final rule in rules) {
    if (rule.targetQuestionId.isEmpty) continue;
    for (final condition in rule.parentAnswerConditions) {
      conditionsByParent
          .putIfAbsent(condition.questionId!, () => <String, Set<String>>{})
          .putIfAbsent(condition.signature, () => <String>{})
          .add(rule.targetQuestionId);
    }
  }
  final branchParents = <String>[];
  for (final parent in conditionsByParent.entries) {
    final signatures = parent.value;
    if (signatures.length < 2) continue;
    // The distinct conditions must actually reach different questions. Two
    // conditions that both gate the same single question are one gate stated
    // twice, not a branch.
    final targets = <String>{for (final set in signatures.values) ...set};
    if (targets.length > 1) branchParents.add(parent.key);
  }
  branchParents.sort();
  final derivedFactConditions = {
    for (final rule in rules)
      for (final condition in rule.parentAnswerConditions)
        if (condition.kind == 'DERIVED_FACT') condition.derivedFactId,
  }.whereType<String>().toList()..sort();

  AdaptivePatternStateView p02;
  if (rules.isEmpty) {
    p02 = AdaptivePatternStateView(
      AdaptivePatternState.notPresent,
      designs.isEmpty ? 'No design recorded' : 'No applied conditional rules',
    );
  } else if (branchParents.isEmpty) {
    final allExclusion = rules.every((r) => r.isExclusionGate);
    p02 = AdaptivePatternStateView(
      AdaptivePatternState.applied,
      'Applied: ${rules.length} ${allExclusion ? 'exclusion rule(s)' : 'rule(s)'}; '
      'no branch point — no single prerequisite question differentiates two '
      'downstream questions',
    );
  } else {
    p02 = AdaptivePatternStateView(
      AdaptivePatternState.applied,
      'Applied: ${rules.length} rule(s) with ${branchParents.length} '
      'branch point(s)'
      '${derivedFactConditions.isEmpty ? '' : ' (${derivedFactConditions.length} derived applicability fact(s) read)'}',
    );
  }

  final exclusionGates = rules.where((r) => r.isExclusionGate).toList();
  final withholding =
      rules.where((r) => r.effect == RoutingEffect.withhold).toList();
  final unverified =
      rules.where((r) => r.effect == RoutingEffect.unknown).toList();

  AdaptivePatternStateView p03;
  if (rules.isEmpty) {
    p03 = const AdaptivePatternStateView(
      AdaptivePatternState.notPresent,
      'Not present in this design yet',
    );
  } else if (exclusionGates.isEmpty) {
    // No rule carries the semantics the exclusion-gate claim requires, so the
    // claim is not made. An unreadable effect is reported, never absorbed.
    final reasons = [
      if (withholding.isNotEmpty)
        '${withholding.length} withholding rule(s) hide a question when the '
            'predicate holds, which is the inverse of an exclusion gate',
      if (unverified.isNotEmpty)
        '${unverified.length} rule(s) carry a routing effect this build does '
            'not recognise${unverified.first.rawEffect.isEmpty ? ' (none stored)' : ' (${unverified.first.rawEffect})'}',
    ].join('; ');
    p03 = AdaptivePatternStateView(
      AdaptivePatternState.unknown,
      'Applied rules do not establish skip logic: $reasons',
    );
  } else {
    final excluded = [
      if (withholding.isNotEmpty)
        '${withholding.length} withholding rule(s) not counted here',
      if (unverified.isNotEmpty)
        '${unverified.length} rule(s) with an unrecognised routing effect not '
            'counted here',
    ].join('; ');
    p03 = AdaptivePatternStateView(
      AdaptivePatternState.applied,
      'Applied: ${exclusionGates.length} question gate(s) — non-applicable '
      'questions are excluded without removing required evidence'
      '${excluded.isEmpty ? '' : ' ($excluded)'}',
    );
  }

  final stoppingPolicy = executionContract?['adopted_stopping_policy_id'];
  AdaptivePatternStateView p05;
  if (contractReadFailed) {
    p05 = const AdaptivePatternStateView(
      AdaptivePatternState.unavailable,
      'Contract not read',
    );
  } else if (policyAdopted && adoptedKinds.contains('NORMAL_COMPLETE')) {
    p05 = AdaptivePatternStateView(
      AdaptivePatternState.adopted,
      'Adopted policy — completes when all applicable mandatory evidence is '
      'resolved${stoppingPolicy is String ? ' ($stoppingPolicy)' : ''}',
    );
  } else if (wholePoolReady) {
    p05 = const AdaptivePatternStateView(
      AdaptivePatternState.validated,
      'Pool fully dispositioned — execution policy not yet adopted',
    );
  } else {
    p05 = const AdaptivePatternStateView(
      AdaptivePatternState.supportedOnly,
      'Supported capability; pool not fully dispositioned yet',
    );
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
