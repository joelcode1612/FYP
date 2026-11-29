"""One active selected question per additional research objective (DD-186).

Why this module exists
----------------------
``public.m2_qg_candidates`` records what a governed pass *generated*. A review
records what a reviewer *thought* of it. Neither records which question is
actually in scope, and the cardinality instruction requires at most one active
selected question per additional objective. Three separate facts, three separate
records; this module owns the third.

Why the selection is not a candidate column
-------------------------------------------
``public.m2_qg_candidates`` is append-only (trigger
``m2_qg_candidates_append_only``). A flag on it would have to be UPDATEd when a
question is replaced, and the trigger refuses that. So the selection is its own
append-only log, ``public.m2_qg_active_question``, and a replacement is a new row
that names the row it supersedes.

What "active" means, precisely
------------------------------
A selection is live when no other selection supersedes it. That is the whole
definition, and it is derived rather than stored, so it cannot drift from the
chain. The database enforces the invariant twice over — a UNIQUE index on
``supersedes`` (one successor per selection, so the chain cannot fork) and a
BEFORE INSERT trigger holding a transaction-scoped advisory lock on
``(assessment_id, objective_id)`` that refuses a second live row. The lock is
what makes it hold under concurrency: two sessions inserting at once are
serialised, and the loser reads the winner's committed row.

Why selection is not review
---------------------------
``APPROVE_FOR_REVIEW`` means a reviewer judged the question fit to be reviewed. It
does not mean the entrepreneur chose it, and several candidates for one objective
can carry it at the same time — which is the state this database was in before
this module existed. So this module never derives a selection from a review. A
selection is an explicit entrepreneur act, recorded by ``select()``, and a
candidate must be ``VALIDATED`` before it can be selected at all.

Scope
-----
Only ``objective_kind = 'ADDITIONAL_ASSESSMENT_OBJECTIVE'``, and the database
enforces it on the *identity*: ``objective_id`` must match
``proposal:<uuid>``. The fixed objectives O1..O6 are excluded structurally, not by
convention, because they may legitimately require several fixed questionnaire
items.
"""
from __future__ import annotations

import re
from uuid import UUID

from sqlalchemy import text

from sitewise.project1.contracts import WorkflowHeld

#: Bumped when a field changes meaning, so a client can refuse a shape it does
#: not understand.
CONTRACT = 'qg-active-question/1'

ADDITIONAL_KIND = 'ADDITIONAL_ASSESSMENT_OBJECTIVE'

#: The additional-objective identity space. A fixed registry code cannot match it,
#: which is why the cap can never apply to O1..O6 by accident.
_ADDITIONAL_IDENTITY = re.compile(
    r'^proposal:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

#: Refusal codes. Stable strings, because the frontend disables a control on them.
ALREADY_SELECTED = 'QG_OBJECTIVE_ALREADY_HAS_ACTIVE_QUESTION'
NOT_ADDITIONAL = 'QG_ACTIVE_QUESTION_REQUIRES_ADDITIONAL_OBJECTIVE'
CANDIDATE_MISMATCH = 'QG_ACTIVE_QUESTION_CANDIDATE_MISMATCH'
CANDIDATE_NOT_SELECTABLE = 'QG_ACTIVE_QUESTION_CANDIDATE_NOT_VALIDATED'
OWNER_REQUIRED = 'QG_ACTIVE_QUESTION_OWNER_REQUIRED'

#: The only candidate state that may be selected. ``ABSTAINED`` is a recorded
#: finding that no question exists, and a non-terminal state has not been judged.
SELECTABLE_STATE = 'VALIDATED'

#: Generation eligibility reasons for one objective. Closed set, mirroring the
#: shape ``bdj-objective-generation/2`` already uses so the frontend can share a
#: switch.
REASONS = ('AVAILABLE', 'ACTIVE_QUESTION_EXISTS', 'NOT_ADDITIONAL')


def is_additional(objective_id) -> bool:
    """Whether ``objective_id`` is in the additional-objective identity space."""
    return bool(_ADDITIONAL_IDENTITY.match(str(objective_id or '')))


def _bind(conn, actor_id) -> None:
    """Bind the owner GUC so RLS applies.

    ``is_local=true``: a session-scoped ``set_config`` inside a transaction that
    COMMITS survives the connection returning to the pool, and the next checkout
    would inherit the previous actor (DD-R20-1).
    """
    if actor_id is None:
        raise WorkflowHeld(OWNER_REQUIRED)
    conn.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                 {'actor': str(actor_id)})


#: Public name for the RLS bind. A caller outside this module must bind the owner
#: before any read: without it RLS returns zero rows, and "no active question"
#: then looks like a fact when it is only a missing setting.
bind_actor = _bind


_SELECT_COLUMNS = """
    selection_id::text        AS selection_id,
    assessment_id::text       AS assessment_id,
    objective_id,
    objective_kind,
    objective_decision_id::text AS objective_decision_id,
    candidate_id::text        AS candidate_id,
    owner_user_id::text       AS owner_user_id,
    confirmation_id::text     AS confirmation_id,
    assessment_revision,
    context_id::text          AS context_id,
    context_packet_hash,
    source_fingerprint,
    selected_by::text         AS selected_by,
    rationale,
    supersedes::text          AS supersedes,
    to_char(recorded_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') AS recorded_at
"""


def live(conn, *, assessment_id, objective_id) -> dict | None:
    """The live selection for one objective, or ``None``.

    Reads the ``m2_qg_active_question_current`` view, which derives liveness from
    the supersede chain rather than trusting a stored flag.
    """
    row = conn.execute(text(f"""
        SELECT {_SELECT_COLUMNS}
          FROM public.m2_qg_active_question_current
         WHERE assessment_id = :assessment_id
           AND objective_id  = :objective_id
    """), {'assessment_id': str(assessment_id),
           'objective_id': str(objective_id)}).mappings().first()
    return dict(row) if row else None


def eligibility(conn, *, assessment_id, objective_id) -> dict:
    """Whether a generation pass may run for one objective.

    ``ACTIVE_QUESTION_EXISTS`` is a refusal, not a spent pass: the objective keeps
    its question and a replacement is a separate, explicit act.
    """
    if not is_additional(objective_id):
        return {
            'contract': CONTRACT,
            'objective_id': str(objective_id),
            'additional': False,
            'has_active': False,
            'selection': None,
            'generation_allowed': False,
            'reason': 'NOT_ADDITIONAL',
        }

    selection = live(conn, assessment_id=assessment_id, objective_id=objective_id)
    return {
        'contract': CONTRACT,
        'objective_id': str(objective_id),
        'additional': True,
        'has_active': selection is not None,
        'selection': selection,
        'generation_allowed': selection is None,
        'reason': 'ACTIVE_QUESTION_EXISTS' if selection is not None else 'AVAILABLE',
    }


def select(conn, *, assessment_id, objective_id, candidate_id, actor_id,
           confirmation_id, assessment_revision, context_id,
           context_packet_hash, source_fingerprint, rationale,
           objective_decision_id=None, replace=False) -> dict:
    """Record one entrepreneur selection, replacing the live one when asked.

    The caller must already have established that ``actor_id`` owns the
    assessment; this function re-checks it against the candidate row so a caller
    that forgot cannot write on someone else's behalf.

    ``replace=False`` refuses when a selection is already live. ``replace=True``
    supersedes exactly that row — the database's advisory lock makes the read and
    the insert atomic against a concurrent writer.
    """
    actor = str(actor_id or '')
    if not actor:
        raise WorkflowHeld(OWNER_REQUIRED)
    _bind(conn, actor)

    if not is_additional(objective_id):
        raise WorkflowHeld(NOT_ADDITIONAL)

    candidate = conn.execute(text("""
        SELECT candidate_id, assessment_id, objective_id, owner_user_id, candidate_state
          FROM public.m2_qg_candidates
         WHERE candidate_id = :candidate_id
    """), {'candidate_id': str(candidate_id)}).mappings().first()

    if candidate is None:
        # A foreign owner's row is indistinguishable from a missing one, which is
        # the point of the RLS binding above.
        raise WorkflowHeld(CANDIDATE_MISMATCH)
    if (str(candidate['assessment_id']) != str(assessment_id)
            or str(candidate['objective_id']) != str(objective_id)):
        raise WorkflowHeld(CANDIDATE_MISMATCH)
    if str(candidate['owner_user_id']) != actor:
        raise WorkflowHeld(OWNER_REQUIRED)
    if str(candidate['candidate_state']) != SELECTABLE_STATE:
        raise WorkflowHeld(CANDIDATE_NOT_SELECTABLE)

    current = live(conn, assessment_id=assessment_id, objective_id=objective_id)
    if current is not None and not replace:
        raise WorkflowHeld(ALREADY_SELECTED)

    supersedes = str(current['selection_id']) if current is not None else None

    row = conn.execute(text("""
        INSERT INTO public.m2_qg_active_question (
            assessment_id, objective_id, objective_kind, objective_decision_id,
            candidate_id, owner_user_id, confirmation_id, assessment_revision,
            context_id, context_packet_hash, source_fingerprint,
            selected_by, rationale, supersedes)
        VALUES (
            :assessment_id, :objective_id, :objective_kind, :objective_decision_id,
            :candidate_id, :owner_user_id, :confirmation_id, :assessment_revision,
            :context_id, :context_packet_hash, :source_fingerprint,
            :selected_by, :rationale, :supersedes)
        RETURNING selection_id
    """), {
        'assessment_id': str(assessment_id),
        'objective_id': str(objective_id),
        'objective_kind': ADDITIONAL_KIND,
        'objective_decision_id': str(objective_decision_id) if objective_decision_id else None,
        'candidate_id': str(candidate_id),
        'owner_user_id': actor,
        'confirmation_id': str(confirmation_id),
        'assessment_revision': int(assessment_revision),
        'context_id': str(context_id),
        'context_packet_hash': str(context_packet_hash),
        'source_fingerprint': str(source_fingerprint),
        'selected_by': actor,
        'rationale': str(rationale),
        'supersedes': supersedes,
    }).scalar_one()

    return {
        'contract': CONTRACT,
        'selection_id': str(row),
        'objective_id': str(objective_id),
        'candidate_id': str(candidate_id),
        'supersedes': supersedes,
        'replaced': supersedes is not None,
    }


def history(conn, *, assessment_id, objective_id) -> dict:
    """Every selection for one objective, newest first, with liveness marked.

    Historical selections are never rewritten, so this is the whole record of
    which question was in scope at which revision.
    """
    rows = conn.execute(text(f"""
        SELECT {_SELECT_COLUMNS},
               NOT EXISTS (SELECT 1 FROM public.m2_qg_active_question s
                            WHERE s.supersedes = q.selection_id) AS live
          FROM public.m2_qg_active_question q
         WHERE q.assessment_id = :assessment_id
           AND q.objective_id  = :objective_id
         ORDER BY q.recorded_at DESC, q.selection_id DESC
    """), {'assessment_id': str(assessment_id),
           'objective_id': str(objective_id)}).mappings().all()
    return {
        'contract': CONTRACT,
        'objective_id': str(objective_id),
        'selections': [dict(row) for row in rows],
        'active_count': sum(1 for row in rows if row['live']),
    }


def parse_uuid(value) -> UUID:
    """Coerce a route parameter, raising the module's own refusal rather than a 500."""
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise WorkflowHeld(CANDIDATE_MISMATCH) from None
