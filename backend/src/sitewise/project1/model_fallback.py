"""One bounded model-fallback mechanism, shared by every provider call.

Why this module exists
----------------------
Three dispatch paths reach the provider -- BDJ source evaluation, BDJ objective
generation and Direct-QG fixed-option generation -- and all three go through
``ModelRunner``. Putting the fallback anywhere else would mean three copies of
the eligibility test, three chances to disagree about which failures qualify,
and three different answers to "did we already spend the authorization?". So the
policy is stated here and enforced at the one seam every path shares.

The shape of the policy
-----------------------
*Primary:* the adopted model on the adapter. *Fallback:* exactly one alternative
model, attempted at most once, and only when the primary failed for a reason
that is **conclusive** -- the provider told us it would not serve the request.

An unknown outcome is never eligible. If a request may already have been
processed upstream, a second dispatch is a duplicate generation, not a recovery;
the original response is what should be recovered, and this module does not
pretend otherwise.

Ineligible by construction
--------------------------
Everything that is not a provider decision is excluded, and the exclusion is
explicit rather than implied by omission: consent, authorization, source
currentness, assessment validity, response validation, and persistence failures
all leave the primary's failure standing. A fallback is not a way around a
refusal, and a validation failure would follow the fallback to the other model.

The authorization rule that is easy to get wrong
-----------------------------------------------
A single-attempt authorization is permission for **one** attempt. It is not
permission for a second one on a different model. ``ModelFallback`` therefore
refuses when the disclosure gate reports a spendable authorization: the second
attempt would either re-spend a single-use row (impossible, by design) or, worse,
disclose the same genuine information under an authorization that was never
issued for it. A caller that wants fallback on genuine data needs an
authorization that covers the fallback model, which is an owner act.
"""
from __future__ import annotations

from dataclasses import dataclass

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.provider import MODEL

#: The adopted alternative model. Stated once; the setting may override it, and
#: the resolved value is what gets recorded on the attempt.
FALLBACK_MODEL = 'mimo-v2.6-flash:free'

#: Conclusive provider-side refusals. In each case the provider declined to
#: serve the request and nothing was generated, so a different model is a
#: recovery rather than a duplicate.
ELIGIBLE = {
    'PROVIDER_RATE_LIMITED': 'RATE_LIMITED',
    'PROVIDER_TEMPORARILY_UNAVAILABLE': 'PROVIDER_UNAVAILABLE',
    'PROVIDER_HTTP_REJECTED': 'PROVIDER_REJECTED_BEFORE_EXECUTION',
}

#: Everything else, named so the exclusion is reviewable rather than incidental.
#: A code that appears in neither set is also ineligible: an unrecognised
#: failure is not evidence that the other model would succeed.
INELIGIBLE = {
    'PROVIDER_CREDENTIALS_REJECTED': 'CREDENTIALS_REJECTED',
    # A billing refusal is about the account, not about this model's answer.
    # Switching models would hide a payment problem behind a different provider
    # response, so it is reported instead of routed around.
    'PROVIDER_PAYMENT_REQUIRED': 'PAYMENT_REQUIRED',
    'PROVIDER_NOT_CONFIGURED': 'NOT_CONFIGURED',
    'PROVIDER_BUDGET_INVALID': 'LOCAL_PRECONDITION',
    'PROVIDER_INPUT_TOO_LARGE': 'LOCAL_PRECONDITION',
    'PROVIDER_MAX_TOKENS_NOT_ADOPTED': 'LOCAL_PRECONDITION',
    'PROVIDER_STRUCTURED_MODE_UNVERIFIED': 'LOCAL_PRECONDITION',
    'PROVIDER_COST_CEILING_NOT_ADOPTED': 'LOCAL_PRECONDITION',
    'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN': 'UNKNOWN_OUTCOME',
    'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN': 'UNKNOWN_OUTCOME',
    'PROVIDER_INVALID_STRUCTURED_RESPONSE': 'RESPONSE_VALIDATION',
    'PROVIDER_NON_JSON_CONTENT': 'RESPONSE_VALIDATION',
    'PROVIDER_SCHEMA_MISMATCH': 'RESPONSE_VALIDATION',
    'PROVIDER_INVALID_ENVELOPE': 'RESPONSE_VALIDATION',
    'PROVIDER_INCOMPLETE_RESPONSE': 'RESPONSE_VALIDATION',
    'PROVIDER_UNEXPECTED_ACTION': 'RESPONSE_VALIDATION',
    'PROVIDER_RESPONSE_TOO_LARGE': 'RESPONSE_VALIDATION',
    'PROVIDER_MODEL_MISMATCH': 'MODEL_IDENTITY',
}

#: A fallback was asked for but the attempt that failed is covered by a
#: single-use authorization, so a second attempt is not permitted.
REQUIRES_SEPARATE_AUTHORIZATION = 'FALLBACK_REQUIRES_SEPARATE_AUTHORIZATION'
#: The disclosure gate refused the fallback model (consent does not name it).
NOT_AUTHORIZED = 'FALLBACK_NOT_AUTHORIZED'
#: The fallback provider failed too. The primary's failure is not replaced.
FAILED = 'FALLBACK_FAILED'


@dataclass(frozen=True)
class FallbackDecision:
    """Whether the failed attempt may be retried on the alternative model."""

    eligible: bool
    reason: str
    code: str

    def as_dict(self) -> dict:
        return {'eligible': self.eligible, 'reason': self.reason,
                'code': self.code}


def decide(exc: BaseException) -> FallbackDecision:
    """Classify a failure. Only a conclusive provider refusal is eligible."""
    code = str(exc) if isinstance(exc, WorkflowHeld) else type(exc).__name__
    if code in ELIGIBLE:
        return FallbackDecision(True, ELIGIBLE[code], code)
    if code in INELIGIBLE:
        return FallbackDecision(False, INELIGIBLE[code], code)
    return FallbackDecision(False, 'UNRECOGNISED_FAILURE', code)


@dataclass(frozen=True)
class ModelFallback:
    """The alternative model, and whether it may be used at all.

    ``provider`` is a second adapter instance bound to the fallback model. It is
    built by the server composition, never by a request, so a web caller cannot
    choose a model, an endpoint or a credential.
    """

    provider: object
    model: str = FALLBACK_MODEL
    enabled: bool = True
    #: Recorded on every attempt so an auditor can see why a model was chosen.
    policy: str = 'ONE_BOUNDED_ATTEMPT_ON_CONCLUSIVE_PROVIDER_FAILURE'

    def as_dict(self) -> dict:
        return {'model': self.model, 'enabled': self.enabled,
                'policy': self.policy}


def build(provider_factory, *, enabled: bool = True,
          model: str | None = None) -> ModelFallback | None:
    """Compose the fallback adapter, or ``None`` when it is switched off.

    ``provider_factory(model)`` returns an adapter bound to that model. Kept as a
    parameter so the composition root owns credentials and this module stays
    free of settings.
    """
    if not enabled:
        return None
    resolved = (model or FALLBACK_MODEL).strip()
    if not resolved:
        return None
    return ModelFallback(provider=provider_factory(resolved), model=resolved)


__all__ = ['ELIGIBLE', 'FAILED', 'FALLBACK_MODEL', 'FallbackDecision',
           'INELIGIBLE', 'ModelFallback', 'NOT_AUTHORIZED',
           'REQUIRES_SEPARATE_AUTHORIZATION', 'build', 'decide']
