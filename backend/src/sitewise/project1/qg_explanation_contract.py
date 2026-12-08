"""QG explanation: its own input contract and its own output contract.

This is a *second* explanation capability, deliberately separate from EE-01.
EE-01 explains a Q01–Q13 measurement snapshot. QG explanation explains a
*proposed* question — a ``QGCandidate`` that no respondent has ever answered.
The two share a discipline, not a contract: an explanation may interpret what is
recorded, and may never assert something the record does not contain.

Why a separate contract rather than a mode on EE-01
---------------------------------------------------
The inputs are different objects with different authority. An EE-01 explanation
is bound to a measurement snapshot whose denominator is fixed and whose findings
are already admitted. A QG explanation is bound to a *proposal* whose status is
``UNDER_REVIEW`` and whose facts are the entrepreneur's own declarations. Forcing
the second through the first would let a proposal inherit a snapshot's authority,
which is exactly the confusion ``qg_contract.field_authority`` exists to prevent.

What this contract refuses to express
-------------------------------------
There is no field in which the explanation can say a question is approved,
validated, pretested, scientifically sound, or fit to field. The only
admissibility vocabulary here is ``format_adequacy``, ``stem_option_alignment``
and ``measurement_requirements_satisfied`` — three judgements that are computed
from the persisted candidate and the persisted validation report, and each of
which can only be reached by pointing at a specific record.

The eight questions the directive requires
------------------------------------------
Every field below maps to one of the eight explanations asked for:

1. intended research construct          -> ``intended_construct``
2. why the format is appropriate        -> ``format_adequacy`` + ``format_rationale``
3. does the stem align with the options -> ``stem_option_alignment`` + rationale
4. do the options meet requirements     -> ``requirement_findings``
5. which confirmed facts support it     -> ``supporting_facts``
6. what remains unverified              -> ``unverified_assumptions``
7. draft, revise or abstain             -> ``recommended_action`` + rationale
8. what correction is needed            -> ``corrections``

Provenance is not optional. ``origin`` defaults to ``DETERMINISTIC_TEMPLATE`` so
a payload that was never touched by a model can never claim model authorship by
omission — the same rule ``explanation_contracts.ExplanationOutput`` applies.
"""
from __future__ import annotations

from typing import Literal

from pydantic import Field

from sitewise.project1.contracts import StrictModel, digest
from sitewise.project1.qg_contract import ConfirmedFacts

INPUT_SCHEMA_VERSION = 'qg-explanation-input/1'
SCHEMA_VERSION = 'qg-explanation/1'

#: The five formats the QG mechanism supports. Kept here as a literal so the
#: explanation contract and the generation contract cannot drift apart silently;
#: ``test_qg_explanation_contract`` asserts the two sets are equal.
RESPONSE_FORMATS = (
    'SINGLE_CHOICE',
    'BINARY_CHOICE',
    'ORDERED_SCALE',
    'NUMERIC_RANGE_OPTIONS',
    'MULTIPLE_CHOICE',
)
ResponseFormat = Literal['SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                         'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE']

#: The eleven measurement requirements, in report order. The explanation may cite
#: only these identifiers; ``qg_explanation_validation`` refuses any other.
MEASUREMENT_REQUIREMENTS = (
    'MV-01', 'MV-02', 'MV-03', 'MV-04', 'MV-05', 'MV-06',
    'MV-07', 'MV-08', 'MV-09', 'MV-10', 'MV-11',
)

#: Requirement outcomes, reusing the project's existing status vocabulary rather
#: than inventing a fourth word for the same three states.
RequirementStatus = Literal['PASS', 'FAIL', 'UNVERIFIED']

#: A format judgement is a claim about the *construct*, and the construct text may
#: simply not carry the signal needed to make it. ``UNDETERMINED`` exists so that
#: absence is reported as absence instead of being smoothed into APPROPRIATE.
FormatAdequacy = Literal['APPROPRIATE', 'INAPPROPRIATE', 'UNDETERMINED']
Alignment = Literal['ALIGNED', 'MISALIGNED', 'UNDETERMINED']
RecommendedAction = Literal['DRAFT', 'REVISE', 'ABSTAIN']

#: Provenance. Only two values, and the deterministic one is the default.
Origin = Literal['DETERMINISTIC_TEMPLATE', 'LLM']


class RequirementFinding(StrictModel):
    """One MV requirement, as the explanation is allowed to report it.

    ``status`` is copied from the persisted measurement report, never re-derived
    here: an explanation that could change a requirement's outcome would be a
    second validator, and the first one would stop being authoritative.
    """

    requirement_id: str = Field(pattern=r'^MV-(?:0[1-9]|1[01])$')
    title: str = Field(min_length=1, max_length=200)
    status: RequirementStatus
    #: The refusal code the report recorded, when it recorded one. Empty on PASS.
    code: str = Field(default='', max_length=120)
    #: What this requirement means for *this* question, in one sentence.
    bearing: str = Field(default='', max_length=600)
    #: Where this finding came from. A persisted ``ValidationReport`` and a status
    #: column are not the same evidence, and a reader must be able to tell them
    #: apart: the first is a verifier's recorded verdict, the second is this
    #: module reading a column that a verifier wrote for a different purpose.
    source: Literal['PERSISTED_REPORT', 'PERSISTED_STATUS', 'DERIVED_FROM_PROPOSAL'] = (
        'PERSISTED_STATUS')


class SupportingFact(StrictModel):
    """A confirmed fact the proposal actually rests on.

    ``kind`` says which of the three confirmed sets the citation came from, so a
    reader can tell a source reference from a number the entrepreneur typed.
    """

    value: str = Field(min_length=1, max_length=200)
    kind: Literal['SOURCE_REF', 'CONFIRMED_NUMBER', 'CONFIRMED_CURRENCY',
                  'CONFIRMED_OFFER']
    #: Where in the proposal it is used, e.g. ``question`` or ``response_options``.
    used_in: list[str] = Field(default_factory=list, max_length=8)


class QGExplanationInput(StrictModel):
    """Everything the explanation is allowed to read. Nothing else.

    Assembled from persisted columns and persisted JSON only. If a value is not
    here, the explanation does not know it — the same rule
    ``qg_contract.ConfirmedFacts`` applies to generation.
    """

    schema_version: Literal['qg-explanation-input/1'] = INPUT_SCHEMA_VERSION

    # -- identity of the proposal being explained ---------------------------
    candidate_id: str = Field(min_length=1, max_length=64)
    assessment_id: str = Field(min_length=1, max_length=64)
    #: sha256 of ``candidate_json`` as persisted. The explanation is bound to it,
    #: so an explanation can never describe a later revision of the proposal.
    output_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    response_format: ResponseFormat
    decision: Literal['DRAFT', 'ABSTAIN_NEEDS_REVIEW']

    # -- provenance of the proposal -----------------------------------------
    execution_mode: str = Field(min_length=1, max_length=32)
    # Adaptive-aware generation binds governed 69-character versions. A 64
    # character cap here rejected a real adaptive candidate before an
    # explanation could even be assembled. Keep this aligned with the
    # widened DB columns and the prompt registry, not with the legacy keys.
    prompt_version: str | None = Field(default=None, max_length=256)
    prompt_sha256: str | None = Field(default=None, max_length=64)
    context_packet_hash: str | None = Field(default=None, max_length=64)
    model_returned: str | None = Field(default=None, max_length=128)

    # -- the proposal -------------------------------------------------------
    candidate: dict[str, object]

    # -- measurement identity, as persisted on the candidate row ------------
    #: These live in columns, not in ``candidate_json``, so they have to be
    #: carried explicitly or the requirement findings would read the wrong place.
    measurement_id: str | None = Field(default=None, max_length=64)
    measurement_version: str | None = Field(default=None, max_length=64)
    #: ``PROPOSED_NOT_CONFIRMED`` when the item proposes a measurement rather
    #: than using an approved one. That is not a defect, and it is not a pass.
    measurement_basis: str | None = Field(default=None, max_length=64)

    # -- authoritative inputs ----------------------------------------------
    confirmed_facts: ConfirmedFacts
    #: The persisted measurement validation report (MV-01..MV-11), or an empty
    #: dict when none was recorded. An empty dict is *not* eleven passes.
    measurement_report: dict[str, object] = Field(default_factory=dict)

    # -- persisted validator verdicts ---------------------------------------
    structural_status: str = Field(default='', max_length=32)
    semantic_status: str = Field(default='', max_length=32)
    provenance_status: str = Field(default='', max_length=32)

    @property
    def fingerprint(self) -> str:
        return digest(self.model_dump())


class QGExplanationOutput(StrictModel):
    """The eight explanations, plus the provenance of the explaining itself.

    No field here grants authority. ``authority`` is a constant ``NONE`` and is
    present so that a consumer reading the JSON cannot mistake a detailed
    explanation for an admission.
    """

    schema_version: Literal['qg-explanation/1'] = SCHEMA_VERSION

    # -- binding ------------------------------------------------------------
    candidate_id: str = Field(min_length=1, max_length=64)
    assessment_id: str = Field(min_length=1, max_length=64)
    #: Copied from the input. A mismatch means the explanation is stale.
    output_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    response_format: ResponseFormat
    decision: Literal['DRAFT', 'ABSTAIN_NEEDS_REVIEW']

    # -- 1. intended construct ---------------------------------------------
    intended_construct: str = Field(min_length=1, max_length=1200)

    # -- 2. format adequacy ------------------------------------------------
    format_adequacy: FormatAdequacy
    format_rationale: str = Field(min_length=1, max_length=1200)

    # -- 3. stem/option alignment ------------------------------------------
    stem_option_alignment: Alignment
    stem_option_rationale: str = Field(min_length=1, max_length=1200)

    # -- 4. measurement requirements ---------------------------------------
    #: True only when every applicable requirement is PASS. A single UNVERIFIED
    #: makes this False: "not disproved" is not "satisfied".
    measurement_requirements_satisfied: bool = Field(strict=True)
    requirement_findings: list[RequirementFinding] = Field(default_factory=list,
                                                           max_length=11)

    # -- 5. confirmed support ----------------------------------------------
    supporting_facts: list[SupportingFact] = Field(default_factory=list, max_length=32)

    # -- 6. what remains unverified ----------------------------------------
    unverified_assumptions: list[str] = Field(default_factory=list, max_length=16)

    # -- 7. recommended action ---------------------------------------------
    recommended_action: RecommendedAction
    action_rationale: str = Field(min_length=1, max_length=1200)

    # -- 8. corrections -----------------------------------------------------
    corrections: list[str] = Field(default_factory=list, max_length=16)

    # -- limits the explanation itself carries ------------------------------
    limitations: list[str] = Field(default_factory=list, max_length=16)

    # -- provenance ---------------------------------------------------------
    origin: Origin = 'DETERMINISTIC_TEMPLATE'
    authority: Literal['NONE'] = 'NONE'

    @property
    def fingerprint(self) -> str:
        return digest(self.model_dump())


def insufficient_input_output(*, input_: QGExplanationInput, reason: str) -> QGExplanationOutput:
    """The explanation for "there is not enough recorded to explain this".

    Returned instead of guessing. Every judgement is ``UNDETERMINED``, the
    recommended action is ``ABSTAIN``, and the reason is the single correction —
    which is what an owner can actually act on.
    """
    return QGExplanationOutput(
        candidate_id=input_.candidate_id,
        assessment_id=input_.assessment_id,
        output_sha256=input_.output_sha256,
        response_format=input_.response_format,
        decision=input_.decision,
        intended_construct=(
            'The construct this question intends to measure cannot be stated from the '
            'recorded proposal: ' + reason),
        format_adequacy='UNDETERMINED',
        format_rationale=(
            'Format adequacy is not judged, because the proposal does not carry the '
            'construct text the judgement would rest on.'),
        stem_option_alignment='UNDETERMINED',
        stem_option_rationale=(
            'Alignment is not judged, because the stem or the option set is absent '
            'from the recorded proposal.'),
        measurement_requirements_satisfied=False,
        requirement_findings=[],
        supporting_facts=[],
        unverified_assumptions=[reason],
        recommended_action='ABSTAIN',
        action_rationale=(
            'No explanation can be grounded in the recorded proposal. Abstaining is '
            'the only action that does not invent one.'),
        corrections=[reason],
        limitations=['This explanation reports an absence of input, not a defect in '
                     'the question.'],
        origin='DETERMINISTIC_TEMPLATE',
    )
