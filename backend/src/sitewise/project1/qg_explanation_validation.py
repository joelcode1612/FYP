"""Grounding checks for a QG explanation.

The renderer is deterministic, so in practice these checks confirm what it
already did. That is the point of having them: the renderer and the checker are
separate code, so a renderer change that starts inventing a fact fails a check
instead of being shipped. ``test_qg_explanation_validation`` exercises each rule
against a hand-built defective explanation, which is the only way to show a rule
can fire.

What is checked
---------------
``QV-01``  the payload satisfies the contract
``QV-02``  the payload is bound to the identity it claims to explain
``QV-03``  no unconfirmed currency appears anywhere in the prose
``QV-04``  every cited supporting fact resolves to a confirmed set
``QV-05``  every requirement identifier is one of MV-01..MV-11
``QV-06``  no *asserted* prohibited claim (negation-aware)
``QV-07``  the recommended action agrees with the recorded judgements
``QV-08``  the aggregate flag agrees with the individual findings
``QV-09``  the input's digest matches the proposal body it carries

QV-06 is the rule that matters most, and it is deliberately the opposite of the
QG generation validator. A generation candidate may not use the word "demand" at
all, because the item must not assert it. An *explanation* must be free to say
"this item cannot establish demand" — that sentence is the limitation the
explanation exists to state. So QV-06 refuses only an unnegated occurrence, which
is what ``prohibited_claim_findings`` already distinguishes.
"""
from __future__ import annotations

from dataclasses import dataclass

from sitewise.project1.contracts import digest
from sitewise.project1.qg_contract import _currency, prohibited_claim_findings
from sitewise.project1.qg_explanation_contract import (
    MEASUREMENT_REQUIREMENTS,
    QGExplanationInput,
    QGExplanationOutput,
)

VALIDATION_RULES = ('QV-01', 'QV-02', 'QV-03', 'QV-04', 'QV-05',
                    'QV-06', 'QV-07', 'QV-08', 'QV-09')

#: The prose fields QV-03 and QV-06 read. Structured fields that legitimately
#: carry counts (``format_rationale`` mentions "5 of 5 labels") are included for
#: the claim check but the currency check only bites on a currency token, which no
#: structural count can produce.
_PROSE_FIELDS = ('intended_construct', 'format_rationale', 'stem_option_rationale',
                 'action_rationale')


@dataclass(frozen=True)
class GroundingFinding:
    rule_id: str
    passed: bool
    code: str | None = None
    detail: str = ''

    def as_record(self) -> dict:
        return {'rule_id': self.rule_id, 'passed': self.passed,
                'code': self.code, 'detail': self.detail}


def _qv01_schema(output: QGExplanationOutput) -> GroundingFinding:
    try:
        QGExplanationOutput.model_validate(output.model_dump())
    except Exception as exc:  # noqa: BLE001
        return GroundingFinding('QV-01', False, 'QG_EXPLANATION_SCHEMA_INVALID',
                                type(exc).__name__)
    return GroundingFinding('QV-01', True)


def _qv02_binding(output: QGExplanationOutput,
                  input_: QGExplanationInput) -> GroundingFinding:
    mismatched = [
        name for name, left, right in (
            ('candidate_id', output.candidate_id, input_.candidate_id),
            ('assessment_id', output.assessment_id, input_.assessment_id),
            ('output_sha256', output.output_sha256, input_.output_sha256),
            ('response_format', output.response_format, input_.response_format),
            ('decision', output.decision, input_.decision),
        ) if left != right
    ]
    if mismatched:
        return GroundingFinding('QV-02', False, 'QG_EXPLANATION_NOT_BOUND',
                                'mismatched: ' + ', '.join(mismatched))
    return GroundingFinding('QV-02', True)


def _qv03_currency(output: QGExplanationOutput,
                   input_: QGExplanationInput) -> GroundingFinding:
    allowed = set(input_.confirmed_facts.confirmed_currency)
    text = '\n'.join(getattr(output, name) for name in _PROSE_FIELDS)
    text += '\n' + '\n'.join(output.corrections)
    text += '\n' + '\n'.join(output.unverified_assumptions)
    found = _currency(text)
    unsourced = found - allowed
    if unsourced:
        return GroundingFinding('QV-03', False, 'QG_EXPLANATION_UNSOURCED_AMOUNT',
                                ', '.join(sorted(unsourced)))
    return GroundingFinding('QV-03', True)


def _qv04_support(output: QGExplanationOutput,
                  input_: QGExplanationInput) -> GroundingFinding:
    facts = input_.confirmed_facts
    allowed = (set(facts.source_refs) | set(facts.confirmed_numbers)
               | set(facts.confirmed_currency)
               | {str(o) for o in facts.confirmed_offers})
    unresolvable = [f.value for f in output.supporting_facts if f.value not in allowed]
    if unresolvable:
        return GroundingFinding('QV-04', False, 'QG_EXPLANATION_UNSOURCED_FACT',
                                ', '.join(unresolvable[:8]))
    return GroundingFinding('QV-04', True)


def _qv05_requirements(output: QGExplanationOutput) -> GroundingFinding:
    bad = [f.requirement_id for f in output.requirement_findings
           if f.requirement_id not in MEASUREMENT_REQUIREMENTS]
    if bad:
        return GroundingFinding('QV-05', False, 'QG_EXPLANATION_UNKNOWN_REQUIREMENT',
                                ', '.join(bad[:8]))
    return GroundingFinding('QV-05', True)


def _qv06_claims(output: QGExplanationOutput) -> GroundingFinding:
    text = ' '.join([
        output.intended_construct, output.format_rationale,
        output.stem_option_rationale, output.action_rationale,
        ' '.join(output.corrections), ' '.join(output.unverified_assumptions),
        ' '.join(output.limitations),
    ])
    asserted = [f for f in prohibited_claim_findings(text) if not f['negated']]
    if asserted:
        return GroundingFinding(
            'QV-06', False, 'QG_EXPLANATION_PROHIBITED_CLAIM',
            '; '.join(sorted({f['code'] + ':' + f['term'] for f in asserted})[:6]))
    return GroundingFinding('QV-06', True)


def _qv07_action(output: QGExplanationOutput) -> GroundingFinding:
    if output.recommended_action == 'DRAFT':
        if output.format_adequacy == 'INAPPROPRIATE':
            return GroundingFinding('QV-07', False, 'QG_EXPLANATION_ACTION_CONTRADICTS',
                                    'DRAFT recommended for an inappropriate format')
        if output.stem_option_alignment == 'MISALIGNED':
            return GroundingFinding('QV-07', False, 'QG_EXPLANATION_ACTION_CONTRADICTS',
                                    'DRAFT recommended for a misaligned stem')
        # Defence in depth for F3. The renderer now forces REVISE on a FAILED
        # requirement, but the checker is deliberately separate code: if a future
        # renderer change drops that branch, the contradiction must fail a check
        # rather than ship. PASS/FAIL/UNVERIFIED stay distinct — UNVERIFIED is a
        # missing governance record, not a defect, and must not trigger this.
        failed = [f.requirement_id for f in output.requirement_findings
                  if f.status == 'FAIL']
        if failed:
            return GroundingFinding(
                'QV-07', False, 'QG_EXPLANATION_ACTION_CONTRADICTS',
                'DRAFT recommended with a failed requirement: ' + ', '.join(failed))
    if output.recommended_action == 'ABSTAIN' and output.decision != 'ABSTAIN_NEEDS_REVIEW':
        return GroundingFinding('QV-07', False, 'QG_EXPLANATION_ACTION_CONTRADICTS',
                                'ABSTAIN recommended for a drafted candidate')
    return GroundingFinding('QV-07', True)


def _qv08_aggregate(output: QGExplanationOutput) -> GroundingFinding:
    expected = bool(output.requirement_findings) and all(
        f.status == 'PASS' for f in output.requirement_findings)
    if output.measurement_requirements_satisfied != expected:
        return GroundingFinding(
            'QV-08', False, 'QG_EXPLANATION_AGGREGATE_INCONSISTENT',
            'flag=' + str(output.measurement_requirements_satisfied) +
            ' findings imply ' + str(expected))
    return GroundingFinding('QV-08', True)


def _qv09_staleness(input_: QGExplanationInput) -> GroundingFinding:
    actual = digest(input_.candidate)
    if actual != input_.output_sha256:
        return GroundingFinding(
            'QV-09', False, 'QG_EXPLANATION_STALE',
            'input carries ' + input_.output_sha256[:16] + ' but the body hashes to '
            + actual[:16])
    return GroundingFinding('QV-09', True)


def validate(output: QGExplanationOutput, input_: QGExplanationInput) -> list[GroundingFinding]:
    """Run every rule. Order is fixed so two runs report identically."""
    return [
        _qv01_schema(output),
        _qv02_binding(output, input_),
        _qv03_currency(output, input_),
        _qv04_support(output, input_),
        _qv05_requirements(output),
        _qv06_claims(output),
        _qv07_action(output),
        _qv08_aggregate(output),
        _qv09_staleness(input_),
    ]


def refused(findings: list[GroundingFinding]) -> list[GroundingFinding]:
    return [f for f in findings if not f.passed]
