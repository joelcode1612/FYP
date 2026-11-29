"""The initial automatic objective generation pass, and its lifecycle ceiling.

Why this module exists
----------------------
Two owner instructions read as incompatible until the *pass* they govern is
separated:

    (a) "initial eligible automatic generation at most once"

    (b) "Do not enforce one generation pass per confirmed source. Multiple
         legitimate manual generation passes must be supported through
         independently authorized execution bindings."

(a) is about the pass the system performs **without the owner pressing
anything**. (b) is about the pass the owner **asks for**. They are different
passes with different ceilings, and nothing here constrains (b).

The mistake to avoid
--------------------
The predicate ``runs.objective_generation_state`` used to carry -- "no attempt
has ever been recorded against this exact source revision" -- was written to
satisfy (a) and violated (b): it made the first pass terminal for the whole
confirmation, so three approvals would have needed three confirmations and the
cap of three was unreachable. That predicate was removed and **must not come
back through this module**.

So the unit of the count here is the **assessment**, not the confirmation and not
the source fingerprint. One automatic pass per assessment lifecycle. A new
confirmation does not grant a new automatic pass; a changed Business Description
does not grant one either. Only a new assessment does.

Why a table and not a query
---------------------------
The question "has an automatic pass already happened?" cannot be answered from
existing rows. ``m2_bdj_objective_proposals.execution_mode`` records LIVE or
SIMULATED -- *how* the pass was transmitted, not *who initiated* it. Rebuilding
initiation from the attempt ledger would be inference presented as evidence, and
inference cannot be made atomic.

``project1_ai.m2_objective_autogeneration`` has ``assessment_id`` as PRIMARY KEY
(migration 20261128_03). At most one row per assessment can exist, so two
concurrent callers cannot both claim the pass: the second INSERT raises a unique
violation. The ceiling is a property of the row, not a check between a read and
a write.

The claim is not released on failure
------------------------------------
:func:`claim` takes the pass **before** the provider is called and does not give
it back if the call fails. "At most once" is a ceiling, and an automatic pass
that retried itself after every failure would be a crash loop spending money on
each restart. A failed automatic pass records ``FAILED`` and stays spent; the
owner still has the Generate control, which this module never touches.

This module does not gate the Generate control
----------------------------------------------
:func:`manual_generation_permitted` exists so the guarantee is stated in code
rather than in a comment: manual generation is permitted unconditionally, and a
claimed automatic pass is not a reason to withhold it. Manual eligibility is
computed elsewhere, from capacity and decisions only.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.principal import restricted_scope

#: ``/1`` is the first contract: a claim, its outcome, and a read that reports
#: whether the single automatic pass is still owed.
CONTRACT = 'bdj-objective-autogeneration/1'

#: The three states a claim can hold. All three consume the automatic pass --
#: that is the point of recording ``FAILED`` rather than deleting the row.
CLAIMED = 'CLAIMED'
DISPATCHED = 'DISPATCHED'
FAILED = 'FAILED'
OUTCOMES = (CLAIMED, DISPATCHED, FAILED)

#: Why the automatic pass will not fire now, when it will not.
ALREADY_CLAIMED = 'ALREADY_CLAIMED'
NOT_AUTHORIZED = 'NOT_AUTHORIZED'
LEDGER_UNAVAILABLE = 'LEDGER_UNAVAILABLE'

_COLUMNS = ('assessment_id, owner_user_id, confirmation_id, assessment_revision, '
            'source_fingerprint, outcome, withhold_reason, proposal_count, '
            'claimed_at')


def _read(session, actor_id: UUID, assessment_id) -> dict | None:
    row = session.execute(text(
        f'SELECT {_COLUMNS} FROM project1_ai.m2_objective_autogeneration'
        ' WHERE assessment_id = :assessment'), {
            'assessment': str(assessment_id)}).mappings().one_or_none()
    return dict(row) if row is not None else None


def initial_automatic_state(engine, actor_id: UUID, assessment_id, *,
                            authorized: bool) -> dict:
    """Whether the single automatic pass is still owed, and whether it may fire.

    ``authorized`` is passed in rather than derived: consent and authorisation
    are established by the caller that already holds the packet, and deriving
    them a second time here would let the two disagree.

    Fails closed. An unreadable claim table reports ``may_dispatch: False`` with
    ``LEDGER_UNAVAILABLE``, because "I cannot tell whether the pass was already
    taken" is not evidence that it was not.
    """
    def answer(owed: bool, *, state: str, row: dict | None = None,
               withheld: str | None = None) -> dict:
        return {
            'contract': CONTRACT,
            'owed': owed,
            'state': state,
            'authorized': bool(authorized),
            'may_dispatch': bool(owed and authorized and state == 'OWED'),
            'withheld_reason': withheld,
            'claimed_at': (row or {}).get('claimed_at'),
            'claimed_revision': (row or {}).get('assessment_revision'),
            'outcome': (row or {}).get('outcome'),
        }

    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            row = _read(session, actor_id, assessment_id)
            session.rollback()
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        return answer(False, state='UNAVAILABLE', withheld=LEDGER_UNAVAILABLE)

    if row is not None:
        return answer(False, state='CLAIMED', row=row, withheld=ALREADY_CLAIMED)
    if not authorized:
        return answer(True, state='OWED', withheld=NOT_AUTHORIZED)
    return answer(True, state='OWED')


def claim(engine, actor_id: UUID, assessment_id, *, confirmation_id,
          revision: int, source_fingerprint: str) -> dict:
    """Take the single automatic pass, or report that it was already taken.

    Returns ``{'claimed': bool, 'row': dict | None}``. ``claimed`` is True only
    for the caller that inserted the row; every later caller -- concurrent or
    not -- gets False and the existing row.

    The insert is the arbitration point. ``ON CONFLICT DO NOTHING`` against a
    primary key on ``assessment_id`` means the database decides the winner, so
    no application-level check can be raced.
    """
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise WorkflowHeld('AUTOGENERATION_REVISION_INVALID')
    if not isinstance(source_fingerprint, str) or not source_fingerprint:
        raise WorkflowHeld('AUTOGENERATION_FINGERPRINT_INVALID')

    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            inserted = session.execute(text(
                'INSERT INTO project1_ai.m2_objective_autogeneration'
                ' (assessment_id, owner_user_id, confirmation_id,'
                '  assessment_revision, source_fingerprint, outcome)'
                ' VALUES (:assessment, :actor, :confirmation, :revision,'
                '         :source, :outcome)'
                ' ON CONFLICT (assessment_id) DO NOTHING RETURNING assessment_id'), {
                    'assessment': str(assessment_id),
                    'actor': str(actor_id),
                    'confirmation': str(confirmation_id),
                    'revision': revision,
                    'source': source_fingerprint,
                    'outcome': CLAIMED}).one_or_none()
            row = _read(session, actor_id, assessment_id)
            session.commit()
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('AUTOGENERATION_STORAGE_UNAVAILABLE') from None

    return {'claimed': inserted is not None, 'row': row}


def record_outcome(engine, actor_id: UUID, assessment_id, *, outcome: str,
                   withhold_reason: str | None = None,
                   proposal_count: int | None = None) -> dict | None:
    """Record how the claimed pass ended. Never releases the claim.

    Only the row already claimed for this assessment can be updated, so this
    cannot create a claim that :func:`claim` did not take.
    """
    if outcome not in OUTCOMES:
        raise WorkflowHeld('AUTOGENERATION_OUTCOME_INVALID')
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            session.execute(text(
                'UPDATE project1_ai.m2_objective_autogeneration'
                '   SET outcome = :outcome,'
                '       withhold_reason = :reason,'
                '       proposal_count = :count'
                ' WHERE assessment_id = :assessment'), {
                    'outcome': outcome, 'reason': withhold_reason,
                    'count': proposal_count,
                    'assessment': str(assessment_id)})
            row = _read(session, actor_id, assessment_id)
            session.commit()
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('AUTOGENERATION_STORAGE_UNAVAILABLE') from None
    return row


def manual_generation_permitted(engine, actor_id: UUID, assessment_id) -> bool:
    """Always True. Stated as a function so the guarantee is executable.

    The owner's instruction is that the initial automatic pass must not prevent
    a later manual pass. This module therefore has no opinion on manual
    eligibility -- but a reader should not have to infer that from the absence of
    a call site, so the assertion is available to a test.
    """
    return True
