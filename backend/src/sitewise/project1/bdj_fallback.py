"""Automatic evaluation-level fallback between Approach B and Approach A.

What this module is
-------------------
A coordinator, and nothing else. It decides *whether* a second evaluation is
allowed, runs it through callables the caller already owns, and records what
actually happened. It does not open a provider connection, does not write a
result row and does not resolve a ruleset: ``run_primary`` and ``run_fallback``
are the existing governed entry points (``model_assisted.run_model_assisted``
and ``model_assisted.run_deterministic``), injected so this module cannot grow a
second copy of either.

Two fallbacks, deliberately kept apart
--------------------------------------
**Provider-level** (DeepSeek -> MiMo) is a transport concern with its own
authorization requirement, and lives in ``model_fallback``. It is *not* this.

**Evaluation-level** (Approach B -> Approach A) is what this module does: an
eligible failure prevents an accepted model-assisted evaluation, so the
deterministic catalogue is asked instead. Conflating the two would let a
provider swap masquerade as a policy change, and vice versa.

When fallback is *not* allowed
------------------------------
The distinction that matters is between "the model-assisted evaluation did not
produce an acceptable result" and "this request should never have been
evaluated". A stale source, a foreign actor, a refused authorization or a
database integrity failure are all the second kind: running Approach A against
them would either reproduce the same refusal or, worse, succeed against a
source that was never valid. They propagate unchanged.

A valid zero-finding result and a valid abstention are *answers*, not failures.
Neither triggers a second evaluation: a deterministic catalogue that also found
nothing would add no information, and treating silence as failure is how a
system talks itself into manufacturing findings.

Unknown provider outcome
------------------------
When the primary dispatch outcome is unknown, the provider is **not** retried.
A deterministic evaluation may still run, because it consults no provider, but
it gets its own execution identity and the unknown primary stays on the record.
``LateResultGuard`` is what stops a provider completion that arrives afterwards
from being accepted as the answer.
"""
from __future__ import annotations

from typing import Callable

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.result_contracts import (
    EXECUTION_OUTCOMES,
    HELD,
    REVIEW_OUTCOMES,
)

# -- persisted vocabulary ----------------------------------------------------
# Taken from ``result_contracts``, which owns the names the ledger can store,
# rather than re-spelled here. The first version of this module compared
# ``execution_outcome`` against the literals ``'unknown'`` and ``'failed'`` and
# listed ``'abstained'`` as an execution outcome. None of the three is a value
# ``EXECUTION_OUTCOMES`` permits, so the unknown-outcome branch below could
# never be reached: an unknown dispatch fell through to ``INELIGIBLE`` and the
# deterministic fallback this module documents was never asked. Deriving the
# names from the owner removes the whole class of defect, and the guard below
# fails loudly if that vocabulary ever moves again.
EXECUTION_RETURNED = 'returned'
EXECUTION_REJECTED = 'rejected'
EXECUTION_UNKNOWN = 'unknown_outcome'

if not {EXECUTION_RETURNED, EXECUTION_REJECTED,
        EXECUTION_UNKNOWN} <= set(EXECUTION_OUTCOMES):
    raise RuntimeError('BDJ_FALLBACK_VOCABULARY_DRIFT')

# -- modes -------------------------------------------------------------------
A_ONLY = 'A_ONLY'
B_ONLY = 'B_ONLY'
B_WITH_A_FALLBACK = 'B_WITH_A_FALLBACK'
MODES = (A_ONLY, B_ONLY, B_WITH_A_FALLBACK)

#: The intended normal configuration. Not the only legal one: A_ONLY and B_ONLY
#: stay selectable so a diagnostic can pin one mechanism without a code change.
DEFAULT_MODE = B_WITH_A_FALLBACK

# -- executed mechanisms -----------------------------------------------------
MODEL_ASSISTED = 'MODEL_ASSISTED'
DETERMINISTIC = 'DETERMINISTIC_RULE_EVALUATION'

# -- how a primary result is read -------------------------------------------
ACCEPTED = 'ACCEPTED'
FALLBACK_ELIGIBLE = 'FALLBACK_ELIGIBLE'
UNKNOWN_OUTCOME = 'UNKNOWN_OUTCOME'
INELIGIBLE = 'INELIGIBLE'

#: ``review_outcome`` values that are a usable answer from the model-assisted
#: path. ``stale`` is deliberately absent: the source moved, so no evaluation of
#: any kind may be accepted for it.
_ACCEPTED_REVIEW_OUTCOMES = frozenset({'reviewed'})

#: A rejected validation means the model's own candidates failed the shared
#: contract. That is a model-assisted evaluation failure, so Approach A may
#: answer instead.
_FALLBACK_REVIEW_OUTCOMES = frozenset({'rejected'})

#: Refusals that must not be papered over by a second evaluation. Each names a
#: condition about the *request*, not about the evaluation. ``held`` comes from
#: the response body: ``result_contracts`` documents it as unrepresentable in
#: ``bdj_results``, so it is checked here before any execution-outcome branch
#: could read a missing review as an ordinary failure.
INELIGIBLE_REASONS = frozenset({
    'stale', HELD, 'forbidden', 'not_found', 'conflict',
})

if not {HELD, 'stale'} <= (set(REVIEW_OUTCOMES) | {HELD}):
    raise RuntimeError('BDJ_FALLBACK_VOCABULARY_DRIFT')

#: Reason codes carried on the record when fallback happened.
REASON_PRIMARY_REJECTED = 'PRIMARY_VALIDATION_REJECTED'
REASON_PRIMARY_FAILED = 'PRIMARY_EXECUTION_FAILED'
REASON_PRIMARY_UNKNOWN = 'PRIMARY_OUTCOME_UNKNOWN'


class FallbackRefused(WorkflowHeld):
    """A coordination refusal, distinct from an evaluation refusal."""


def classify_primary(result: dict | None) -> tuple[str, str | None]:
    """Read one primary result as (verdict, reason).

    The verdict is about *this result*, never about the policy that produced it.
    ``result is None`` is a failure to produce anything, which is eligible: there
    is no accepted evaluation to protect.
    """
    if not result:
        return FALLBACK_ELIGIBLE, REASON_PRIMARY_FAILED
    outcome = result.get('review_outcome')
    execution = result.get('execution_outcome')
    validation = result.get('validation_status')

    # Refusals about the *request* come first. A stale source stays stale however
    # the dispatch ended, and must never be re-evaluated under another policy.
    if outcome in INELIGIBLE_REASONS:
        return INELIGIBLE, outcome
    # An unknown dispatch is neither a refusal nor an answer: the provider may
    # still be running, and the call may still have been billed. It is the one
    # case where a deterministic evaluation is allowed to answer while the
    # unknown primary stays on the record.
    if execution == EXECUTION_UNKNOWN:
        return UNKNOWN_OUTCOME, REASON_PRIMARY_UNKNOWN
    if outcome in _ACCEPTED_REVIEW_OUTCOMES and execution == EXECUTION_RETURNED:
        # A zero-finding result and a finding-bearing result are both accepted.
        # An abstention is a 'returned' review carrying no findings, not a
        # separate execution outcome: the ledger has no 'abstained' value.
        return ACCEPTED, None
    if outcome in _FALLBACK_REVIEW_OUTCOMES:
        return FALLBACK_ELIGIBLE, REASON_PRIMARY_REJECTED
    if validation == 'invalid':
        return FALLBACK_ELIGIBLE, REASON_PRIMARY_REJECTED
    if execution in (EXECUTION_REJECTED, None) and outcome is None:
        return FALLBACK_ELIGIBLE, REASON_PRIMARY_FAILED
    # Anything unclassified is treated as a refusal rather than as permission:
    # an unrecognised shape must not silently authorise a second evaluation.
    return INELIGIBLE, 'unclassified'


class LateResultGuard:
    """Refuses a provider completion that arrives after an accepted fallback.

    The guard holds no lock and no state beyond the accepted identities: it is a
    comparison, not a race arbiter. Its job is to make "the fallback is the
    answer" checkable at the point a late result would otherwise be written.
    """

    def __init__(self) -> None:
        self.accepted_execution_id: str | None = None
        self.accepted_mechanism: str | None = None
        self.superseded_primary_id: str | None = None

    def accept(self, *, execution_id: str, mechanism: str,
               superseded_primary_id: str | None = None) -> None:
        self.accepted_execution_id = execution_id
        self.accepted_mechanism = mechanism
        self.superseded_primary_id = superseded_primary_id

    def late_result_allowed(self, *, primary_execution_id: str | None) -> bool:
        """Whether a late provider result may replace the accepted result.

        Only when nothing was accepted, or when the late result is not the
        primary this guard already superseded. A late result for a superseded
        primary is refused: the accepted answer was chosen on the record.
        """
        if self.accepted_execution_id is None:
            return True
        return str(primary_execution_id) != str(self.superseded_primary_id)


def _execution_id(result: dict | None) -> str | None:
    if not result:
        return None
    return result.get('result_id') or result.get('execution_id')


class FallbackCoordinator:
    """Run one BDJ evaluation under a stated mode, with a recorded provenance.

    ``run_primary`` and ``run_fallback`` are injected and must be the existing
    governed entry points. Injecting them is what keeps this module free of a
    second provider engine, a second result store and a second ruleset resolver.
    """

    def __init__(self, *, mode: str = DEFAULT_MODE,
                 run_primary: Callable[[], dict],
                 run_fallback: Callable[[], dict],
                 requested_policy: str,
                 primary_policy: str,
                 fallback_policy: str) -> None:
        if mode not in MODES:
            raise FallbackRefused('BDJ_FALLBACK_MODE_INVALID')
        self.mode = mode
        self.run_primary = run_primary
        self.run_fallback = run_fallback
        self.requested_policy = requested_policy
        self.primary_policy = primary_policy
        self.fallback_policy = fallback_policy
        self.late = LateResultGuard()

    # -- the decision ----------------------------------------------------
    def fallback_allowed(self, verdict: str) -> bool:
        if self.mode != B_WITH_A_FALLBACK:
            return False
        return verdict in (FALLBACK_ELIGIBLE, UNKNOWN_OUTCOME)

    def run(self) -> dict:
        """Execute the mode and return the accepted result plus its provenance."""
        if self.mode == A_ONLY:
            result = self.run_fallback()
            return self._envelope(result, mechanism=DETERMINISTIC,
                                  primary=None, verdict=None, reason=None)

        primary = self.run_primary()
        verdict, reason = classify_primary(primary)

        if self.mode == B_ONLY or not self.fallback_allowed(verdict):
            return self._envelope(primary, mechanism=MODEL_ASSISTED,
                                  primary=primary, verdict=verdict,
                                  reason=reason)

        # Eligible. The deterministic evaluation runs on its own identity; the
        # primary result, including an unknown outcome, stays on the record.
        fallback = self.run_fallback()
        accepted_id = _execution_id(fallback)
        if accepted_id is None:
            raise FallbackRefused('BDJ_FALLBACK_PRODUCED_NO_RESULT')
        self.late.accept(execution_id=accepted_id, mechanism=DETERMINISTIC,
                         superseded_primary_id=_execution_id(primary))
        return self._envelope(fallback, mechanism=DETERMINISTIC,
                              primary=primary, verdict=verdict,
                              reason=reason, fallback_used=True)

    # -- the record ------------------------------------------------------
    def _envelope(self, result, *, mechanism, primary, verdict, reason,
                  fallback_used=False) -> dict:
        """The accepted result plus the provenance that explains the choice.

        ``requested_policy`` is what the operator asked for; ``executed_mechanism``
        is what actually ran. They are separate fields because a fallback run is
        requested as Approach B and executed as Approach A, and a single field
        could only be wrong about one of them.
        """
        primary = primary or {}
        findings = result.get('findings') if result else []
        return {
            'result': result,
            'findings': findings or [],
            'fallback': {
                'mode': self.mode,
                'requested_policy': self.requested_policy,
                'executed_mechanism': mechanism,
                'primary_policy': self.primary_policy,
                'fallback_policy': self.fallback_policy,
                'primary_outcome': primary.get('review_outcome'),
                'primary_execution_outcome': primary.get('execution_outcome'),
                'primary_verdict': verdict,
                'fallback_used': bool(fallback_used),
                'fallback_reason': reason if fallback_used else None,
                'primary_execution_id': _execution_id(primary),
                'accepted_execution_id': _execution_id(result),
                'accepted_mechanism': mechanism,
                # Approach A never dispatches, so these are properties of the
                # mechanism, not claims about a run.
                'provider_dispatched': mechanism == MODEL_ASSISTED,
                'deterministic_evaluation': mechanism == DETERMINISTIC,
            },
            'provenance': {
                'requested_policy': self.requested_policy,
                'executed_mechanism': mechanism,
                'source_fingerprint': (result or {}).get('source_fingerprint'),
                'assessment_revision': (result or {}).get('assessment_revision'),
                'validation_status': (result or {}).get('validation_status'),
                'finding_authority': (result or {}).get('finding_authority'),
            },
        }


__all__ = [
    'ACCEPTED', 'A_ONLY', 'B_ONLY', 'B_WITH_A_FALLBACK', 'DEFAULT_MODE',
    'DETERMINISTIC', 'FALLBACK_ELIGIBLE', 'FallbackCoordinator', 'FallbackRefused',
    'INELIGIBLE', 'INELIGIBLE_REASONS', 'LateResultGuard', 'MODEL_ASSISTED',
    'MODES', 'REASON_PRIMARY_FAILED', 'REASON_PRIMARY_REJECTED',
    'REASON_PRIMARY_UNKNOWN', 'UNKNOWN_OUTCOME', 'classify_primary',
]
