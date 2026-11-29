"""Authoritative cause-effect semantics for adaptive questionnaire design.

Why this module exists
----------------------
Defect D-17 was not a bug in a validator. It was the absence of a definition.
``R4-03`` treated two stimulus facts as applicability conditions; ``R4-04``
rejected stimulus facts as conditions on principle. Both candidates were
internally consistent, so no per-candidate check could see a disagreement. The
only thing that can adjudicate them is a statement of what a cause *is*, written
before the candidates are compared.

This module is that statement, in executable form. It is deliberately small and
imports nothing from the contract, the fixtures or the reference, so it cannot
drift with them and cannot be shaped to fit a particular proposal.

The definition
--------------
A **cause** is a grounded condition whose evaluation has a justified relationship
to question applicability or to a required questionnaire prerequisite.

Four categories follow from that, and a condition in the wrong category is a
defect even when its fact and value are correct:

``RESPONDENT_APPLICABILITY``
    Derived from a valid, accepted respondent answer. Determines whether the
    target question is relevant *to this respondent*.
``STIMULUS_DEPENDENCY``
    Establishes that a required business artefact — concept, menu, product
    specification, price offer, occasion card, feature bank — has actually been
    delivered. Not merely configured, not merely available.
``GOVERNANCE_PREREQUISITE``
    A mandatory system control: question authority, respondent eligibility,
    objective admission, permitted execution. These are already enforced by the
    pipeline. Restating one in a design does not make the design adaptive; it
    makes the design look adaptive while doing nothing, which is why
    ``is_global_prerequisite`` exists and why the corrected scorer reports such a
    condition as ``REDUNDANT_GLOBAL_PREREQUISITE`` rather than as agreement.
``BUSINESS_CONTEXT_DEPENDENCY``
    Business declarations and questionnaire context resolved. Construction
    readiness, not respondent-time applicability — the two are different
    questions and must not be conflated.

The stimulus ladder
-------------------
Availability does not prove delivery. The four states are ordered, and only the
last two can justify withholding a question:

    CONFIGURED          the manifest declares the stimulus
    AVAILABLE           bytes exist and are addressable
    DELIVERED           the exposure event for this respondent is recorded
    IDENTITY_VERIFIED   the delivered digest equals the manifest digest

``cq_runtime.route()`` implements exactly the last two: its ``ready(kind)``
requires ``exposures[kind] == digest(manifest['stimuli'][kind])``. A condition
``MENU_READY IS_TRUE`` therefore asserts *delivered and identity-verified*, and a
reviewer reading a design card should understand it that way. A rule that meant
"configured" would be satisfiable without the respondent ever seeing the menu.

Construct kinds
---------------
A dependency is justified by the *construct*, not by commercial interest. The
five synthetic questions measure different kinds of thing, and the kind decides
which facts may legitimately gate them. ``CONSTRUCT_KIND`` records that
classification with its reason, so a disagreement is a disagreement about a
stated reading rather than an intuition.

``STATED_ATTITUDE`` is added to the owner's list of four. An ordinal importance
rating is not a past behaviour, a future preference, a hypothetical intention or
an actual experience; forcing it into one of those would be the same category
error this module exists to prevent.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Cause categories
# ---------------------------------------------------------------------------

RESPONDENT_APPLICABILITY = 'RESPONDENT_APPLICABILITY'
STIMULUS_DEPENDENCY = 'STIMULUS_DEPENDENCY'
GOVERNANCE_PREREQUISITE = 'GOVERNANCE_PREREQUISITE'
BUSINESS_CONTEXT_DEPENDENCY = 'BUSINESS_CONTEXT_DEPENDENCY'
UNCLASSIFIED = 'UNCLASSIFIED'

CAUSE_CATEGORIES = (RESPONDENT_APPLICABILITY, STIMULUS_DEPENDENCY,
                    GOVERNANCE_PREREQUISITE, BUSINESS_CONTEXT_DEPENDENCY,
                    UNCLASSIFIED)

#: Fact id -> cause category, for the governed vocabulary this programme uses.
#:
#: A fact absent from this map is ``UNCLASSIFIED``, and an unclassified fact is
#: not silently treated as respondent applicability — the scorer reports it so a
#: new fact cannot slip into a rule with an assumed meaning.
FACT_CATEGORY: dict[str, str] = {
    # Respondent-derived. Each is produced from an accepted answer.
    'Q01_COMPLETED': RESPONDENT_APPLICABILITY,
    'Q02_VISIBLE': RESPONDENT_APPLICABILITY,
    'Q04_ANSWER': RESPONDENT_APPLICABILITY,
    # Stimulus delivery. Each is true only when the delivered digest matches.
    'CONCEPT_READY': STIMULUS_DEPENDENCY,
    'MENU_READY': STIMULUS_DEPENDENCY,
    'APPROVED_EXACT_OFFER_STIMULUS': STIMULUS_DEPENDENCY,
    'OCCASION_READY': STIMULUS_DEPENDENCY,
    'FEATURE_BANK_READY': STIMULUS_DEPENDENCY,
    # Governance. Enforced for every question by the pipeline.
    'Q01_SCREEN': GOVERNANCE_PREREQUISITE,
    # Business context resolved at construction time.
    'OPTIONAL_CONTEXT_ENABLED': BUSINESS_CONTEXT_DEPENDENCY,
}

#: Facts the pipeline already enforces on every question. A condition on one of
#: these cannot change any outcome, because a false value withholds the question
#: whether or not the rule names it. ``Q01_SCREEN`` is the only member for this
#: vocabulary: every fixed-core gate descends from it.
GLOBAL_PREREQUISITE_FACTS = frozenset({'Q01_SCREEN'})

#: Facts whose value is a general purchase frequency over all channels.
GENERAL_PURCHASE_FACTS = frozenset({'Q04_ANSWER'})

#: Questions whose construct is specific to one purchase channel. Gating one of
#: these on a general purchase fact substitutes a different behaviour for the one
#: being measured — the error ``RECONCILIATION_20261129_B`` withdrew ``REF-A1-1``
#: for.
CHANNEL_SPECIFIC_QUESTIONS = frozenset({'TESTQ-A1-1'})

# ---------------------------------------------------------------------------
# Stimulus ladder
# ---------------------------------------------------------------------------

CONFIGURED = 'CONFIGURED'
AVAILABLE = 'AVAILABLE'
DELIVERED = 'DELIVERED'
IDENTITY_VERIFIED = 'IDENTITY_VERIFIED'

STIMULUS_STATES = (CONFIGURED, AVAILABLE, DELIVERED, IDENTITY_VERIFIED)

#: The state a ``*_READY IS_TRUE`` condition actually asserts. Not CONFIGURED and
#: not AVAILABLE: ``route()`` compares the delivered exposure digest to the
#: manifest digest, which is delivery plus identity.
ENGINE_ASSERTED_STATE = IDENTITY_VERIFIED

STIMULUS_FACTS: dict[str, str] = {
    'CONCEPT_READY': 'concept',
    'MENU_READY': 'menu',
    'APPROVED_EXACT_OFFER_STIMULUS': 'offer',
    'OCCASION_READY': 'occasion',
    'FEATURE_BANK_READY': 'features',
}

# ---------------------------------------------------------------------------
# Construct kinds
# ---------------------------------------------------------------------------

PREVIOUS_BEHAVIOUR = 'PREVIOUS_BEHAVIOUR'
FUTURE_STATED_PREFERENCE = 'FUTURE_STATED_PREFERENCE'
HYPOTHETICAL_INTENTION = 'HYPOTHETICAL_INTENTION'
ACTUAL_EXPERIENCE = 'ACTUAL_EXPERIENCE'
STATED_ATTITUDE = 'STATED_ATTITUDE'
NONRESPONSE = 'NONRESPONSE'
MISSING_INFORMATION = 'MISSING_INFORMATION'

CONSTRUCT_KINDS = (PREVIOUS_BEHAVIOUR, FUTURE_STATED_PREFERENCE,
                   HYPOTHETICAL_INTENTION, ACTUAL_EXPERIENCE, STATED_ATTITUDE,
                   NONRESPONSE, MISSING_INFORMATION)


@dataclass(frozen=True)
class ConstructReading:
    """One question's construct classification, with the reason for it."""
    question_id: str
    kind: str
    reading: str
    #: Facts a dependency on this construct may legitimately use, by category.
    #: A stimulus fact is admissible only when the stem names the artefact.
    admissible_categories: tuple[str, ...] = (
        RESPONDENT_APPLICABILITY, STIMULUS_DEPENDENCY)


#: Derived from the stems, not from the reference rules. The two are kept apart
#: so a disagreement between them is visible rather than circular.
CONSTRUCT_READING: dict[str, ConstructReading] = {
    'TESTQ-A1-1': ConstructReading(
        question_id='TESTQ-A1-1',
        kind=PREVIOUS_BEHAVIOUR,
        reading=('Reports when a takeaway purchase most recently happened. A '
                 'reported occasion, and channel-specific: it is about takeaway, '
                 'not about buying in general.'),
        admissible_categories=(RESPONDENT_APPLICABILITY,),
    ),
    'TESTQ-A1-2': ConstructReading(
        question_id='TESTQ-A1-2',
        kind=PREVIOUS_BEHAVIOUR,
        reading=('Reports which days the respondent usually visits. A stated '
                 'visit pattern, not a purchase pattern.'),
        admissible_categories=(RESPONDENT_APPLICABILITY,),
    ),
    'TESTQ-A2-1': ConstructReading(
        question_id='TESTQ-A2-1',
        kind=FUTURE_STATED_PREFERENCE,
        reading=('States whether a reusable cup would be acceptable at an '
                 'unchanged price. A preference about a packaging change, and '
                 'only meaningful once the concept has been shown.'),
        admissible_categories=(STIMULUS_DEPENDENCY, RESPONDENT_APPLICABILITY),
    ),
    # -- Q04: the governed question a respondent-answer dependency reads ------
    # Registered so a rule conditioned on `Q04_ANSWER` has a *source* construct to
    # be assessed against. The reading is the governed contract's own: Q04 asks how
    # many occasions in the past 30 days the respondent bought food or drink from an
    # existing cafe, with its own option_to_state_map. A reported purchase count in a
    # fixed recall window, channel-specific to existing-cafe purchases -- not
    # takeaway, and not an amount spent.
    'Q04': ConstructReading(
        question_id='Q04',
        kind=PREVIOUS_BEHAVIOUR,
        reading=('Reports how many occasions in the past 30 days the respondent '
                 'bought food or drink from an existing cafe. A reported purchase '
                 'count in a fixed recall window, channel-specific to existing-cafe '
                 'purchases -- not takeaway, and not an amount spent.'),
        admissible_categories=(RESPONDENT_APPLICABILITY,),
    ),
    # -- A5: the respondent-answer-dependent fixture -------------------------
    # Missing until now, which is why `assess_relationship` returned UNRESOLVED and
    # `source_construct: unknown construct` for the CL-05 proposal: the assessor
    # reads the *target* question's reading, and this question had none.
    'TESTQ-A5-1': ConstructReading(
        question_id='TESTQ-A5-1',
        kind=PREVIOUS_BEHAVIOUR,
        reading=('States the usual time of day of the cafe purchases the respondent '
                 'reported in the past 30 days. A recalled pattern over purchases '
                 'that already happened, so it has no referent for a respondent who '
                 'reported none -- and it is not takeaway timing.'),
        admissible_categories=(RESPONDENT_APPLICABILITY,),
    ),
    'TESTQ-A3-1': ConstructReading(
        question_id='TESTQ-A3-1',
        kind=FUTURE_STATED_PREFERENCE,
        reading=('States how long the respondent would be willing to travel. A '
                 'stated tolerance, not a trip taken, so it is answerable by '
                 'someone who has never bought.'),
        admissible_categories=(RESPONDENT_APPLICABILITY,),
    ),
    'TESTQ-A3-2': ConstructReading(
        question_id='TESTQ-A3-2',
        kind=STATED_ATTITUDE,
        reading=('Rates how important a short walk from parking is. An ordinal '
                 'attitude about access, not a behaviour and not an intention.'),
        admissible_categories=(RESPONDENT_APPLICABILITY,),
    ),
    'TESTQ-A4-1': ConstructReading(
        question_id='TESTQ-A4-1',
        kind=HYPOTHETICAL_INTENTION,
        reading=('States whether the takeaway set shown on the menu would be '
                 'ordered at the price shown. The stem names two artefacts, so '
                 'both must have been delivered for the answer to be about the '
                 'question asked.'),
        admissible_categories=(STIMULUS_DEPENDENCY, RESPONDENT_APPLICABILITY),
    ),
}


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

def category_of(fact_id: str) -> str:
    """The cause category of a fact, or ``UNCLASSIFIED``.

    Never guesses. A new fact has to be classified here before a scorer can say
    anything about a rule that uses it.
    """
    return FACT_CATEGORY.get(fact_id, UNCLASSIFIED)


def is_global_prerequisite(fact_id: str) -> bool:
    """Whether the pipeline enforces this fact on every question already."""
    return fact_id in GLOBAL_PREREQUISITE_FACTS


def is_stimulus(fact_id: str) -> bool:
    return fact_id in STIMULUS_FACTS


def stimulus_kind(fact_id: str) -> str | None:
    return STIMULUS_FACTS.get(fact_id)


def construct_reading(question_id: str) -> ConstructReading | None:
    return CONSTRUCT_READING.get(question_id)


def channel_substitution_defect(fact_id: str, question_id: str) -> str | None:
    """Detect a general purchase fact standing in for a channel-specific one.

    Returns a code, or ``None`` when the substitution is not being made. This is
    the one semantic error the reference withdrew a rule for, so it is checked by
    name rather than left to a reviewer's memory.
    """
    if fact_id in GENERAL_PURCHASE_FACTS and question_id in CHANNEL_SPECIFIC_QUESTIONS:
        return 'RD_CHANNEL_SUBSTITUTION'
    return None


def category_defect(fact_id: str, question_id: str) -> str | None:
    """Whether a fact's category may legitimately gate this question's construct.

    A stimulus fact on a construct whose stem names no artefact is a category
    error: the question can be answered without the artefact, so requiring it
    withholds the question from respondents who could have answered.
    """
    reading = CONSTRUCT_READING.get(question_id)
    if reading is None:
        return None
    category = category_of(fact_id)
    if category == UNCLASSIFIED:
        return 'RD_FACT_UNCLASSIFIED'
    if category == GOVERNANCE_PREREQUISITE:
        # Not a defect of category — a redundant restatement. The scorer reports
        # it separately so the design is not failed for a harmless addition.
        return None
    if category not in reading.admissible_categories:
        return 'RD_CAUSE_CATEGORY_INADMISSIBLE'
    return None


# ---------------------------------------------------------------------------
# The ten-point relationship assessment
# ---------------------------------------------------------------------------

NECESSARY = 'NECESSARY'
SUFFICIENT = 'SUFFICIENT'
NECESSARY_AND_SUFFICIENT = 'NECESSARY_AND_SUFFICIENT'
NEITHER = 'NEITHER'
UNRESOLVED = 'UNRESOLVED'


@dataclass(frozen=True)
class RelationshipAssessment:
    """The ten things every proposed relationship must answer.

    Ordered as the directive orders them, because the order is the argument: a
    reviewer who cannot fill in 1–3 has no basis for 4–5, and a rule that cannot
    state its counterexamples (7) has not been tested.
    """
    source_construct: str
    target_construct: str
    required_information: tuple[str, ...]
    cause_necessity: str
    cause_sufficiency: str
    supporting_evidence: str
    counterexamples: tuple[str, ...]
    population_implication: str
    measurement_consequence: str
    expected_routing_effect: str
    categories: tuple[str, ...] = ()
    defects: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict:
        return {
            'source_construct': self.source_construct,
            'target_construct': self.target_construct,
            'required_information': list(self.required_information),
            'cause_necessity': self.cause_necessity,
            'cause_sufficiency': self.cause_sufficiency,
            'supporting_evidence': self.supporting_evidence,
            'counterexamples': list(self.counterexamples),
            'population_implication': self.population_implication,
            'measurement_consequence': self.measurement_consequence,
            'expected_routing_effect': self.expected_routing_effect,
            'categories': list(self.categories),
            'defects': list(self.defects),
        }


def _source_construct(facts: list[str]) -> str:
    """The construct of the fact the rule reads, not of the question it gates.

    `source_construct` used to report the *target* reading. That is why a rule
    conditioned on `Q04_ANSWER` described its source as the question it gates, and
    reported "unknown construct" whenever the target had no reading. A fact named
    `<question>_ANSWER` is produced by that question, so that question's reading is
    the source construct.
    """
    for fact in facts:
        if fact.endswith('_ANSWER'):
            source = CONSTRUCT_READING.get(fact[:-len('_ANSWER')])
            if source is not None:
                return source.reading
    return 'unknown construct'


def assess_relationship(*, question_id: str, conditions, routing_effect: str,
                        rationale: str = '',
                        counterexamples: tuple[str, ...] = ()) -> RelationshipAssessment:
    """Assess a proposed relationship against the semantics contract.

    ``conditions`` is any iterable of objects with ``fact``, ``operator`` and
    ``values`` — the contract's ``CauseCondition`` or the reference's tuples
    normalised by the caller. The function reads only those three attributes, so
    it can assess a model candidate and a reference rule with the same code and
    cannot be tuned to one of them.
    """
    reading = CONSTRUCT_READING.get(question_id)
    facts: list[str] = []
    categories: list[str] = []
    defects: list[str] = []
    for c in conditions:
        fact = getattr(c, 'fact', None)
        if fact is None:
            continue
        facts.append(fact)
        categories.append(category_of(fact))
        for code in (channel_substitution_defect(fact, question_id),
                     category_defect(fact, question_id)):
            if code and code not in defects:
                defects.append(code)
        # A restated global prerequisite adds nothing to a rule of any size. It is
        # reported whenever it appears, not only when it is the whole rule: the
        # defect is that the condition does no work, and three conditions do not
        # make the redundant one do more work than one condition does.
        if is_global_prerequisite(fact) and 'RD_REDUNDANT_GLOBAL_PREREQUISITE' not in defects:
            defects.append('RD_REDUNDANT_GLOBAL_PREREQUISITE')

    stimulus_needed = tuple(
        stimulus_kind(f) for f in facts if is_stimulus(f))
    required = tuple(dict.fromkeys([*facts]))

    if reading is None:
        necessity = sufficiency = UNRESOLVED
    elif not facts:
        # No conditions is a legitimate answer: the question is asked of
        # everyone. It is neither necessary nor sufficient — there is no cause.
        necessity = sufficiency = NEITHER
    elif any(is_global_prerequisite(f) for f in facts) and len(facts) == 1:
        # A rule made only of a restated global prerequisite cannot change any
        # outcome, so there is no relationship to assess.
        necessity = sufficiency = UNRESOLVED
    else:
        necessity = NECESSARY if reading.admissible_categories else UNRESOLVED
        sufficiency = NECESSARY_AND_SUFFICIENT if stimulus_needed else SUFFICIENT

    population = ('Every respondent screened in' if not facts
                  else 'Only respondents satisfying: ' + ', '.join(facts))

    return RelationshipAssessment(
        source_construct=_source_construct(facts),
        target_construct=question_id,
        required_information=required,
        cause_necessity=necessity,
        cause_sufficiency=sufficiency,
        supporting_evidence=rationale,
        counterexamples=counterexamples,
        population_implication=population,
        measurement_consequence=(
            'Withholding redefines the population the construct describes; the '
            'denominator becomes the satisfied subset, not the screened set.'),
        expected_routing_effect=routing_effect,
        categories=tuple(categories),
        defects=tuple(defects),
    )


__all__ = [
    'ACTUAL_EXPERIENCE', 'AVAILABLE', 'BUSINESS_CONTEXT_DEPENDENCY',
    'CAUSE_CATEGORIES', 'CHANNEL_SPECIFIC_QUESTIONS', 'CONFIGURED',
    'CONSTRUCT_KINDS', 'CONSTRUCT_READING', 'ConstructReading', 'DELIVERED',
    'ENGINE_ASSERTED_STATE', 'FACT_CATEGORY', 'FUTURE_STATED_PREFERENCE',
    'GENERAL_PURCHASE_FACTS', 'GLOBAL_PREREQUISITE_FACTS',
    'GOVERNANCE_PREREQUISITE', 'HYPOTHETICAL_INTENTION', 'IDENTITY_VERIFIED',
    'MISSING_INFORMATION', 'NECESSARY', 'NECESSARY_AND_SUFFICIENT', 'NEITHER',
    'NONRESPONSE', 'PREVIOUS_BEHAVIOUR', 'RESPONDENT_APPLICABILITY',
    'RelationshipAssessment', 'STATED_ATTITUDE', 'STIMULUS_DEPENDENCY',
    'STIMULUS_FACTS', 'STIMULUS_STATES', 'SUFFICIENT', 'UNCLASSIFIED',
    'UNRESOLVED', 'assess_relationship', 'category_defect', 'category_of',
    'channel_substitution_defect', 'construct_reading', 'is_global_prerequisite',
    'is_stimulus', 'stimulus_kind',
]
