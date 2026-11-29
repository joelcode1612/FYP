"""Durable application outcome for one QG dispatch.

``project1_ai.attempt_receipts`` answers "did the provider reply". It never
answered "did the application accept the reply", so a 409 after HTTP 200 left no
record of which gate refused the answer — only a log line that rotates away. The
observed consequence on 2026-11-29 was nine spent attempts producing nothing, of
which only two could be attributed after the fact.

Why the outcome lives in its own table
--------------------------------------
The first design updated the receipt row in place. That is impossible, and the
reason is governance rather than oversight: ``project1_ai.immutable_history``
raises ``Workflow history is append-only`` on any UPDATE or DELETE, and a
receipt is written by the ledger at dispatch time, before the application has
validated the answer. So the outcome can neither be patched onto the row nor
supplied at INSERT. ``project1_ai.qg_dispatch_outcomes`` (migration
``20261129_01_qg_dispatch_outcome.sql``) is the companion: same immutability,
one INSERT per dispatch, written once by the application.

This module is forgiving in one direction only: if the table is absent it
degrades to a structured log line, because refusing a request *because the
diagnostic could not be stored* would replace a real refusal with an unrelated
one. It never invents an outcome it did not observe, never updates a row, and
never backfills history.
"""
from __future__ import annotations

import logging

from sqlalchemy import text

logger = logging.getLogger('sitewise')

TABLE = 'qg_dispatch_outcomes'

#: The columns ``20261129_01_qg_dispatch_outcome.sql`` creates. Their presence is
#: the only reliable statement that the deployment adopted the companion table;
#: a feature flag cannot be trusted because the INSERT is what needs them.
OUTCOME_COLUMNS = ('outcome_id', 'run_id', 'attempt_no', 'outcome', 'refusal_code',
                   'refusal_recoverable', 'dispatch_no', 'prompt_version',
                   'prompt_fingerprint', 'model_identity', 'owner_user_id',
                   'created_at')

#: Written into a read model for a dispatch that predates the table. Not a
#: refusal code and never stored: it is the honest answer for evidence that no
#: longer exists, and it must not be confused with "no refusal happened".
REFUSAL_REASON_UNAVAILABLE = 'REFUSAL_REASON_UNAVAILABLE'

VALIDATED = 'VALIDATED'
ABSTENTION = 'ABSTENTION'
REFUSED = 'REFUSED'
PERSIST_FAILED = 'PERSIST_FAILED'
OUTCOMES = (VALIDATED, ABSTENTION, REFUSED, PERSIST_FAILED)


def outcome_columns_adopted(engine) -> bool:
    """True when the companion table exists. Probe, never assume."""
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT column_name
                  FROM information_schema.columns
                 WHERE table_schema = 'project1_ai'
                   AND table_name   = :t
                   AND column_name  = ANY(:names)
            """), {'t': TABLE, 'names': list(OUTCOME_COLUMNS)}).scalars().all()
    except Exception:  # noqa: BLE001 - a probe must never fail the request
        return False
    return len(set(rows)) == len(OUTCOME_COLUMNS)


def record(engine, *, run_id, attempt_no, outcome, refusal_code=None,
           prompt_version=None, prompt_fingerprint=None, model_identity=None,
           dispatch_no=1, owner_user_id=None) -> bool:
    """Append the application outcome for one dispatch. True when stored.

    ``outcome`` must be one of ``OUTCOMES``. ``refusal_code`` is the
    ``WorkflowHeld`` code the application raised — never a provider status,
    which the receipt already holds in its own column. Exactly one row exists
    per ``(run_id, attempt_no)``; a second call for the same dispatch fails on
    the unique constraint rather than silently upserting, because the table is
    append-only and an upsert would be an update wearing a different name.
    """
    if outcome not in OUTCOMES:
        raise ValueError(f'unknown application outcome {outcome!r}')

    recoverable = None
    if refusal_code:
        from sitewise.project1.qg_iteration import is_recoverable

        # Frozen at write time. If the recoverable set is later widened, a
        # historical refusal must not retroactively appear retryable.
        recoverable = is_recoverable(refusal_code)

    if run_id is None or attempt_no is None:
        # A refusal that happened before the runner provisioned a run has no
        # run to attach to. Logged with the same fields rather than invented
        # under a synthetic run id, which would corrupt the ledger's join.
        logger.warning(
            'qg-dispatch-outcome run=NONE attempt=NONE outcome=%s refusal=%s '
            'recoverable=%s prompt=%s fingerprint=%s model=%s reason=NO_RECEIPT',
            outcome, refusal_code, recoverable, prompt_version,
            prompt_fingerprint, model_identity)
        return False

    if not outcome_columns_adopted(engine):
        # One line, same facts, no content. This is the pre-migration path and
        # it is deliberately as informative as the table would have been.
        logger.warning(
            'qg-dispatch-outcome run=%s attempt=%s dispatch=%s outcome=%s '
            'refusal=%s recoverable=%s prompt=%s fingerprint=%s model=%s '
            'schema=UNADOPTED',
            run_id, attempt_no, dispatch_no, outcome, refusal_code,
            recoverable, prompt_version, prompt_fingerprint, model_identity)
        return False

    if owner_user_id is None:
        # The table is RLS-scoped on owner_user_id, so a row without an owner
        # would be invisible to the very actor whose refusal it describes.
        logger.warning(
            'qg-dispatch-outcome run=%s attempt=%s not stored: owner_user_id '
            'is required for the owner-scoped RLS policy', run_id, attempt_no)
        return False

    try:
        with engine.begin() as conn:
            # The table's RLS policy is ``owner_user_id = current_setting(
            # 'project1.actor_id')`` with FORCE ROW LEVEL SECURITY, so an INSERT
            # without the actor set is refused by the WITH CHECK clause. That is
            # what happened on 2026-11-30: every refusal write raised
            # InsufficientPrivilege, was logged as a bare ``ProgrammingError``,
            # and the table stayed empty through 29 dispatches. Setting the GUC
            # transaction-locally (``true``) is the same pattern the rest of the
            # tree uses, and it cannot leak to the next borrower of a pooled
            # connection.
            conn.execute(
                text("SELECT set_config('project1.actor_id', :actor, true)"),
                {'actor': str(owner_user_id)})
            conn.execute(text("""
                INSERT INTO project1_ai.qg_dispatch_outcomes
                    (run_id, attempt_no, outcome, refusal_code, refusal_recoverable,
                     dispatch_no, prompt_version, prompt_fingerprint, model_identity,
                     owner_user_id)
                VALUES (:run_id, :attempt_no, :outcome, :refusal, :recoverable,
                        :dispatch_no, :prompt_version, :fingerprint, :model,
                        :owner)
            """), {'run_id': str(run_id), 'attempt_no': int(attempt_no),
                   'outcome': outcome, 'refusal': refusal_code,
                   'recoverable': recoverable, 'dispatch_no': dispatch_no,
                   'prompt_version': prompt_version,
                   'fingerprint': prompt_fingerprint, 'model': model_identity,
                   'owner': str(owner_user_id)})
        return True
    except Exception as exc:  # noqa: BLE001 - diagnostics must not replace a refusal
        # The type name alone is not a diagnosis: ``ProgrammingError`` covered an
        # RLS WITH CHECK violation for a whole session on 2026-11-30 and read as
        # an unrelated schema problem. The message names the actual clause.
        logger.warning(
            'qg-dispatch-outcome write failed run=%s attempt=%s outcome=%s '
            'refusal=%s reason=%s detail=%s',
            run_id, attempt_no, outcome, refusal_code, type(exc).__name__,
            ' '.join(str(exc).split())[:300])
        return False


def latest_attempt_no(engine, run_id) -> int | None:
    """The most recent ``attempt_no`` written for ``run_id``, or ``None``.

    The runner's ``last_execution`` carries the ``run_id`` but not the attempt
    number, which the ledger assigns inside ``reserve``. Rather than widen the
    provider's receipt with a field it does not own, the number is read back
    from the row the ledger just wrote. One query, only on the refusal path.
    """
    if run_id is None:
        return None
    try:
        with engine.connect() as conn:
            value = conn.execute(text("""
                SELECT max(attempt_no) FROM project1_ai.attempts
                 WHERE run_id = :run_id
            """), {'run_id': str(run_id)}).scalar()
    except Exception:  # noqa: BLE001
        return None
    return int(value) if value is not None else None


def read_outcome(engine, *, run_id, attempt_no) -> dict:
    """The stored outcome for one dispatch, or an explicit "unavailable".

    A dispatch that predates the table reports ``REFUSAL_REASON_UNAVAILABLE``
    rather than an empty success. The distinction matters: "we did not record
    why" and "nothing went wrong" are different claims, and only one of them is
    true here.
    """
    if not outcome_columns_adopted(engine):
        return {'application_outcome': REFUSAL_REASON_UNAVAILABLE,
                'refusal_code': None, 'schema_adopted': False}
    with engine.connect() as conn:
        row = conn.execute(text("""
            SELECT outcome, refusal_code, refusal_recoverable, dispatch_no,
                   prompt_version, prompt_fingerprint, model_identity, created_at
              FROM project1_ai.qg_dispatch_outcomes
             WHERE run_id = :run_id AND attempt_no = :attempt_no
        """), {'run_id': str(run_id), 'attempt_no': int(attempt_no)}).mappings().one_or_none()
    if row is None:
        return {'application_outcome': REFUSAL_REASON_UNAVAILABLE,
                'refusal_code': None, 'schema_adopted': True}
    stored = dict(row)
    stored['application_outcome'] = stored.pop('outcome')
    stored['schema_adopted'] = True
    return stored


__all__ = ['ABSTENTION', 'OUTCOMES', 'OUTCOME_COLUMNS', 'PERSIST_FAILED',
           'REFUSAL_REASON_UNAVAILABLE', 'REFUSED', 'TABLE', 'VALIDATED',
           'latest_attempt_no', 'outcome_columns_adopted', 'read_outcome',
           'record']
