"""Independent cause-mechanism-effect-evidence reference for the AR-LT pretest.

This module is the authority a proposal is scored against. It is written from
the sealed contract and the published gates, and it reads no model output — not
at import, not at evaluation. That separation is the only thing that makes
"the model agreed with the reference" mean anything; a reference derived from
the model's own answer would score 100% by construction.

The rule that decides every case here
--------------------------------------
**A routing dependency is justified only when the stem's own construct cannot be
reported without the fact.**

Not "when the answer would be more interesting for a subset". Not "when the
subset is commercially important". The stem fixes what is being measured, and
the dependency has to follow the stem. Applying that rule to the five synthetic
questions withdrew three of the five dependencies this register originally
asserted (see ``RECONCILIATION_20261129`` below). A second pass withdrew the
fourth (``RECONCILIATION_20261129_B``), because it used a general purchase fact
as evidence of a channel-specific one. One dependency survives, and it is the
only one the stems actually require. That is the most useful thing in this file:
a dependency that quietly changes the population a construct describes is a
measurement defect no structural validator can catch.

The four outcomes
-----------------
``ADMITTED`` — the conditions hold.
``WITHHELD_INPUT_UNDECIDED`` — an input the rule needs has not been given.
``WITHHELD_CONDITION_FALSE`` — the input was given and does not satisfy the rule.
``UNCONDITIONAL`` — the question has no dependency and is asked of everyone
screened in; any proposed routing effect on it is a defect.

The second and third are kept apart on purpose. They read the same to a
respondent ("this question is not being asked") and mean different things to a
reviewer: one is an incomplete interview, the other is a routing decision.
"""
from __future__ import annotations

from dataclasses import dataclass

ADMITTED = 'ADMITTED'
WITHHELD_INPUT_UNDECIDED = 'WITHHELD_INPUT_UNDECIDED'
WITHHELD_CONDITION_FALSE = 'WITHHELD_CONDITION_FALSE'
UNCONDITIONAL = 'UNCONDITIONAL'

#: Values that mean "this fact has no value yet" rather than "this fact is
#: false". ``NOT_ANSWERED`` is the router's own token for it.
_UNDECIDED_VALUES = frozenset({'NOT_ANSWERED'})

#: Why three dependencies were withdrawn on 2026-11-29, in one place so the
#: reasoning travels with the code that depends on it.
RECONCILIATION_20261129 = (
    'Verified against the stems, not against commercial interest. The spend '
    'question (Q04) counts purchases; the visit-frequency question (Q02) counts '
    'visits. Three of the five synthetic stems measure the visit, a stated '
    'willingness, or an ordinal attitude — none of which requires a purchase. '
    'Conditioning them on Q04 would have excluded visitors who do not buy and '
    'silently redefined the population each construct describes.'
)

#: The second withdrawal, on the same day and by the same rule.
#:
#: ``REF-A1-1`` was the last surviving dependency, and it was wrong for a reason
#: the first reconciliation did not reach: it used a *general* purchase fact as
#: evidence of a *channel-specific* one. Q04 counts food or drink bought in any
#: channel; the stem asks about a takeaway purchase. Two populations are
#: misdescribed by that substitution — dine-in-only customers who do buy takeaway
#: elsewhere are excluded, and customers who only sit in are admitted.
#:
#: The reason it looked necessary is a wording defect in the stem: with no
#: "I have not bought takeaway" code, a non-buyer could only answer "Prefer not
#: to answer", which is a refusal. Adding the code removed the reason for the
#: gate. This is the order the correction has to happen in — fix what makes the
#: question unanswerable, then ask whether the dependency is still needed. Doing
#: it the other way round keeps the gate and calls the wording a limitation.
RECONCILIATION_20261129_B = (
    'REF-A1-1 withdrew its Q04_ANSWER dependency. General cafe purchase frequency '
    'is not evidence of a takeaway purchase, and the stem now records "I have not '
    'bought takeaway" so a non-buyer has an honest answer. The item is asked of '
    'everyone screened in; the non-buyer code is a substantive answer, not missing '
    'data.'
)


@dataclass(frozen=True)
class ReferenceRule:
    """One authored applicability rule: the expected behaviour of a question.

    ``prohibited`` records the near-miss formulations that *look* equivalent and
    are not. It is the most useful field in this file: the ``NE 'ZERO'`` entry
    below passes every scenario the 18/18 retest exercises and admits the
    question to a respondent who refused to answer.

    ``counter_argument`` records the strongest case *for* a dependency this
    register rejects. A reviewer who disagrees should be able to see that the
    disagreement was considered rather than missed.
    """
    rule_id: str
    question_id: str
    objective_id: str
    conditions: tuple[tuple[str, str, tuple[str, ...]], ...]
    logical_operator: str
    rationale: str
    prohibited: tuple[str, ...] = ()
    measurement_implication: str = ''
    uncertainty: str = ''
    design_title: str = ''
    research_contribution: str = ''
    research_limitation: str = ''
    #: True when this register concludes the question has no dependency at all.
    unconditional: bool = False
    #: The best case for the dependency that was rejected.
    counter_argument: str = ''
    #: True when the conclusion is a research-design judgement the owner may
    #: overturn, rather than a mechanical reading of the stem.
    owner_review_required: bool = False

    def __post_init__(self) -> None:
        """Coerce the prose fields to strings.

        These are written as wrapped string literals, and a trailing comma
        inside the parentheses silently makes a one-element tuple instead of a
        string. That is invisible until the value reaches a validator three
        modules away, where it surfaces as a schema error about a field that
        looks correct in the source. Normalising here keeps the failure local
        and cannot change a value that was already a string.
        """
        for name in ('rationale', 'measurement_implication', 'uncertainty',
                     'design_title', 'research_contribution', 'research_limitation',
                     'counter_argument'):
            value = getattr(self, name)
            if isinstance(value, tuple):
                object.__setattr__(self, name, ' '.join(str(v) for v in value))

    def as_dict(self) -> dict:
        return {
            'rule_id': self.rule_id,
            'question_id': self.question_id,
            'objective_id': self.objective_id,
            'conditions': [{'fact': f, 'operator': o, 'values': list(v)}
                           for f, o, v in self.conditions],
            'logical_operator': self.logical_operator,
            'rationale': self.rationale,
            'prohibited': list(self.prohibited),
            'measurement_implication': self.measurement_implication,
            'uncertainty': self.uncertainty,
            'design_title': self.design_title,
            'research_contribution': self.research_contribution,
            'research_limitation': self.research_limitation,
            'unconditional': self.unconditional,
            'counter_argument': self.counter_argument,
            'owner_review_required': self.owner_review_required,
        }


REFERENCE_RULES: tuple[ReferenceRule, ...] = (    ReferenceRule(
        rule_id='REF-A1-1',
        question_id='TESTQ-A1-1',
        objective_id='TEST-OBJ-A1',
        conditions=(),
        logical_operator='ALL',
        unconditional=True,
        rationale=('The stem asks when the respondent "most recently bought food or '
                   'drink to take away, if at all". It measures a takeaway occasion, '
                   'and the option set now records "I have not bought takeaway" '
                   'explicitly, so every screened respondent can answer it. No supplied '
                   'fact measures takeaway purchasing: Q04_ANSWER counts purchases of '
                   'food or drink in any channel, so conditioning on it would exclude '
                   'customers who buy takeaway without sitting in, and admit customers '
                   'who sit in and never take away. A dependency that changes the '
                   'population the construct describes is worse than no dependency, so '
                   'the item is asked of everyone screened in.'),
        prohibited=(
            "Q04_ANSWER IN ('SUBSTANTIVE_NONZERO') — general cafe purchase frequency "
            'is not takeaway purchasing. It is a proxy for the wrong behaviour, and it '
            'was the original assertion of this register until 2026-11-29.',
            "Q04_ANSWER NE 'ZERO' — admits REFUSED and ANSWERED_NON_SUBSTANTIVE, which "
            'are not a purchase frequency and not evidence of one.',
            'Q01_SCREEN EQ ELIGIBLE — already enforced by every gate; restating it '
            'adds nothing and hides that the real question is takeaway behaviour.',
        ),
        measurement_implication=('The denominator is every respondent screened in. '
                                 '"I have not bought takeaway" is a substantive answer '
                                 'about the construct, not missing data, and must be '
                                 'counted rather than dropped.'),
        uncertainty=('One reported occasion is not a frequency, and a respondent who '
                     'has never bought takeaway gives no information about the band a '
                     'future purchase would fall in.'),
        design_title='When customers buy takeaway',
        research_contribution=('Tells the owner which part of the day carries takeaway '
                               'demand, and how much of the screened population buys '
                               'takeaway at all.'),
        research_limitation=('One reported occasion is not a frequency, so it cannot '
                             'size a day part on its own.'),
        counter_argument=('A respondent who has never bought takeaway has no occasion '
                          'to place in a band, so asking them adds a code that carries '
                          'no information about timing.'),
        owner_review_required=True,
    ),
    ReferenceRule(
        rule_id='REF-A1-2',
        question_id='TESTQ-A1-2',
        objective_id='TEST-OBJ-A1',
        conditions=(),
        logical_operator='ALL',
        unconditional=True,
        rationale=('The stem asks on which days the respondent "usually visits". It '
                   'measures visits, and every respondent in this configuration has '
                   'been screened for a visit pattern. The spend-frequency question '
                   'counts purchases, so conditioning on it would exclude visitors who '
                   'never buy.'),
        prohibited=('Q04_ANSWER IN (SUBSTANTIVE_NONZERO,) — conditions a visit '
                    'construct on a purchase fact, which is a different population.',
                    'Q02_VISIBLE IS_TRUE — the visibility flag says the question was '
                    'shown, not that a visit happened.'),
        measurement_implication=('Asked of everyone screened in, so the day-of-week '
                                 'profile describes visitors rather than buyers.'),
        uncertainty=('A stated weekly pattern is not observed footfall, and a '
                     'multi-select cannot rank the days against each other.'),
        design_title='Which days customers come',
        research_contribution=('Shows whether trade is concentrated on particular days, '
                               'which supports a staffing decision.'),
        research_limitation=('A stated pattern is not footfall and a multi-select cannot '
                             'rank the days against each other.'),
        counter_argument=('A respondent who buys nothing is not a customer, so their '
                          'visit pattern may be commercially irrelevant.'),
        owner_review_required=True,
    ),
    ReferenceRule(
        rule_id='REF-A2-1',
        question_id='TESTQ-A2-1',
        objective_id='TEST-OBJ-A2',
        conditions=(('CONCEPT_READY', 'IS_TRUE', ()),),
        logical_operator='ALL',
        rationale=('The reusable-cup choice is a choice about the packaging of the '
                   'confirmed concept. Without the concept card the respondent has not '
                   'been told what is being offered, so the answer would be about a '
                   'different question.'),
        prohibited=('Q04_ANSWER IN (SUBSTANTIVE_NONZERO,) — packaging preference does '
                    'not depend on how often someone buys.',),
        measurement_implication=('The item is only comparable between respondents who '
                                 'saw the same concept card version.'),
        uncertainty=('Stated acceptance at an unchanged price says nothing about '
                     'behaviour once the cup has to be returned.',),
        design_title='Whether a reusable cup is acceptable',
        research_contribution=('Tests a packaging change against customer acceptance '
                               'rather than against assumption.'),
        research_limitation=('Acceptance at an unchanged price is not uptake, and says '
                             'nothing about the cost of running a return scheme.'),
    ),
    ReferenceRule(
        rule_id='REF-A3-1',
        question_id='TESTQ-A3-1',
        objective_id='TEST-OBJ-A3',
        conditions=(),
        logical_operator='ALL',
        unconditional=True,
        rationale=('The stem asks how long the respondent "would be willing to travel". '
                   'That is stated tolerance, not a report of a trip taken. A '
                   'respondent with no purchase can state a tolerance, and excluding '
                   'them would bias the catchment estimate towards people who already '
                   'buy — the opposite of what a catchment question is for.'),
        prohibited=('Q04_ANSWER IN (SUBSTANTIVE_NONZERO,) — converts a stated '
                    'willingness into a property of existing buyers.',
                    'OCCASION_READY IS_TRUE — an occasion card is not needed to answer '
                    'a hypothetical travel question.'),
        measurement_implication=('Asked of everyone screened in, so the catchment bound '
                                 'describes the screened population, not its buyers.'),
        uncertainty=('Acceptable travel time is stated, not observed, and does not '
                     'establish that a trip would be made.',),
        design_title='How far customers will travel',
        research_contribution=('Puts a respondent-derived bound on the trade area the '
                               'business currently assumes.'),
        research_limitation=('A stated willingness to travel is not an observed '
                             'catchment, and one outlet cannot describe a second site.'),
        counter_argument=('Willingness to travel is only meaningful for people who '
                          'already come; for others it is a hypothetical they have never '
                          'tested.'),
        owner_review_required=True,
    ),
    ReferenceRule(
        rule_id='REF-A3-2',
        question_id='TESTQ-A3-2',
        objective_id='TEST-OBJ-A3',
        conditions=(),
        logical_operator='ALL',
        unconditional=True,
        rationale=('The stem asks how important "a short walk from where you park to '
                   'the outlet" is. The walk is a property of the visit, and everyone '
                   'screened in has made the trip. It does not require a purchase.'),
        prohibited=('OCCASION_READY IS_TRUE — access friction is not an occasion.',
                    'Q04_ANSWER IN (SUBSTANTIVE_NONZERO,) — conditions a visit '
                    'construct on a purchase fact.'),
        measurement_implication=('Asked of everyone screened in; the access finding '
                                 'therefore covers visitors who did not buy.'),
        uncertainty=('Importance is ordinal and stated; it does not show that access '
                     'would change where someone goes.',),
        design_title='Whether the walk from parking matters',
        research_contribution=('Separates access from convenience, which the '
                               'service-mode objective does not distinguish.'),
        research_limitation=('Importance is ordinal and stated; it does not show that '
                             'access would change where someone goes.'),
        counter_argument=('Only buyers care about the walk, because only they have a '
                          'reason to return.'),
        owner_review_required=True,
    ),
    ReferenceRule(
        rule_id='REF-A4-1',
        question_id='TESTQ-A4-1',
        objective_id='TEST-OBJ-A4',
        conditions=(('MENU_READY', 'IS_TRUE', ()),
                    ('APPROVED_EXACT_OFFER_STIMULUS', 'IS_TRUE', ())),
        logical_operator='ALL',
        rationale=('The stem names two things: "the takeaway set shown on the menu" '
                   'and "the price shown". Neither can be supplied by the other. '
                   'Without the menu there is no set to order, and without the '
                   'approved exact offer there is no price to accept — so a '
                   'respondent shown only one of them would be answering about a '
                   'different question than the one the objective states. This is the '
                   'one stem in the register whose construct genuinely requires two '
                   'facts, which is why the dependency is conjunctive rather than '
                   'reduced to the more convenient half.'),
        prohibited=('CONCEPT_READY IS_TRUE — the concept card is neither the set nor '
                    'the price, so it does not establish either referent.',
                    'MENU_READY IS_TRUE alone — states the set but not the price, and '
                    'the stem asserts a price.',
                    "Q04_ANSWER IN ('SUBSTANTIVE_NONZERO') — purchase history is not "
                    'intention to order at a stated price.'),
        measurement_implication=('The denominator is respondents who were shown both '
                                 'the menu and the approved exact offer; the intention '
                                 'estimate is not comparable across offer versions.'),
        uncertainty=('Stated intention at a shown price is not an order, and one set '
                     'cannot characterise the whole menu.'),
        design_title='Whether the set at the shown price would be ordered',
        research_contribution=('Tests a price against stated intention instead of '
                               'against the price the owner assumed was acceptable.'),
        research_limitation=('Intention at a shown price is not an order, and the '
                             'result is specific to the offer version shown.'),
        counter_argument=('The price can be restated in the stem, so the approved '
                          'offer stimulus is a delivery detail rather than a '
                          'precondition of the construct.'),
        owner_review_required=True,
    ),
    # -- A5: the respondent-answer-dependent case ---------------------------
    ReferenceRule(
        rule_id='REF-A5-1',
        question_id='TESTQ-A5-1',
        objective_id='TEST-OBJ-A5',
        conditions=(('Q04_ANSWER', 'EQ', ('SUBSTANTIVE_NONZERO',)),),
        logical_operator='ALL',
        rationale=('The stem asks about "the cafe purchases you reported in the past '
                   '30 days", so the referent is the respondent\'s own purchase-frequency '
                   'answer. That answer records how many occasions in the past 30 days the '
                   'respondent bought food or drink from an existing cafe, so a respondent '
                   'who reported no purchases has no purchase occasion to place in a time '
                   'band. The two items share the recall period and the channel, which is '
                   'what makes the dependency legitimate rather than convenient. The '
                   'purchase-frequency answer is one of the ten facts the runtime computes, '
                   'so this is also the one dependency in the register that the interpreter '
                   'can execute on a respondent-derived fact.'),
        prohibited=(
            "Q04_ANSWER NE 'ZERO' — admits REFUSED, CANNOT_REMEMBER and NOT_ANSWERED, "
            'none of which is a purchase occasion.',
            'Q04_ANSWER IS_TRUE — Q04_ANSWER is an enumerated fact, not a boolean.',
            'Q01_SCREEN EQ ELIGIBLE — every additional question already inherits the '
            'screen, so restating it adds nothing and hides that the real dependency '
            'is the respondent\'s own purchase history.',
            'Q04_ANSWER EQ SUBSTANTIVE_NONZERO AND CONCEPT_READY IS_TRUE — the concept '
            'card is not needed to report when a past purchase happened.'),
        measurement_implication=('The denominator becomes respondents who reported at '
                                 'least one cafe purchase in the past 30 days, so the '
                                 'time-of-day distribution is conditional on recent '
                                 'purchasing and is smaller than the screened-in base.'),
        uncertainty=('One stated usual band is not a distribution across occasions, and '
                     'the recall window is 30 days while the construct describes "usual" '
                     'behaviour, which the two need not agree on.'),
        counter_argument=('A respondent who bought nothing in the past 30 days could '
                          'still be asked when they usually buy, since "usually" need '
                          'not be anchored to the recall window. Rejected because the '
                          'stem explicitly anchors to the reported purchases, so that '
                          'respondent would be answering a question about no occasion.'),
        design_title='When recent cafe purchases usually happen',
        research_contribution=('Tests proposed trading hours against when existing cafe '
                               'purchases actually occur, instead of against the hours '
                               'the owner assumed.'),
        research_limitation=('A single stated band is not a visit distribution, and the '
                             'estimate excludes respondents with no purchase in the '
                             'recall window.'),
        owner_review_required=True,
    ),
)


def rule(rule_id: str) -> ReferenceRule:
    for r in REFERENCE_RULES:
        if r.rule_id == rule_id:
            return r
    raise KeyError(rule_id)


def rule_for_question(question_id: str) -> ReferenceRule:
    """The reference for one question. One rule per question, never two."""
    matches = [r for r in REFERENCE_RULES if r.question_id == question_id]
    if len(matches) != 1:
        raise KeyError(f'{question_id} has {len(matches)} reference rules')
    return matches[0]


def rules_for_questions(question_ids) -> tuple[ReferenceRule, ...]:
    return tuple(rule_for_question(q) for q in question_ids)


# ---------------------------------------------------------------------------
# Condition evaluation — the shared semantics
# ---------------------------------------------------------------------------

def _condition_holds(fact: str, operator: str, values: tuple[str, ...],
                     facts: dict) -> bool | None:
    """``True`` / ``False`` / ``None`` for "no value yet".

    ``None`` is not False. An undecided input is reported as undecided so the
    outcome can say so; collapsing it to False would make an unfinished
    interview indistinguishable from a routing decision.
    """
    if fact not in facts:
        return None
    value = facts[fact]
    if isinstance(value, str) and value in _UNDECIDED_VALUES:
        return None
    if operator == 'IS_TRUE':
        return value is True
    if operator == 'IS_FALSE':
        return value is False
    if operator == 'EQ':
        return value == values[0]
    if operator == 'NE':
        return value != values[0]
    if operator == 'IN':
        return value in values
    if operator == 'NOT_IN':
        return value not in values
    raise ValueError(f'unknown operator {operator!r}')


def evaluate_rule(conditions: tuple[tuple[str, str, tuple[str, ...]], ...],
                  logical_operator: str, facts: dict) -> str:
    """One of the four outcomes, by the engine's own fail-closed order."""
    if not conditions:
        return ADMITTED
    results = [_condition_holds(f, o, v, facts) for f, o, v in conditions]
    if logical_operator == 'ALL':
        if any(r is False for r in results):
            return WITHHELD_CONDITION_FALSE
        if any(r is None for r in results):
            return WITHHELD_INPUT_UNDECIDED
        return ADMITTED
    if any(r is True for r in results):
        return ADMITTED
    if any(r is None for r in results):
        return WITHHELD_INPUT_UNDECIDED
    return WITHHELD_CONDITION_FALSE


def expected_effect(outcome: str) -> str:
    return 'ADMIT' if outcome in (ADMITTED, UNCONDITIONAL) else 'WITHHOLD'


def _applied_effect(candidate, question_id: str, facts: dict) -> str | None:
    """The effect the candidate actually applies, from its own conditions."""
    declared = [e.effect for e in candidate.routing_effects if e.question_id == question_id]
    if not declared:
        return None
    applied = evaluate_rule(
        tuple((c.fact, c.operator, tuple(c.values)) for c in candidate.cause_conditions),
        candidate.logical_operator, facts)
    fires = applied == ADMITTED
    return declared[0] if fires else ('WITHHOLD' if declared[0] == 'ADMIT' else 'ADMIT')


def score_candidate(candidate, rule_obj: ReferenceRule, facts: dict) -> dict:
    """Compare one proposal against the independent expected outcome.

    The candidate's *applied* effect is computed from its own conditions, not
    read off ``routing_effects``. A proposal that says "ADMIT when the
    respondent buys" withholds for a respondent who does not buy; scoring the
    declared word instead of the applied outcome would mark a correct rule wrong
    in exactly the scenarios that matter.

    For an unconditional question the comparison is different in kind: the
    reference says the question has no dependency, so *any* routing effect on it
    is a defect — not because the effect is the wrong direction, but because
    introducing a withhold redefines the population the construct describes.
    """
    base = {
        'rule_id': rule_obj.rule_id,
        'question_id': rule_obj.question_id,
        'owner_review_required': rule_obj.owner_review_required,
    }
    if rule_obj.unconditional:
        observed = _applied_effect(candidate, rule_obj.question_id, facts)
        addressed = observed is not None
        return {**base,
                'expected_outcome': UNCONDITIONAL,
                'expected_effect': 'ADMIT',
                'observed_effect': observed,
                'match': not addressed,
                'reason': ('agrees: the question is asked of everyone screened in'
                           if not addressed else
                           f'introduces a routing effect ({observed}) on a question the '
                           'reference says has no dependency')}
    outcome = evaluate_rule(rule_obj.conditions, rule_obj.logical_operator, facts)
    want = expected_effect(outcome)
    observed = _applied_effect(candidate, rule_obj.question_id, facts)
    if observed is None:
        return {**base, 'expected_outcome': outcome, 'expected_effect': want,
                'observed_effect': None, 'match': False,
                'reason': 'the candidate does not address this question'}
    return {**base,
            'expected_outcome': outcome,
            'expected_effect': want,
            'observed_effect': observed,
            'match': observed == want,
            'reason': ('agrees with the reference' if observed == want
                       else f'reference says {want} ({outcome}), candidate applies '
                            f'{observed}')}


__all__ = [
    'ADMITTED', 'RECONCILIATION_20261129', 'RECONCILIATION_20261129_B',
    'REFERENCE_RULES', 'ReferenceRule',
    'UNCONDITIONAL', 'WITHHELD_CONDITION_FALSE', 'WITHHELD_INPUT_UNDECIDED',
    'evaluate_rule', 'expected_effect', 'rule', 'rule_for_question',
    'rules_for_questions', 'score_candidate',
]
