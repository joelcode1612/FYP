"""One unresolved question candidate per additional research objective (DD-186).

Why this is separate from the selection cap
-------------------------------------------
``qg_active_question`` owns "at most one *selected* question". This module owns
"at most one *unresolved* candidate". They guard different acts and fail at
different moments:

``qg_candidate_cardinality``
    Refuses a second generation pass while a question is still waiting for the
    owner's decision. Without it, an objective can accumulate several
    ``APPROVE_FOR_REVIEW`` candidates that nobody chose between — the state this
    database was in before ``qg_active_question`` existed.
``qg_active_question``
    Refuses a second selection. A candidate can be generated, reviewed and left
    unselected; only this cap stops two of them being live at once.

Neither implies the other, so both are enforced.

What "unresolved" means, and why it is not "pending review"
----------------------------------------------------------
The owner's rule is "maximum one unresolved question candidate per additional
objective", and the reconciliation clause says two candidates from different
runs are not a violation "unless both remain unresolved **and applicable**".
So the predicate is two-dimensional:

*unresolved*
    No decision has been recorded. ``VALIDATED`` counts: it means the candidate
    passed the structural, semantic and provenance checks, not that anyone
    accepted it. ``APPROVED``, ``REJECTED``, ``ABSTAINED``, ``INVALID`` and
    ``SUPERSEDED`` are decisions, and each one frees the objective for another
    attempt — which is exactly how the five-attempt budget is meant to be spent
    ("if the generated question is rejected, another generation may be
    requested, provided fewer than five attempts remain").

*applicable*
    Written against the confirmation and revision the caller is acting on. A
    candidate left unresolved at an older revision is a real historical record,
    but it no longer blocks generation at the current revision — blocking on it
    would deadlock an objective behind a question nobody can now decide.

Scope
-----
Additional objectives only, decided by identity (``proposal:<uuid>``) rather
than by a caller's flag, so a fixed registry code can never be capped by
accident. O1 legitimately holds seven unresolved candidates at one revision and
the registry requires them.

The database enforces the same rule independently, through the partial unique
index ``m2_qg_candidates_one_unresolved_additional``. This module exists so a
caller receives a 409 that names the reason instead of an IntegrityError that
reads as a server fault; the index exists so no code path — route, service or
script — can skip the rule.
"""
from __future__ import annotations

import re

from sqlalchemy import bindparam, text

from sitewise.project1.contracts import WorkflowHeld

#: Bumped when a field changes meaning, so a client can refuse a shape it does
#: not understand.
CONTRACT = 'qg-candidate-cardinality/1'

#: States in which no decision has been recorded. Kept as an explicit tuple
#: rather than "everything not in RESOLVED" so a future state added to the
#: column's CHECK constraint has to be classified deliberately instead of
#: silently inheriting one side of the rule.
UNRESOLVED_STATES = ('GENERATED', 'STRUCTURALLY_VALID', 'VALIDATED', 'UNDER_REVIEW')

#: States that are a decision. Listed for documentation and for the tests that
#: assert the two sets partition the column's vocabulary.
RESOLVED_STATES = ('APPROVED', 'REJECTED', 'ABSTAINED', 'INVALID', 'SUPERSEDED')

#: Refusal code. Prefixed ``QG_OBJECTIVE_`` because the cap belongs to the
#: objective; every route already maps that prefix to 409.
PENDING_EXISTS = 'QG_OBJECTIVE_PENDING_QUESTION_EXISTS'

#: The additional-objective identity space, identical to the one
#: ``qg_active_question`` uses. A fixed registry code cannot match it.
_ADDITIONAL_IDENTITY = re.compile(
    r'^proposal:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

#: The SQL predicate the partial unique index uses, restated so a reader can see
#: the two agree. ``LIKE`` rather than a regex because the index must be
#: immutable.
ADDITIONAL_SQL_PREDICATE = "objective_id LIKE 'proposal:%'"


def is_additional(objective_id) -> bool:
    """Whether ``objective_id`` is in the additional-objective identity space."""
    return bool(_ADDITIONAL_IDENTITY.match(str(objective_id or '')))


def unresolved(conn, *, assessment_id, objective_id,
               confirmation_id=None, assessment_revision=None) -> dict:
    """The unresolved, applicable candidates for one objective, oldest first.

    The caller must bind the owner on ``conn`` first: ``m2_qg_candidates`` is
    RLS-scoped, and an unbound read returns zero rows — which would report
    "nothing pending" for an objective that has one. A false pass on the single
    check this function exists for is worse than no check.
    """
    rows = conn.execute(text("""
        SELECT candidate_id::text        AS candidate_id,
               candidate_state,
               assessment_revision,
               confirmation_id::text     AS confirmation_id,
               to_char(created_at AT TIME ZONE 'UTC',
                       'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') AS created_at
          FROM public.m2_qg_candidates
         WHERE assessment_id = :assessment_id
           AND objective_id  = :objective_id
           AND candidate_state IN :states
           AND (CAST(:confirmation AS uuid) IS NULL
                OR confirmation_id = CAST(:confirmation AS uuid))
           AND (CAST(:revision AS integer) IS NULL
                OR assessment_revision = CAST(:revision AS integer))
         ORDER BY created_at ASC, candidate_id ASC
    """).bindparams(bindparam('states', expanding=True)), {
        'assessment_id': str(assessment_id),
        'objective_id': str(objective_id),
        'states': list(UNRESOLVED_STATES),
        'confirmation': str(confirmation_id) if confirmation_id else None,
        'revision': int(assessment_revision) if assessment_revision is not None else None,
    }).mappings().all()

    candidates = [dict(row) for row in rows]
    return {
        'contract': CONTRACT,
        'objective_id': str(objective_id),
        'additional': is_additional(objective_id),
        'unresolved': candidates,
        'unresolved_count': len(candidates),
        'generation_allowed': not candidates,
    }


def refusal(conn, *, assessment_id, objective_id,
            confirmation_id=None, assessment_revision=None) -> dict | None:
    """The 409 detail to raise, or ``None`` when generation may proceed.

    ``None`` is also the answer for a fixed objective, and deliberately so: the
    cap belongs to the additional-objective identity space, so asking about O1
    would answer a question the policy does not ask.
    """
    if not is_additional(objective_id):
        return None
    state = unresolved(conn, assessment_id=assessment_id,
                       objective_id=objective_id,
                       confirmation_id=confirmation_id,
                       assessment_revision=assessment_revision)
    if state['generation_allowed']:
        return None
    first = state['unresolved'][0]
    return {
        'code': PENDING_EXISTS,
        'message': ('This research objective already has a question awaiting '
                    'review. Review it before generating another.'),
        'check_id': 'CP-M2-REV-GEN-23',
        'objective_id': state['objective_id'],
        'unresolved_count': state['unresolved_count'],
        'candidate_id': first['candidate_id'],
        'candidate_state': first['candidate_state'],
        'assessment_revision': first['assessment_revision'],
    }


def require_available(conn, *, assessment_id, objective_id,
                      confirmation_id=None, assessment_revision=None) -> None:
    """Raise the refusal code instead of returning it, for non-route callers."""
    detail = refusal(conn, assessment_id=assessment_id,
                     objective_id=objective_id,
                     confirmation_id=confirmation_id,
                     assessment_revision=assessment_revision)
    if detail is not None:
        raise WorkflowHeld(detail['code'])


__all__ = ['CONTRACT', 'UNRESOLVED_STATES', 'RESOLVED_STATES', 'PENDING_EXISTS',
           'ADDITIONAL_SQL_PREDICATE', 'is_additional', 'unresolved', 'refusal',
           'require_available']
