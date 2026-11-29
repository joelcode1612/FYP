"""Complete cause-effect comparison between a candidate and the reference.

Why this module exists
----------------------
Defect D-18. The original ``score_candidate`` compared one thing — the *effect*
the candidate applies — against the effect the reference expects. ``R4-03``
declared three conditions where ``REF-A4-1`` names two, and still scored
``match: true``, because the third condition did not change the effect at the
point that was tested. A rule that over-declares is not wrong in that state; it
is wrong in the states the test never visited, and it misdescribes its own
population in all of them.

The correction is not "compare condition sets literally". Two rules can be
written differently and mean the same thing, and a literal comparison would call
the correct one wrong. The correction is to compare the rules **as functions over
the feasible questionnaire states**: enumerate the states the engine can actually
reach, evaluate both rules in each, and compare the resulting behaviour vectors.
Literal equality then becomes the special case it is.

Three-valued evaluation
-----------------------
A state can leave a fact undecided, and an undecided input is not a false one.
``_admits`` therefore returns ``True`` / ``False`` / ``None`` and the vector keeps
the three apart. Collapsing ``None`` into ``False`` would make "the interview has
not reached this question" indistinguishable from "the respondent does not
qualify", which is the distinction the whole engine is built to preserve.

Feasible states, not the full boolean cube
------------------------------------------
A global prerequisite is enforced by every gate, so a state in which it is false
is unreachable for any question the design could gate. Enumerating it would make
every correct rule look over-declared. ``_feasible_domains`` pins such a fact to
its enforced value and records that it did so, so the restriction is visible in
the result rather than hidden in the arithmetic.
"""
from __future__ import annotations

import itertools

from sitewise.project1 import routing_design_semantics as S

# ---------------------------------------------------------------------------
# Outcome vocabulary
# ---------------------------------------------------------------------------
# These are *comparison* outcomes, not refusal codes. A refusal code (``RD_*``)
# says a candidate may not be admitted. A comparison outcome says how a candidate
# that *was* admitted relates to the reference. Keeping the two vocabularies
# apart matters: ``REDUNDANT_GLOBAL_PREREQUISITE`` is not a refusal — R4-03 is
# admissible and redundant at the same time.

EXACT_MATCH = 'EXACT_MATCH'
SEMANTICALLY_EQUIVALENT = 'SEMANTICALLY_EQUIVALENT'
REDUNDANT_GLOBAL_PREREQUISITE = 'REDUNDANT_GLOBAL_PREREQUISITE'
OVERDECLARED_CONDITION = 'OVERDECLARED_CONDITION'
MISSING_REQUIRED_CONDITION = 'MISSING_REQUIRED_CONDITION'
INCORRECT_CONDITION = 'INCORRECT_CONDITION'
INCORRECT_LOGICAL_OPERATOR = 'INCORRECT_LOGICAL_OPERATOR'
INCORRECT_EFFECT = 'INCORRECT_EFFECT'
UNSUPPORTED_DEPENDENCY = 'UNSUPPORTED_DEPENDENCY'
REVIEW_REQUIRED = 'REVIEW_REQUIRED'

OUTCOMES = (EXACT_MATCH, SEMANTICALLY_EQUIVALENT, REDUNDANT_GLOBAL_PREREQUISITE,
            OVERDECLARED_CONDITION, MISSING_REQUIRED_CONDITION, INCORRECT_CONDITION,
            INCORRECT_LOGICAL_OPERATOR, INCORRECT_EFFECT, UNSUPPORTED_DEPENDENCY,
            REVIEW_REQUIRED)

#: Outcomes that mean "the candidate states the same rule as the reference".
#: Only these may be reported as agreement. Everything else is a finding.
AGREEMENT_OUTCOMES = frozenset({EXACT_MATCH, SEMANTICALLY_EQUIVALENT})

#: Outcomes that are findings but not refusals: the rule works, and a reviewer
#: must still see what is wrong with it.
NON_BLOCKING_FINDINGS = frozenset({REDUNDANT_GLOBAL_PREREQUISITE})

#: Fallback domains when no context is supplied. Deliberately conservative: a
#: fact whose domain is unknown is treated as boolean, except the one enum this
#: programme always has.
_DOMAIN_FALLBACK: dict[str, tuple] = {
    'Q04_ANSWER': ('ZERO', 'SUBSTANTIVE_NONZERO', 'REFUSED', 'NOT_ANSWERED',
                   'SKIPPED', 'INVALID'),
}

#: Upper bound on enumerated states. Exceeding it is a programming error, not a
#: rule defect, so it raises rather than silently sampling.
MAX_STATES = 50_000


# ---------------------------------------------------------------------------
# Normalisation — accept a candidate or a reference rule with the same code
# ---------------------------------------------------------------------------

def _condition_tuple(c) -> tuple[str, str, tuple[str, ...]]:
    """One condition as ``(fact, operator, values)`` from either source.

    A contract ``CauseCondition`` has ``.fact/.operator/.values``; a reference
    rule stores plain tuples. Normalising here means the comparison cannot be
    tuned to one of them, which is the property that makes "the model agrees with
    the reference" mean anything.
    """
    if isinstance(c, (tuple, list)):
        fact, operator = c[0], c[1]
        values = tuple(c[2]) if len(c) > 2 and c[2] else ()
        return fact, operator, values
    return (c.fact, c.operator, tuple(c.values or ()))


def _normalise(conditions) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """Canonical, order-independent, duplicate-free condition set.

    Sorted so that ``[a, b]`` and ``[b, a]`` compare equal: with ``ALL`` and
    ``ANY`` the order carries no meaning, and treating it as significant would
    report a reordering as a difference.
    """
    seen: dict[tuple[str, str, tuple[str, ...]], None] = {}
    for c in conditions or ():
        fact, operator, values = _condition_tuple(c)
        seen[(fact, operator, tuple(sorted(values)))] = None
    return tuple(sorted(seen))


def _facts_of(conditions) -> frozenset[str]:
    return frozenset(f for f, _o, _v in conditions)


# ---------------------------------------------------------------------------
# Three-valued admission
# ---------------------------------------------------------------------------

def _holds(fact: str, operator: str, values: tuple[str, ...], state: dict) -> bool | None:
    if fact not in state:
        return None
    value = state[fact]
    if value is None:
        return None
    if operator == 'IS_TRUE':
        return value is True
    if operator == 'IS_FALSE':
        return value is False
    if operator == 'EQ':
        return value == (values[0] if values else None)
    if operator == 'NE':
        return value != (values[0] if values else None)
    if operator == 'IN':
        return value in values
    if operator == 'NOT_IN':
        return value not in values
    raise ValueError(f'unknown operator {operator!r}')


def _admits(conditions, operator: str, state: dict) -> bool | None:
    """``True`` / ``False`` / ``None`` — the rule's behaviour in one state.

    Uses the engine's own fail-closed order: for ``ALL`` a definite false wins
    over an undecided, and for ``ANY`` a definite true does. That order is not
    arbitrary — it is what ``evaluate_rule`` and ``A2.gate`` both do, so a
    comparison that used a different order would disagree with the system it is
    supposed to be checking.
    """
    if not conditions:
        return True
    results = [_holds(f, o, v, state) for f, o, v in conditions]
    if operator == 'ANY':
        if any(r is True for r in results):
            return True
        if any(r is None for r in results):
            return None
        return False
    if any(r is False for r in results):
        return False
    if any(r is None for r in results):
        return None
    return True


# ---------------------------------------------------------------------------
# State space
# ---------------------------------------------------------------------------

def _domain(fact: str, facts_spec: dict | None) -> tuple:
    if facts_spec and fact in facts_spec:
        spec = facts_spec[fact]
        kind = getattr(spec, 'kind', None)
        domain = tuple(getattr(spec, 'domain', ()) or ())
        if kind == 'BOOLEAN':
            return (True, False)
        if domain:
            return domain + (None,)
    if fact in _DOMAIN_FALLBACK:
        return _DOMAIN_FALLBACK[fact] + (None,)
    return (True, False, None)


def _feasible_domains(facts: frozenset[str], facts_spec: dict | None) -> tuple[dict, list[str]]:
    """Domains restricted to states the engine can actually reach.

    A global prerequisite is pinned to its enforced value. ``Q01_SCREEN`` is only
    ever ``'ELIGIBLE'`` for a question any design could gate, so enumerating
    ``'AREA_OUTSIDE'`` would score every correct rule as over-declared in a state
    that cannot occur. The pin is returned alongside so the result states it.
    """
    domains: dict[str, tuple] = {}
    pinned: list[str] = []
    for fact in sorted(facts):
        if fact in S.GLOBAL_PREREQUISITE_FACTS:
            domains[fact] = ('ELIGIBLE',)
            pinned.append(fact)
        else:
            domains[fact] = _domain(fact, facts_spec)
    return domains, pinned


def _behaviour_vector(conditions, operator: str, domains: dict) -> tuple:
    keys = list(domains)
    combos = itertools.product(*(domains[k] for k in keys))
    vector = []
    for combo in combos:
        if len(vector) >= MAX_STATES:
            raise RuntimeError(f'state space exceeds {MAX_STATES}')
        vector.append(_admits(conditions, operator, dict(zip(keys, combo))))
    return tuple(vector)


# ---------------------------------------------------------------------------
# The comparison
# ---------------------------------------------------------------------------

def compare_candidate(candidate, rule_obj, facts: dict | None = None,
                      facts_spec: dict | None = None) -> dict:
    """Compare one admitted candidate with one reference rule, completely.

    ``facts`` is the fact state the reference is evaluated in (the scenario
    state). ``facts_spec`` is the contract's ``FactSpec`` map, used for domains;
    omitting it falls back to conservative domains and the result says so.

    Returns a dict. The original candidate is never mutated: ``normalised`` is a
    separate representation, so a caller can record both and a reviewer can see
    that the model's output was preserved.
    """
    candidate_conditions = _normalise(getattr(candidate, 'cause_conditions', ()))
    reference_conditions = _normalise(rule_obj.conditions)
    candidate_operator = getattr(candidate, 'logical_operator', 'ALL') or 'ALL'
    reference_operator = rule_obj.logical_operator or 'ALL'

    declared = [e.effect for e in getattr(candidate, 'routing_effects', ())
                if e.question_id == rule_obj.question_id]
    declared_effect = declared[0] if declared else None

    # -- effect, computed from the candidate's own conditions -----------------
    if facts is None:
        facts = {}
    applied = _admits(candidate_conditions, candidate_operator,
                      {k: (None if v == 'NOT_ANSWERED' else v) for k, v in facts.items()})
    applied_effect = (None if declared_effect is None
                      else declared_effect if applied is True
                      else ('WITHHOLD' if declared_effect == 'ADMIT' else 'ADMIT'))

    # -- expected effect ------------------------------------------------------
    if rule_obj.unconditional:
        expected_effect = 'ADMIT'
        expected_outcome = 'UNCONDITIONAL'
    else:
        ref_applied = _admits(reference_conditions, reference_operator,
                              {k: (None if v == 'NOT_ANSWERED' else v) for k, v in facts.items()})
        expected_effect = 'ADMIT' if ref_applied is True else 'WITHHOLD'
        expected_outcome = 'ADMITTED' if ref_applied is True else (
            'WITHHELD_INPUT_UNDECIDED' if ref_applied is None
            else 'WITHHELD_CONDITION_FALSE')

    # -- state-space behaviour ------------------------------------------------
    union = _facts_of(candidate_conditions) | _facts_of(reference_conditions)
    domains, pinned = _feasible_domains(union, facts_spec)
    cand_vec = _behaviour_vector(candidate_conditions, candidate_operator, domains)
    ref_vec = _behaviour_vector(reference_conditions, reference_operator, domains)
    behaviour_equal = cand_vec == ref_vec

    # -- condition-set relations ----------------------------------------------
    cand_facts = _facts_of(candidate_conditions)
    ref_facts = _facts_of(reference_conditions)
    extra = cand_facts - ref_facts
    missing = ref_facts - cand_facts
    extra_are_global = bool(extra) and all(S.is_global_prerequisite(f) for f in extra)

    literal_equal = (candidate_conditions == reference_conditions
                     and candidate_operator == reference_operator)

    # -- outcome, in priority order -------------------------------------------
    # The effect is checked first for a conditional reference: a rule that
    # withholds where the reference admits is wrong regardless of how neatly it
    # is written, and reporting "over-declared" would bury that.
    outcome: str
    reasons: list[str] = []

    if rule_obj.unconditional:
        if candidate_conditions:
            outcome = UNSUPPORTED_DEPENDENCY
            reasons.append('the reference says this question has no dependency; '
                           'the candidate introduces one')
        elif declared_effect == 'WITHHOLD':
            # Withholding is a real routing decision and the reference forbids it.
            outcome = INCORRECT_EFFECT
            reasons.append('the candidate withholds a question the reference asks '
                           'of everyone screened in')
        else:
            # No conditions and an ADMIT (or no declared effect at all) restates
            # the default. It is not a dependency, so it is not a defect — but it
            # is also not an adaptive design, and the card projection refuses it.
            outcome = EXACT_MATCH
            reasons.append('both ask the question of everyone screened in; the '
                           'candidate adds no dependency')
    elif applied_effect is not None and applied_effect != expected_effect:
        outcome = INCORRECT_EFFECT
        reasons.append(f'reference expects {expected_effect} ({expected_outcome}); '
                       f'candidate applies {applied_effect}')
    elif literal_equal:
        outcome = EXACT_MATCH
        reasons.append('identical conditions, operator and effect')
    elif behaviour_equal and extra_are_global:
        outcome = REDUNDANT_GLOBAL_PREREQUISITE
        reasons.append(
            'behaviour is identical once the global prerequisite '
            f'({", ".join(sorted(extra))}) is pinned to its enforced value; the '
            'extra condition does no work')
    elif behaviour_equal:
        outcome = SEMANTICALLY_EQUIVALENT
        reasons.append('different written form, identical behaviour in every '
                       'feasible state')
    elif extra_are_global:
        outcome = REDUNDANT_GLOBAL_PREREQUISITE
        reasons.append(f'only difference is a global prerequisite '
                       f'({", ".join(sorted(extra))})')
    elif extra:
        outcome = OVERDECLARED_CONDITION
        reasons.append(f'candidate adds {sorted(extra)} beyond the reference')
    elif missing:
        outcome = MISSING_REQUIRED_CONDITION
        reasons.append(f'candidate omits {sorted(missing)} required by the reference')
    elif candidate_operator != reference_operator:
        outcome = INCORRECT_LOGICAL_OPERATOR
        reasons.append(f'candidate combines with {candidate_operator}, reference '
                       f'with {reference_operator}')
    elif cand_facts == ref_facts:
        outcome = INCORRECT_CONDITION
        reasons.append('same facts, different operator or value')
    else:
        outcome = REVIEW_REQUIRED
        reasons.append('the difference could not be classified')

    # -- semantics contract findings -----------------------------------------
    assessment = S.assess_relationship(
        question_id=rule_obj.question_id,
        conditions=[_NamedCondition(f, o, v) for f, o, v in candidate_conditions],
        routing_effect=declared_effect or 'NONE',
        rationale=rule_obj.rationale,
        counterexamples=(rule_obj.counter_argument,) if rule_obj.counter_argument else (),
    )

    # A reviewer must see the qualified status: "one tested effect matched" is not
    # a pass, and an unqualified PASS is what D-18 was.
    qualified = outcome in AGREEMENT_OUTCOMES

    return {
        'rule_id': rule_obj.rule_id,
        'question_id': rule_obj.question_id,
        'outcome': outcome,
        'qualified': qualified,
        'reasons': reasons,
        'expected_outcome': expected_outcome,
        'expected_effect': expected_effect,
        'observed_effect': applied_effect,
        'declared_effect': declared_effect,
        'behaviour_equal': behaviour_equal,
        'literal_equal': literal_equal,
        'states_examined': len(cand_vec),
        'pinned_facts': pinned,
        'extra_conditions': sorted(extra),
        'missing_conditions': sorted(missing),
        'categories': list(assessment.categories),
        'semantic_defects': list(assessment.defects),
        'relationship': assessment.as_dict(),
        'owner_review_required': rule_obj.owner_review_required,
        # Preserved and normalised are separate keys on purpose: the model's own
        # output must remain readable, and a reviewer must be able to tell which
        # representation a verdict was computed from.
        'normalised': {
            'conditions': [{'fact': f, 'operator': o, 'values': list(v)}
                           for f, o, v in candidate_conditions],
            'logical_operator': candidate_operator,
            'declared_effect': declared_effect,
        },
    }


class _NamedCondition:
    """Adapter so a normalised tuple satisfies the semantics interface."""

    __slots__ = ('fact', 'operator', 'values')

    def __init__(self, fact: str, operator: str, values: tuple):
        self.fact, self.operator, self.values = fact, operator, values


def decision_table(candidate, rule_obj, facts_spec: dict | None = None) -> list[dict]:
    """Every feasible state, with both rules' behaviour. The evidence for the outcome.

    Returned separately from the comparison so a reviewer can check the verdict
    rather than trust it. This is the "decision-table testing" the directive
    requires, made inspectable instead of implied.
    """
    candidate_conditions = _normalise(getattr(candidate, 'cause_conditions', ()))
    reference_conditions = _normalise(rule_obj.conditions)
    union = _facts_of(candidate_conditions) | _facts_of(reference_conditions)
    domains, pinned = _feasible_domains(union, facts_spec)
    keys = list(domains)
    rows = []
    for combo in itertools.product(*(domains[k] for k in keys)):
        state = dict(zip(keys, combo))
        rows.append({
            'state': {k: (None if v is None else v) for k, v in state.items()},
            'candidate': _admits(candidate_conditions,
                                 getattr(candidate, 'logical_operator', 'ALL') or 'ALL',
                                 state),
            'reference': _admits(reference_conditions,
                                 rule_obj.logical_operator or 'ALL', state),
        })
    return [{'pinned_facts': pinned, 'rows': rows}][0]['rows']


__all__ = [
    'AGREEMENT_OUTCOMES', 'EXACT_MATCH', 'INCORRECT_CONDITION', 'INCORRECT_EFFECT',
    'INCORRECT_LOGICAL_OPERATOR', 'MISSING_REQUIRED_CONDITION',
    'NON_BLOCKING_FINDINGS', 'OUTCOMES', 'OVERDECLARED_CONDITION',
    'REDUNDANT_GLOBAL_PREREQUISITE', 'REVIEW_REQUIRED', 'SEMANTICALLY_EQUIVALENT',
    'UNSUPPORTED_DEPENDENCY', 'compare_candidate', 'decision_table',
]
