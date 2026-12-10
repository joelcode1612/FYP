"""Candidate EE-01 explanation surface. Default-held; no admission or report write.

Mounted unconditionally so the hold is discoverable (a 503 explains itself),
rather than silently absent behind a flag. Every response is no-store.
"""
import re
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.engine import make_url

from sitewise.core.config import settings
from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
from sitewise.domain.cq_runtime import CqRefused
from sitewise.project1.contracts import WorkflowHeld
#: The sealed provider model identity, read from the one place that seals it.
#: Restating the literal here duplicated the identity and would let the
#: validation in :mod:`sitewise.project1.explanation_context` and this service
#: disagree (CP-R00H #16/#18).
from sitewise.project1.provider import MODEL as SEALED_MODEL

router = APIRouter()
Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]


def get_explanation_service(user: Owner):
    if not settings.ee01_explanation_enabled:
        raise HTTPException(503, detail={'code': 'EXPLANATION_MODULE_HOLD',
            'message': 'EE-01 explanation candidates are not activated.'},
            headers={'Cache-Control': 'no-store'})
    # Reuse the EE-01 target verification: restricted principal, expected DB,
    # no fallback to the application or analytics connections. The preview
    # capability is the *caller's own*: without a cq_synthetic_preview_grants
    # row the boundary still refuses with SYNTHETIC_DATA_NOT_REPORTABLE, exactly
    # as the CQ measurement routes do. Reading the snapshot without it made every
    # synthetic EE-01 snapshot unreadable from this surface even with the module
    # flag on (403 SYNTHETIC_DATA_NOT_REPORTABLE).
    from sitewise.api.v1.customer_questionnaire import (
        _synthetic_preview, build_ee01_service)
    raw = settings.explanation_store_database_url.get_secret_value()
    return ProductionV2ExplanationService(
        user, build_ee01_service(_synthetic_preview(user)),
        _explanation_store(user), _explanation_store_engine(raw))


Service = Annotated[object, Depends(get_explanation_service)]


@lru_cache(maxsize=2)
def _explanation_store_engine(raw_url: str):
    from sqlalchemy import create_engine
    return create_engine(raw_url, hide_parameters=True, pool_pre_ping=True)


def _explanation_store(user: Owner):
    """The candidate-result store, verified against its declared target.

    Shared by the write path and the readback path so both address the same
    append-only table under the same role and the same RLS actor. Without it the
    write route rendered a candidate and returned ``result_id=None``, so the
    readback route could only ever answer 404.
    """
    raw = settings.explanation_store_database_url.get_secret_value()
    if not raw:
        raise HTTPException(503, detail={'code': 'EXPLANATION_STORE_TARGET_UNVERIFIED'},
            headers={'Cache-Control': 'no-store'})
    url = make_url(raw)
    if (url.drivername != 'postgresql+psycopg2'
            or url.host not in ('127.0.0.1', 'localhost')
            or url.port != settings.explanation_store_expected_port
            or url.database != settings.explanation_store_expected_database):
        raise HTTPException(503, detail={'code': 'EXPLANATION_STORE_TARGET_UNVERIFIED'},
            headers={'Cache-Control': 'no-store'})
    from sitewise.project1.explanation_store import PostgresExplanationStore
    return PostgresExplanationStore(
        _explanation_store_engine(raw), actor_id=str(user.user_id),
        role='p1ai_runtime', allowed_databases=frozenset(
            {settings.explanation_store_expected_database}),
        allowed_port=settings.explanation_store_expected_port)


class ProductionV2ExplanationService:
    """Application-side composition of the approved V2 cloud explanation path.

    This is not a second engine. It only supplies the three seams the production
    factory used to omit: the exact V2 evidence packet, a governed provider
    dispatch bound to that packet, and the execution authorization flags. Every
    measurement, validation and persistence decision remains with the existing
    ``Ee01ExplanationService`` and its deterministic guards.
    """

    PROMPT_VERSION = 'EE01-ENTREPRENEUR-REPORT-2'
    PROMPT_SHA256 = ('3495c7701e6b24f1aa55656861396fcb974f4f19efb38d0c803dface462fb1ec')
    #: The one sealed identity, not a second copy of it. ``provider.dispatch_model``
    #: remains the accessor a new dispatch uses; this attribute is the identity a
    #: stored result was produced under.
    MODEL = SEALED_MODEL
    MAX_OUTPUT_TOKENS = 8000
    MAX_INPUT_BYTES = 64000

    def __init__(self, user: Owner, ee, store, engine):
        self.user = user
        self.ee = ee
        self.store = store
        self.engine = engine

    def _base_service(self, bundle: dict):
        from sitewise.services.ee01_explanation_service import Ee01ExplanationService
        return Ee01ExplanationService(
            self.ee, store=self.store, technical_interpretation=True,
            authorized_prompt_version=self.PROMPT_VERSION,
            explanation_context=bundle['context'],
            entrepreneur_concept=bundle['concept'],
            entrepreneur_accounting=bundle['accounting'])

    def _dispatch(self, *, actor, assessment_id, revision, source_fingerprint,
                  entry, bundle, snapshot_id, question_id):
        from sitewise.project1.contracts import digest
        from sitewise.project1.explanation_live import (
            ExplanationPromptBinding, prepare_dispatch)
        from sitewise.project1.provider import TokenHarbor
        from sitewise.project1.runs import ensure_run

        binding = ExplanationPromptBinding(entry, prompt_version=self.PROMPT_VERSION)
        if binding.fingerprint != self.PROMPT_SHA256:
            raise CqRefused('EXPLANATION_PRODUCTION_PROMPT_MISMATCH', 503)
        provider = TokenHarbor(
            settings.tokenharbor_api_key, enabled=True,
            structured_mode=settings.tokenharbor_structured_mode,
            max_tokens=self.MAX_OUTPUT_TOKENS,
            max_input_bytes=self.MAX_INPUT_BYTES)
        if provider.model != self.MODEL:
            raise CqRefused('EXPLANATION_PRODUCTION_MODEL_MISMATCH', 503)
        policy = digest({
            'scope': 'AUTHORIZED_PRODUCTION_ENTREPRENEUR_EXPLANATION/2',
            'prompt_version': self.PROMPT_VERSION,
            'prompt_sha256': binding.fingerprint,
            'model': provider.model,
            'release_id': bundle['release_id'],
            'manifest_hash': bundle['manifest_hash'],
            # Each frozen snapshot/question has its own evidence packet. Binding
            # the run policy to both prevents a later question from reusing the
            # earlier question's run and its exhausted attempt slots.
            'snapshot_id': str(snapshot_id),
            'question_id': question_id,
        })
        run = ensure_run(
            self.engine, actor, assessment_id, revision, source_fingerprint,
            policy_fingerprint=policy)
        # A governed retry must not collide with an earlier attempt for the same
        # (run, stage). The ledger owns slot allocation; the production route
        # must never hardcode slot 1 once a retry is possible.
        from sitewise.project1.ledger import PostgresAttemptLedger
        from sitewise.project1.explanation_live import STAGE as EXPLANATION_STAGE
        attempt_slot = PostgresAttemptLedger(
            self.engine, actor, run).next_free_slot(EXPLANATION_STAGE)
        receipt = 'Owner-authorized production V2 explanation; ' + digest({
            'assessment_id': str(assessment_id),
            'campaign_id': str(bundle['context']['bindings']['campaign_id']),
            'snapshot_id': str(snapshot_id),
            'question_id': question_id,
            'prompt_sha256': binding.fingerprint,
            'policy_fingerprint': policy,
        })
        return prepare_dispatch(
            engine=self.engine, actor_id=actor, run_id=run,
            operator_receipt=receipt, source_fingerprint=source_fingerprint,
            entry=entry, provider=provider, prompt_version=self.PROMPT_VERSION,
            attempt_slot=attempt_slot)

    def explain(self, actor, assessment_id, campaign_id, snapshot_id, *,
                task_mode: str, claim_ids: list[str], context_hash: str,
                question_id: str | None = None) -> dict:
        if task_mode != 'CLAIM_EXPLANATION':
            raise CqRefused('EXPLANATION_TASK_MODE_NOT_SUPPORTED', 422)
        from sitewise.api.v1.customer_questionnaire import explanation_context_bundle
        if not question_id:
            snap = self.ee.read(actor, assessment_id, campaign_id, snapshot_id)
            question_id = str(snap.get('slot_id') or '')
        bundle = explanation_context_bundle(
            self.user, self.ee, m2_id=assessment_id, campaign_id=campaign_id,
            snapshot_id=snapshot_id, question_id=question_id)
        if bundle is None:
            raise CqRefused('EXPLANATION_CONTEXT_EXECUTION_BINDING_INVALID', 409)
        # Prepare once under the approved contract so the dispatch is bound to
        # the exact packet the model will receive, not to a chart hash supplied
        # by the caller.
        readback, _registry, _question, packet = self._base_service(bundle).prepare(
            actor, assessment_id, campaign_id, snapshot_id,
            task_mode=task_mode, context_hash=context_hash, question_id=question_id)
        entry = self.ee.dynamic_question_registry(
            actor, assessment_id, campaign_id, snapshot_id).raw_entry
        dispatch = self._dispatch(
            actor=actor, assessment_id=assessment_id, revision=bundle['revision'],
            source_fingerprint=packet['source_fingerprint'], entry=entry,
            bundle=bundle, snapshot_id=snapshot_id, question_id=question_id)
        from sitewise.services.ee01_explanation_service import Ee01ExplanationService
        service = Ee01ExplanationService(
            self.ee, store=self.store, dispatch=dispatch, execution_authorized=True,
            authorized_prompt_version=self.PROMPT_VERSION, report_sections=('R12',),
            technical_interpretation=True, explanation_context=bundle['context'],
            entrepreneur_concept=bundle['concept'],
            entrepreneur_accounting=bundle['accounting'])
        return service.explain(
            actor, assessment_id, campaign_id, snapshot_id,
            task_mode=task_mode, claim_ids=claim_ids, context_hash=context_hash,
            question_id=question_id)


def get_explanation_read_service(user: Owner):
    if not settings.ee01_explanation_enabled:
        raise HTTPException(503, detail={'code': 'EXPLANATION_MODULE_HOLD',
            'message': 'EE-01 explanation candidates are not activated.'},
            headers={'Cache-Control': 'no-store'})
    from sitewise.api.v1.customer_questionnaire import (
        _synthetic_preview, build_ee01_service)
    from sitewise.services.explanation_read_service import ExplanationReadService
    return ExplanationReadService(build_ee01_service(_synthetic_preview(user)),
                                  _explanation_store(user))


ReadService = Annotated[object, Depends(get_explanation_read_service)]


def get_explanation_binding_service():
    """Server-resolved campaign/snapshot chain; never trusts client IDs."""
    if not settings.ee01_explanation_enabled:
        raise HTTPException(503, detail={'code': 'EXPLANATION_MODULE_HOLD'},
                            headers={'Cache-Control': 'no-store'})
    from sitewise.api.v1.customer_questionnaire import get_ee01_service
    return get_ee01_service()


BindingService = Annotated[object, Depends(get_explanation_binding_service)]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class ExplainRequest(Strict):
    task_mode: str = Field(pattern=r'^(CLAIM_EXPLANATION|REPORT_SYNTHESIS)$')
    claim_ids: list[str] = Field(default_factory=list, max_length=32)
    context_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    question_id: str | None = None


# Namespaced under /explanations: the CQ router already owns /cq/availability.
@router.get('/explanations/availability')
def availability(user: Owner, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return {'contract_version': 'ee01-explanation-availability/1', 'state': 'candidate_generation_active',
        'code': 'EXPLANATION_REPORT_ADMISSION_HELD',
        'message': 'The approved V2 cloud Explanation Engine is the active candidate-generation '
                   'path. Report findings remain withheld until governed admission is granted.',
        'prompt_version': ProductionV2ExplanationService.PROMPT_VERSION,
        'prompt_sha256': ProductionV2ExplanationService.PROMPT_SHA256,
        'model': ProductionV2ExplanationService.MODEL,
        'candidate_generation_authorized': True, 'report_admission_authorized': False}


@router.get('/assessments/{assessment_id}/explanations/binding')
def explanation_binding(assessment_id: UUID, user: Owner,
                        service: BindingService, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        return service.explanation_binding(user.user_id, assessment_id)
    except CqRefused as exc:
        raise HTTPException(exc.status, detail={'code': exc.code,
            'message': 'The explanation source binding could not be verified.'},
            headers={'Cache-Control': 'no-store'}) from exc


@router.post('/assessments/{assessment_id}/campaigns/{campaign_id}/measurements/{snapshot_id}/explanations')
def explain(assessment_id: UUID, campaign_id: UUID, snapshot_id: UUID,
            body: ExplainRequest, user: Owner, service: Service, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    if body.question_id is not None and not re.fullmatch(
            r'v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
            body.question_id):
        raise HTTPException(422, detail={'code': 'EXPLANATION_QUESTION_ID_INVALID'},
            headers={'Cache-Control': 'no-store'})
    try:
        return service.explain(user.user_id, assessment_id, campaign_id, snapshot_id,
            task_mode=body.task_mode, claim_ids=body.claim_ids,
            context_hash=body.context_hash, question_id=body.question_id)
    except CqRefused as exc:
        raise HTTPException(exc.status, detail={'code': exc.code,
            'message': 'The explanation could not be authorized or completed.'},
            headers={'Cache-Control': 'no-store'}) from exc
    except WorkflowHeld as exc:
        # A governed validation refusal is a held result, never a partial report.
        raise HTTPException(503, detail={'code': str(exc),
            'message': 'The explanation candidate failed governed validation.'},
            headers={'Cache-Control': 'no-store'}) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, detail={'code': 'EXPLANATION_CONTEXT_UNAVAILABLE',
            'message': 'The versioned EE-01 explanation context is unavailable.'},
            headers={'Cache-Control': 'no-store'}) from exc


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/'
            'measurements/{snapshot_id}/explanations/{question_id}')
def read_explanation(assessment_id: UUID, campaign_id: UUID, snapshot_id: UUID,
                     question_id: str, user: Owner, service: ReadService,
                     response: Response, context_hash: str | None = None,
                     official: bool = False):
    response.headers['Cache-Control'] = 'no-store'
    if not (1 <= len(question_id) <= 16 or re.fullmatch(r'v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',question_id)):
        raise HTTPException(422, detail={'code': 'EXPLANATION_QUESTION_ID_INVALID'},
                            headers={'Cache-Control': 'no-store'})
    if context_hash is not None and not re.fullmatch(r'[0-9a-f]{64}', context_hash):
        raise HTTPException(422, detail={'code': 'EXPLANATION_CONTEXT_HASH_INVALID'},
                            headers={'Cache-Control': 'no-store'})
    try:
        try:
            return service.read(user.user_id, assessment_id, campaign_id, snapshot_id,
                                question_id, expected_context_hash=context_hash,
                                official=official)
        except CqRefused as exc:
            if exc.code != 'EXPLANATION_CONTEXT_RESULT_BINDING_INVALID':
                raise
            # A reader-facing result is bound to the context packet it was
            # written with, so this surface has to reproduce that packet to
            # verify the row. Rebuilding it is the opposite of skipping the
            # check: the read service compares the rebuilt hash against the
            # stored ``context_id`` and still refuses a mismatch.
            from sitewise.api.v1.customer_questionnaire import explanation_context_for
            packet = explanation_context_for(
                user, service, m2_id=assessment_id, campaign_id=campaign_id,
                snapshot_id=snapshot_id, question_id=question_id)
            if packet is None:
                raise
            return service.read(user.user_id, assessment_id, campaign_id, snapshot_id,
                                question_id, expected_context_hash=context_hash,
                                explanation_context=packet, official=official)
    except CqRefused as exc:
        raise HTTPException(exc.status, detail={'code': exc.code,
            'message': 'The explanation result could not be authorized.'},
            headers={'Cache-Control': 'no-store'}) from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(503, detail={'code': 'EXPLANATION_READBACK_UNAVAILABLE',
            'message': 'The versioned explanation readback is unavailable.'},
            headers={'Cache-Control': 'no-store'}) from exc
