"""Explicit external-AI-processing permission, recorded with the confirmation.

An M2 declaration confirmation deliberately grants nothing downstream: its
snapshot carries ``confirmation_scope: M2_DECLARATIONS_ONLY`` and pins
``qj_handoff_authorized: false``. Sending those declarations to a cloud model is
a *different* act from confirming them, so it needs its own disclosure and its
own affirmative decision rather than being inferred from a business
confirmation. Reinterpreting a historical confirmation as cloud permission is
therefore impossible by construction: v3 snapshots simply have no
``ai_processing`` block.

This module owns the canonical disclosure terms. They are never taken from the
client: the client may only *echo* what it was shown, and any disagreement is
refused. A caller cannot widen the disclosure, change the provider, or claim a
purpose the product does not have.

Versioned on purpose. Adding a term or changing a purpose requires a new
``ai-processing-consent/N``; older grants keep their own version and are
refused once the contract they described no longer exists.
"""
from __future__ import annotations

import hashlib
import json
from uuid import UUID

from sitewise.project1.contracts import WorkflowHeld

#: Bumped whenever the disclosed terms change. A grant recorded under an older
#: version is not silently reinterpreted as consent to the new terms.
CONSENT_VERSION = 'ai-processing-consent/1'

PROVIDER = 'tokenharbor'
GRANTED = 'GRANTED'
NOT_GRANTED = 'NOT_GRANTED'

PURPOSE = ('Derive research objectives for this assessment from its confirmed '
           'business declarations, using an external AI model.')

#: The objective route sends the whole context packet to the model
#: (``provider.py``: ``prompt.messages(packet, ...)``), so the disclosure names
#: every information-bearing section rather than implying a subset.
DATA_SHARED = (
    'm2_answers',
    'business_description',
    'sections',
    'confirmed_uncertainty',
    'unknowns',
    'supporting_sources',
    'geography',
    'identity',
)
ENTIRE_CONTEXT_PACKET = True

#: The one attempt a synthetic trial grant covers. Never widened by a caller.
MAX_ATTEMPTS = 1


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def consent_digest(block: dict) -> str:
    """Digest of a consent block, excluding the digest itself."""
    body = {k: v for k, v in block.items() if k != 'consent_digest'}
    return hashlib.sha256(_canonical(body).encode('utf-8')).hexdigest()


def build_consent(*, request, endpoint: str, model: str, owner_id) -> dict:
    """Turn an explicit client decision into the canonical consent block.

    ``request`` is only an *echo* of what the interface showed. Every term is
    re-derived from the canonical constants above, so a client that omits,
    renames or rewrites a term produces a refusal rather than a wider grant.
    """
    if request is None:
        return not_granted()
    if getattr(request, 'granted', None) is not True:
        return not_granted()
    shown = {
        'disclosure_version': CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': PURPOSE,
        'endpoint': endpoint,
        'model': model,
    }
    for key, value in shown.items():
        if getattr(request, key, None) != value:
            # The interface showed something other than what this release
            # discloses. Refusing is the only safe reading: the owner did not
            # agree to these terms, whatever they agreed to.
            raise WorkflowHeld('AI_PROCESSING_DISCLOSURE_MISMATCH')
    return {
        'contract_version': CONSENT_VERSION,
        'decision': GRANTED,
        'provider': PROVIDER,
        'endpoint': endpoint,
        'model': model,
        'purpose': PURPOSE,
        'data_shared': list(DATA_SHARED),
        'entire_context_packet': ENTIRE_CONTEXT_PACKET,
        'single_attempt': True,
        'max_attempts': MAX_ATTEMPTS,
        'granted_by': str(owner_id),
        'consent_digest': consent_digest({
            'contract_version': CONSENT_VERSION, 'decision': GRANTED,
            'provider': PROVIDER, 'endpoint': endpoint, 'model': model,
            'purpose': PURPOSE, 'data_shared': list(DATA_SHARED),
            'entire_context_packet': ENTIRE_CONTEXT_PACKET,
            'single_attempt': True, 'max_attempts': MAX_ATTEMPTS,
            'granted_by': str(owner_id)}),
    }


def not_granted() -> dict:
    """Explicit absence. Never omitted, so a reader cannot mistake it for v3."""
    return {
        'contract_version': CONSENT_VERSION,
        'decision': NOT_GRANTED,
        'provider': PROVIDER,
        'endpoint': None,
        'model': None,
        'purpose': PURPOSE,
        'data_shared': [],
        'entire_context_packet': False,
        'single_attempt': True,
        'max_attempts': 0,
        'granted_by': None,
        'consent_digest': None,
    }


def verify_consent(block, *, endpoint: str, model: str, owner_id) -> dict:
    """Return the block only when it is a genuine, current, matching grant."""
    if not isinstance(block, dict):
        raise WorkflowHeld('AI_PROCESSING_CONSENT_REQUIRED')
    if block.get('decision') != GRANTED:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_REQUIRED')
    if block.get('contract_version') != CONSENT_VERSION:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_VERSION_UNSUPPORTED')
    if block.get('consent_digest') != consent_digest(block):
        # A grant whose own digest does not cover its terms is not evidence of
        # anything: refuse rather than read the unverified fields.
        raise WorkflowHeld('AI_PROCESSING_CONSENT_TAMPERED')
    if block.get('provider') != PROVIDER:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_PROVIDER_MISMATCH')
    if block.get('endpoint') != endpoint:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_ENDPOINT_MISMATCH')
    if block.get('model') != model:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_MODEL_MISMATCH')
    if block.get('purpose') != PURPOSE:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_PURPOSE_MISMATCH')
    if list(block.get('data_shared') or []) != list(DATA_SHARED):
        raise WorkflowHeld('AI_PROCESSING_CONSENT_SCOPE_MISMATCH')
    if block.get('single_attempt') is not True or block.get('max_attempts') != MAX_ATTEMPTS:
        raise WorkflowHeld('AI_PROCESSING_CONSENT_ATTEMPTS_MISMATCH')
    if block.get('granted_by') != str(owner_id):
        # Consent belongs to the owner who gave it; a different actor cannot
        # inherit it.
        raise WorkflowHeld('AI_PROCESSING_CONSENT_OWNER_MISMATCH')
    return block


def disclosure(block: dict | None = None, *, endpoint: str | None = None,
               model: str | None = None) -> dict:
    """The human-facing disclosure the interface must show before consent.

    ``endpoint`` and ``model`` are part of the disclosure because
    :func:`build_consent` refuses an echo that disagrees with them. Without them
    here, an honest interface could not produce a valid echo at all: the owner
    would be asked to agree to terms the disclosure never named, and every
    attempt to grant the permission would be refused as a mismatch. This is the
    same requirement ``qg_disclosure`` already meets; the BDJ route omitted it,
    which is why consent was structurally ungrantable from the interface.

    ``block`` is accepted and ignored for call-site compatibility with the
    original route. The terms are never taken from a caller.
    """
    if endpoint is None or model is None:
        from sitewise.project1.provider import ENDPOINT as _ENDPOINT
        from sitewise.project1.provider import MODEL as _MODEL
        endpoint = endpoint or _ENDPOINT
        model = model or _MODEL
    return {
        'contract_version': CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': PURPOSE,
        'data_shared': list(DATA_SHARED),
        'entire_context_packet': ENTIRE_CONTEXT_PACKET,
        'max_attempts': MAX_ATTEMPTS,
        # Named because the owner is agreeing to *this* recipient and *this*
        # model, not to "an external AI model" in the abstract.
        'endpoint': endpoint,
        'model': model,
        'note': ('This permission is separate from confirming your business '
                 'declarations. Declining it does not affect your confirmation.'),
    }


# ---------------------------------------------------------------------------
# QG disclosure — a second, separately versioned permission
# ---------------------------------------------------------------------------
#
# Deriving research objectives and generating candidate questions are two
# different acts on the same business information. The first consent contract
# names only the first, and ``build_consent`` refuses any purpose but its own.
# That is correct: it means a grant for objectives can never be read as
# permission to generate questions.
#
# Rather than widen ``PURPOSE`` — which would silently reinterpret every
# historical grant — this block is a **separate contract version** with its own
# purpose text, its own data list and its own digest. A v1 snapshot simply has
# no QG block, so a QG dispatch against it is refused rather than inherited.

QG_CONSENT_VERSION = 'ai-processing-consent-qg/1'

#: What the owner is agreeing to when they grant this block. Deliberately says
#: what the output is *not*: a candidate is not a fielded question and not a
#: scientifically approved measurement.
QG_PURPOSE = (
    'Generate candidate customer questions for one admitted research objective '
    'from this assessment\'s confirmed business facts, using an external AI '
    'model. Candidate questions are reviewed by you, are not sent to customers '
    'and are not scientifically approved.')

#: The QG packet carries confirmed facts, the admitted objective, the approved
#: measurement specification and its source references -- not the whole BCB.
QG_DATA_SHARED = (
    'confirmed_facts',
    'objective',
    'measurement_specification',
    'source_refs',
)
QG_ENTIRE_CONTEXT_PACKET = False

#: One grant, one attempt. Never widened by a caller.
QG_MAX_ATTEMPTS = 1


def build_qg_consent(*, request, endpoint: str, model: str, owner_id) -> dict:
    """Turn an explicit QG decision into the canonical QG consent block.

    Same discipline as :func:`build_consent`: ``request`` is only an echo, every
    term is re-derived here, and any disagreement is a refusal rather than a
    wider grant.
    """
    if request is None:
        return not_granted_qg()
    if getattr(request, 'granted', None) is not True:
        return not_granted_qg()
    shown = {
        'disclosure_version': QG_CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': QG_PURPOSE,
        'endpoint': endpoint,
        'model': model,
    }
    for key, value in shown.items():
        if getattr(request, key, None) != value:
            raise WorkflowHeld('AI_PROCESSING_QG_DISCLOSURE_MISMATCH')
    return {
        'contract_version': QG_CONSENT_VERSION,
        'decision': GRANTED,
        'provider': PROVIDER,
        'endpoint': endpoint,
        'model': model,
        'purpose': QG_PURPOSE,
        'data_shared': list(QG_DATA_SHARED),
        'entire_context_packet': QG_ENTIRE_CONTEXT_PACKET,
        'single_attempt': True,
        'max_attempts': QG_MAX_ATTEMPTS,
        'granted_by': str(owner_id),
        'consent_digest': consent_digest({
            'contract_version': QG_CONSENT_VERSION, 'decision': GRANTED,
            'provider': PROVIDER, 'endpoint': endpoint, 'model': model,
            'purpose': QG_PURPOSE, 'data_shared': list(QG_DATA_SHARED),
            'entire_context_packet': QG_ENTIRE_CONTEXT_PACKET,
            'single_attempt': True, 'max_attempts': QG_MAX_ATTEMPTS,
            'granted_by': str(owner_id)}),
    }


def not_granted_qg() -> dict:
    """Explicit absence of the QG permission, always written.

    A snapshot without this key is *older than the QG contract*, which is a
    different fact from "the owner declined". Both refuse a QG dispatch, and
    :func:`verify_qg_consent` reports which one it was.
    """
    return {
        'contract_version': QG_CONSENT_VERSION,
        'decision': NOT_GRANTED,
        'provider': PROVIDER,
        'endpoint': None,
        'model': None,
        'purpose': QG_PURPOSE,
        'data_shared': [],
        'entire_context_packet': False,
        'single_attempt': True,
        'max_attempts': 0,
        'granted_by': None,
        'consent_digest': None,
    }


def verify_qg_consent(block, *, endpoint: str, model: str, owner_id) -> dict:
    """Return the block only when it is a genuine, current, matching QG grant.

    Every refusal has its own code so an operator can tell "the owner declined"
    from "this snapshot predates the QG contract" from "the terms changed".
    """
    if block is None:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_ABSENT')
    if not isinstance(block, dict):
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_REQUIRED')
    if block.get('contract_version') != QG_CONSENT_VERSION:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_VERSION_UNSUPPORTED')
    if block.get('decision') != GRANTED:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_REQUIRED')
    if block.get('consent_digest') != consent_digest(block):
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_TAMPERED')
    if block.get('provider') != PROVIDER:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_PROVIDER_MISMATCH')
    if block.get('endpoint') != endpoint:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_ENDPOINT_MISMATCH')
    if block.get('model') != model:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_MODEL_MISMATCH')
    if block.get('purpose') != QG_PURPOSE:
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_PURPOSE_MISMATCH')
    if list(block.get('data_shared') or []) != list(QG_DATA_SHARED):
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_SCOPE_MISMATCH')
    if (block.get('single_attempt') is not True
            or block.get('max_attempts') != QG_MAX_ATTEMPTS):
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_ATTEMPTS_MISMATCH')
    if block.get('granted_by') != str(owner_id):
        raise WorkflowHeld('AI_PROCESSING_QG_CONSENT_OWNER_MISMATCH')
    return block


def qg_disclosure(*, endpoint: str | None = None,
                  model: str | None = None) -> dict:
    """The terms the interface must display before asking for the QG permission.

    ``endpoint`` and ``model`` are part of the disclosure because
    :func:`build_qg_consent` refuses an echo that disagrees with them. Without
    them here, an honest interface could not produce a valid echo at all: the
    owner would be asked to agree to terms the disclosure never named. They
    default to the deployment's provider identity and are passed explicitly only
    when a caller already holds it.
    """
    if endpoint is None or model is None:
        from sitewise.project1.provider import ENDPOINT as _ENDPOINT
        from sitewise.project1.provider import MODEL as _MODEL
        endpoint = endpoint or _ENDPOINT
        model = model or _MODEL
    return {
        'contract_version': QG_CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': QG_PURPOSE,
        'data_shared': list(QG_DATA_SHARED),
        'entire_context_packet': QG_ENTIRE_CONTEXT_PACKET,
        'max_attempts': QG_MAX_ATTEMPTS,
        # Named because the owner is agreeing to *this* recipient and *this*
        # model, not to "an external AI model" in the abstract.
        'endpoint': endpoint,
        'model': model,
        'note': ('This permission is separate from deriving your research '
                 'objectives and from confirming your declarations. Declining '
                 'it does not affect either.'),
    }


__all__ = ['CONSENT_VERSION', 'DATA_SHARED', 'ENTIRE_CONTEXT_PACKET', 'GRANTED',
           'MAX_ATTEMPTS', 'NOT_GRANTED', 'PROVIDER', 'PURPOSE',
           'QG_CONSENT_VERSION', 'QG_DATA_SHARED', 'QG_ENTIRE_CONTEXT_PACKET',
           'QG_MAX_ATTEMPTS', 'QG_PURPOSE', 'RD_CONSENT_VERSION', 'RD_DATA_SHARED',
           'RD_ENTIRE_CONTEXT_PACKET', 'RD_MAX_ATTEMPTS', 'RD_PURPOSE',
           'build_consent', 'build_qg_consent', 'build_rd_consent', 'consent_digest',
           'disclosure', 'not_granted', 'not_granted_qg', 'not_granted_rd',
           'qg_disclosure', 'rd_disclosure', 'verify_consent', 'verify_qg_consent',
           'verify_rd_consent']


# ---------------------------------------------------------------------------
# Routing-design evaluation — a third act on the same business information
# ---------------------------------------------------------------------------
#
# Why a third contract rather than a fourth field on the QG one
# ------------------------------------------------------------
# The QG purpose is "generate candidate customer questions for one admitted
# research objective". The routing-design purpose is "evaluate whether a model
# can propose how those questions should be asked". Different act, different
# output, different audience: a QG candidate is reviewed by the owner, a routing
# proposal is scored against an independent reference and never shown to a
# respondent.
#
# Widening QG_PURPOSE would silently reinterpret every grant already given for
# question generation. A separate version means a v1 or QG snapshot has no ``rd``
# block at all, so a routing dispatch against it is refused rather than
# inherited — the same discipline the QG block used against ``PURPOSE``.
#
# What is *not* shared is the attempt budget. One grant is one attempt here for
# the same reason it is for QG: a grant that authorises an unbounded number of
# dispatches is not a consent, it is a standing permission.

RD_CONSENT_VERSION = 'ai-processing-consent-rd/1'

#: What the owner is agreeing to. The last sentence is load-bearing: the owner is
#: authorising an *evaluation of a capability*, not the creation of questionnaire
#: content and not a measurement of customers.
RD_PURPOSE = (
    'Evaluate whether an external AI model can propose adaptive routing rules '
    'for a customer questionnaire, using this assessment\'s governed question '
    'definitions and synthetic test-only research objectives. No confirmed '
    'business declaration and no customer response is sent. The proposals are '
    'not adopted, not published and not shown to any respondent.')

#: The packet carries question definitions, fact domains, the routing policy and
#: synthetic objectives. It carries no declaration value and no respondent
#: answer — see ``PHASE5_SYNTHETIC_PURPOSE.md`` §3 for the closed key set.
RD_DATA_SHARED = (
    'question_definitions',
    'fact_domains',
    'routing_policy',
    'synthetic_objectives',
)
RD_ENTIRE_CONTEXT_PACKET = False

#: One grant, one attempt. Four configurations need four grants, not one wide one.
RD_MAX_ATTEMPTS = 1

# A distinct disclosure is required: historical RD consent promised that no
# confirmed business declaration would leave the application.
RD_POOL_CONSENT_VERSION = 'ai-processing-consent-rd-pool/1'
RD_POOL_PURPOSE = ('Propose routing dependencies for the entire owner-confirmed '
    'questionnaire pool. Question wording may contain confirmed business facts '
    'and explicitly hypothetical alternatives. No customer answers are sent. '
    'Generated routing is a draft requiring separate review and adoption.')
RD_POOL_DATA_SHARED = ('confirmed_question_versions', 'response_codes_and_labels',
    'question_measurement_specifications', 'research_objective_associations',
    'answer_fact_domains', 'questionnaire_and_bcb_provenance')


def rd_pool_disclosure(*, endpoint, model):
    return {'contract_version':RD_POOL_CONSENT_VERSION, 'provider':PROVIDER,
        'endpoint':endpoint, 'model':model, 'purpose':RD_POOL_PURPOSE,
        'data_shared':list(RD_POOL_DATA_SHARED), 'entire_context_packet':False,
        'single_attempt':True, 'max_attempts':1}


def build_rd_pool_consent(*, granted, endpoint, model, owner_id, disclosure_digest):
    terms=rd_pool_disclosure(endpoint=endpoint,model=model)
    if granted is not True or disclosure_digest != consent_digest(terms):
        raise WorkflowHeld('AI_PROCESSING_RD_POOL_CONSENT_REQUIRED')
    block={**terms,'decision':GRANTED,'granted_by':str(owner_id)}
    return {**block,'consent_digest':consent_digest(block)}


def verify_rd_pool_consent(block, *, endpoint, model, owner_id):
    terms=rd_pool_disclosure(endpoint=endpoint,model=model)
    if not isinstance(block,dict) or any(block.get(k)!=v for k,v in terms.items()):
        raise WorkflowHeld('AI_PROCESSING_RD_POOL_SCOPE_MISMATCH')
    if block.get('decision')!=GRANTED or block.get('granted_by')!=str(owner_id):
        raise WorkflowHeld('AI_PROCESSING_RD_POOL_CONSENT_REQUIRED')
    if block.get('consent_digest')!=consent_digest(block):
        raise WorkflowHeld('AI_PROCESSING_RD_POOL_CONSENT_TAMPERED')
    return block


def build_rd_consent(*, request, endpoint: str, model: str, owner_id) -> dict:
    """Turn an explicit routing-design decision into the canonical RD block.

    Same discipline as :func:`build_qg_consent`: ``request`` is only an echo,
    every term is re-derived here, and any disagreement is a refusal rather than
    a wider grant.
    """
    if request is None:
        return not_granted_rd()
    if getattr(request, 'granted', None) is not True:
        return not_granted_rd()
    shown = {
        'disclosure_version': RD_CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': RD_PURPOSE,
        'endpoint': endpoint,
        'model': model,
    }
    for key, value in shown.items():
        if getattr(request, key, None) != value:
            raise WorkflowHeld('AI_PROCESSING_RD_DISCLOSURE_MISMATCH')
    return {
        'contract_version': RD_CONSENT_VERSION,
        'decision': GRANTED,
        'provider': PROVIDER,
        'endpoint': endpoint,
        'model': model,
        'purpose': RD_PURPOSE,
        'data_shared': list(RD_DATA_SHARED),
        'entire_context_packet': RD_ENTIRE_CONTEXT_PACKET,
        'single_attempt': True,
        'max_attempts': RD_MAX_ATTEMPTS,
        'granted_by': str(owner_id),
        'consent_digest': consent_digest({
            'contract_version': RD_CONSENT_VERSION, 'decision': GRANTED,
            'provider': PROVIDER, 'endpoint': endpoint, 'model': model,
            'purpose': RD_PURPOSE, 'data_shared': list(RD_DATA_SHARED),
            'entire_context_packet': RD_ENTIRE_CONTEXT_PACKET,
            'single_attempt': True, 'max_attempts': RD_MAX_ATTEMPTS,
            'granted_by': str(owner_id)}),
    }


def not_granted_rd() -> dict:
    """Explicit absence of the routing-design permission, always written."""
    return {
        'contract_version': RD_CONSENT_VERSION,
        'decision': NOT_GRANTED,
        'provider': PROVIDER,
        'endpoint': None,
        'model': None,
        'purpose': RD_PURPOSE,
        'data_shared': [],
        'entire_context_packet': False,
        'single_attempt': True,
        'max_attempts': 0,
        'granted_by': None,
        'consent_digest': None,
    }


def verify_rd_consent(block, *, endpoint: str, model: str, owner_id) -> dict:
    """Return the block only when it is a genuine, current, matching RD grant.

    Mirrors :func:`verify_qg_consent` term for term, with its own codes, so an
    operator can tell "the owner declined" from "this snapshot predates the
    routing contract" from "the terms changed" without reading a shared code and
    guessing which stage it came from.
    """
    if block is None:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_ABSENT')
    if not isinstance(block, dict):
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_REQUIRED')
    if block.get('contract_version') != RD_CONSENT_VERSION:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_VERSION_UNSUPPORTED')
    if block.get('decision') != GRANTED:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_REQUIRED')
    if block.get('consent_digest') != consent_digest(block):
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_TAMPERED')
    if block.get('provider') != PROVIDER:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_PROVIDER_MISMATCH')
    if block.get('endpoint') != endpoint:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_ENDPOINT_MISMATCH')
    if block.get('model') != model:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_MODEL_MISMATCH')
    if block.get('purpose') != RD_PURPOSE:
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_PURPOSE_MISMATCH')
    if list(block.get('data_shared') or []) != list(RD_DATA_SHARED):
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_SCOPE_MISMATCH')
    if (block.get('single_attempt') is not True
            or block.get('max_attempts') != RD_MAX_ATTEMPTS):
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_ATTEMPTS_MISMATCH')
    if block.get('granted_by') != str(owner_id):
        raise WorkflowHeld('AI_PROCESSING_RD_CONSENT_OWNER_MISMATCH')
    return block


def rd_disclosure(*, endpoint: str | None = None,
                  model: str | None = None) -> dict:
    """The terms to display before asking for the routing-design permission."""
    if endpoint is None or model is None:
        from sitewise.project1.provider import ENDPOINT as _ENDPOINT
        from sitewise.project1.provider import MODEL as _MODEL
        endpoint = endpoint or _ENDPOINT
        model = model or _MODEL
    return {
        'contract_version': RD_CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': RD_PURPOSE,
        'data_shared': list(RD_DATA_SHARED),
        'entire_context_packet': RD_ENTIRE_CONTEXT_PACKET,
        'max_attempts': RD_MAX_ATTEMPTS,
        'endpoint': endpoint,
        'model': model,
        'note': ('This permission is separate from deriving your research '
                 'objectives, generating questions and confirming declarations. '
                 'Declining it does not affect any of them, and no proposal it '
                 'produces is ever shown to a customer.'),
    }
