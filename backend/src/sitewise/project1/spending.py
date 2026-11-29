"""The existing spending control, stated once and shared by every dispatch path.

Why this module exists
----------------------
The same six-line refusal -- "has this deployment adopted a per-attempt cost
ceiling?" -- was written three times inside ``qg_candidate_live.py`` and not at
all on the two BDJ dispatch paths. A guard present on one of three routes is not
a policy; it is a property of the route someone happened to write it in. This
module states it once so each route asks the same question and cannot drift.

What this module is not
-----------------------
It is **not** a budgeting subsystem. The owner has directed that existing
spending controls are preserved as-is until a subscription-based policy is
explicitly adopted, and that no monetary machinery be built in the meantime. So
there is no price table here, no token-to-dollar estimate, no accumulator and no
per-account ledger. The single question asked is the one the deployment can
actually answer today.

The distinction the module does keep
------------------------------------
Two different things are easy to conflate, so they are named separately:

* **The enforceable provider-side cap** is ``max_tokens`` in the request body.
  The provider itself refuses to generate past it. It is the only term on this
  path that a third party honours.
* **The pre-dispatch refusal threshold** is the adopted ceiling. It is applied
  before a request is built, to a deployment-level configuration, and it stops a
  dispatch the deployment never agreed to fund. It does not bound what the
  provider charges for a request that was sent; it bounds whether one is sent.

A post-execution figure -- the adapter's ``provider_reported_cost`` -- is an
observation of what happened. It is never read here and is never presented as
protection. Reporting an unavailable cost as zero is likewise forbidden: an
unknown figure stays ``None``.

Refusal is fail-closed
----------------------
An unset ceiling, or one above the maximum the owner authorised, yields
``PROVIDER_COST_CEILING_NOT_ADOPTED``. Nothing substitutes a default number for
an unadopted one.
"""
from __future__ import annotations

from sitewise.core import config as core_config
from sitewise.project1.contracts import WorkflowHeld

#: No ceiling adopted, or one above the owner-authorised maximum.
CEILING_NOT_ADOPTED = 'PROVIDER_COST_CEILING_NOT_ADOPTED'
#: No output-token cap adopted, or one above the authorised maximum. Without it
#: there is no enforceable bound at all, so a dispatch is refused.
TOKEN_CAP_NOT_ADOPTED = 'PROVIDER_MAX_TOKENS_NOT_ADOPTED'
#: The serialized request exceeds the adapter's hard input threshold.
INPUT_TOO_LARGE = 'PROVIDER_INPUT_TOO_LARGE'

REFUSALS = (CEILING_NOT_ADOPTED, TOKEN_CAP_NOT_ADOPTED, INPUT_TOO_LARGE)


def adopted_ceiling() -> float:
    """The adopted per-attempt ceiling, or a refusal. Never a default."""
    ceiling = core_config.provider_cost_ceiling_usd()
    if ceiling is None:
        raise WorkflowHeld(CEILING_NOT_ADOPTED)
    return ceiling


def adopted_output_cap() -> int:
    """The adopted ``max_tokens``, or a refusal. This is the enforceable term."""
    cap = core_config.provider_max_tokens()
    if cap is None:
        raise WorkflowHeld(TOKEN_CAP_NOT_ADOPTED)
    return cap


#: The adopted output cap per stage, where a stage's cap differs from the
#: deployment default.
#:
#: Owner decision, 2026-11-29: the QG Explanation stage dispatches under 4,000
#: tokens. The value is a *stage* term, not a deployment term, because the
#: output contract it was sized against is that stage's own: the ``pg18``
#: profile's global ``TOKENHARBOR_MAX_TOKENS=12000`` was adopted for other
#: stages, and sending it here would dispatch under a limit nobody adopted for
#: this contract — while recording a figure the cap was never checked against.
STAGE_OUTPUT_CAPS = {
    'QG_EXPLANATION': 4000,
}


def stage_output_cap(stage: str, *, adopted: int | None = None) -> int:
    """The ``max_tokens`` [stage] must dispatch under.

    Refuses rather than clamps, in both directions:

    * a stage with no adopted cap of its own — there is no number to substitute,
      and the deployment default is not that stage's adopted term;
    * a stage cap *above* the deployment's adopted cap — requesting more than
      the deployment funded is exactly the silent increase the owner forbade.

    A stage cap *below* the adopted cap is the normal case: the deployment
    adopted more room than this contract needs, and this contract uses only what
    it was sized for.
    """
    cap = STAGE_OUTPUT_CAPS.get(stage)
    if cap is None:
        raise WorkflowHeld('STAGE_OUTPUT_CAP_NOT_DEFINED')
    if adopted is None:
        adopted = adopted_output_cap()
    if cap > adopted:
        raise WorkflowHeld('STAGE_OUTPUT_CAP_EXCEEDS_ADOPTED')
    return cap


def require_dispatch_terms() -> dict:
    """Every term a dispatch path must hold before it builds a request.

    Returns the adopted values so the caller can record what it dispatched
    under, instead of re-reading the settings and risking a different answer.
    """
    return {
        'cost_ceiling_usd': adopted_ceiling(),
        'max_output_tokens': adopted_output_cap(),
    }


def describe() -> dict:
    """The policy as data, for an execution report or an authorization package."""
    ceiling = core_config.provider_cost_ceiling_usd()
    cap = core_config.provider_max_tokens()
    return {
        'cost_ceiling_usd': ceiling,
        'cost_ceiling_adopted': ceiling is not None,
        'max_output_tokens': cap,
        'output_cap_adopted': cap is not None,
        'provider_enforced': ['max_tokens'],
        'pre_dispatch_refusal_threshold': ['cost_ceiling_usd'],
        'post_execution_observations': ['provider_reported_cost'],
        'monetary_estimation': 'NOT_IMPLEMENTED_BY_OWNER_DIRECTION',
        'note': ('max_tokens is the only term the provider itself enforces. '
                 'The ceiling decides whether a request is sent, not what one '
                 'costs once sent. An unavailable cost is reported as null, '
                 'never as zero.'),
    }


__all__ = ['CEILING_NOT_ADOPTED', 'INPUT_TOO_LARGE', 'REFUSALS',
           'TOKEN_CAP_NOT_ADOPTED', 'adopted_ceiling', 'adopted_output_cap',
           'describe', 'require_dispatch_terms']
