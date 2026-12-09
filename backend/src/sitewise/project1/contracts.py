"""Strict candidate contracts; source code and provider data confer no authority."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


class WorkflowHeld(ValueError):
    """Safe fixed reason only; never include raw provider/source exceptions.

    ``detail`` carries non-sensitive diagnosis — counts, field names, the ids the
    caller could have read from the status endpoint. It exists because a bare
    code was not enough: four distinct validation failures in the recovery path
    all surfaced as ``..._BINDING_MISMATCH``, so an owner who had supplied a
    correct acknowledgement was told their acknowledgement was wrong. Nothing
    provider-supplied may be put here; ``detail`` is echoed to the client.
    """

    def __init__(self, code: str, *, detail: dict | None = None, status: int = 409):
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.status = status


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, serialize_by_alias=True)


class SourceRef(StrictModel):
    # The pattern must admit every registered instrument's keys, not just the
    # first one. It previously allowed only M2-* and M2V1-*, so an M2V2 finding
    # failed model validation before validate_candidates() could inspect it —
    # the model would have been asked for references it was structurally unable
    # to return (DD-010). M2V2 registers items 01..19.
    item_key: str = Field(
        pattern=r'^(?:M2-(?:\d{2}|O-0[12])|M2V1-(?:0[1-9]|1[01])|M2V2-(?:0[1-9]|1[0-9]))$')
    answer_revision_id: str = Field(min_length=1, max_length=64)
    item_version_id: str = Field(min_length=1, max_length=64)
    # BDJ-QUOTE-01: the quote is the evidence span, so it must be copied from the
    # declaration's `value`, never from the question text and never a question+value
    # concatenation. validate_candidates() enforces this by substring containment.
    quote: str = Field(min_length=1, max_length=4000, description=(
        "An exact substring copied from this declaration's value field. "
        "For a list value, copy one element verbatim. "
        "Never quote the question text and never append the value to the question."))


#: Finding kinds the rule-driven policy (``RULES_V1``) may emit. Retained
#: verbatim: every stored payload was written under this vocabulary, and a
#: historical result must keep re-reading as what it said.
FINDING_KINDS_RULES_V1 = ('SOURCE_CONFLICT', 'UNSUPPORTED_ASSERTION',
                          'INFORMATION_GAP')

#: Finding categories the evidence-supported policy (``APPROACH_B``) may emit.
#: ``INFORMATION_GAP`` is deliberately shared: an explicit gap is still a gap,
#: and re-using the word keeps one concept instead of two near-synonyms.
FINDING_KINDS_APPROACH_B = ('INFORMATION_GAP', 'POTENTIAL_INCONSISTENCY',
                            'AMBIGUITY', 'UNVERIFIED_HYPOTHESIS',
                            'INSUFFICIENT_EVIDENCE')

FINDING_KINDS = tuple(dict.fromkeys(
    FINDING_KINDS_RULES_V1 + FINDING_KINDS_APPROACH_B))

#: What the finding asks for next. These are dispositions, not research
#: objectives: only ``CUSTOMER_RESEARCH`` may justify a new objective, and only
#: after coverage and duplication checks.
DISPOSITIONS = ('ENTREPRENEUR_CLARIFICATION', 'CUSTOMER_RESEARCH',
                'EXTERNAL_EVIDENCE_REQUIRED', 'EXISTING_RESEARCH_COVERAGE',
                'NO_FURTHER_ACTION')

#: The policy identifiers, carried on every result so a reader can tell which
#: evaluation produced it. ``RULES_V1`` is the historical information-gap
#: mechanism; ``APPROACH_B`` is the evidence-supported one.
POLICY_RULES_V1 = 'BDJ-POLICY-RULES-V1'
POLICY_APPROACH_B = 'BDJ-POLICY-APPROACH-B-1'

#: The expanded deterministic policy. It is a *third* identifier rather than a
#: new version of ``RULES_V1`` because it is a different mechanism, not a
#: correction of the old one: ``RULES_V1`` fires on literal uncertainty tokens
#: and lets the model cite only rules that already fired, while this policy
#: derives findings from the instrument's own option semantics. Stored results
#: from the old ruleset must keep re-reading as what they said, so the old
#: identifier is never reused. It is also distinct from ``APPROACH_B`` so that
#: a deterministic finding can never be mistaken for a model interpretation.
POLICY_EXPANDED_A = 'BDJ-POLICY-EXPANDED-A-2'


class Finding(StrictModel):
    rule_id: str = Field(min_length=1, max_length=64)
    kind: Literal['SOURCE_CONFLICT', 'UNSUPPORTED_ASSERTION', 'INFORMATION_GAP',
                  'POTENTIAL_INCONSISTENCY', 'AMBIGUITY',
                  'UNVERIFIED_HYPOTHESIS', 'INSUFFICIENT_EVIDENCE']
    source_refs: list[SourceRef] = Field(min_length=1, max_length=8)
    observed_condition: str = Field(min_length=1, max_length=1000)
    counterargument: str = Field(min_length=1, max_length=1000)
    justification: str = Field(min_length=1, max_length=1000)
    next_action: str = Field(min_length=1, max_length=500)

    # --- Approach B extension -------------------------------------------
    # All optional with ``None`` defaults so a payload written under
    # ``RULES_V1`` still validates byte-for-byte as what it was. The
    # ``APPROACH_B`` gate requires them; the ``RULES_V1`` gate ignores them.
    #
    # ``rule_id`` keeps its name because it is the finding's stable identifier
    # everywhere downstream. Under ``RULES_V1`` it must be a catalogue id; under
    # ``APPROACH_B`` it is the reviewer's own label (e.g. ``BF-01``), because
    # there is no rule catalogue to copy from and inventing a rule-shaped
    # identifier would misrepresent where the finding came from.
    business_attribute: str | None = Field(default=None, min_length=1, max_length=500)
    nature_of_uncertainty: str | None = Field(default=None, min_length=1, max_length=1000)
    evidence_limitations: str | None = Field(default=None, min_length=1, max_length=1000)
    decision_relevance: str | None = Field(default=None, min_length=1, max_length=1000)
    disposition: Literal['ENTREPRENEUR_CLARIFICATION', 'CUSTOMER_RESEARCH',
                         'EXTERNAL_EVIDENCE_REQUIRED',
                         'EXISTING_RESEARCH_COVERAGE',
                         'NO_FURTHER_ACTION'] | None = None
    # Which coverage entry the ``EXISTING_RESEARCH_COVERAGE`` disposition relies
    # on. Optional in the contract because the other four dispositions need no
    # reference, but mandatory *for that disposition*: "this is already covered"
    # is a dismissal, and a dismissal the server cannot locate in the coverage it
    # supplied is an unsupported claim. The id is checked against that same list,
    # so it cannot be invented.
    covered_by: str | None = Field(default=None, min_length=1, max_length=200)


class BDJOutput(StrictModel):
    issues: list[Finding] = Field(max_length=20)
    overall_note: str = Field(min_length=1, max_length=1000)


class Measurement(StrictModel):
    uncertainty_version: str = Field(min_length=1, max_length=100)
    construct_name: str = Field(alias='construct', min_length=1, max_length=500)
    population: str = Field(min_length=1, max_length=500)
    timeframe: str = Field(min_length=1, max_length=500)
    stimulus: str = Field(min_length=1, max_length=2000)
    response_options: list[str] = Field(min_length=2, max_length=12)
    response_codes: list[str] = Field(min_length=2, max_length=12)
    routing: dict[str, str]
    denominator: str = Field(min_length=1, max_length=500)
    source_refs: list[str] = Field(min_length=1, max_length=20)
    limitations: str = Field(min_length=1, max_length=1000)


class QJOutput(StrictModel):
    route: Literal['CUSTOMER_SURVEY_CANDIDATE', 'SCENARIO_ANALYSIS_REQUIRED',
                   'EXTERNAL_EVIDENCE_REQUIRED', 'HOLD']
    justification: str = Field(min_length=1, max_length=1000)
    measurement: Measurement | None


class QGOutput(StrictModel):
    decision: Literal['DRAFT', 'ABSTAIN_NEEDS_REVIEW']
    question: str = Field(max_length=2000)
    measurement: Measurement
    justification: str = Field(min_length=1, max_length=1000)


def no_authority() -> dict:
    # Deliberately do not persist proposed SCI/OWN/FIELD/WF enums as deployed codes.
    return {'scientific_acceptance': False, 'owner_authorization': False,
            'publication_authorized': False, 'fielding_authorized': False,
            'report_release_authorized': False}
