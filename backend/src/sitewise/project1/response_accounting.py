"""Deterministic accounting of the answers a substantive denominator excludes.

The measurement engine decides ``V``: substantive answers only. Everything else
— "not sure", "none of these", refusals — is real recorded data that the engine
correctly keeps out of the share base, but a reader who is shown only the
substantive distribution cannot tell a considered "I would take the set on its
own" from a shrug. This module decomposes the remainder; it never redefines it.

Three rules make that safe:

*   The per-code counts are only ever *subtracted from* an authoritative total.
    ``V`` and ``A`` come from the frozen snapshot, and the decomposition is
    refused unless it reproduces both exactly.
*   A code is classified by an explicit table, never by inference from the
    distribution. An unknown code is reported as ``OTHER_NON_SUBSTANTIVE``
    rather than being guessed into a preference.
*   Single-select and multi-select are counted differently because they *are*
    different: a single answer names one option, so its substantive counts
    partition ``V``; a multi-select answer may name several, so they do not.

Nothing here writes, recalculates a percentage, or changes a stored answer.
"""
from __future__ import annotations

from sqlalchemy import text

from sitewise.project1.contracts import WorkflowHeld

#: Meaning of each non-substantive code, stated once.
#:
#: ``NON_PURCHASE_PREFERENCE`` is the case that motivated this module: the
#: respondent gave a considered answer ("none — I would choose the set on its
#: own"), it simply does not name a category, so it cannot join a category
#: share. That is not the same fact as not knowing, and a reader is entitled to
#: see which is which.
CLASSIFICATION = {
    'NONE_SET_ONLY': 'NON_PURCHASE_PREFERENCE',
    'NONE_REQUIRED': 'NON_PURCHASE_PREFERENCE',
    'NONE_OF_THESE': 'NON_PURCHASE_PREFERENCE',
    'NO_ADDITIONAL': 'NON_PURCHASE_PREFERENCE',
    'NOT_SURE': 'UNCERTAINTY',
    'UNSURE': 'UNCERTAINTY',
    'CANNOT_JUDGE': 'UNCERTAINTY',
    'DONT_KNOW': 'UNCERTAINTY',
    'NOT_CERTAIN': 'UNCERTAINTY',
    'PREFER_NOT_TO_SAY': 'REFUSAL',
    'PREFER_NOT_TO_ANSWER': 'REFUSAL',
    'REFUSED': 'REFUSAL',
    'DECLINED': 'REFUSAL',
}

#: Codes whose meaning is a stated position rather than a missing answer.
POSITIONAL = ('NON_PURCHASE_PREFERENCE',)


def classify(code: str) -> str:
    return CLASSIFICATION.get(str(code).upper(), 'OTHER_NON_SUBSTANTIVE')


def _labels(question: dict) -> dict:
    options = (question.get('validation') or {}).get('options') or []
    return {str(o['code']): str(o.get('label') or o['code']) for o in options
            if isinstance(o, dict) and o.get('code')}


def _respondent_codes(connection, *, campaign_id, slot_id: str) -> list[tuple[str, str]]:
    """``(session_id, code)`` pairs from each session's latest revision.

    A multi-select answer is stored as a JSON array, so it is expanded into one
    pair per selected code. Counting the pairs per code then gives the number of
    respondents who selected it — which is the only quantity a multi-select
    share may be computed from.
    """
    rows = connection.execute(text("""
        WITH latest AS (
          SELECT r.session_id, r.value_json
          FROM cq_answer_revisions r
          JOIN cq_sessions s ON s.id = r.session_id
          WHERE s.campaign_id = :c AND r.slot_id = :q
            AND r.revision = (SELECT max(x.revision) FROM cq_answer_revisions x
                              WHERE x.session_id = r.session_id AND x.slot_id = r.slot_id)
        )
        SELECT DISTINCT latest.session_id::text AS session_id, code
        FROM latest
        CROSS JOIN LATERAL (
          SELECT jsonb_array_elements_text(latest.value_json) AS code
          WHERE jsonb_typeof(latest.value_json) = 'array'
          UNION ALL
          SELECT latest.value_json #>> '{}' AS code
          WHERE jsonb_typeof(latest.value_json) <> 'array'
        ) AS exploded
        WHERE code IS NOT NULL AND code <> ''"""),
        {'c': campaign_id, 'q': slot_id}).all()
    return [(str(sid), str(code)) for sid, code in rows]


def build_accounting(connection, *, campaign_id, slot_id: str, question: dict,
                     snapshot: dict) -> dict:
    """Decompose ``A - V`` into per-code counts, refusing anything that does not fit."""
    validation = question.get('validation') or {}
    codes = [str(c) for c in (validation.get('codes') or [])]
    substantive = [str(c) for c in (validation.get('substantive_codes') or [])]
    exclusive = [str(c) for c in (validation.get('exclusive_codes') or [])]
    if not codes or not substantive:
        raise WorkflowHeld('EXPLANATION_ACCOUNTING_DEFINITION_INCOMPLETE')

    answered = int(snapshot.get('a') or 0)
    base = int(snapshot.get('v') or 0)
    if not 0 <= base <= answered:
        raise WorkflowHeld('EXPLANATION_ACCOUNTING_COUNTS_INVALID')
    remainder = answered - base

    pairs = _respondent_codes(connection, campaign_id=campaign_id, slot_id=slot_id)
    per_code: dict[str, set[str]] = {}
    for session_id, code in pairs:
        per_code.setdefault(code, set()).add(session_id)
    all_sessions = {sid for sid, _ in pairs}
    substantive_sessions = {sid for sid, code in pairs if code in substantive}

    # Reconciliation, not estimation: the decomposition must reproduce the
    # engine's own substantive total and its own remainder. A different cohort,
    # a later answer revision or a mis-scoped slot fails here rather than
    # silently producing a plausible-looking breakdown.
    if len(substantive_sessions) != base:
        raise WorkflowHeld('EXPLANATION_ACCOUNTING_SUBSTANTIVE_MISMATCH')
    if len(all_sessions) - len(substantive_sessions) != remainder:
        raise WorkflowHeld('EXPLANATION_ACCOUNTING_REMAINDER_MISMATCH')

    labels = _labels(question)
    excluded = [{
        'code': code,
        'label': labels.get(code, code),
        'count': len(per_code.get(code, ())),
        'classification': classify(code),
    } for code in codes if code not in substantive and per_code.get(code)]
    if sum(item['count'] for item in excluded) != remainder:
        raise WorkflowHeld('EXPLANATION_ACCOUNTING_REMAINDER_MISMATCH')

    response_kind = str(validation.get('type') or '')
    selection = 'MULTI_SELECT' if 'multi' in response_kind.lower() else 'SINGLE_SELECT'
    selection_total = sum(len(per_code.get(code, ())) for code in substantive)
    if selection == 'SINGLE_SELECT' and selection_total != base:
        raise WorkflowHeld('EXPLANATION_ACCOUNTING_SUBSTANTIVE_MISMATCH')

    return {
        'answered': answered,
        'substantive': base,
        'excluded_total': remainder,
        'excluded': excluded,
        'selection': selection,
        'selection_total': selection_total,
        # A single-select answer names one option, so the substantive counts
        # partition V. A multi-select answer may name several, so they do not;
        # asserting otherwise is the arithmetic error this flag exists to stop.
        'counts_sum_to_substantive': selection == 'SINGLE_SELECT',
        'exclusive_codes': [c for c in exclusive if c in substantive],
        'has_positional_exclusion': any(
            item['classification'] in POSITIONAL for item in excluded),
        'has_uncertainty_exclusion': any(
            item['classification'] == 'UNCERTAINTY' for item in excluded),
    }
