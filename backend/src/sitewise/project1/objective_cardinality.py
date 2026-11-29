"""How many research objectives an assessment may hold active, how many of those
may be additional, and how many one pass may propose.

Three numbers, deliberately not one:

``FIXED_OBJECTIVES``
    The six mandatory objectives ``O1..O6``. They exist for every assessment
    regardless of what a model proposes, they are not produced by a pass, and no
    pass may create, retire or re-rank them (``objective_registry``).

``APPROVED_CAP``
    The most **additional** objectives that may be active at one time. Three is
    the owner's instruction (2026-11-28), superseding the earlier figure of six:
    *"Retain the following cardinality requirements: FIXED_OBJECTIVES = 6,
    APPROVED_CAP = 3, PER_PASS = 1."*

    This one **is** an invariant: it is enforced where the approval is written
    (``objective_adapter.decide``), under the same row lock that already refuses a
    conflicting second decision. A pass cannot talk its way past it, and a client
    cannot either.

``PER_PASS``
    What a single governed pass may propose. One. It is a ceiling, not a quota: a
    pass that finds no genuine gap proposes nothing, and that is a complete
    answer.

``ACTIVE_CAP``
    ``FIXED_OBJECTIVES + APPROVED_CAP`` = 9. The maximum number of **active**
    research objectives an assessment may hold. It is derived, never configured
    separately, so the two halves cannot drift apart.

What "active" means, and what it excludes
-----------------------------------------
Active means approved **and current**: an objective the entrepreneur has approved
against the confirmation being read, which has not been superseded. Two
populations deliberately do **not** consume capacity:

* **Rejected** objectives. A rejection is a decision, not a commitment of scope.
  Rejecting an objective must free the slot, otherwise a single mistaken
  generation would permanently reduce what the assessment may research. Rejected
  objectives keep their decision record and remain visible in the Rejected
  Research Objectives section; they are simply not active.
* **Historical** proposals from an earlier confirmation. Capacity is measured
  over the rows current for this source, so a Business Description modification
  starts a new capacity window. That is consistent with "current applicable
  additional objectives" and with the fact that the earlier approvals are bound
  to a confirmation that no longer exists.

``approved_count`` therefore counts only ``review_state == APPROVED`` among the
rows it is given, and callers must pass current rows (the route already does).

The pass request and its enforcement
------------------------------------
The two are connected by ``plan()``: a pass proposes ``min(PER_PASS, remaining)``
where ``remaining`` is ``APPROVED_CAP - approved``. ``PER_PASS`` travels to the
model as a *request*, and a model can ignore a request, so the same number is
re-applied to the model's output in
``objective_proposal.validate_objective_proposal`` (``max_recommendations``),
which refuses an oversized response with ``BDJ_OBJECTIVE_TOO_MANY_FOR_PASS``. The
request and the enforcement come from one constant and cannot drift apart.

The schema ceiling (``MAX_RECOMMENDATIONS``) stays at six because it describes
the *payload shape* that historical rows were written under, not today's policy.
It is deliberately no longer equal to ``APPROVED_CAP``; the two were only ever
equal by coincidence.

The plan travels to the model as ``source_data.objective_request``. It is added
to the model-facing packet the same way ``rule_catalogue``, ``research_coverage``
and ``finding_intake`` are: after ``verify_source`` has checked the packet, and
therefore *outside* the source fingerprint. It is policy, not source, so it must
not be able to change ``source_fingerprint`` -- and it does not.
"""
from __future__ import annotations

from sitewise.project1.contracts import WorkflowHeld

#: Contract identity for the plan the model receives.
CONTRACT = 'bdj-objective-cardinality/2'

#: Field name inside the model-facing source packet. Shared with the prompt text
#: by name; the prompt reads ``source_data.objective_request``.
MODEL_FIELD = 'objective_request'

#: The six mandatory objectives ``O1..O6``. Derived from the registry rather than
#: restated, so a registry change cannot leave this number behind.
def _fixed_objective_count() -> int:
    from sitewise.project1.objective_registry import OBJECTIVE_IDS
    return len(OBJECTIVE_IDS)


FIXED_OBJECTIVES = _fixed_objective_count()

#: Additional objectives one pass may propose. Owner instruction, 2026-11-28.
#: A pass may propose zero; the number is a ceiling, never a quota.
PER_PASS = 1

#: The most additional objectives that may be **active** at one time. Owner
#: instruction, 2026-11-28, superseding the earlier figure of six.
APPROVED_CAP = 3

#: The maximum number of active research objectives: the six fixed ones plus the
#: additional cap. Derived, so it cannot disagree with its two components.
ACTIVE_CAP = FIXED_OBJECTIVES + APPROVED_CAP

#: Attempt slots one ledger run can hold. This is **structural, not policy**: it
#: mirrors the ``attempts.attempt_slot`` CHECK constraint and
#: ``ledger.MAX_ATTEMPT_SLOT``, and ``tests/project1/test_objective_cardinality.py``
#: asserts the three cannot drift apart.
#:
#: A confirmed revision may hold several runs -- one per *pass epoch* -- so this
#: bounds a single run and never the revision. It is deliberately NOT a limit on
#: how many passes an entrepreneur may make: three approvals need at least three
#: passes, and a pass that finds no genuine gap still spends a slot, so a
#: per-revision interpretation of this number is what used to make the third
#: approval unreachable without reconfirming an unchanged declaration.
ATTEMPT_SLOTS_PER_RUN = 3


def pass_budget(attempts_since_approval: int,
                *, allowance: int = 0) -> dict:
    """The operational cost breaker, stated as data.

    ``allowance == 0`` disables it, and that is the default because no owner
    instruction adopts a per-confirmation cap on generation passes. The breaker
    is **not** derived from ``APPROVED_CAP``: approval capacity answers "how many
    additional objectives may be active", this answers "how much provider spend
    without progress", and the two must be tunable independently.

    ``attempts_since_approval`` resets to zero on every approval, so an
    entrepreneur who is making progress never meets the breaker. Nothing here
    can be satisfied by editing or reconfirming the M2 declaration.
    """
    if isinstance(allowance, bool) or not isinstance(allowance, int) or allowance < 0:
        raise WorkflowHeld('BDJ_OBJECTIVE_PASS_BUDGET_INVALID')
    if (isinstance(attempts_since_approval, bool)
            or not isinstance(attempts_since_approval, int)
            or attempts_since_approval < 0):
        raise WorkflowHeld('BDJ_OBJECTIVE_PASS_BUDGET_INVALID')
    return {
        'contract': 'bdj-objective-pass-budget/1',
        'enabled': allowance > 0,
        'allowance': allowance,
        'used': attempts_since_approval,
        'remaining': (max(0, allowance - attempts_since_approval)
                      if allowance > 0 else None),
        'exhausted': allowance > 0 and attempts_since_approval >= allowance,
    }

#: Decision-time refusal code. Distinct from the schema refusal so a reader can
#: tell "the model returned too many" from "you have approved as many as you may".
APPROVAL_CAP_REACHED = 'BDJ_OBJECTIVE_APPROVAL_CAP_REACHED'

#: Pass-time refusal code: the model returned more recommendations than this pass
#: was asked for. Separate from ``APPROVAL_CAP_REACHED`` because the two describe
#: different events -- an oversized *response* versus an exhausted *budget* -- and
#: collapsing them would make a misbehaving model look like a full approval list.
TOO_MANY_FOR_PASS = 'BDJ_OBJECTIVE_TOO_MANY_FOR_PASS'

#: Refusal when a pass is requested while a generated objective is still waiting
#: for a decision. One decision at a time is what keeps the capacity count
#: meaningful: two pending objectives would make "two of three approved" true and
#: "one slot left" false at the same moment.
AWAITING_DECISION = 'BDJ_OBJECTIVE_AWAITING_DECISION'


def _state(row) -> str:
    state = (row or {}).get('review_state')
    return state.strip().upper() if isinstance(state, str) else ''


def approved_count(rows) -> int:
    """Count **active** additional objectives among the rows given.

    Takes the readback rows as they are stored, so the number the server enforces
    and the number the page displays come from one source.

    Only ``APPROVED`` counts. A rejected objective is a decision that commits no
    scope, so it must not consume a slot; a pending one has not been decided yet
    and is handled separately by :func:`pending_count`. An unrecognised state is
    not counted in either direction -- guessing would either overstate the scope
    or silently block an approval.

    Callers must pass rows current for the source being read. The route does:
    ``_current_rows`` filters on fingerprint, context and context hash.
    """
    return sum(1 for row in (rows or ()) if _state(row) == 'APPROVED')


def pending_count(rows) -> int:
    """Count objectives generated but not yet decided.

    ``CANDIDATE`` is the only pending state. It is reported separately from
    ``approved_count`` because the two answer different questions -- "how much
    scope is committed" versus "is a decision outstanding" -- and merging them
    would make the disable rule unable to tell which condition fired.
    """
    return sum(1 for row in (rows or ()) if _state(row) == 'CANDIDATE')


def rejected_count(rows) -> int:
    """Count rejected objectives. Reported for display; consumes no capacity."""
    return sum(1 for row in (rows or ()) if _state(row) == 'REJECTED')


def plan(approved: int, *, pending: int = 0) -> dict:
    """The request one pass is given, and the cap it is measured against.

    ``pending`` is carried so the caller can decide eligibility from one reading
    rather than re-counting the rows it already has. It does not change
    ``propose``: a pending objective does not consume capacity, it blocks the
    next pass until it is decided.
    """
    if isinstance(approved, bool) or not isinstance(approved, int) or approved < 0:
        raise WorkflowHeld('BDJ_OBJECTIVE_CAPACITY_INVALID')
    if isinstance(pending, bool) or not isinstance(pending, int) or pending < 0:
        raise WorkflowHeld('BDJ_OBJECTIVE_CAPACITY_INVALID')
    remaining = max(0, APPROVED_CAP - approved)
    return {
        'contract': CONTRACT,
        'fixed': FIXED_OBJECTIVES,
        'active_cap': ACTIVE_CAP,
        'approved': approved,
        'pending': pending,
        'approve_cap': APPROVED_CAP,
        'per_pass': PER_PASS,
        'propose': min(PER_PASS, remaining),
        'remaining': remaining,
    }


def approval_refusal(approved: int) -> str | None:
    """Code to raise for one more approval, or ``None`` when there is room.

    Called with the count *before* the requested approval is written, so the
    boundary is exact: the third approval is allowed, the fourth is refused.
    """
    if isinstance(approved, bool) or not isinstance(approved, int):
        raise WorkflowHeld('BDJ_OBJECTIVE_CAPACITY_INVALID')
    if approved >= APPROVED_CAP:
        return APPROVAL_CAP_REACHED
    return None


__all__ = [
    'ACTIVE_CAP', 'APPROVAL_CAP_REACHED', 'APPROVED_CAP', 'ATTEMPT_SLOTS_PER_RUN',
    'AWAITING_DECISION', 'CONTRACT', 'FIXED_OBJECTIVES', 'MODEL_FIELD', 'PER_PASS',
    'TOO_MANY_FOR_PASS', 'approval_refusal', 'approved_count', 'pass_budget',
    'pending_count', 'plan', 'rejected_count',
]
