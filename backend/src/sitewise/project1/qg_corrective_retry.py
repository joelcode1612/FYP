"""Bounded corrective re-dispatch, and the policy that decides how bounded.

The engine already knew how to repair a refusal: ``qg_iteration.RECOVERABLE``
maps 21 refusal codes to a targeted instruction. It was simply never reachable
from the route an entrepreneur uses, because ``qg_candidate_adapter`` dispatched
once and let any ``WorkflowHeld`` end the operation. A one-word lexical slip
therefore consumed the attempt and produced nothing.

This module supplies the missing piece as a pure function, so the loop can be
tested without a database or a provider, and so the adapter does not grow a
second, subtly different retry implementation next to ``run_with_retries``.

What it will not do
-------------------
It does not decide whether a *second dispatch is authorised*. That is the
consent contract's answer, and today the answer is no: ``QG_MAX_ATTEMPTS = 1``
means one grant covers one dispatch, and ``qg_attempt.reserve`` spends the
authorization and the grant together before the socket opens. A retry therefore
needs a second authorisation, which needs a second grant, which is a separately
authorised act — not something a loop may invent.

``dispatches_per_operation`` computes the real number from those inputs instead
of assuming 3, so the ceiling cannot drift away from the policy again.
"""
from __future__ import annotations

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.qg_iteration import is_recoverable

#: Version of the decision this module makes. A behavioural change is a new
#: version, because the number it returns is quoted in a persisted receipt.
DISPATCH_CONTRACT = 'P1-QG-DISPATCH-1.0'

#: The hard bound the operating policy proposes: one user-initiated operation
#: may use at most three provider dispatches *including* the initial one.
PROPOSED_CEILING = 3


def dispatches_per_operation(*, consent_attempts_per_grant: int,
                             grants_available: int,
                             objective_attempts_remaining: int,
                             ceiling: int = PROPOSED_CEILING) -> int:
    """How many dispatches one operation may make, given the live policy.

    Returns 1 under the current contract. That is not a placeholder: with
    ``consent_attempts_per_grant == 1`` the second dispatch has no grant to
    spend, so any larger number would either fail at ``reserve`` or — worse —
    dispatch without authorisation.

    The function is written as a minimum rather than a series of special cases
    so that raising the consent policy is the only change needed to enable
    corrective retry, and so no branch can return more than the ceiling.
    """
    if consent_attempts_per_grant < 1:
        raise WorkflowHeld('QG_CONSENT_ATTEMPTS_INVALID')
    if grants_available < 1:
        return 0
    # ``grants_available`` gates *whether* an operation may run; it does not
    # multiply the dispatches inside one operation. Five unspent grants are five
    # separately authorised operations, not permission to retry five times in
    # one — treating them as the latter is exactly how a single-use consent
    # becomes a multi-dispatch one without anyone deciding it.
    return max(0, min(consent_attempts_per_grant,
                      max(0, objective_attempts_remaining),
                      max(1, ceiling)))


def may_retry(code, *, dispatches_used: int, allowed: int) -> tuple[bool, str | None]:
    """Whether ``code`` justifies one more dispatch, and why not when it does not.

    The refusals here mirror ``run_with_retries`` deliberately. Two retry engines
    that disagree about what is recoverable is exactly the defect this programme
    is correcting, so the recoverability question is delegated to
    ``qg_iteration.is_recoverable`` rather than re-answered.
    """
    if dispatches_used >= allowed:
        return False, 'QG_RETRY_CEILING_REACHED'
    if not is_recoverable(code):
        return False, 'QG_RETRY_NOT_RECOVERABLE'
    return True, None


def run_dispatches(generate, validate, *, allowed: int = 1, authorizer=None,
                   on_refusal=None):
    """Dispatch, validate, and re-dispatch a recoverable refusal.

    ``generate(attempt, feedback)`` returns the raw payload. ``validate(raw)``
    returns the accepted candidate or raises ``WorkflowHeld``. ``feedback`` is
    ``None`` on the first dispatch and
    ``{'code': ..., 'instruction': ...}`` on every retry, which is the shape
    ``research.py`` already consumes as ``previous_attempt``.

    ``authorizer(attempt, code)`` is consulted before every dispatch after the
    first. Returning ``False`` stops the cycle without a second call, so a
    caller that cannot mint a fresh authorisation refuses instead of dispatching
    unauthorised. ``on_refusal(attempt, code)`` observes every refusal, including
    the last, so the caller can persist it.

    Returns ``{'outcome', 'attempts', 'candidate', 'code'}`` where ``outcome`` is
    ``VALIDATED | ABSTENTION | REFUSED``. An abstention is never retried: it is
    a result, and re-asking to force a question would be a policy violation.
    """
    if allowed < 1:
        raise WorkflowHeld('QG_DISPATCH_ALLOWANCE_INVALID')

    attempts: list[dict] = []
    feedback = None

    for attempt in range(1, allowed + 1):
        if attempt > 1:
            if authorizer is None or not authorizer(attempt, attempts[-1]['code']):
                return {'outcome': 'REFUSED', 'attempts': attempts,
                        'candidate': None,
                        'code': 'QG_RETRY_NOT_AUTHORIZED'}
        try:
            raw = generate(attempt, feedback)
        except WorkflowHeld as exc:
            code = str(exc)
            attempts.append({'attempt': attempt, 'outcome': 'REFUSED', 'code': code})
            if on_refusal is not None:
                on_refusal(attempt, code)
            proceed, reason = may_retry(code, dispatches_used=attempt, allowed=allowed)
            if not proceed:
                return {'outcome': 'REFUSED', 'attempts': attempts,
                        'candidate': None, 'code': code, 'stop_reason': reason}
            feedback = {'code': code,
                        'instruction': _instruction_for(code)}
            continue

        candidate = validate(raw)
        decision = getattr(candidate, 'decision', None)
        if decision == 'ABSTAIN_NEEDS_REVIEW':
            attempts.append({'attempt': attempt, 'outcome': 'ABSTENTION', 'code': None})
            return {'outcome': 'ABSTENTION', 'attempts': attempts,
                    'candidate': candidate, 'code': None}
        attempts.append({'attempt': attempt, 'outcome': 'VALIDATED', 'code': None})
        return {'outcome': 'VALIDATED', 'attempts': attempts,
                'candidate': candidate, 'code': None}

    return {'outcome': 'REFUSED', 'attempts': attempts, 'candidate': None,
            'code': attempts[-1]['code'] if attempts else 'QG_RETRY_EXHAUSTED',
            'stop_reason': 'QG_RETRY_CEILING_REACHED'}


def _instruction_for(code: str) -> str:
    from sitewise.project1.qg_iteration import RECOVERABLE

    return RECOVERABLE[code]


__all__ = ['DISPATCH_CONTRACT', 'PROPOSED_CEILING', 'dispatches_per_operation',
           'may_retry', 'run_dispatches']
