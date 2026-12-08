"""Outcome classification for the Adaptive Routing cloud design evaluation.

The two-path workflow must not treat every zero-PROPOSE AR response as a failure.
This module keeps scientifically meaningful outcomes distinct from provider,
schema and deterministic validation failures. It never edits provider output and
never converts an unknown provider outcome into a success.
"""
from __future__ import annotations

from dataclasses import dataclass

VALID_CONDITIONAL_DESIGN = 'VALID_CONDITIONAL_DESIGN'
LEGITIMATELY_INDEPENDENT = 'LEGITIMATELY_INDEPENDENT'
MISSING_CONDITIONAL_MEASUREMENT = 'MISSING_CONDITIONAL_MEASUREMENT'
UNSUPPORTED_APPLICABILITY_REPRESENTATION = 'UNSUPPORTED_APPLICABILITY_REPRESENTATION'
AR_PROVIDER_FAILURE = 'AR_PROVIDER_FAILURE'
AR_SCHEMA_FAILURE = 'AR_SCHEMA_FAILURE'
AR_VALIDATION_FAILURE = 'AR_VALIDATION_FAILURE'
UNRESOLVED = 'UNRESOLVED'

CATEGORIES = frozenset({
    VALID_CONDITIONAL_DESIGN, LEGITIMATELY_INDEPENDENT,
    MISSING_CONDITIONAL_MEASUREMENT,
    UNSUPPORTED_APPLICABILITY_REPRESENTATION, AR_PROVIDER_FAILURE,
    AR_SCHEMA_FAILURE, AR_VALIDATION_FAILURE, UNRESOLVED,
})

RECOVERY_NONE = 'NONE'
RECOVERY_TARGETED_QG = 'TARGETED_QG'
RECOVERY_AR = 'SCOPED_AR_RECOVERY'
RECOVERY_SCHEMA = 'VERIFIED_SCHEMA_RECOVERY'
RECOVERY_CONDITION = 'CONDITION_FACT_INVESTIGATION'
RECOVERY_BUSINESS = 'EXISTING_CLARIFICATION_OR_HOLD'
RECOVERY_INDEPENDENT = 'ACCEPT_INDEPENDENT_ROUTING'

_UNKNOWN_MARKERS = ('UNKNOWN', 'TIMEOUT', 'E_PROVIDER_TIMEOUT')
_SCHEMA_MARKERS = ('SCHEMA', 'VALIDATIONERROR', 'STRING_TOO_LONG', 'JSON', 'PARSE')
_UNSUPPORTED_MARKERS = ('UNSUPPORTED', 'NOT_REPRESENTABLE', 'CONDITION_FACT',
                       'AR_DERIVED_FACT', 'RD_UNKNOWN_FACT', 'RD_UNKNOWN_OBJECTIVE')
_MISSING_MARKERS = ('MISSING', 'NO FOLLOW', 'NOT AVAILABLE', 'DEPENDENCY_UNDECLARED',
                    'DOES NOT MATCH', 'MISMATCH')


@dataclass(frozen=True)
class AdaptiveEvaluation:
    category: str
    recovery_path: str
    reasoning: tuple[str, ...]
    unknown_outcome: bool = False
    accepted_proposal_id: str | None = None
    provider_failures: int = 0

    def as_dict(self) -> dict:
        return {
            'category': self.category,
            'recovery_path': self.recovery_path,
            'reasoning': list(self.reasoning),
            'unknown_outcome': self.unknown_outcome,
            'accepted_proposal_id': self.accepted_proposal_id,
            'provider_failures': self.provider_failures,
        }


def _text(value) -> str:
    return '' if value is None else str(value).upper()


def _reason_text(record: dict) -> str:
    parts = [
        record.get('reason'), record.get('outcome'),
        (record.get('provider_evidence') or {}).get('finish_reason'),
    ]
    for proposal in (record.get('parsed', {}).get('proposals') or []):
        parts.extend([proposal.get('validation'), ' '.join(proposal.get('compiler_defects') or [])])
    for abstention in (record.get('parsed', {}).get('abstentions') or []):
        parts.append(abstention.get('abstention_reason'))
    return ' '.join(_text(p) for p in parts if p)


def _has(value: str, markers: tuple[str, ...]) -> bool:
    return any(marker in value for marker in markers)


def classify_adaptive_evaluation(
    ar_record: dict,
    *,
    expects_conditional: bool,
    expected_fact_id: str = '',
    expected_follow_up_id: str = '',
) -> AdaptiveEvaluation:
    """Classify one genuine AR response into a distinct recovery decision."""
    record = ar_record or {}
    outcome = _text(record.get('outcome'))
    reason = _reason_text(record)
    parsed = record.get('parsed') or {}
    proposals = parsed.get('proposals') or []
    abstentions = parsed.get('abstentions') or []
    accepted = []

    for proposal in proposals:
        if proposal.get('validation') != 'ACCEPTED' or proposal.get('compiler_defects'):
            continue
        related = [str(v) for v in proposal.get('related_questions') or []]
        conditions = [str(c.get('fact')) for c in proposal.get('cause_conditions') or []]
        matches_follow = not expected_follow_up_id or expected_follow_up_id in related
        matches_fact = not expected_fact_id or expected_fact_id in conditions
        if matches_follow and matches_fact:
            accepted.append(proposal)

    if outcome and outcome != 'COMPLETE':
        if _has(reason, _UNKNOWN_MARKERS):
            return AdaptiveEvaluation(
                AR_PROVIDER_FAILURE, RECOVERY_AR,
                ('AR outcome is not complete and may be unknown; no recovery question is generated.',),
                unknown_outcome=True, provider_failures=1)
        if _has(reason, _SCHEMA_MARKERS):
            return AdaptiveEvaluation(
                AR_SCHEMA_FAILURE, RECOVERY_SCHEMA,
                ('AR response could not be parsed against the verified schema.',),
                provider_failures=1)
        return AdaptiveEvaluation(
            AR_PROVIDER_FAILURE, RECOVERY_AR,
            ('AR provider did not complete a validated design evaluation.',),
            provider_failures=1)

    if accepted:
        return AdaptiveEvaluation(
            VALID_CONDITIONAL_DESIGN, RECOVERY_NONE,
            ('AR produced a validator-accepted conditional design for the expected follow-up.',),
            accepted_proposal_id=str(accepted[0].get('candidate_id') or ''))

    independent_only = bool(abstentions) and all(
        _text(a.get('abstention_code')) == 'INDEPENDENT_QUESTION' for a in abstentions)
    if independent_only and not expects_conditional:
        return AdaptiveEvaluation(
            LEGITIMATELY_INDEPENDENT, RECOVERY_INDEPENDENT,
            ('All substantive questions were classified independent by AR and the plan '
             'did not require a conditional measurement.',))

    if _has(reason, _UNSUPPORTED_MARKERS):
        return AdaptiveEvaluation(
            UNSUPPORTED_APPLICABILITY_REPRESENTATION, RECOVERY_CONDITION,
            ('AR identified a relationship that the executable fact/condition contract '
             'cannot represent.',))

    if expects_conditional and (_has(reason, _MISSING_MARKERS)
                                or not proposals or independent_only):
        return AdaptiveEvaluation(
            MISSING_CONDITIONAL_MEASUREMENT, RECOVERY_TARGETED_QG,
            ('The approved plan requires a conditional measurement, but the confirmed '
             'pool does not contain a scientifically usable follow-up for AR to adopt.',))

    if proposals and not accepted:
        return AdaptiveEvaluation(
            AR_VALIDATION_FAILURE, RECOVERY_AR,
            ('AR proposals were received but deterministic validation did not accept '
             'a design for the expected follow-up.',))

    return AdaptiveEvaluation(
        UNRESOLVED, RECOVERY_BUSINESS,
        ('AR outcome does not establish independence, a valid conditional design or a '
         'specific automatic recovery path.',),
        unknown_outcome=False)


__all__ = [
    'AR_PROVIDER_FAILURE', 'AR_SCHEMA_FAILURE', 'AR_VALIDATION_FAILURE',
    'CATEGORIES', 'LEGITIMATELY_INDEPENDENT', 'MISSING_CONDITIONAL_MEASUREMENT',
    'RECOVERY_AR', 'RECOVERY_BUSINESS', 'RECOVERY_CONDITION', 'RECOVERY_INDEPENDENT',
    'RECOVERY_NONE', 'RECOVERY_SCHEMA', 'RECOVERY_TARGETED_QG', 'UNRESOLVED',
    'UNSUPPORTED_APPLICABILITY_REPRESENTATION', 'VALID_CONDITIONAL_DESIGN',
    'AdaptiveEvaluation', 'classify_adaptive_evaluation',
]
