"""Explicit lifecycle of one Adaptive Routing authorization.

Why this module exists
----------------------
The previous classifier answered one question — "does an authorization file
exist?" — and gave that answer two meanings. A *granted but never executed*
consent and a *call that is on the wire right now* were both reported as
``in_flight``, so recording consent immediately made the same preview report
``RD_ADAPTIVE_EXECUTION_IN_PROGRESS``. The owner saw a consent they had just
given become unavailable, and the only thing that cleared it was the one-hour
expiry running out. Consent appeared to withdraw itself.

An authorization file is not evidence that anything ran. The evidence that
something ran is:

* ``calls[call_id].consumed`` — written and fsynced *before* the socket opens,
  so a crash after that point spends the attempt;
* the evidence row appended when the dispatcher returns;
* the ``.result.json`` artifact written by the caller that owns the dispatch.

This module classifies a grant against that evidence, and nothing else. It is
pure: it takes already-parsed dictionaries and a clock, so every branch is
testable without a filesystem, a database or a provider.

The states are deliberately separate because they license different actions:

======================  =============================================
State                   What the owner may do next
======================  =============================================
``CONSENT_REQUIRED``    record a consent
``AUTHORIZED``          execute *this* grant (nothing else)
``PROCESSING``          wait; a call may be on the wire
``COMPLETED``           review and adopt; no new dispatch
``FAILED``              record a fresh consent to retry
``UNKNOWN_OUTCOME``     reconcile; never re-dispatch blindly
``EXPIRED``             record a fresh consent
``REVOKED``             record a fresh consent
``OUTDATED``            record a fresh consent for the new pool
======================  =============================================
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

CONSENT_REQUIRED = 'CONSENT_REQUIRED'
AUTHORIZED = 'AUTHORIZED'
PROCESSING = 'PROCESSING'
COMPLETED = 'COMPLETED'
FAILED = 'FAILED'
UNKNOWN_OUTCOME = 'UNKNOWN_OUTCOME'
EXPIRED = 'EXPIRED'
REVOKED = 'REVOKED'
OUTDATED = 'OUTDATED'

#: Every state a single authorization may hold, in lifecycle order.
EXECUTION_STATES = (CONSENT_REQUIRED, AUTHORIZED, PROCESSING, COMPLETED, FAILED,
                    UNKNOWN_OUTCOME, EXPIRED, REVOKED, OUTDATED)

#: A call may be on the wire. A new consent must not be offered, and no second
#: dispatch may start — including after ``expires_at`` has passed, because a
#: call started before expiry is still a call that may have reached the provider.
BLOCKING_STATES = (PROCESSING, UNKNOWN_OUTCOME)

#: A dispatch produced a usable result for the current pool.
RESULT_STATES = (COMPLETED,)

#: The states in which a *new* consent is the correct next action. ``FAILED``
#: is included because the previous grant is spent and a retry needs its own
#: single-use permission rather than an extension of a consumed one.
RENEWABLE_STATES = (CONSENT_REQUIRED, EXPIRED, FAILED, OUTDATED, REVOKED)

#: Reported when the previous grant cannot be reused but nothing is running.
#: ``CONSENT_REQUIRED`` is excluded: there is nothing to renew.
_RENEWAL_CODES = {
    EXPIRED: 'RD_POOL_AUTHORIZATION_EXPIRED',
    OUTDATED: 'RD_POOL_AUTHORIZATION_OUTDATED',
    FAILED: 'RD_ADAPTIVE_EXECUTION_FAILED',
    REVOKED: 'RD_POOL_AUTHORIZATION_SUPERSEDED',
}

#: The provider-failure categories that make a result a failure rather than an
#: answer. Mirrors the prefixes ``routing_pool_integration`` already uses.
FAILED_CATEGORIES = ('AR_PROVIDER_FAILURE', 'AR_SCHEMA_FAILURE',
                     'AR_VALIDATION_FAILURE')

#: Margin added to the authorization's own provider timeout before an
#: unconsumed-result call stops being "in flight" and becomes "unknown".
GRACE_SECONDS = 30


def _grace(authorization: dict) -> timedelta:
    """How long a consumed-but-unanswered call is still genuinely in flight.

    Derived from the timeout *this grant* dispatched under, not from a global
    default: an artifact that approved a 120-second call is in flight for longer
    than one that approved a 90-second call, and calling it unknown early would
    invite a second dispatch while the first socket is still open.
    """
    timeout = authorization.get('timeout_seconds')
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        from sitewise.project1.runs import provider_timeout_seconds
        timeout = provider_timeout_seconds()
    return timedelta(seconds=float(timeout) + GRACE_SECONDS)


def _parse(value) -> datetime | None:
    """Aware datetime, or None. A naive value is treated as UTC."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _category(result: dict) -> str:
    """The evaluator's category, read from the level it is actually stored at."""
    evaluation = (result.get('adaptive_evaluation') or {}).get('evaluation') or {}
    return str(evaluation.get('category') or '')


def _result_names_no_current_question(result: dict, *, question_versions) -> bool:
    """Whether a stored result describes a pool that no longer exists here.

    "Outdated" and "superseded" are different verdicts and the owner needs
    different words for them. Outdated means *this* design is stale: the same
    questions, a changed version or context, so the answer is unusable but the
    work belongs to the current generation. Superseded means the artifact
    belongs to a previous generation: it names questions the current pool does
    not contain at all.

    Fails closed on an empty set. With no stored bindings, or no current
    questions, disjointness cannot be established, so the caller falls through
    to the ordinary currency comparison rather than declaring history.
    """
    stored = {str(k) for k in (result.get('question_bindings') or {})}
    current = {str(k) for k in (question_versions or {})}
    if not stored or not current:
        return False
    return not (stored & current)


def _result_matches_pool(result: dict, *, question_versions, context_digest) -> bool:
    """Whether a stored result describes exactly this pool.

    Separate from :func:`_result_usable` on purpose: "produced for another pool"
    and "produced for this pool and failed" are different facts, and collapsing
    them is what made every failed attempt report as outdated history.
    """
    if str(result.get('context_digest')) != str(context_digest):
        return False
    stored = {str(k): (v or {}).get('question_version')
              for k, v in (result.get('question_bindings') or {}).items()}
    return stored == {str(k): v for k, v in (question_versions or {}).items()}


def _result_usable(result: dict) -> bool:
    """A result counts only when its design validated and it is not a failure."""
    design = result.get('transition_design') or {}
    if design.get('validation') != 'VALID':
        return False
    return not any(_category(result).startswith(prefix) for prefix in FAILED_CATEGORIES)


def _call_binding(authorization: dict) -> dict | None:
    """The call binding this grant carries, spent or not.

    The context digest the grant was issued for lives here, so an unspent grant
    still has to be compared against the current context — otherwise a consent
    given for one packet would be offered as executable for another.
    """
    for binding in (authorization.get('calls') or {}).values():
        if isinstance(binding, dict):
            return binding
    return None


def _consumed_binding(authorization: dict) -> dict | None:
    """The call binding that was spent, if any.

    One grant carries one call for the confirmed-pool path, but the artifact is
    a dict so a future round could carry more. The earliest consumed binding is
    the one that describes the attempt actually made.
    """
    spent = [(binding.get('consumed_at'), binding)
             for binding in (authorization.get('calls') or {}).values()
             if isinstance(binding, dict) and binding.get('consumed')]
    if not spent:
        return None
    spent.sort(key=lambda pair: str(pair[0] or ''))
    return spent[0][1]


def classify_authorization(*, authorization_id, authorization, result=None,
                           evidence=(), now=None, question_versions=None,
                           context_digest=None, request_prompt_sha256=None,
                           assessment_revision=None,
                           generation_scope_id=None) -> dict:
    """One authorization, classified against its own execution evidence.

    ``authorization`` is the parsed artifact; ``result`` is the parsed
    ``.result.json`` beside it, or ``None``. ``evidence`` is the sequence of
    rows the dispatcher appended, which is what distinguishes "the socket was
    opened and answered" from "the process died holding a spent attempt".
    """
    now = now or datetime.now(timezone.utc)
    authorization = authorization if isinstance(authorization, dict) else {}
    record = {
        'authorization_id': str(authorization_id),
        'state': CONSENT_REQUIRED,
        'reason': None,
        'assessment_revision': authorization.get('assessment_revision'),
        'expires_at': authorization.get('expires_at'),
        'seconds_remaining': None,
        'consumed': False,
        'consumed_at': None,
        'manifest_sha256': authorization.get('manifest_sha256'),
        'adaptive_application': bool(authorization.get('adaptive_application')),
        'executable': False,
        'result_present': result is not None,
        'evidence_present': bool(evidence),
        'category': None,
        'issued_at': authorization.get('issued_at'),
        # Carried so the preparation surface can still name the recovery path
        # the evaluator already derived. Absent is None, never a guess.
        'recovery_required': False,
        'recovery_path': None,
    }

    # 1. Explicitly retired. A superseded artifact stays on disk so the calls it
    #    dispatched remain readable, but it can never authorise anything again.
    if authorization.get('revoked_at') or authorization.get('superseded_by'):
        record['state'] = REVOKED
        record['reason'] = 'RD_POOL_AUTHORIZATION_SUPERSEDED'
        return record

    expires = _parse(authorization.get('expires_at'))
    if expires is not None:
        record['seconds_remaining'] = int((expires - now).total_seconds())

    # 2. A dispatch returned. The result decides the state, but only for the pool
    #    it was produced from.
    if isinstance(result, dict):
        record['category'] = _category(result) or None
        evaluation = result.get('adaptive_evaluation') or {}
        record['recovery_path'] = (evaluation.get('recovery') or {}).get(
            'automatic_action')
        record['recovery_required'] = any(
            str(record['category'] or '').startswith(prefix)
            for prefix in FAILED_CATEGORIES)
        stored_scope = result.get('generation_scope_id')
        scope_moved = (generation_scope_id and stored_scope
                       and str(stored_scope) != str(generation_scope_id))
        pool_matches = _result_matches_pool(
            result, question_versions=question_versions,
            context_digest=context_digest)
        if scope_moved or _result_names_no_current_question(
                result, question_versions=question_versions):
            # A different generation, or a pool this result does not describe at
            # all. History, not authority — and not a failure either, because
            # nothing about it failed. Reported as superseded so the interface
            # does not tell the owner their current design is stale.
            record['state'] = REVOKED
            record['reason'] = 'RD_POOL_AUTHORIZATION_SUPERSEDED'
            return record
        if not pool_matches:
            # The same generation, but this exact pool differs from the one the
            # result was produced from. The design is stale rather than absent.
            record['state'] = OUTDATED
            record['reason'] = 'RD_POOL_RESULT_OUTDATED'
            return record
        if _result_usable(result):
            record['state'] = COMPLETED
            return record
        record['state'] = FAILED
        record['reason'] = 'RD_ADAPTIVE_EXECUTION_FAILED'
        return record

    # 3. No result. Was the attempt spent?
    binding = _consumed_binding(authorization)
    if binding is not None:
        record['consumed'] = True
        record['consumed_at'] = binding.get('consumed_at')
        started = _parse(binding.get('consumed_at')) or _parse(
            authorization.get('issued_at'))
        waited = (now - started) if started is not None else _grace(authorization)
        if waited <= _grace(authorization):
            record['state'] = PROCESSING
            record['reason'] = 'RD_ADAPTIVE_EXECUTION_IN_PROGRESS'
        else:
            # Spent, no answer, past the timeout it was granted under. The call
            # may have reached the provider; re-dispatching would be a second
            # paid call for work that may already have happened.
            record['state'] = UNKNOWN_OUTCOME
            record['reason'] = 'RD_ADAPTIVE_OUTCOME_UNKNOWN'
        return record

    # 4. Unspent. Expiry is the only thing that can retire it, and expiry of an
    #    *unspent* grant is harmless: nothing was sent, so a renewal is a fresh
    #    decision rather than a lost one.
    if expires is not None and expires <= now:
        record['state'] = EXPIRED
        record['reason'] = 'RD_POOL_AUTHORIZATION_EXPIRED'
        return record

    # 5. Still describes the pool it was granted for? These are the same three
    #    identities ``ConfirmedPoolDisclosure.require_current`` refuses on, so a
    #    grant that would fail at dispatch is not offered as executable.
    moved = []
    if (assessment_revision is not None
            and str(authorization.get('assessment_revision')) != str(assessment_revision)):
        moved.append('revision')
    if (request_prompt_sha256 is not None
            and str(authorization.get('request_prompt_sha256')) != str(request_prompt_sha256)):
        moved.append('prompt')
    if (context_digest is not None
            and str((_call_binding(authorization) or {}).get('context_digest'))
            != str(context_digest)):
        moved.append('context')
    if moved:
        record['state'] = OUTDATED
        record['reason'] = 'RD_POOL_CURRENT_BINDING_MISMATCH'
        return record

    record['state'] = AUTHORIZED
    record['executable'] = True
    return record


#: Highest-priority first. A state that forbids action outranks one that offers
#: it, so a pool with one completed result and one live call reports the live
#: call rather than inviting a duplicate dispatch.
_PRECEDENCE = (PROCESSING, UNKNOWN_OUTCOME, COMPLETED, AUTHORIZED, FAILED,
               EXPIRED, OUTDATED, REVOKED)


def pool_execution_state(records, *, assessment_id=None) -> dict:
    """Aggregate per-authorization records into one pool-level verdict.

    The governing ``consent_state`` answers "what should the owner do next",
    which is a different question from "which artifacts exist". The lists are
    kept so an operator can audit the whole history without re-deriving it.
    """
    records = [r for r in (records or []) if isinstance(r, dict)]
    by_state: dict[str, list[dict]] = {}
    for record in records:
        by_state.setdefault(str(record.get('state')), []).append(record)

    consent_state = CONSENT_REQUIRED
    for state in _PRECEDENCE:
        if by_state.get(state):
            consent_state = state
            break

    # The grant the owner may resume. Only an AUTHORIZED record is executable;
    # a completed or in-flight one is reported but never offered as a grant.
    resumable = by_state.get(AUTHORIZED) or []
    resumable.sort(key=lambda r: (r.get('seconds_remaining') is None,
                                  -(r.get('seconds_remaining') or 0)))
    authorization = resumable[0] if resumable else None

    def _ids(state):
        return [r['authorization_id'] for r in by_state.get(state) or []]

    completed = by_state.get(COMPLETED) or []
    completed.sort(key=lambda r: str(r.get('issued_at') or ''), reverse=True)

    renewal = consent_state in RENEWABLE_STATES and consent_state != CONSENT_REQUIRED
    return {
        'states': list(EXECUTION_STATES),
        'consent_state': consent_state,
        'authorization': authorization,
        'authorizations': records,
        'current': completed,
        'outdated': by_state.get(OUTDATED) or [],
        # Narrowed on purpose. ``in_flight`` used to include an unspent grant,
        # which is what made recording consent look like starting a call.
        'in_flight': (by_state.get(PROCESSING) or []) + (by_state.get(UNKNOWN_OUTCOME) or []),
        'processing': _ids(PROCESSING),
        'unknown_outcome': _ids(UNKNOWN_OUTCOME),
        'failed': _ids(FAILED),
        'expired': _ids(EXPIRED),
        'revoked': _ids(REVOKED),
        'superseded': by_state.get(REVOKED) or [],
        'current_authorization_id': (completed[0]['authorization_id']
                                     if completed else None),
        # A new consent is the correct next action only when nothing is running
        # and nothing current already answers this pool.
        'can_dispatch': consent_state in RENEWABLE_STATES,
        'renewal_required': renewal,
        'renewal_reason': _RENEWAL_CODES.get(consent_state) if renewal else None,
        'assessment_id': str(assessment_id) if assessment_id is not None else None,
    }


def blocking_codes(state: dict) -> list[str]:
    """The refusal codes a pool-level verdict contributes to a preview.

    Returned rather than appended by the caller so the wording of a state and
    the code that reports it cannot drift apart.
    """
    consent_state = str((state or {}).get('consent_state') or CONSENT_REQUIRED)
    if consent_state == PROCESSING:
        return ['RD_ADAPTIVE_EXECUTION_IN_PROGRESS']
    if consent_state == UNKNOWN_OUTCOME:
        return ['RD_ADAPTIVE_OUTCOME_UNKNOWN']
    if consent_state == COMPLETED:
        return ['RD_ADAPTIVE_RESULTS_ALREADY_CURRENT']
    return []


def recovery_payload(state: dict, *, assessment_id, assessment_revision=None) -> dict:
    """What an owner needs to resume a valid grant after a reload.

    Deliberately narrow: the consent *terms* are not repeated here, because the
    interface must show the current disclosure before asking for a decision.
    This only says whether a decision already exists, and which one.
    """
    state = state or {}
    authorization = state.get('authorization') or None
    return {
        'contract_version': 'routing-pool-authorization/1',
        'assessment_id': str(assessment_id),
        'assessment_revision': assessment_revision,
        'consent_state': state.get('consent_state', CONSENT_REQUIRED),
        'renewal_required': bool(state.get('renewal_required')),
        'renewal_reason': state.get('renewal_reason'),
        'authorization': authorization,
        'authorization_id': (authorization or {}).get('authorization_id'),
        'expires_at': (authorization or {}).get('expires_at'),
        'seconds_remaining': (authorization or {}).get('seconds_remaining'),
        'executable': bool((authorization or {}).get('executable')),
        'processing': list(state.get('processing') or []),
        'unknown_outcome': list(state.get('unknown_outcome') or []),
        'completed_authorization_id': state.get('current_authorization_id'),
        'blockers': blocking_codes(state),
        # Stated so a client cannot read an empty list as "nothing happened".
        'authorizations': list(state.get('authorizations') or []),
    }


__all__ = [
    'AUTHORIZED', 'BLOCKING_STATES', 'COMPLETED', 'CONSENT_REQUIRED',
    'EXECUTION_STATES', 'EXPIRED', 'FAILED', 'GRACE_SECONDS', 'OUTDATED',
    'PROCESSING', 'RENEWABLE_STATES', 'RESULT_STATES', 'REVOKED',
    'UNKNOWN_OUTCOME', 'blocking_codes', 'classify_authorization',
    'pool_execution_state', 'recovery_payload',
]
