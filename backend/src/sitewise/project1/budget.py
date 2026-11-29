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

#: The Project Owner's authorized cumulative limit. Historical attempts are
#: preserved; this is a ceiling, not a reset.
#:
#: Raised 50 -> 120 by the Owner on 2026-11-29, authorising up to four further
#: routing-design calls (``CL-01…CL-04``). The 50 attempts already spent stay in
#: ``attempts`` and in ``spent``: the ledger is a history, so raising the ceiling
#: grants headroom and never refunds an attempt.
AUTHORIZED_CUMULATIVE_LIMIT = 120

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


#: What became of a reserved slot.
#:
#: A reservation is a *claim*, not an event. The four outcomes below are what a
#: slot actually became, and they are not interchangeable:
#:
#: ``COMPLETED``          the provider answered and the answer was accepted
#: ``PROVIDER_REFUSED``   the provider answered with a refusal (bad request,
#:                        content refusal, schema rejection at its end)
#: ``TRANSPORT_FAILED``   no usable answer: connection, timeout, TLS, 5xx
#: ``NOT_DISPATCHED``     the slot was consumed and no request was ever sent —
#:                        a pre-dispatch refusal, or a crash before dispatch
#:
#: A slot with **no** outcome is ``UNSETTLED``: reserved, and nobody recorded
#: what happened. That is a real state, not a missing one, and it is reported as
#: unknown rather than assumed to be a completed call or a zero cost.
OUTCOMES = ('COMPLETED', 'PROVIDER_REFUSED', 'TRANSPORT_FAILED', 'NOT_DISPATCHED')
UNSETTLED = 'UNSETTLED'


def settle(path: Path | str | None = None, *, request_id: str, outcome: str,
           run_id: str | None = None, attempt_no: int | None = None,
           usage: dict | None = None, provider_reported_cost=None,
           detail: str = '') -> dict:
    """Record what a reserved slot became. Idempotent; never rewrites history.

    Why this exists
    ---------------
    ``reserve`` recorded a slot and nothing else, so ``spent`` counted *claims*.
    A reader could not tell a slot that produced an answer from one that was
    consumed by a crash, and every downstream figure inherited that ambiguity.

    The join key
    ------------
    ``run_id`` and ``attempt_no`` are the Postgres attempt ledger's identity of
    the same call. Recording them here is what makes the two ledgers joinable:
    before this, the file ledger held a sequence number and the database held a
    (run, attempt) pair, and nothing connected them.

    Cost
    ----
    ``provider_reported_cost`` is stored exactly as reported. A provider that
    reported nothing yields ``None``, and ``None`` is never rewritten to ``0``:
    an unknown figure is not a free one. A caller that passes ``0.0`` is
    asserting the provider reported zero, which is a different claim.

    Idempotency
    -----------
    Re-settling the same slot with the same outcome returns the stored record
    and writes nothing, so a retried call after a crash is safe. A *different*
    outcome for an already-settled slot is refused: that would be rewriting what
    happened, which is exactly what this ledger exists to prevent.
    """
    if outcome not in OUTCOMES:
        raise ValueError(f'unknown outcome: {outcome!r}')
    if not request_id:
        raise ValueError('settle requires the reservation request_id')
    if provider_reported_cost is not None:
        if isinstance(provider_reported_cost, bool) or not isinstance(
                provider_reported_cost, (int, float)):
            raise ValueError('provider_reported_cost must be a number or None')
        if provider_reported_cost < 0:
            raise ValueError('provider_reported_cost cannot be negative')
    if usage is not None:
        if not isinstance(usage, dict):
            raise ValueError('usage must be a mapping or None')
        # Counts only. A non-integer count is not a measurement.
        for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
            value = usage.get(key)
            if value is not None and (isinstance(value, bool)
                                      or not isinstance(value, int)):
                raise ValueError(f'usage.{key} must be an integer or None')

    target = state_path(path)
    with _exclusive(target):
        state = read_state(path)
        requests = state.get('requests') or {}
        if request_id not in requests:
            raise KeyError(f'no reservation for {request_id!r}')
        settlements = state.get('settlements') or {}
        existing = settlements.get(request_id)
        if existing is not None:
            if existing.get('outcome') != outcome:
                raise ValueError(
                    f'{request_id!r} already settled as {existing.get("outcome")!r}; '
                    f'refusing to rewrite it as {outcome!r}')
            return existing
        record = {
            'outcome': outcome,
            'slot': int(requests[request_id]),
            'settled_at': datetime.now(timezone.utc).isoformat(),
            'run_id': run_id,
            'attempt_no': attempt_no,
            'usage': usage,
            'provider_reported_cost': provider_reported_cost,
            'detail': detail,
        }
        settlements[request_id] = record
        state['settlements'] = settlements
        _write_atomic(target, state)
        return record


def accounting(path: Path | str | None = None) -> dict:
    """Every reserved slot, classified. A reservation is not a request.

    The distinctions the Owner asked for, in the order they narrow:

    ``reserved_slots``    what ``spent`` counts — claims on the ceiling
    ``dispatched``        slots that reached the provider at all
    ``completed``         slots the provider answered and validation accepted
    ``provider_refused``  slots the provider answered with a refusal
    ``transport_failed``  slots with no usable answer
    ``not_dispatched``    slots consumed without a request being sent
    ``unsettled``         slots with no recorded outcome — unknown, not zero

    ``dispatched`` is deliberately *not* ``reserved_slots``. Equating them is the
    error this function exists to make impossible: a crash after ``reserve``
    consumes a slot and sends nothing.

    Cost is reported three ways and none of them is a guess:
    ``reported_cost_usd`` is the sum over slots that reported one, ``None`` when
    no slot did; ``cost_unknown_slots`` counts dispatched slots whose cost was
    never reported; and ``cost_complete`` is true only when every dispatched slot
    reported a cost.
    """
    state = read_state(path)
    attempts = [a for a in (state.get('attempts') or []) if isinstance(a, dict)]
    settlements = state.get('settlements') or {}
    counts = {name: 0 for name in OUTCOMES}
    unsettled = 0
    costs = []
    unknown_cost = 0
    tokens = {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}
    tokens_unknown = 0
    for attempt in attempts:
        slot = attempt.get('n')
        # A settlement is keyed by request id; a slot without one is unsettled.
        record = None
        for request_id, settlement in settlements.items():
            if settlement.get('slot') == slot:
                record = settlement
                break
        if record is None:
            unsettled += 1
            continue
        counts[record['outcome']] += 1
        if record['outcome'] in {'COMPLETED', 'PROVIDER_REFUSED',
                                 'TRANSPORT_FAILED'}:
            cost = record.get('provider_reported_cost')
            if cost is None:
                unknown_cost += 1
            else:
                costs.append(cost)
            usage = record.get('usage') or {}
            if usage.get('total_tokens') is None:
                tokens_unknown += 1
            else:
                for key in tokens:
                    value = usage.get(key)
                    if isinstance(value, int) and not isinstance(value, bool):
                        tokens[key] += value
    dispatched = counts['COMPLETED'] + counts['PROVIDER_REFUSED'] + counts['TRANSPORT_FAILED']
    return {
        'reserved_slots': int(state.get('spent', 0)),
        'attempts_recorded': len(attempts),
        'dispatched': dispatched,
        'completed': counts['COMPLETED'],
        'provider_refused': counts['PROVIDER_REFUSED'],
        'transport_failed': counts['TRANSPORT_FAILED'],
        'not_dispatched': counts['NOT_DISPATCHED'],
        'unsettled': unsettled,
        'reported_cost_usd': (sum(costs) if costs else None),
        'cost_unknown_slots': unknown_cost,
        'cost_complete': dispatched > 0 and unknown_cost == 0,
        'tokens': tokens,
        'tokens_unknown_slots': tokens_unknown,
        'settlements_recorded': len(settlements),
    }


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
        # The classification a reader needs to avoid reading `spent` as "calls
        # that happened". Nested so no existing field changes meaning.
        'accounting': accounting(path),
    }


__all__ = ['AUTHORIZED_CUMULATIVE_LIMIT', 'BudgetExhausted', 'DEFAULT_STATE_PATH',
           'OUTCOMES', 'QG_EXPLANATION_PILOT_REQUEST', 'UNSETTLED', 'accounting',
           'read_state', 'remaining', 'reserve', 'settle', 'state_path', 'status']
