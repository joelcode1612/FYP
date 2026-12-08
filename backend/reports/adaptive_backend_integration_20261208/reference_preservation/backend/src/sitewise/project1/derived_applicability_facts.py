"""Server-owned derived Boolean applicability facts.

This module is an isolated experimental extension. It does not change the
candidate schema, the answer codebook, the AR contract version, the deterministic
engine, EGD-CS or any production registry.

A derived fact is not a new answer and not a new routing rule. It is a governed
projection of accepted answers to one source question: for example,

    REPORTED_DIFFICULTY = VERY_DIFFICULT OR SOMEWHAT_DIFFICULT

The source question keeps every original option code. The derived Boolean is a
separate, versioned, approval-bound fact that AR may read with ``IS_TRUE`` and
that the runtime may resolve before evaluating applicability. A missing,
refused or cannot-judge answer is ``UNRESOLVED``; it is never coerced to FALSE.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

from sitewise.project1.contracts import WorkflowHeld

DERIVED_APPLICABILITY_VERSION = 'AR-DERIVED-BOOLEAN-FACT/1'
TRUE_STATE = 'TRUE'
FALSE_STATE = 'FALSE'
UNRESOLVED_STATE = 'UNRESOLVED'

_FACT_ID = re.compile(r'^[A-Z][A-Z0-9_]{2,63}$')


@dataclass(frozen=True)
class DerivedBooleanFact:
    """One governed Boolean predicate over an unchanged answer codebook."""

    fact_id: str
    source_question_id: str
    true_codes: tuple[str, ...]
    resolution_codes: tuple[str, ...]
    description: str
    approval_ref: str
    version: str = DERIVED_APPLICABILITY_VERSION

    def as_dict(self) -> dict:
        return {
            'fact_id': self.fact_id,
            'version': self.version,
            'source_question_id': self.source_question_id,
            'true_codes': list(self.true_codes),
            'resolution_codes': list(self.resolution_codes),
            'domain': [TRUE_STATE, FALSE_STATE, UNRESOLVED_STATE],
            'description': self.description,
            'approval_ref': self.approval_ref,
            'authority': 'SERVER_OWNED_DERIVED_FACT',
        }


def _norm_codes(values) -> tuple[str, ...]:
    return tuple(dict.fromkeys(str(v) for v in (values or ())))


def definition_digest(fact: 'DerivedBooleanFact') -> str:
    """Hash the governed definition only, never an answer or respondent value."""
    payload = {key: value for key, value in fact.as_dict().items()
               if key != 'domain'}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False).encode('utf-8')).hexdigest()


def governed_record(fact: 'DerivedBooleanFact', *, pool_fingerprint: str) -> dict:
    """Bind one validated fact to the exact confirmed pool that authored it.

    The result is server-owned evidence for the application compiler. It is not
    an answer, not a routing expression and never originates in model output.
    """
    if not isinstance(pool_fingerprint, str) or not pool_fingerprint.strip():
        raise WorkflowHeld('AR_DERIVED_FACT_POOL_FINGERPRINT_REQUIRED')
    return {
        'fact_id': fact.fact_id,
        'version': fact.version,
        'source_question_id': fact.source_question_id,
        'true_codes': list(fact.true_codes),
        'resolution_codes': list(fact.resolution_codes),
        'approval_ref': fact.approval_ref,
        'definition_digest': definition_digest(fact),
        'pool_fingerprint': pool_fingerprint.strip(),
        'authority': 'SERVER_OWNED_DERIVED_FACT',
    }


def validate_fact(fact: DerivedBooleanFact, question: dict) -> DerivedBooleanFact:
    """Bind a fact to an existing codebook; refuse silent or circular facts."""
    if not _FACT_ID.match(fact.fact_id):
        raise WorkflowHeld('AR_DERIVED_FACT_ID_INVALID')
    question_id = str(question.get('question_id') or '')
    if not question_id or question_id != fact.source_question_id:
        raise WorkflowHeld('AR_DERIVED_FACT_SOURCE_MISMATCH')
    codes = _norm_codes(question.get('codes'))
    true_codes = _norm_codes(fact.true_codes)
    resolution_codes = _norm_codes(fact.resolution_codes)
    if not codes or not true_codes or not resolution_codes:
        raise WorkflowHeld('AR_DERIVED_FACT_CODEBOOK_INVALID')
    if not set(true_codes) <= set(codes):
        raise WorkflowHeld('AR_DERIVED_TRUE_CODE_UNKNOWN')
    if not set(resolution_codes) <= set(codes):
        raise WorkflowHeld('AR_DERIVED_RESOLUTION_CODE_UNKNOWN')
    if not set(true_codes) <= set(resolution_codes):
        raise WorkflowHeld('AR_DERIVED_TRUE_CODE_NOT_RESOLUTION')
    if set(true_codes) == set(resolution_codes):
        raise WorkflowHeld('AR_DERIVED_FACT_HAS_NO_FALSE_STATE')
    if not fact.approval_ref.strip() or not fact.description.strip():
        raise WorkflowHeld('AR_DERIVED_FACT_APPROVAL_REQUIRED')
    return DerivedBooleanFact(
        fact_id=fact.fact_id,
        source_question_id=question_id,
        true_codes=true_codes,
        resolution_codes=resolution_codes,
        description=fact.description.strip(),
        approval_ref=fact.approval_ref.strip(),
        version=fact.version,
    )


def validate_facts(facts, questions) -> tuple[DerivedBooleanFact, ...]:
    """Validate every derived fact against a pool's real question codebooks."""
    by_id = {}
    for question in questions:
        qid = str(question.get('question_id') or '')
        if qid:
            by_id[qid] = question
    seen = set()
    out = []
    for raw in facts:
        fact = raw if isinstance(raw, DerivedBooleanFact) else DerivedBooleanFact(**raw)
        if fact.fact_id in seen:
            raise WorkflowHeld('AR_DERIVED_FACT_DUPLICATE')
        seen.add(fact.fact_id)
        source = by_id.get(fact.source_question_id)
        if source is None:
            raise WorkflowHeld('AR_DERIVED_SOURCE_QUESTION_UNKNOWN')
        out.append(validate_fact(fact, source))
    return tuple(out)


def resolve_state(fact: DerivedBooleanFact, answer_codes) -> str:
    """Resolve a fact from an accepted answer without changing that answer.

    UNRESOLVED dominance is intentional: an unanswered item, a refusal, cannot
    judge, or any code outside the governed resolution set cannot be turned into
    a negative applicability finding by this projection.
    """
    codes = _norm_codes(answer_codes)
    substantive = [code for code in codes if code in fact.resolution_codes]
    if not substantive:
        return UNRESOLVED_STATE
    if any(code in fact.true_codes for code in substantive):
        return TRUE_STATE
    false_codes = set(fact.resolution_codes) - set(fact.true_codes)
    if substantive and all(code in false_codes for code in substantive):
        return FALSE_STATE
    return UNRESOLVED_STATE


def context_spec(fact: DerivedBooleanFact) -> dict:
    """The FactSpec-shaped projection handed to the AR context and schema."""
    return {
        'fact_id': fact.fact_id,
        'kind': 'BOOLEAN',
        'question_id': fact.source_question_id,
        'domain': [TRUE_STATE, FALSE_STATE],
        'authority': 'SERVER_OWNED_DERIVED_FACT',
        'approval_ref': fact.approval_ref,
        'description': (
            fact.description + ' Server-owned derivation from '
            + fact.source_question_id + '; states: ' + TRUE_STATE + '/'
            + FALSE_STATE + '; unresolved never becomes false; approval '
            + fact.approval_ref + '.'),
    }


def compile_facts(facts, context, *, allowed_fact_ids=None) -> dict:
    """Return only facts bindable in this context; never infer a new fact."""
    allowed = set(allowed_fact_ids) if allowed_fact_ids is not None else set(context.facts)
    out = {}
    for fact in facts:
        if fact.fact_id not in allowed:
            raise WorkflowHeld('AR_DERIVED_FACT_NOT_IN_CONTEXT')
        if not context.has_question(fact.source_question_id):
            raise WorkflowHeld('AR_DERIVED_SOURCE_QUESTION_UNKNOWN')
        out[fact.fact_id] = context_spec(fact)
    return out


__all__ = [
    'DERIVED_APPLICABILITY_VERSION', 'FALSE_STATE', 'TRUE_STATE',
    'UNRESOLVED_STATE', 'DerivedBooleanFact', 'compile_facts', 'context_spec',
    'definition_digest', 'governed_record', 'resolve_state', 'validate_fact',
    'validate_facts',
]
