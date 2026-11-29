"""Project a routing decision into the eight execution states, without changing it.

Why a projection and not more keys
----------------------------------
``cq_runtime.route()`` returns a decision object whose shape is fixed: adding a
key changes every recorded trace and every scenario expectation, and the retest's
R-10 determinism oracle compares those decisions byte for byte. More importantly,
a status *inside* the decision would be a second source of truth about whether a
question applies, sitting next to the verdict that actually decides it.

So this module derives. It reads the decision the runtime produced — plus the
manifest, the exposure set and the adopted rules — and says which of eight states
the question is in. Nothing here writes to a decision and nothing here changes a
verdict: :func:`project` is a pure function of its inputs.

The eight states
----------------
=====================================  =========================================
``APPLICABLE``                         the gate showed it, nothing outstanding
``NOT_APPLICABLE``                     the gate withheld it for a definite reason
``REQUIRED_INPUT_UNDECIDED``           an answer the gate needs has not been given
``REQUIRED_STIMULUS_UNAVAILABLE``      the manifest has no such stimulus at all
``REQUIRED_STIMULUS_NOT_DELIVERED``    the stimulus exists but this respondent was
                                       not shown it, or was shown another version
``QUESTION_AUTHORITY_ABSENT``          the release does not authorise the question
``ROUTING_DESIGN_STALE``               an adopted rule exists but no longer
                                       describes this assessment
``COMPLETION_OBLIGATIONS_UNRESOLVED``  shown and required, but not yet answered
=====================================  =========================================

The distinction that matters most
---------------------------------
**Missing input is not a negative answer.** A gate predicate reading
``Q04_ANSWER eq ZERO`` evaluates to ``False`` when Q04 has not been answered — and
``False`` is exactly what it evaluates to when the respondent answered "nothing".
Those are different facts about the respondent, and collapsing them would silently
drop a question for everyone who had not reached Q04 yet.

So before a withheld verdict is reported as ``NOT_APPLICABLE``, this module finds
the facts that made the predicate false and asks why each was false. A fact false
*because the input is missing* produces ``REQUIRED_INPUT_UNDECIDED``; only a fact
false because of a substantive answer produces ``NOT_APPLICABLE``. The same
reasoning covers refusals: a respondent who declined Q04 has not said their spend
was zero, and reading a refusal as ``ZERO`` would be inventing an answer.

Fixed-core authority is never overridden
----------------------------------------
An adopted rule can only *narrow*. The fixed-core gate decides whether a question
may be shown; an adopted rule may withhold it further, never show it where the
fixed core withheld it. That is what "do not overwrite existing fixed-core routing
policies" means in code: the combination is a conjunction, and there is no flag to
make it otherwise.

No provider is reachable from here
----------------------------------
Nothing in this module imports a network client, a provider adapter or a prompt.
Respondent execution is deterministic: the same answers, manifest and rules
produce the same states, and no model is consulted.
"""
from __future__ import annotations

from typing import Any

from sitewise.project1.routing_design_comparison import _admits, _holds, _normalise

APPLICABLE = 'APPLICABLE'
NOT_APPLICABLE = 'NOT_APPLICABLE'
REQUIRED_INPUT_UNDECIDED = 'REQUIRED_INPUT_UNDECIDED'
REQUIRED_STIMULUS_UNAVAILABLE = 'REQUIRED_STIMULUS_UNAVAILABLE'
REQUIRED_STIMULUS_NOT_DELIVERED = 'REQUIRED_STIMULUS_NOT_DELIVERED'
QUESTION_AUTHORITY_ABSENT = 'QUESTION_AUTHORITY_ABSENT'
ROUTING_DESIGN_STALE = 'ROUTING_DESIGN_STALE'
COMPLETION_OBLIGATIONS_UNRESOLVED = 'COMPLETION_OBLIGATIONS_UNRESOLVED'

STATES = (APPLICABLE, NOT_APPLICABLE, REQUIRED_INPUT_UNDECIDED,
          REQUIRED_STIMULUS_UNAVAILABLE, REQUIRED_STIMULUS_NOT_DELIVERED,
          QUESTION_AUTHORITY_ABSENT, ROUTING_DESIGN_STALE,
          COMPLETION_OBLIGATIONS_UNRESOLVED)

#: States in which the question is not put to the respondent. ``APPLICABLE`` and
#: ``COMPLETION_OBLIGATIONS_UNRESOLVED`` are shown; the latter is shown *and*
#: still owed an answer. ``ROUTING_DESIGN_STALE`` belongs here: the design that
#: would decide the question no longer describes the assessment, so nothing may be
#: shown on its authority.
NOT_SHOWN_STATES = frozenset({NOT_APPLICABLE, REQUIRED_STIMULUS_UNAVAILABLE,
                              REQUIRED_STIMULUS_NOT_DELIVERED,
                              QUESTION_AUTHORITY_ABSENT, ROUTING_DESIGN_STALE})

#: Fact -> stimulus kind, matching the mapping ``cq_runtime`` uses to build facts.
FACT_TO_STIMULUS = {
    'CONCEPT_READY': 'concept',
    'MENU_READY': 'menu',
    'OCCASION_READY': 'occasion',
    'FEATURE_BANK_READY': 'features',
    'APPROVED_EXACT_OFFER_STIMULUS': 'offer',
}

#: Answer states that carry no information about the underlying quantity.
UNDECIDED_ANSWER_STATES = frozenset({
    'SKIPPED', 'REFUSED', 'INVALID', 'ANSWERED_NON_SUBSTANTIVE',
    'NOT_ANSWERED', 'PENDING',
})

#: Q01 screen values that are undecided rather than a definite exclusion.
UNDECIDED_SCREENS = frozenset({'AREA_UNKNOWN', 'SCREEN_INVALID'})


def _clauses(policy: dict, token: str) -> list[dict]:
    predicate = (policy.get('gate', {}).get('token_predicates', {}).get(token) or {})
    return list(predicate.get('clauses') or [])


def _false_facts(policy: dict, token: str, facts: dict) -> list[str]:
    """The ``lhs`` of each non-const clause that evaluates false in this state.

    These are the only facts that can have caused a withheld verdict, so they are
    the only ones worth explaining. A ``const`` clause is skipped: it is the
    release's own literal, not a fact about the respondent.
    """
    out: list[str] = []
    for clause in _clauses(policy, token):
        op = clause.get('op')
        lhs = clause.get('lhs')
        if op == 'const' or lhs is None or lhs not in facts:
            continue
        value = facts[lhs]
        if op == 'is_true' and value is not True:
            out.append(lhs)
        elif op == 'eq' and value != clause.get('rhs'):
            out.append(lhs)
    return out


def _why_undecided(fact: str, facts: dict) -> str | None:
    """The undecided-input state for a false fact, or ``None`` if it is definite."""
    value = facts.get(fact)
    if fact == 'Q01_SCREEN':
        return REQUIRED_INPUT_UNDECIDED if value in UNDECIDED_SCREENS else None
    if fact == 'Q01_COMPLETED':
        # False here means Q01 has no recorded answer at all.
        return REQUIRED_INPUT_UNDECIDED
    if fact == 'Q04_ANSWER':
        return REQUIRED_INPUT_UNDECIDED if value in UNDECIDED_ANSWER_STATES else None
    if fact == 'Q02_VISIBLE':
        return REQUIRED_INPUT_UNDECIDED if value is False else None
    return None


def _stimulus_state(fact: str, manifest: dict, exposures: dict) -> str | None:
    """Whether a stimulus fact is false because it is absent or undelivered.

    ``None`` when the fact is not a stimulus fact. The distinction is the
    difference between "this questionnaire has no menu" — an authoring decision —
    and "this respondent was not shown the menu" — an execution fact. They call
    for different repairs, so they are different states.
    """
    kind = FACT_TO_STIMULUS.get(fact)
    if kind is None:
        return None
    if kind not in (manifest.get('stimuli') or {}):
        return REQUIRED_STIMULUS_UNAVAILABLE
    return REQUIRED_STIMULUS_NOT_DELIVERED


def _question_item(manifest: dict, question_id: str) -> dict:
    for item in manifest.get('questions') or []:
        if item.get('id') == question_id:
            return item
    return {}


def _explain_withheld(false_facts, facts, manifest, exposures, reason):
    for fact in false_facts:
        stimulus = _stimulus_state(fact, manifest, exposures)
        if stimulus is not None:
            return stimulus, fact
    for fact in false_facts:
        undecided = _why_undecided(fact, facts)
        if undecided is not None:
            return undecided, fact
    return NOT_APPLICABLE, (false_facts[0] if false_facts else reason)


def _stored_conditions(rule) -> tuple:
    """A stored rule's conditions as ``(fact, operator, values)`` triples.

    A rule row keeps its conditions as jsonb, so they arrive as dicts, while the
    evaluator is written against triples and contract objects. Converting here
    means the engine evaluates exactly what the comparison module evaluates, with
    no second interpretation of the stored shape.
    """
    out = []
    for condition in rule.get('conditions') or []:
        if isinstance(condition, dict):
            out.append((condition.get('fact'),
                        condition.get('operator'),
                        tuple(condition.get('values') or ())))
        else:
            out.append(condition)
    return tuple(out)


def _rule_narrows(rule, facts: dict) -> tuple[bool | None, str]:
    """Whether an adopted rule still admits the question in this state.

    ``True`` when there is no rule. ``None`` when the rule's conditions cannot be
    decided from the available facts — not the same as withholding, and reported
    as undecided input so the respondent is asked rather than skipped.
    """
    if rule is None:
        return True, 'NO_ADOPTED_RULE'
    conditions = _normalise(_stored_conditions(rule))
    operator = rule.get('logical_operator') or 'ALL'
    verdict = _admits(conditions, operator, facts)
    if verdict is False:
        # The evaluator is three-valued only about facts that are *absent*. A fact
        # that is present but holds an undecided answer — Q04 refused, Q01 unknown
        # — compares as a definite False, and reading that as "the rule withholds
        # it" would turn a refusal into a substantive answer. The same reasoning
        # that governs the gate governs the adopted rule.
        for fact, op, values in conditions:
            if _why_undecided(fact, facts) is not None and not _holds(fact, op, values, facts):
                return None, 'ADOPTED_RULE_UNDECIDED'
    if verdict is True:
        return True, 'ADOPTED_RULE_ADMITS'
    if verdict is False:
        return False, 'ADOPTED_RULE_WITHHOLDS'
    return None, 'ADOPTED_RULE_UNDECIDED'


def project(decisions, *, manifest: dict, policy: dict, exposures: dict,
            authorized, rules: dict | None = None,
            rule_current: dict | None = None) -> list[dict[str, Any]]:
    """One state per decision. Pure: the decisions are read, never written.

    ``exposures`` is required rather than read from the decision. The decision
    object carries ``facts`` but not the exposure digests, and attaching them
    would change the object the retest hashes — so they are passed alongside.

    ``rules`` maps ``question_id`` to an adopted rule row and ``rule_current``
    maps the same key to whether its binding fingerprint still matches. A rule
    present but not current is ``ROUTING_DESIGN_STALE``: the question is not shown,
    because guessing which rule to apply is exactly what the fingerprint prevents.
    """
    rules = rules or {}
    rule_current = rule_current or {}
    authorized = set(authorized or ())
    out: list[dict[str, Any]] = []

    for decision in decisions:
        question_id = decision['question_id']
        facts = decision.get('facts') or {}
        verdict = decision.get('verdict')
        reason = decision.get('reason')
        item = _question_item(manifest, question_id)
        rule = rules.get(question_id)
        applied = str(rule.get('id')) if rule else None

        # 1. Authority first. A question the release does not authorise is not
        #    shown, and calling it "not applicable" would blame the respondent for
        #    a release defect.
        if reason == 'QUESTION_AUTHORITY_UNVERIFIED' or question_id not in authorized:
            state, detail = QUESTION_AUTHORITY_ABSENT, 'QUESTION_AUTHORITY_UNVERIFIED'

        # 2. A stale adopted rule, checked before the verdict: the verdict was
        #    computed without it, and reporting "applicable" would present a design
        #    the system is not entitled to apply.
        elif rule is not None and not rule_current.get(question_id, False):
            state, detail = ROUTING_DESIGN_STALE, 'RULE_BINDING_MISMATCH'

        elif verdict == 'SHOWN':
            narrowed, why = _rule_narrows(rule, facts)
            if narrowed is False:
                state, detail = NOT_APPLICABLE, why
            elif narrowed is None:
                state, detail = REQUIRED_INPUT_UNDECIDED, why
            elif (item.get('required_for_answer')
                  and decision.get('state') != 'ANSWERED_SUBSTANTIVE'):
                state, detail = (COMPLETION_OBLIGATIONS_UNRESOLVED,
                                 'REQUIRED_QUESTION_UNANSWERED')
            else:
                state, detail = APPLICABLE, 'GATE_SHOWN'

        else:
            # 3. Withheld. "The gate said no" is not an explanation, and three of
            #    the eight states are indistinguishable without one.
            state, detail = _explain_withheld(
                _false_facts(policy, decision.get('gate'), facts),
                facts, manifest, exposures, reason)

        out.append({
            'slot_id': decision['slot_id'],
            'question_id': question_id,
            'state': state,
            'detail': detail,
            'shown': state not in NOT_SHOWN_STATES,
            'fixed_core_verdict': verdict,
            'fixed_core_reason': reason,
            'adopted_rule_id': applied,
            # An answer already recorded is reported as recorded. Nothing here
            # infers a value from the absence of one.
            'answered': decision.get('state') == 'ANSWERED_SUBSTANTIVE',
        })
    return out


def completion(projection) -> dict:
    """Whether the questionnaire's own completion obligations are met.

    Separate from the per-question states because "every question has a state" and
    "the questionnaire is complete" are different claims: a questionnaire can be
    fully decided and still owe a required answer.
    """
    outstanding = [row['question_id'] for row in projection
                   if row['state'] == COMPLETION_OBLIGATIONS_UNRESOLVED]
    blocked = [row['question_id'] for row in projection
               if row['state'] in (REQUIRED_INPUT_UNDECIDED,
                                   REQUIRED_STIMULUS_UNAVAILABLE,
                                   REQUIRED_STIMULUS_NOT_DELIVERED,
                                   QUESTION_AUTHORITY_ABSENT,
                                   ROUTING_DESIGN_STALE)]
    return {
        'complete': not outstanding,
        'unanswered_required': outstanding,
        'blocked': blocked,
    }
