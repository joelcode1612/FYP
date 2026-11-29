"""Persistent execution dispositions for the BDJ objective arm (DD-209/DD-210).

WHY THIS EXISTS
``runs.refine_with_domain`` downgrades a ``RETURNED`` receipt to
``RETURNED_NOT_PERSISTED`` whenever the attempt-bound domain count is zero.
Five different endings collapse into that one reason: recommendations that
persisted, a valid empty recommendation set, recommendations the duplicate
guard withheld, recommendations validation refused, and a governed write that
<<<<<<< Updated upstream
itself failed.

This module records which ending actually happened, per attempt, at the moment
the route knows it. The store is ``project1_ai.bdj_objective_dispositions``
(migration ``migrations/project1_ai/20261130_01_bdj_objective_dispositions.sql``),
one append-only row per ``(run_id, attempt_no)``.

FEATURE DETECTION
If the table is absent, *nothing here may break generation*. ``record()``
therefore feature-detects the table (cached per engine URL) and returns ``False``
when it is absent or the write fails. The route echoes the disposition in its
response, so a silent drop is impossible.
=======
itself failed. The owner cannot tell "the system refused a repeat" from "the
write failed", and every ending costs an attempt slot.

This module records which ending actually happened, per attempt, at the moment
the route knows it. The store is ``project1_ai.bdj_objective_dispositions``
(migration ``migrations/deferred/20261130_01_bdj_objective_dispositions.sql``,
pending owner approval), one append-only row per ``(run_id, attempt_no)``.

FEATURE DETECTION
Until the owner applies the migration the table does not exist, and *nothing
here may break generation*. ``record()`` therefore feature-detects the table
(cached per engine URL) and returns ``False`` when it is absent or the write
fails. The route echoes ``disposition_recorded`` in its response, so a silent
drop is impossible — the caller can always see that the disposition was not
recorded. A disposition write failure never fails a generation: the objective
already exists in the provider's answer, and a 503 would discard real work to
save a diagnostic.

READERS
``refine_with_domain`` (in ``runs.py``) accepts an optional disposition and
upgrades the reason a zero-row ``RETURNED`` carries, so
``/workflow/execution-status`` can say *which* of the five endings happened.
The reader is also feature-detected: on a database without the table it
returns ``None`` and the status output is byte-for-byte what it was before.
>>>>>>> Stashed changes
"""
from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from sitewise.project1.principal import restricted_scope

CONTRACT = 'bdj-objective-dispositions/1'

<<<<<<< Updated upstream
=======
#: The disposition vocabulary. Must match the CHECK constraint on
#: ``bdj_objective_dispositions.disposition`` exactly — a value the CHECK
#: refuses is a typo caught by tests against the migration, not a runtime
#: surprise.
>>>>>>> Stashed changes
PERSISTED = 'PERSISTED'
ZERO_RECOMMENDATION = 'ZERO_RECOMMENDATION'
DUPLICATE_WITHHELD = 'DUPLICATE_WITHHELD'
VALIDATION_REFUSED = 'VALIDATION_REFUSED'
PERSISTENCE_FAILED = 'PERSISTENCE_FAILED'
PRE_DISPATCH_ABORT = 'PRE_DISPATCH_ABORT'

VOCAB = frozenset({
    PERSISTED, ZERO_RECOMMENDATION, DUPLICATE_WITHHELD,
    VALIDATION_REFUSED, PERSISTENCE_FAILED, PRE_DISPATCH_ABORT,
})

#: The duplicate ``basis`` values the duplicate report already carries. Only
#: meaningful for :data:`DUPLICATE_WITHHELD` (enforced by the CHECK too).
BASIS_VALUES = frozenset({'TEXT', 'CONSTRUCT'})

_TABLE = 'bdj_objective_dispositions'

<<<<<<< Updated upstream
=======
#: engine-url → whether the table exists there. The check is one cheap
#: information_schema query, but generation is a hot path that runs it once
#: per pass; caching by URL is safe because migrations are applied out of
#: band and a restart clears the cache.
>>>>>>> Stashed changes
_present_cache: dict[str, bool] = {}


def _table_present(engine) -> bool:
<<<<<<< Updated upstream
=======
    # A substituted engine (the route tests' double) is not a database: report
    # absent rather than guessing at its shape. Anything without ``url`` cannot
    # be interrogated for the table either.
>>>>>>> Stashed changes
    url = getattr(engine, 'url', None)
    if url is None:
        return False
    url = str(url)
    cached = _present_cache.get(url)
    if cached is not None:
        return cached
    try:
        with engine.connect() as conn:
            row = conn.execute(text(
                "SELECT 1 FROM information_schema.tables "
                "WHERE table_schema='project1_ai' AND table_name=:t"),
                {'t': _TABLE}).scalar()
    except Exception:  # noqa: BLE001 - unreadable catalogue = absent here
        row = None
    present = row is not None
    _present_cache[url] = present
    return present


def forget_cache() -> None:
    """Clear the feature-detection cache (used by tests that apply/drop the table)."""
    _present_cache.clear()


def record(engine: Engine, *, actor_id: uuid.UUID | str, run_id: uuid.UUID | str,
           attempt_no: int, assessment_id: uuid.UUID | str, disposition: str,
           proposal_count: int = 0, withheld_count: int | None = None,
           duplicate_basis: str | None = None,
           validation_detail: str | None = None,
           detail: dict | None = None) -> bool:
    """Record one attempt's ending. Returns whether a row was written.

<<<<<<< Updated upstream
    ``False`` means the disposition was *not* recorded -- the table is absent or
    the write failed -- and the caller must surface that in its response. It
    never means the attempt failed: by the time this runs, the attempt already
    has its ledger receipt.
=======
    ``False`` means the disposition was *not* recorded — the table is absent
    (migration unapplied) or the write failed — and the caller must surface
    that in its response. It never means the attempt failed: by the time this
    runs, the attempt already has its ledger receipt.

    ``duplicate_basis`` is validated here as well as by the CHECK so a caller
    passing ``CONSTRUCT`` with a non-duplicate disposition is a programming
    error caught immediately, not a row that quietly lost its basis.
>>>>>>> Stashed changes
    """
    if disposition not in VOCAB:
        raise ValueError(f'unknown disposition: {disposition!r}')
    if duplicate_basis is not None:
        if duplicate_basis not in BASIS_VALUES:
            raise ValueError(f'unknown duplicate basis: {duplicate_basis!r}')
        if disposition != DUPLICATE_WITHHELD:
            raise ValueError('duplicate_basis requires DUPLICATE_WITHHELD')
    if disposition == PERSISTED and proposal_count <= 0:
        raise ValueError('PERSISTED requires proposal_count > 0')
    if not _table_present(engine):
        return False
    try:
        with engine.connect() as conn:
            restricted_scope(conn, actor_id)
            written = conn.execute(text(
                f'INSERT INTO project1_ai.{_TABLE} '
                '(run_id, attempt_no, owner_user_id, assessment_id, disposition,'
                ' proposal_count, withheld_count, duplicate_basis,'
                ' validation_detail, detail) '
                'VALUES (:run, :attempt, :actor, :assessment, :disposition,'
                ' :count, :withheld, :basis, :validation,'
                ' CAST(:detail AS jsonb))'
                ' ON CONFLICT (run_id, attempt_no) DO NOTHING RETURNING 1'),
                {'run': str(run_id), 'attempt': int(attempt_no),
                 'actor': str(actor_id), 'assessment': str(assessment_id),
                 'disposition': disposition, 'count': int(proposal_count),
                 'withheld': withheld_count, 'basis': duplicate_basis,
                 'validation': validation_detail,
                 'detail': None if detail is None else
                 json.dumps(detail, ensure_ascii=False,
                            separators=(',', ':'))}).scalar()
            conn.commit()
            return written is not None
    except Exception:  # noqa: BLE001 - a disposition never fails its attempt
        return False


<<<<<<< Updated upstream
def latest_for_assessment(engine: Engine, *, actor_id: uuid.UUID | str,
                          assessment_id: uuid.UUID | str) -> dict | None:
    """The most recent disposition recorded for this assessment, or ``None``.

    Used to explain an identical-request refusal: the owner is owed *why* the
    previous attempt produced nothing, not merely that repeating it is
    pointless. Scope is the assessment because the table carries no
    confirmation id; the caller compares the returned ``run_id`` itself when it
    needs a stricter match.
    """
    if not _table_present(engine):
        return None
    try:
        with engine.connect() as conn:
            restricted_scope(conn, actor_id)
            row = conn.execute(text(
                f'SELECT run_id, attempt_no, disposition, proposal_count,'
                ' withheld_count, duplicate_basis, validation_detail, detail,'
                ' created_at'
                f' FROM project1_ai.{_TABLE}'
                ' WHERE assessment_id=:assessment'
                ' ORDER BY created_at DESC LIMIT 1'),
                {'assessment': str(assessment_id)}).mappings().first()
    except Exception:  # noqa: BLE001 - unreadable = unrecorded
        return None
    if row is None:
        return None
    out: dict[str, Any] = {
        'contract': CONTRACT,
        'run_id': str(row['run_id']),
        'attempt_no': int(row['attempt_no']),
        'disposition': row['disposition'],
        'proposal_count': int(row['proposal_count'] or 0),
    }
    if row['withheld_count'] is not None:
        out['withheld_count'] = int(row['withheld_count'])
    if row['duplicate_basis'] is not None:
        out['duplicate_basis'] = row['duplicate_basis']
    if row['validation_detail'] is not None:
        out['validation_detail'] = row['validation_detail']
    if row['detail'] is not None:
        out['detail'] = row['detail']
    return out


def latest_for_attempt(engine: Engine, *, actor_id: uuid.UUID | str,
                       run_id: uuid.UUID | str, attempt_no: int) -> dict | None:
    """The disposition recorded for one attempt, or ``None``."""
=======
def latest_for_attempt(engine: Engine, *, actor_id: uuid.UUID | str,
                       run_id: uuid.UUID | str, attempt_no: int) -> dict | None:
    """The disposition recorded for one attempt, or ``None``.

    ``None`` covers all three honest absences: the table is not deployed, the
    row was never written, or the row belongs to another actor (RLS). A caller
    cannot distinguish them and must not pretend to.
    """
>>>>>>> Stashed changes
    if not _table_present(engine):
        return None
    try:
        with engine.connect() as conn:
            restricted_scope(conn, actor_id)
            row = conn.execute(text(
                f'SELECT disposition, proposal_count, withheld_count,'
                ' duplicate_basis, validation_detail, created_at'
                f' FROM project1_ai.{_TABLE}'
                ' WHERE run_id=:run AND attempt_no=:attempt'
                ' ORDER BY created_at DESC LIMIT 1'),
                {'run': str(run_id), 'attempt': int(attempt_no)}).mappings().first()
    except Exception:  # noqa: BLE001 - unreadable = unrecorded
        return None
    if row is None:
        return None
    out: dict[str, Any] = {
        'disposition': row['disposition'],
        'proposal_count': int(row['proposal_count'] or 0),
        'contract': CONTRACT,
    }
    if row['withheld_count'] is not None:
        out['withheld_count'] = int(row['withheld_count'])
    if row['duplicate_basis'] is not None:
        out['duplicate_basis'] = row['duplicate_basis']
    if row['validation_detail'] is not None:
        out['validation_detail'] = row['validation_detail']
    return out
