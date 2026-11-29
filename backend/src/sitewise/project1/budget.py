"""The authoritative provider-attempt budget.

Why this module exists
----------------------
The limit used to live in two unrelated places: a ``BUDGET = 6`` constant inside
a test-side campaign runner, and a ``len(previous) >= 6`` check inside the
production ledger. Neither was the other's authority, and a change to one would
have silently disagreed with the other. This module is the single place the
authorized ceiling is stated.

What it is not
--------------
* Not a flag. There is no argument, environment variable or API field that can
  raise the limit at run time; raising it is a code change a reviewer can see.
* Not a reset. ``reserve`` only ever increments ``spent`` and appends to
  ``attempts``. Existing attempt records are preserved across limit changes, so
  the ledger stays a history rather than becoming a counter that can be zeroed.
* Not a cost control by itself. The zero-cost ceiling lives in the provider
  configuration; this bounds *attempts*, and the two are independent.

Reservation order matters: the slot is consumed and fsynced to disk **before** a
transport is constructed, so a crash after the increment consumes the slot rather
than refunding it. An attempt that was never made is cheap to explain; an
unbounded loop that lost count is not.
"""
from __future__ import annotations

import contextlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

#: The Project Owner's authorized cumulative limit (directive V3.0, CP-03).
#: Historical attempts are preserved; this is a ceiling, not a reset.
AUTHORIZED_CUMULATIVE_LIMIT = 50

#: Slots the QG-explanation pilot asks the Owner for. **A request, not a grant.**
#:
#: The earlier preflight for this pilot recorded ``requested_for_this_pilot: 6``.
#: The current directive authorises **five** attempts, so the request is restated
#: here at five and the two numbers are no longer allowed to differ silently:
#: ``test_qg_explanation_pilot_budget`` pins the value and asserts it cannot exceed
#: the ledger's per-run cap or the authorized cumulative ceiling.
#:
#: It is deliberately **not** wired to ``reserve``. A request that could raise the
#: ceiling would be the workaround this module exists to prevent — the Owner
#: raising ``AUTHORIZED_CUMULATIVE_LIMIT`` is a code change a reviewer can see.
QG_EXPLANATION_PILOT_REQUEST = 5

_BACKEND = Path(__file__).resolve().parents[3]
DEFAULT_STATE_PATH = _BACKEND / 'var' / 'llm_campaign' / 'budget_state.json'


class BudgetExhausted(RuntimeError):
    """Raised before any socket is opened."""


def state_path(path: Path | str | None = None) -> Path:
    return Path(path) if path is not None else DEFAULT_STATE_PATH


def read_state(path: Path | str | None = None) -> dict:
    """Read the ledger, defaulting to the authorized limit and zero spend.

    A missing file is a fresh ledger, not an error: the first reservation creates
    it. A file whose ``limit`` disagrees with ``AUTHORIZED_CUMULATIVE_LIMIT`` is
    reported by ``status()`` rather than silently trusted, because a stale state
    file is exactly how a budget change goes unnoticed.
    """
    target = state_path(path)
    if not target.exists():
        return {'limit': AUTHORIZED_CUMULATIVE_LIMIT, 'spent': 0, 'attempts': []}
    return json.loads(target.read_text(encoding='utf-8'))


def _write_atomic(target: Path, payload: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, target)


@contextlib.contextmanager
def _exclusive(target: Path):
    """Hold an exclusive lock across the read-modify-write of the ledger.

    Why this exists
    ---------------
    ``reserve`` used to be read, increment, write. Two processes that read the
    same ``spent`` both wrote ``spent + 1``, so four calls were reserved twice
    and the ledger recorded eight attempts for four dispatches (2026-11-29,
    rows 39-42 and 43-46). The counting was not wrong; the file was never held.

    A separate ``.lock`` file is locked rather than the state file itself,
    because ``os.replace`` swaps the state file's inode and a lock on the old
    inode would no longer be the lock anyone else waits on.

    ``msvcrt.locking`` needs at least one byte in the file, so a byte is written
    before locking. Failure to lock raises rather than being ignored: an
    unlocked reservation is exactly the defect being fixed.
    """
    lock_path = target.with_suffix(target.suffix + '.lock')
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, 'a+b')
    try:
        if os.name == 'nt':  # pragma: no cover - exercised on Windows
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b'\0')
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:  # pragma: no cover - exercised on POSIX
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == 'nt':  # pragma: no cover
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def remaining(path: Path | str | None = None) -> int:
    state = read_state(path)
    return max(0, AUTHORIZED_CUMULATIVE_LIMIT - int(state.get('spent', 0)))


def reserve(path: Path | str | None = None, scenario: str = '', *,
            limit: int | None = None, request_id: str | None = None) -> int:
    """Consume one slot and persist it. Raises before any transport is built.

    ``limit`` exists only so a test can exercise the boundary without consuming
    fifty slots. It can lower the ceiling, never raise it past the authorized
    value — a caller cannot grant itself more attempts than the Owner did.

    ``request_id`` makes the reservation idempotent. Two dispatches of the same
    durable request — same call id, same prompt body — return the same slot and
    consume nothing the second time, so a re-run after a crash cannot book a
    second attempt for work already paid for. A deliberate repeat (a
    repeatability scenario) is a *different* call id and therefore a different
    ``request_id``; it consumes a slot, as it should.
    """
    ceiling = AUTHORIZED_CUMULATIVE_LIMIT if limit is None else min(
        int(limit), AUTHORIZED_CUMULATIVE_LIMIT)
    target = state_path(path)
    with _exclusive(target):
        state = read_state(path)
        spent = int(state.get('spent', 0))
        requests = state.get('requests') or {}
        if request_id and request_id in requests:
            # Already paid for. Return the slot that was booked; add nothing.
            return int(requests[request_id])
        if spent >= ceiling:
            raise BudgetExhausted(
                f'budget exhausted: {spent}/{ceiling} calls already spent; '
                'refusing to open a socket')
        spent += 1
        state['spent'] = spent
        # The authorized limit is written on every reservation so the file can never
        # claim a ceiling the code does not hold.
        state['limit'] = ceiling
        state.setdefault('attempts', []).append({
            'n': spent, 'scenario': scenario,
            'at': datetime.now(timezone.utc).isoformat()})
        if request_id:
            requests[request_id] = spent
            state['requests'] = requests
        _write_atomic(target, state)
        return spent


def status(path: Path | str | None = None) -> dict:
    """Report the budget and any disagreement between the file and the code.

    ``cost_ceiling_usd`` reports the **adopted** per-attempt ceiling, read from
    :mod:`sitewise.project1.spending`, not a literal. It used to be a hard-coded
    ``0.00``, which made this report contradict the dispatch gate: the gate
    enforces the configured ceiling (``0.50``, capped by
    ``MAX_TOKENHARBOR_COST_CEILING_USD``), while the status said zero. Two
    different numbers for one policy is how a reader ends up believing provider
    calls are free.

    Neither figure is a measurement of what was spent. The only such observation
    is the adapter's ``provider_reported_cost``, and where the provider reports
    none it stays ``None`` — never zero. ``actual_cost_observed_usd`` is therefore
    ``None`` unless every preserved attempt carries a reported cost.
    """
    from sitewise.project1.spending import describe as describe_spending

    state = read_state(path)
    spent = int(state.get('spent', 0))
    attempts = state.get('attempts') or []
    reported = [a.get('provider_reported_cost') for a in attempts
                if isinstance(a, dict) and a.get('provider_reported_cost') is not None]
    policy = describe_spending()
    return {
        'authorized_limit': AUTHORIZED_CUMULATIVE_LIMIT,
        'state_limit': state.get('limit'),
        'limit_matches_authorized': state.get('limit') == AUTHORIZED_CUMULATIVE_LIMIT,
        'spent': spent,
        'remaining': max(0, AUTHORIZED_CUMULATIVE_LIMIT - spent),
        'attempts_preserved': len(attempts),
        'cost_ceiling_usd': policy['cost_ceiling_usd'],
        'cost_ceiling_adopted': policy['cost_ceiling_adopted'],
        'cost_ceiling_source': 'provider configuration (spending.describe())',
        'max_output_tokens': policy['max_output_tokens'],
        'attempts_with_reported_cost': len(reported),
        'actual_cost_observed_usd': (sum(reported)
                                     if len(reported) == len(attempts) and attempts
                                     else None),
    }


__all__ = ['AUTHORIZED_CUMULATIVE_LIMIT', 'BudgetExhausted', 'DEFAULT_STATE_PATH',
           'QG_EXPLANATION_PILOT_REQUEST', 'read_state', 'remaining', 'reserve',
           'state_path', 'status']
