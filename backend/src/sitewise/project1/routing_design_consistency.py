"""Consistency evaluation across configurations (D-14) and cause categories (D-17).

Two different questions, often confused
---------------------------------------
**D-14 — cross-configuration consistency.** The same target question is proposed
in two questionnaire configurations, and the two proposals disagree. Is that a
contradiction? Only if the configurations are the same in every respect that
could justify a difference. If configuration D supplies a fact that B does not,
two different rules may both be correct.

**D-17 — cause-category consistency.** A candidate treats stimulus facts as
applicability conditions; another rejects them on principle. Is that a
contradiction? Only if both candidates concern a construct that requires the
stimulus. `TESTQ-A4-1` names a menu and a price, so requiring both is correct;
`TESTQ-A1-2` names neither, so requiring a menu would be wrong.

The failure mode this module exists to prevent is the cheap answer: declaring two
candidates contradictory because they look different. That would be a false
positive, and a false positive here is expensive — it accuses a correct rule of
being wrong.

What is deliberately not claimed
--------------------------------
This module reports what the *records* say. It cannot establish that the model is
consistent, because the call designed to test D-14 live (R4-02) timed out and no
further call is authorised. Every result carries ``establishes_model_consistency``
as a literal ``False`` so a reader cannot mistake a replay for a live comparison.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sitewise.project1 import routing_design_semantics as SEM

# ---------------------------------------------------------------------------
# Verdicts
# ---------------------------------------------------------------------------

CONSISTENT = 'CONSISTENT'
CONTRADICTION = 'CONTRADICTION'
JUSTIFIED_DIFFERENCE = 'JUSTIFIED_DIFFERENCE'
UNRESOLVED = 'UNRESOLVED'
#: Two candidates treat one cause category differently on comparable constructs.
#: Deliberately not called a contradiction: the rules do not conflict with each
#: other, they apply a definition unevenly.
INCONSISTENT = 'INCONSISTENT'

#: An observation whose target question could not be established. Grouped apart
#: and never compared: an abstention that does not say which question it declines
#: cannot contradict anything about a specific question.
UNATTRIBUTED = 'UNATTRIBUTED'

#: Finding kinds. Each is a distinct reason, not a severity.
SAME_RULE = 'SAME_RULE'
DIFFERENT_RULE_SAME_CONTEXT = 'DIFFERENT_RULE_SAME_CONTEXT'
DIFFERENT_RULE_CHANGED_FACTS = 'DIFFERENT_RULE_CHANGED_FACTS'
DIFFERENT_RULE_CHANGED_STIMULI = 'DIFFERENT_RULE_CHANGED_STIMULI'
DIFFERENT_RULE_CHANGED_PROMPT = 'DIFFERENT_RULE_CHANGED_PROMPT'
ABSTAIN_VERSUS_PROPOSE = 'ABSTAIN_VERSUS_PROPOSE'
ABSTAIN_VERSUS_ABSTAIN = 'ABSTAIN_VERSUS_ABSTAIN'
CATEGORY_REASONING_DEFECT = 'CATEGORY_REASONING_DEFECT'
CATEGORY_INCONSISTENCY = 'CATEGORY_INCONSISTENCY'
CONSTRUCT_JUSTIFIES_DIFFERENCE = 'CONSTRUCT_JUSTIFIES_DIFFERENCE'


@dataclass(frozen=True)
class Observation:
    """One recorded outcome for one question in one configuration.

    Built from a stored cloud record. ``facts`` and ``stimuli`` describe what the
    *configuration* made available, because a difference is only justified by a
    difference in what could have been said.
    """
    configuration_id: str
    question_id: str
    decision: str                     # PROPOSE | ABSTAIN_NEEDS_REVIEW
    conditions: tuple = ()
    operator: str = 'ALL'
    effects: tuple = ()
    abstention_code: str | None = None
    abstention_reason: str | None = None
    facts: frozenset = frozenset()
    stimuli: frozenset = frozenset()
    source: str = ''
    #: The exact prompt bytes that produced this observation. Two rounds can carry
    #: the same version *label* while running different text (defect D-13), so a
    #: comparison that used the label would report a prompt change as a model
    #: inconsistency. The fingerprint is what actually distinguishes them.
    prompt_fingerprint: str = ''

    def condition_set(self) -> frozenset:
        return frozenset(self.conditions)

    def effect_for(self, question_id: str) -> str | None:
        for q, e in self.effects:
            if q == question_id:
                return e
        return None


def _behaviour_key(observation: Observation) -> tuple:
    """A comparable identity for a proposal: conditions, operator and effect."""
    return (observation.condition_set(), observation.operator,
            observation.effect_for(observation.question_id))


def compare_question(observations: list[Observation]) -> dict:
    """Compare every observation of one question across configurations."""
    if not observations:
        return {'question_id': None, 'verdict': UNRESOLVED, 'findings': [],
                'establishes_model_consistency': False}

    question_id = observations[0].question_id
    findings: list[dict] = []
    proposes = [o for o in observations if o.decision == 'PROPOSE']
    abstains = [o for o in observations if o.decision != 'PROPOSE']

    # -- propose vs propose ---------------------------------------------------
    for i, a in enumerate(proposes):
        for b in proposes[i + 1:]:
            same_facts = a.facts == b.facts
            same_stimuli = a.stimuli == b.stimuli
            same_prompt = a.prompt_fingerprint == b.prompt_fingerprint
            if _behaviour_key(a) == _behaviour_key(b):
                findings.append({'kind': SAME_RULE,
                                 'between': [a.configuration_id, b.configuration_id],
                                 'sources': [a.source, b.source]})
            elif not same_prompt:
                # Different prompt text is a different treatment, so a difference
                # in output is not evidence about the model's stability.
                findings.append({
                    'kind': DIFFERENT_RULE_CHANGED_PROMPT,
                    'between': [a.configuration_id, b.configuration_id],
                    'sources': [a.source, b.source],
                    'detail': {'a': a.prompt_fingerprint[:12],
                               'b': b.prompt_fingerprint[:12]}})
            elif not same_facts:
                findings.append({
                    'kind': DIFFERENT_RULE_CHANGED_FACTS,
                    'between': [a.configuration_id, b.configuration_id],
                    'sources': [a.source, b.source],
                    'detail': sorted(a.facts ^ b.facts)})
            elif not same_stimuli:
                findings.append({
                    'kind': DIFFERENT_RULE_CHANGED_STIMULI,
                    'between': [a.configuration_id, b.configuration_id],
                    'sources': [a.source, b.source],
                    'detail': sorted(a.stimuli ^ b.stimuli)})
            else:
                findings.append({
                    'kind': DIFFERENT_RULE_SAME_CONTEXT,
                    'between': [a.configuration_id, b.configuration_id],
                    'sources': [a.source, b.source],
                    'detail': {'a': sorted(a.condition_set()),
                               'b': sorted(b.condition_set())}})

    # -- propose vs abstain ---------------------------------------------------
    for p in proposes:
        for a in abstains:
            # A different question is not a disagreement about this one.
            if a.question_id != p.question_id:
                continue
            if p.prompt_fingerprint != a.prompt_fingerprint:
                kind = DIFFERENT_RULE_CHANGED_PROMPT
            elif p.facts == a.facts and p.stimuli == a.stimuli:
                kind = ABSTAIN_VERSUS_PROPOSE
            else:
                kind = DIFFERENT_RULE_CHANGED_FACTS
            findings.append({
                'kind': kind,
                'between': [p.configuration_id, a.configuration_id],
                'sources': [p.source, a.source],
                'detail': {'abstention_code': a.abstention_code,
                           'proposed': sorted(p.condition_set())}})

    # -- abstain vs abstain ---------------------------------------------------
    for i, a in enumerate(abstains):
        for b in abstains[i + 1:]:
            same = (a.abstention_code or '') == (b.abstention_code or '')
            findings.append({
                'kind': ABSTAIN_VERSUS_ABSTAIN,
                'between': [a.configuration_id, b.configuration_id],
                'detail': {'same_code': same, 'a': a.abstention_code,
                           'b': b.abstention_code}})

    verdict = _verdict(findings)
    return {'question_id': question_id, 'verdict': verdict, 'findings': findings,
            'establishes_model_consistency': False}


def _verdict(findings: list[dict]) -> str:
    if not findings:
        return CONSISTENT
    kinds = {f['kind'] for f in findings}
    if DIFFERENT_RULE_SAME_CONTEXT in kinds or ABSTAIN_VERSUS_PROPOSE in kinds:
        return CONTRADICTION
    if kinds <= {SAME_RULE, ABSTAIN_VERSUS_ABSTAIN}:
        return CONSISTENT
    if kinds & {DIFFERENT_RULE_CHANGED_FACTS, DIFFERENT_RULE_CHANGED_STIMULI,
                DIFFERENT_RULE_CHANGED_PROMPT, CONSTRUCT_JUSTIFIES_DIFFERENCE}:
        return JUSTIFIED_DIFFERENCE
    return UNRESOLVED


# ---------------------------------------------------------------------------
# D-17 — cause-category consistency
# ---------------------------------------------------------------------------

#: Phrases that reveal a candidate rejecting a stimulus fact because it "does not
#: identify a subgroup". That reasoning is a category error: a stimulus
#: prerequisite is not supposed to identify a respondent subgroup, and judging it
#: by that standard rejects a legitimate condition for the wrong reason.
_SUBGROUP_MISREADING = (
    'subgroup', 'does not identify', "doesn't identify", 'not identify',
    'no subgroup', 'does not distinguish', 'does not segment',
)


def cause_category_review(observations: list[Observation]) -> dict:
    """Whether the candidates apply the cause categories coherently.

    Two distinct questions are answered separately, because merging them is how
    D-17 was misdiagnosed:

    * **Is a rule inconsistent with another rule?** Only if the two concern the
      same construct. Different questions with different constructs are allowed
      to treat stimuli differently.
    * **Is a candidate's *reasoning* wrong?** Yes if it concludes "no dependency"
      on a construct that admits a stimulus dependency, having searched only for
      an answer-fact subgroup. That is a defect of the argument, not of the rule's
      relationship to another rule.
    """
    findings: list[dict] = []

    # -- per-candidate reasoning ---------------------------------------------
    for o in observations:
        if o.decision == 'PROPOSE':
            continue
        if o.abstention_code != 'NO_MEANINGFUL_DEPENDENCY':
            continue
        reading = SEM.construct_reading(o.question_id)
        if reading is None:
            continue
        admits_stimulus = SEM.STIMULUS_DEPENDENCY in reading.admissible_categories
        reason = (o.abstention_reason or '').lower()
        # A reason that only speaks of answer facts is searching category A. On a
        # construct that also admits category B, concluding "no dependency" from
        # a search of A alone is a category error — the candidate did not look
        # where the justified dependency lives.
        searches_answers_only = (
            'answer fact' in reason or 'subgroup' in reason
            or not any(k in reason for k in ('concept', 'menu', 'offer', 'stimulus',
                                             'occasion', 'feature')))
        if admits_stimulus and searches_answers_only:
            findings.append({
                'kind': CATEGORY_REASONING_DEFECT,
                'configuration_id': o.configuration_id,
                'question_id': o.question_id,
                'detail': ('concluded no dependency on a construct that admits a '
                           'stimulus dependency, having searched only for an '
                           'answer-fact subgroup; a stimulus prerequisite is not a '
                           'respondent subgroup and would not be found that way'),
            })
        elif not admits_stimulus:
            # The construct genuinely has no admissible dependency beyond the
            # respondent's own answers, so the abstention is correct and the
            # wording is incidental.
            findings.append({
                'kind': CONSTRUCT_JUSTIFIES_DIFFERENCE,
                'configuration_id': o.configuration_id,
                'question_id': o.question_id,
                'detail': 'the construct admits no stimulus dependency, so declining '
                          'one is correct',
            })

    # -- cross-question treatment of the stimulus category --------------------
    stimulus_proposals = [
        o for o in observations
        if o.decision == 'PROPOSE' and any(SEM.is_stimulus(f) for f, _o, _v in o.conditions)]
    stimulus_abstentions = [
        o for o in observations
        if o.decision != 'PROPOSE' and o.abstention_code == 'NO_MEANINGFUL_DEPENDENCY'
        and (SEM.construct_reading(o.question_id) is not None)
        and SEM.STIMULUS_DEPENDENCY in SEM.construct_reading(
            o.question_id).admissible_categories]
    for p in stimulus_proposals:
        for a in stimulus_abstentions:
            if a.question_id == p.question_id:
                continue
            findings.append({
                'kind': CATEGORY_INCONSISTENCY,
                'configuration_id': p.configuration_id,
                'question_id': p.question_id,
                'against': {'configuration_id': a.configuration_id,
                            'question_id': a.question_id},
                'detail': ('one candidate conditions on stimulus delivery while '
                           'another concludes no dependency on a construct of the '
                           'same kind, so the stimulus category is applied '
                           'differently to comparable constructs'),
            })

    return {'findings': findings,
            'verdict': _category_verdict(findings),
            'establishes_model_consistency': False}


def _category_verdict(findings: list[dict]) -> str:
    kinds = {f['kind'] for f in findings}
    if CATEGORY_INCONSISTENCY in kinds:
        return INCONSISTENT
    if CATEGORY_REASONING_DEFECT in kinds:
        # The rules do not conflict; one argument is unsound. Calling that a
        # contradiction would overstate it and accuse a coherent rule.
        return UNRESOLVED
    if not findings:
        return CONSISTENT
    return JUSTIFIED_DIFFERENCE


# ---------------------------------------------------------------------------
# Whole-record evaluation
# ---------------------------------------------------------------------------

def evaluate(observations: list[Observation]) -> dict:
    """Group by question and report both dimensions."""
    by_question: dict[str, list[Observation]] = {}
    unattributed: list[Observation] = []
    for o in observations:
        if not o.question_id or o.question_id == UNATTRIBUTED:
            unattributed.append(o)
            continue
        by_question.setdefault(o.question_id, []).append(o)

    per_question = [compare_question(group)
                    for _q, group in sorted(by_question.items())]
    categories = cause_category_review(observations)

    contradictions = [r for r in per_question if r['verdict'] == CONTRADICTION]
    justified = [r for r in per_question if r['verdict'] == JUSTIFIED_DIFFERENCE]

    return {
        'questions_examined': len(per_question),
        'observations': len(observations),
        'per_question': per_question,
        'cause_categories': categories,
        'contradictions': [r['question_id'] for r in contradictions],
        'justified_differences': [r['question_id'] for r in justified],
        'unattributed': [
            {'configuration_id': o.configuration_id, 'source': o.source,
             'decision': o.decision, 'abstention_code': o.abstention_code}
            for o in unattributed],
        'establishes_model_consistency': False,
        'limitation': ('A replay of recorded outcomes. The live cross-configuration '
                       'comparison was not completed: R4-02 timed out and no further '
                       'provider call is authorised. Nothing here establishes that the '
                       'model is consistent; it establishes what the records say.'),
    }


__all__ = [
    'ABSTAIN_VERSUS_ABSTAIN', 'ABSTAIN_VERSUS_PROPOSE', 'CATEGORY_INCONSISTENCY',
    'CATEGORY_REASONING_DEFECT', 'CONSISTENT', 'CONTRADICTION',
    'CONSTRUCT_JUSTIFIES_DIFFERENCE', 'DIFFERENT_RULE_CHANGED_FACTS',
    'DIFFERENT_RULE_CHANGED_STIMULI', 'DIFFERENT_RULE_SAME_CONTEXT',
    'JUSTIFIED_DIFFERENCE', 'Observation', 'SAME_RULE', 'UNATTRIBUTED',
    'INCONSISTENT', 'UNRESOLVED',
    'cause_category_review', 'compare_question', 'evaluate',
]
