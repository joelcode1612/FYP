"""Authenticated CQ application API; production fielding is default-held."""
import logging
from datetime import datetime
from typing import Annotated, Literal
from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy.exc import SQLAlchemyError

from sitewise.core.config import settings
from sitewise.dependencies import AuthenticatedUser,get_active_user,require_entrepreneur
from sitewise.domain.cq_runtime import CqRefused,refusal_detail
from sitewise.project1.contracts import WorkflowHeld

logger = logging.getLogger(__name__)

router=APIRouter()
Actor=Annotated[AuthenticatedUser,Depends(get_active_user)]
Owner=Annotated[AuthenticatedUser,Depends(require_entrepreneur)]


def get_cq_authority():
    from sitewise.services.cq_production_authority import ProductionCqAuthority
    return ProductionCqAuthority()


def get_cq_service(authority=Depends(get_cq_authority)):
    if not settings.cq_runtime_enabled:
        raise HTTPException(503,detail={'code':'PRODUCTION_FIELDING_HOLD','message':'Customer questionnaires are not activated.'})
    from sitewise.repositories.cq_repository import PostgresCqStore,get_cq_engine
    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService
    # The CQ write principal, not the M2 read-only login. See DD-CQ-11.
    return CustomerQuestionnaireService(PostgresCqStore(get_cq_engine()),authority)


Service=Annotated[object,Depends(get_cq_service)]


def get_cq_withdrawal_service():
    # Withholding new participation must not trap a respondent's consent.
    from sitewise.repositories.cq_repository import PostgresCqStore,UnverifiedCqAuthority,get_cq_engine
    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService
    return CustomerQuestionnaireService(PostgresCqStore(get_cq_engine()),UnverifiedCqAuthority())


WithdrawalService=Annotated[object,Depends(get_cq_withdrawal_service)]


def get_ee01_service():
    # A FastAPI dependency: it must keep a zero-argument signature, because any
    # defaulted parameter would be published as a query parameter. The
    # capability-carrying variant is ``build_ee01_service``.
    return build_ee01_service(None)


def build_ee01_service(synthetic_preview):
    """Verified EE-01 reader, optionally bound to a per-caller preview capability.

    ``synthetic_preview`` is the ``SyntheticPreviewAuthorization`` the CQ
    measurement routes already resolve per record (``_synthetic_preview``). It is
    passed in rather than read from the request so the boundary's grant check
    stays the only way in.
    """
    from sqlalchemy.engine import make_url
    from sitewise.services.ee01_service import Ee01Service
    raw=settings.ee01_database_url.get_secret_value()
    if not raw:
        raise HTTPException(503,detail={'code':'EE01_DATABASE_TARGET_UNVERIFIED'})
    url=make_url(raw)
    if url.drivername!='postgresql+psycopg2' or url.database!=settings.ee01_expected_database or url.username!='p1_ee01_runtime':
        raise HTTPException(503,detail={'code':'EE01_DATABASE_TARGET_UNVERIFIED'})
    return Ee01Service(_ee01_engine(raw),synthetic_preview=synthetic_preview)


@lru_cache(maxsize=2)
def _ee01_engine(raw):
    from sqlalchemy import create_engine
    return create_engine(raw,hide_parameters=True,pool_pre_ping=True)


Ee01=Annotated[object,Depends(get_ee01_service)]


def _compile_routing_gates(*, policy, assessment_id, revision, question_ids,
                           expected_versions):
    """Compile adopted routing rules into this release's policy.

    Runs on the application principal, in its own short transaction, *before* the
    publication transaction opens: ``p1_cq_publisher`` holds no privilege on
    schema ``project1``, and widening it so it could read design records would
    undo the separation DD-096 introduced. The result is frozen into the release,
    so nothing is re-read while a respondent is answering.
    """
    from sqlmodel import Session
    from sqlalchemy import text
    from sitewise.project1.contracts import WorkflowHeld

    from sitewise.db.session import engine
    from sitewise.project1 import routing_design_compiler as compiler

    with Session(engine) as session:
        dynamic=[qid for qid in question_ids if qid.startswith('v7:')]
        if dynamic:
            from copy import deepcopy
            from sitewise.db.m2_session import get_m2_engine
            from sitewise.services.confirmed_routing_policy import assemble
            owner=session.execute(text('SELECT owner_user_id FROM public.m2_assessments WHERE id=:a'),
                {'a':str(assessment_id)}).scalar_one_or_none()
            if not owner:raise CqRefused('CQ_PUBLICATION_ASSESSMENT_NOT_FOUND',404)
            try:
                resolved=assemble(session,get_m2_engine(),actor_id=owner,
                    assessment_id=assessment_id,expected_revision=revision)
            except WorkflowHeld as exc:
                return policy,[],[{'question_id':qid,'reason':str(exc)} for qid in dynamic]
            if not resolved['ready']:return policy,[],resolved['blockers']
            bundle=resolved['bundle']
            if set(bundle['question_versions'])!=set(dynamic) or any(
                bundle['question_versions'][q]!=expected_versions.get(q) for q in dynamic):
                return policy,[],[{'question_id':qid,'reason':'RD_RELEASE_ENTIRE_POOL_VERSION_REQUIRED'} for qid in dynamic]
            base,gates,skipped=compiler.resolve_and_derive(policy,session=session,
                assessment_id=assessment_id,revision=revision,
                question_ids=[q for q in question_ids if q not in dynamic],expected_versions=expected_versions)
            base=deepcopy(base);base['confirmed_pool_transitions']=bundle
            return base,gates+[{'question_id':qid,'compiler_version':'TransitionDesign',
                'design_digest':bundle['design_digest']} for qid in dynamic],skipped
        return compiler.resolve_and_derive(
            policy, session=session, assessment_id=assessment_id,
            revision=revision, question_ids=question_ids,
            expected_versions=expected_versions)


def get_publication_service():
    """Publication, deliberately independent of ``cq_runtime_enabled``.

    The respondent route is held by ``CQ_RUNTIME_ENABLED`` because customer
    fielding is not authorised. Publication is a different operation with a
    different principal: it writes the instrument, it does not field it. Gating
    it on the respondent switch is what made the Publish Questionnaire button
    permanently dead (DD-096). The real gate is
    ``get_publication_engine()``, which refuses unless the DSN names
    ``p1_cq_publisher`` and the declared database, so a deployment without the
    principal fails closed with ``CQ_PUBLICATION_TARGET_UNVERIFIED``.
    """
    from sitewise.repositories.cq_repository import PostgresCqStore,get_publication_engine
    from sitewise.services.cq_publication_service import PublicationService
    from sitewise.services.dynamic_cq_publication import DynamicPublicationService
    return DynamicPublicationService(PublicationService(PostgresCqStore(get_publication_engine()),
                              rule_reader=_compile_routing_gates))


def get_collection_state_service():
    """Respondent target and collection lifecycle (DD-097).

    Runs as ``p1_ee01_runtime`` — the CQ *write* principal — not the publisher
    and not the M2 read-only login. Publishing starts a collection; configuring
    and ending one is a different act with a different principal, which is why
    the migration grants the publisher SELECT only.
    """
    from sqlalchemy.engine import make_url
    from sitewise.services.cq_collection_state_service import CollectionStateService
    raw=settings.ee01_database_url.get_secret_value()
    if not raw:
        raise HTTPException(503,detail={'code':'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'})
    url=make_url(raw)
    if (url.drivername!='postgresql+psycopg2'
            or url.database!=settings.ee01_expected_database
            or url.username!='p1_ee01_runtime'):
        raise HTTPException(503,detail={'code':'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'})
    return CollectionStateService(_ee01_engine(raw))


Collection=Annotated[object,Depends(get_collection_state_service)]


Publication=Annotated[object,Depends(get_publication_service)]


class PublicationRequest(BaseModel):
    """No *option* is accepted from the client except none.

    ``optional_context``, ``mode`` and ``q02_policy`` are the builder's
    fail-closed defaults and the owner has not decided them, so the request
    body carries no way to set them. A client that wants a different instrument
    is asking for a different publication decision, not a different parameter.

    ``expected_revision`` and ``expected_manifest_hash`` are *not* options: they
    are the caller's statement of what it previewed, and they exist so that a
    publish cannot land on a revision the owner never saw. Both are optional, so
    ``{}`` remains a valid body and every existing caller keeps working -- an
    omitted field means "no binding requested", not "bind to whatever is there
    now". Stage 5 §5.
    """
    model_config=ConfigDict(extra='forbid')

    #: The confirmed revision the preview was read from.
    expected_revision:int|None=Field(default=None,ge=0)
    #: The manifest digest the preview reported. Checked against the manifest
    #: this call would actually write, which is what makes the check a check.
    expected_manifest_hash:str|None=Field(default=None,pattern=r'^[0-9a-f]{64}$')
    synthetic_run_id:UUID|None=None


@router.get('/publication/{assessment_id}')
def publication_preview(assessment_id:UUID,user:Owner,service:Publication,response:Response,synthetic_run_id:UUID|None=None):
    """What publishing would do. Read-only; writes no row."""
    return call(response,lambda:service.preview(str(assessment_id),user.user_id,
        **({'synthetic_run_id':synthetic_run_id} if synthetic_run_id else {})))


@router.post('/publication/{assessment_id}')
def publication_publish(assessment_id:UUID,user:Owner,service:Publication,response:Response,
                        body:PublicationRequest|None=None):
    """Publish the questionnaire for an assessment the caller owns.

    Idempotent by content: republishing an unchanged questionnaire returns
    ``ALREADY_PUBLISHED`` with the same release id and writes nothing.
    """
    body=body or PublicationRequest()
    return call(response,lambda:service.publish(
        str(assessment_id),user.user_id,
        expected_revision=body.expected_revision,
        expected_manifest_hash=body.expected_manifest_hash,
        **({'synthetic_run_id':body.synthetic_run_id} if body.synthetic_run_id else {})))


def _synthetic_preview(user):
    """The developer-preview capability for this caller, resolved per record.

    The snapshot id is in the path but the synthetic run id is only in the
    snapshot's metadata, so the run cannot be named before the record is read.
    ``for_record`` therefore carries the developer identity and lets the boundary
    resolve the run — and still require a ``cq_synthetic_preview_grants`` row for
    it. Without a grant the read fails exactly as before. DD-126.
    """
    from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
    return SyntheticPreviewAuthorization.for_record(developer_user_id=user.user_id)


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/measurements/{snapshot_id}')
def measurement_readback(assessment_id:UUID,campaign_id:UUID,snapshot_id:UUID,user:Owner,service:Ee01,response:Response):
    return call(response,lambda:service.read(user.user_id,assessment_id,campaign_id,snapshot_id,
                                             synthetic_preview=_synthetic_preview(user)))


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/measurements/{snapshot_id}/report-readback')
def measurement_report_readback(assessment_id:UUID,campaign_id:UUID,snapshot_id:UUID,user:Owner,service:Ee01,response:Response):
    return call(response,lambda:service.report_readback(user.user_id,assessment_id,campaign_id,snapshot_id,
                                                        synthetic_preview=_synthetic_preview(user)))


def call(response,operation):
    response.headers['Cache-Control']='no-store'
    try: return operation()
    except CqRefused as exc:
        raise HTTPException(exc.status,detail=refusal_detail(exc),headers={'Cache-Control':'no-store'}) from exc
    except (KeyError,TypeError,ValueError) as exc:
        raise HTTPException(503,detail={'code':'CQ_CONTRACT_UNAVAILABLE','category':'INFRASTRUCTURE','message':'The versioned questionnaire contract is unavailable.'},headers={'Cache-Control':'no-store'}) from exc
    except SQLAlchemyError as exc:
        # A source-read failure used to escape as an unhandled ASGI 500 with
        # psycopg2 detail in the server log and nothing usable for the owner.
        # Name the class of failure without leaking table names or SQL to the
        # client; keep the full traceback server-side only.
        original = getattr(exc, 'orig', None)
        pgcode = str(getattr(original, 'pgcode', '') or '')
        # SQLAlchemy's DBAPI subclasses carry .orig; a bare SQLAlchemyError may
        # not, so fall back to the driver's own text to pick the right code.
        denied = (pgcode == '42501' or
                  'permission denied' in str(original or exc).lower())
        logger.exception('CQ publication source read failed (pgcode=%s)',
                         pgcode or '-')
        raise HTTPException(
            503,
            detail={
                'code': ('CQ_PUBLICATION_SOURCE_PRIVILEGE_INSUFFICIENT'
                         if denied else 'CQ_PUBLICATION_SOURCE_UNAVAILABLE'),
                'category': 'INFRASTRUCTURE',
                'message': ('The questionnaire source could not be read. '
                            'Nothing was published or changed.'),
            },
            headers={'Cache-Control': 'no-store'},
        ) from exc


class Strict(BaseModel): model_config=ConfigDict(extra='forbid')


class ReleaseAuthorityRequest(Strict):
    scope:Literal['FIELDING','MEASUREMENT','REPORT_MAPPING']
    action:Literal['AUTHORIZE','REVOKE']
    receipt:str=Field(min_length=8,max_length=1000)
    expected_manifest_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    report_mappings:dict[str,list[str]]|None=None
    expected_notice_hash:str|None=Field(default=None,pattern=r'^[0-9a-f]{64}$')


class ProductionMeasurementRequest(Strict):
    question_id:str=Field(pattern=r'^v7:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$')
    cutoff:datetime


@router.post('/assessments/{assessment_id}/campaigns/{campaign_id}/measurements')
def production_measurement(assessment_id:UUID,campaign_id:UUID,body:ProductionMeasurementRequest,
                           user:Owner,response:Response,service:Ee01):
    from sitewise.services.cq_production_authority import MEASUREMENT_POLICY
    return call(response,lambda:service.build_diagnostic(user.user_id,assessment_id,campaign_id,
        body.question_id,body.cutoff,MEASUREMENT_POLICY))


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/measurements/{snapshot_id}/chart')
def production_chart(assessment_id:UUID,campaign_id:UUID,snapshot_id:UUID,user:Owner,
                      response:Response,service:Ee01):
    reader=build_ee01_service(_synthetic_preview(user)) if settings.cq_synthetic_preview_enabled else service
    return call(response,lambda:reader.dynamic_chart(user.user_id,assessment_id,campaign_id,snapshot_id))


def get_release_authority_service():
    from sitewise.repositories.cq_repository import PostgresCqStore,get_cq_engine
    from sitewise.services.cq_production_authority import ReleaseAuthorityService
    return ReleaseAuthorityService(PostgresCqStore(get_cq_engine()))

class PrivacyDraft(Strict):
    terms:dict[str,str|int]

@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/privacy-draft')
def privacy_draft_read(assessment_id:UUID,campaign_id:UUID,user:Owner,response:Response,
                       service=Depends(get_release_authority_service)):
    return call(response,lambda:service.privacy_draft(user.user_id,assessment_id,campaign_id))

@router.post('/assessments/{assessment_id}/campaigns/{campaign_id}/privacy-draft')
def privacy_draft_save(assessment_id:UUID,campaign_id:UUID,body:PrivacyDraft,user:Owner,response:Response,
                       service=Depends(get_release_authority_service)):
    return call(response,lambda:service.privacy_draft(user.user_id,assessment_id,campaign_id,body.terms))


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/authority')
def release_authority_read(assessment_id:UUID,campaign_id:UUID,user:Owner,response:Response,
                           service=Depends(get_release_authority_service)):
    return call(response,lambda:service.read(user.user_id,assessment_id,campaign_id))


@router.post('/assessments/{assessment_id}/campaigns/{campaign_id}/authority')
def release_authority_decide(assessment_id:UUID,campaign_id:UUID,body:ReleaseAuthorityRequest,
                             user:Owner,response:Response,service=Depends(get_release_authority_service)):
    return call(response,lambda:service.decide(user.user_id,assessment_id,campaign_id,**body.model_dump()))
class Campaign(Strict): release_id:UUID
class Participant(Strict): respondent_id:UUID
class Start(Strict):
    campaign_id:UUID
    manifest_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
    locale:str=Field(pattern=r'^(EN|BM)$')
class Version(Strict):
    expected_revision:int=Field(ge=0,strict=True)
    manifest_hash:str=Field(pattern=r'^[0-9a-f]{64}$')
class Consent(Version):
    request_id:UUID
    consented:bool=Field(strict=True)
    consent_version:str=Field(min_length=1,max_length=100)
class Exposure(Version): kind:str=Field(max_length=20)
class Present(Version): edit_slot_id:str|None=Field(default=None,max_length=100)
class Answer(Version):
    request_id:UUID
    display_id:UUID
    slot_id:str=Field(max_length=100)
    value:str|list[str]|None
class Submit(Version): request_id:UUID
class Rendered(Version): display_id:UUID
class CollectionTarget(Strict):
    request_id:UUID
    respondent_target:int=Field(ge=1,le=9999)
class CollectionEnd(Strict):
    request_id:UUID
    #: A label, not a governed vocabulary. Which reasons are legitimate is a
    #: policy decision (DD-097) and is not pre-empted here.
    #:
    #: REQUIRED when ``completion_policy`` is ``OWNER_DISCRETION``: the owner
    #: adopted below-target closure with a mandatory recorded reason on
    #: 2026-11-25. Optional under ``TARGET_REACHED_ONLY``, where the policy is
    #: itself the statement.
    reason:str|None=Field(default=None,max_length=200)
    #: Required, with no default. Closing below target and closing with sessions
    #: still in progress are exactly the two rules DD-097 leaves open, so the
    #: caller must state the decision instead of inheriting one from code.
    completion_policy:Literal['TARGET_REACHED_ONLY','OWNER_DISCRETION']
    in_progress_disposition:Literal['LEAVE_OPEN']
    #: Defaults to the closure instant. An earlier cutoff may be stated when the
    #: last admissible response predates the closure.
    evidence_cutoff:datetime|None=None

    @model_validator(mode='after')
    def _reason_required_below_target(self):
        """Reject a below-target closure that does not say why.

        Validated at the boundary so the 422 names the field, rather than
        surfacing later as a database CHECK violation. The CHECK still exists as
        the backstop; this is the readable front door.
        """
        if self.completion_policy == 'OWNER_DISCRETION' and not (self.reason or '').strip():
            raise ValueError('reason is required when completion_policy is OWNER_DISCRETION')
        return self


@router.get('/availability')
def availability(user:Actor,response:Response):
    response.headers['Cache-Control']='no-store'
    return {'contract_version':'cq-availability/1','state':'held','code':'PRODUCTION_FIELDING_HOLD',
        'message':'Customer participation requires an approved instrument, bank, scientific policy, consent and fielding authorization.',
        'production_fielding_authorized':False}


@router.get('/invitations')
def invitations(user:Actor,response:Response,authority=Depends(get_cq_authority)):
    if not settings.cq_runtime_enabled:
        response.headers['Cache-Control']='no-store'
        # `state` and `code` are unchanged so existing consumers keep working.
        # `reason` is the additive field that separates "the feature is switched
        # off" from "this respondent is not authorized": both used to report
        # PRODUCTION_FIELDING_HOLD, which made them indistinguishable.
        return {'contract_version':'cq-invitations/1','state':'held',
            'code':'PRODUCTION_FIELDING_HOLD','reason':'CQ_RUNTIME_DISABLED',
            'invitations':[]}
    return call(response,lambda:get_cq_service(authority).invitations(user.user_id))


@router.get('/manifests/{release_id}')
def manifest(release_id:UUID,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.manifest(release_id,user.user_id))


@router.post('/assessments/{assessment_id}/campaign')
def campaign(assessment_id:UUID,body:Campaign,user:Owner,service:Service,response:Response):
    return call(response,lambda:service.create_campaign(assessment_id,body.release_id,user.user_id))


@router.post('/campaigns/{campaign_id}/participants')
def participant(campaign_id:UUID,body:Participant,user:Owner,service:Service,response:Response):
    return call(response,lambda:service.invite(campaign_id,body.respondent_id,user.user_id))


@router.post('/sessions')
def start(body:Start,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.start(body.campaign_id,body.manifest_hash,body.locale,user.user_id))


@router.get('/sessions/{session_id}')
def read(session_id:UUID,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.read(session_id,user.user_id))


@router.post('/sessions/{session_id}/consent')
def consent(session_id:UUID,body:Consent,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.consent(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,request_id=body.request_id,consented=body.consented,version=body.consent_version))


@router.post('/sessions/{session_id}/stimuli')
def expose(session_id:UUID,body:Exposure,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.expose(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,kind=body.kind))


@router.post('/sessions/{session_id}/presentations')
def present(session_id:UUID,body:Present,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.present(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,edit_slot_id=body.edit_slot_id))


@router.post('/sessions/{session_id}/answers')
def answer(session_id:UUID,body:Answer,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.answer(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,request_id=body.request_id,display_id=body.display_id,slot_id=body.slot_id,value=body.value))


@router.post('/sessions/{session_id}/submit')
def submit(session_id:UUID,body:Submit,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.submit(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,request_id=body.request_id))


@router.post('/sessions/{session_id}/pause')
def pause(session_id:UUID,body:Submit,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.lifecycle(session_id,user.user_id,action='PAUSE',
        revision=body.expected_revision,manifest_hash=body.manifest_hash,request_id=body.request_id))


@router.post('/sessions/{session_id}/resume')
def resume(session_id:UUID,body:Submit,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.lifecycle(session_id,user.user_id,action='RESUME',
        revision=body.expected_revision,manifest_hash=body.manifest_hash,request_id=body.request_id))


@router.post('/sessions/{session_id}/rendered')
def rendered(session_id:UUID,body:Rendered,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.rendered(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,display_id=body.display_id))


@router.get('/sessions/{session_id}/history')
def history(session_id:UUID,user:Actor,service:Service,response:Response):
    return call(response,lambda:service.history(session_id,user.user_id))


@router.post('/sessions/{session_id}/withdraw')
def withdraw(session_id:UUID,body:Submit,user:Actor,service:WithdrawalService,response:Response):
    return call(response,lambda:service.withdraw(session_id,user.user_id,revision=body.expected_revision,
        manifest_hash=body.manifest_hash,request_id=body.request_id))


# --- collection state (respondent target + lifecycle, DD-097) ---------------
# Declared after the request models so the annotations resolve.

@router.get('/assessments/{assessment_id}/collection')
def collection_state(assessment_id:UUID,user:Owner,service:Collection,response:Response):
    """The respondent target and the collection lifecycle for this assessment.

    Deliberately independent of ``cq_runtime_enabled``: reading one's own target
    is not customer fielding, and gating it on the respondent switch is what made
    the Publish button dead (DD-096).
    """
    return call(response,lambda:service.read(user.user_id,assessment_id))


@router.get('/assessments/{assessment_id}/collection/report-eligibility')
def collection_report_eligibility(assessment_id:UUID,user:Owner,
                                  service:Collection,response:Response):
    """The six report concepts, each with its own reason.

    Kept server-side and separate from button enablement: a direct API call must
    get the same answer as the rendered page, and the report readback endpoint
    enforces the same rule independently of this response.
    """
    return call(response,lambda:service.report_eligibility(user.user_id,assessment_id))


@router.put('/assessments/{assessment_id}/collection/target')
def collection_set_target(assessment_id:UUID,body:CollectionTarget,user:Owner,
                          service:Collection,response:Response):
    """Set the planning figure. Idempotent per ``request_id``."""
    return call(response,lambda:service.set_target(
        user.user_id,assessment_id,body.respondent_target,body.request_id))


@router.post('/assessments/{assessment_id}/collection/end')
def collection_end(assessment_id:UUID,body:CollectionEnd,user:Owner,
                   service:Collection,response:Response):
    """Explicit End Collection. Atomic, idempotent, and deletes nothing."""
    return call(response,lambda:service.end_collection(
        user.user_id,assessment_id,body.request_id,body.reason,
        completion_policy=body.completion_policy,
        in_progress_disposition=body.in_progress_disposition,
        evidence_cutoff=body.evidence_cutoff))


# --- Synthetic chart preview (Round 24 / Gate 5) ---------------------------
#
# A developer diagnostic, not a report finding. Three independent controls sit
# between a request and a count:
#
# 1. ``cq_synthetic_preview_enabled`` — a module switch that is false in every
#    production configuration. Disabled means 503, not an empty list.
# 2. The per-run developer grant. ``Ee01Service`` is constructed with a
#    ``SyntheticPreviewAuthorization`` resolved against the *caller*, so the
#    boundary refuses (403) a caller with no grant for the run the snapshot
#    belongs to. The service is never built without it on this path.
# 3. The instrument gate. A slot whose frozen contract requires an approved
#    stimulus keeps ``UNAVAILABLE_MISSING_APPROVED_STIMULUS`` even in preview:
#    a preview may disclose a count, never manufacture an authorization.
#
# The response is marked ``synthetic`` and ``reportable: false`` so a client
# cannot present it as a finding, and nothing here writes an admission row.

#: Gate 3 — how one snapshot per slot is chosen when a campaign holds several.
#:
#: A *total* order, so the same stored evidence always selects the same
#: snapshot regardless of the order the binding happens to list them in:
#: latest ``cutoff`` first, ties broken by ``snapshot_id``. Ordering by cutoff
#: alone left ties resolved by iteration order, which is not a policy.
#:
#: What this policy cannot do: it selects, it does not *pin*. A report revision
#: that rendered the 18:00 snapshot and is re-rendered after a 19:00 snapshot
#: lands will show the 19:00 evidence, because no row binds a revision to the
#: snapshot it was assembled from. Persisting that binding is a schema change
#: and is recorded as an open Owner decision (DD-R24-3), not quietly assumed
#: away here. The per-slot ``candidates`` count and ``selection`` label are
#: published so a reader can at least see that a choice was made.
SELECTION_POLICY = 'LATEST_CUTOFF_PER_SLOT_THEN_SNAPSHOT_ID/1'


def _snapshot_order(entry: dict) -> tuple[str, str]:
    """Total order over one slot's snapshots: ``(cutoff, snapshot_id)``."""
    return (str(entry.get('cutoff') or ''), str(entry.get('snapshot_id') or ''))


#: Refusals that describe the *caller*, not the slot.
#:
#: These come from the synthetic-preview boundary and mean "this principal may
#: not read synthetic evidence at all". They must abort the whole request with
#: the boundary's own status, not be collected into a per-slot ineligibility:
#: a 200 whose every slot says "refused" is not an authorization decision, and a
#: client could mistake it for a preview with nothing eligible in it.
_AUTHORIZATION_REFUSALS = frozenset({
    'SYNTHETIC_PREVIEW_NOT_AUTHORIZED',
    'SYNTHETIC_DATA_NOT_REPORTABLE',
    'EE01_RESTRICTED_ROLE_REQUIRED',
})


def get_ee01_preview_service(user: Actor):
    """EE-01 bound to the caller's own synthetic-preview grant.

    Deliberately a different dependency from ``get_ee01_service``: the ordinary
    service carries no authorization and is therefore refused by the boundary on
    any synthetic record. This one names the caller so the per-run grant can be
    checked, and it is only reachable from the preview route below.
    """
    from sqlalchemy.engine import make_url
    from sitewise.services.ee01_service import Ee01Service
    from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
    raw = settings.ee01_database_url.get_secret_value()
    if not raw:
        raise HTTPException(503, detail={'code': 'EE01_DATABASE_TARGET_UNVERIFIED'})
    url = make_url(raw)
    if (url.drivername != 'postgresql+psycopg2'
            or url.database != settings.ee01_expected_database
            or url.username != 'p1_ee01_runtime'):
        raise HTTPException(503, detail={'code': 'EE01_DATABASE_TARGET_UNVERIFIED'})
    return Ee01Service(
        _ee01_engine(raw),
        synthetic_preview=SyntheticPreviewAuthorization.for_record(
            developer_user_id=user.user_id),
    )


PreviewEe01 = Annotated[object, Depends(get_ee01_preview_service)]


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/chart-previews')
def chart_previews(assessment_id: UUID, campaign_id: UUID, user: Owner,
                   service: PreviewEe01, response: Response):
    """Eligible frozen-snapshot charts for one campaign, for a developer session.

    One request answers for every measured slot, because eligibility is decided
    per slot by the frozen contract and a client that asked slot by slot would
    have to re-implement that decision.
    """
    if not settings.cq_synthetic_preview_enabled:
        raise HTTPException(503, detail={
            'code': 'SYNTHETIC_PREVIEW_DISABLED',
            'message': 'Synthetic chart preview is not enabled on this server.',
        })
    return call(response, lambda: _chart_previews(
        service, user.user_id, assessment_id, campaign_id))


def _chart_previews(service, actor, assessment_id, campaign_id) -> dict:
    from sitewise.project1 import chart_question_source as cqs
    from sitewise.project1.chart_spec import ChartRefused, from_ee01

    binding = service.explanation_binding(actor, assessment_id)
    if str(binding.get('campaign_id') or '') != str(campaign_id):
        # The campaign in the path is not the campaign this assessment owns.
        raise CqRefused('CAMPAIGN_ASSESSMENT_MISMATCH', 404)

    latest: dict[str, dict] = {}
    competing: dict[str, int] = {}
    for entry in binding.get('snapshots') or []:
        slot = entry.get('slot_id')
        if not slot:
            continue
        competing[slot] = competing.get(slot, 0) + 1
        current = latest.get(slot)
        if current is None or _snapshot_order(entry) > _snapshot_order(current):
            latest[slot] = entry

    slots = []
    for slot in sorted(latest):
        frozen = latest[slot]
        record = {
            'slot_id': slot,
            'snapshot_id': frozen.get('snapshot_id'),
            'cutoff': frozen.get('cutoff'),
            'question_version': frozen.get('question_version'),
            # Gate 3: say how the choice was made and whether more than one
            # revision existed, so a reader can see that this evidence was
            # selected rather than assume it was the only one.
            'candidates': competing.get(slot, 1),
            'selection': SELECTION_POLICY,
        }
        try:
            source = cqs.source_for(slot)
        except ChartRefused as exc:
            slots.append({**record, 'eligible': False, 'code': exc.code})
            continue
        try:
            snapshot = service.read(actor, assessment_id, campaign_id,
                                    frozen['snapshot_id'])
            readback = service.report_readback(actor, assessment_id, campaign_id,
                                               frozen['snapshot_id'])
            # A gate that requires an approved stimulus keeps its restriction;
            # everything else may be inspected as a preview — except a slot that
            # was never shown. NOT_SHOWN has no distribution to preview (V=0),
            # and a preview percentage over a zero denominator is not a number
            # the contract will accept. It stays NOT_SHOWN.
            if source.render_state_override:
                override = source.render_state_override
            elif str(snapshot.get('status')) == 'NOT_SHOWN':
                override = None
            else:
                override = 'SYNTHETIC_PREVIEW_ONLY'
            spec = from_ee01(
                snapshot, readback, dict(source.question,
                                         report_sections=list(source.report_sections)),
                title=f'{slot} · {source.question.get("construct") or "diagnostic"}',
                labels=source.labels,
                render_state_override=override,
            )
        except ChartRefused as exc:
            slots.append({**record, 'eligible': False, 'code': exc.code})
            continue
        except CqRefused as exc:
            if exc.code in _AUTHORIZATION_REFUSALS:
                # The caller may not read synthetic evidence at all. Refuse the
                # request rather than reporting seven per-slot refusals.
                raise
            slots.append({**record, 'eligible': False, 'code': exc.code})
            continue
        except ValueError as exc:
            # A chart-spec validation refusal is a per-slot outcome, not a
            # failure of the whole preview: the other slots are still readable.
            # The reason is logged, because a bare code here hides *which* rule
            # refused the slot — and a slot that should have been described as
            # withheld would otherwise look merely unconvertible.
            logger.warning('chart preview slot %s refused: %s: %s',
                           slot, type(exc).__name__, str(exc)[:400])
            slots.append({**record, 'eligible': False,
                          'code': getattr(exc, 'code', 'CHART_SPEC_INVALID')})
            continue
        slots.append({
            **record,
            'eligible': True,
            'spec': spec.model_dump(mode='json'),
            'provenance': source.describe(),
            'funnel': {'q': snapshot.get('q'), 's': snapshot.get('s'),
                       'a': snapshot.get('a'), 'v': snapshot.get('v')},
        })

    return {
        'contract_version': 'chart-preview/1',
        'assessment_id': str(assessment_id),
        'campaign_id': str(campaign_id),
        'selection_policy': SELECTION_POLICY,
        'synthetic': True,
        'reportable': False,
        'admission': {'status': 'HELD', 'real_reportable': False},
        'slots': slots,
    }


QUESTION_CHARTS_VERSION = 'question-charts/1'

#: The module's own sentence, reused rather than paraphrased so the register and
#: ``GET /cq/explanations/availability`` cannot describe the hold two ways.
EXPLANATION_MODULE_MESSAGE = (
    'Explanation candidates require an admitted measurement, a disclosure '
    'adapter and a reviewed attempt ledger row.')

#: Refusal codes the readback service raises, mapped to the register's states.
#: A code that is not listed stays ``REFUSED`` with the code intact — the
#: register never guesses what an unknown refusal meant.
_EXPLANATION_REFUSAL_STATES = {
    'EXPLANATION_RESULT_NOT_FOUND': 'NO_RESULT',
    'EXPLANATION_RESULT_INVALID': 'INVALID',
    'EXPLANATION_RESULT_AUTHORITY_INVALID': 'INVALID',
    'EXPLANATION_RESULT_BINDING_INVALID': 'BINDING_MISMATCH',
    'EXPLANATION_SOURCE_BINDING_INVALID': 'BINDING_MISMATCH',
    'EXPLANATION_SNAPSHOT_BINDING_INVALID': 'BINDING_MISMATCH',
    'EXPLANATION_CONTEXT_HASH_MISMATCH': 'BINDING_MISMATCH',
}


def _explanation_state(reason_code: str | None, *, state: str,
                       context_hash: str | None = None,
                       result: dict | None = None,
                       message: str | None = None) -> dict:
    """One row's explanation slot, in a shape the report can print verbatim.

    ``context_hash`` is the EE-01 readback hash the narrative was built from —
    the same value ``chart-spec/1`` carries as ``evidence_context_hash``. The
    client asserts the two are equal before it prints prose under a chart, so
    "this narrative is about this chart" is checked rather than assumed.
    """
    return {
        'state': state,
        'reason_code': reason_code,
        'message': message,
        'context_hash': context_hash,
        'result_id': (result or {}).get('result_id'),
        'registry_version': (result or {}).get('registry_version'),
        'model_returned': (result or {}).get('model_returned'),
        'execution_kind': (result or {}).get('execution_kind'),
        'interpretation_scope': (result or {}).get('interpretation_scope'),
        'validation_status': (result or {}).get('validation_status'),
        'candidate': (result or {}).get('candidate'),
    }


def _row_explanation(user, service, preview_service, *, m2_id, campaign_id,
                     entry, question_id: str, drawable_hash: str | None) -> dict:
    """The stored explanation for one fixed question, or the reason there is none.

    Three things this deliberately does *not* do:

    * it never generates a candidate — the module switch is the first check, so
      a held module produces a withholding with the module's own reason instead
      of prose;
    * it never repairs a stale or unbound result — each refusal is reported as
      its own state, because "stale" and "never generated" are different facts
      about the evidence;
    * it never reads through a different EE-01 service than the one that built
      the row's spec. The context hash is only comparable when both sides read
      the same snapshot through the same principal, so a preview-authorized
      spec is paired with a preview-authorized readback.
    """
    if not settings.ee01_explanation_enabled:
        return _explanation_state('EXPLANATION_MODULE_HOLD', state='HELD_MODULE',
                                  message=EXPLANATION_MODULE_MESSAGE)
    if entry is None or not m2_id or not campaign_id:
        return _explanation_state('NO_FROZEN_SNAPSHOT', state='NO_MEASUREMENT',
                                  message='No frozen measurement exists for this '
                                          'question, so nothing can be explained.')
    slot = entry.get('slot_id')
    snapshot_id = entry.get('snapshot_id')
    if not slot or not snapshot_id:
        return _explanation_state('NO_FROZEN_SNAPSHOT', state='NO_MEASUREMENT')

    from sitewise.api.v1.ee01_explanation import _explanation_store
    from sitewise.services.explanation_read_service import ExplanationReadService

    try:
        store = _explanation_store(user)
    except HTTPException as exc:
        code = (exc.detail or {}).get('code') if isinstance(exc.detail, dict) else None
        return _explanation_state(code or 'EXPLANATION_STORE_TARGET_UNVERIFIED',
                                  state='UNAVAILABLE')

    reader = ExplanationReadService(preview_service or service, store)
    try:
        result = reader.read(
            user.user_id, UUID(str(m2_id)), UUID(str(campaign_id)),
            UUID(str(snapshot_id)), question_id,
            expected_context_hash=entry.get('context_hash'))
    except CqRefused as exc:
        # ``EXPLANATION_RESULT_STALE:<reason>`` carries its reason as a suffix;
        # the state stays STALE and the full code is preserved for diagnostics.
        state = ('STALE' if exc.code.startswith('EXPLANATION_RESULT_STALE')
                 else _EXPLANATION_REFUSAL_STATES.get(exc.code, 'REFUSED'))
        return _explanation_state(exc.code, state=state)
    except Exception as exc:  # noqa: BLE001 - a named state, not a 500
        logger.warning('question chart %s explanation unreadable: %s',
                       question_id, type(exc).__name__)
        return _explanation_state(type(exc).__name__, state='UNAVAILABLE')

    context_hash = result.get('context_id')
    if drawable_hash and context_hash != drawable_hash:
        # The narrative and the drawn chart name different evidence. Printing it
        # under this chart would attach one measurement's prose to another's
        # bars, so the row reports the divergence instead of the prose.
        return _explanation_state('CHART_EXPLANATION_HASH_MISMATCH',
                                  state='BINDING_MISMATCH',
                                  context_hash=context_hash)
    return _explanation_state(None, state='BOUND', context_hash=context_hash,
                              result=result)


def build_question_charts(service, user, assessment_id, *, resolve_m2) -> dict:
    """Every fixed question with its measurement state — always thirteen rows.

    The route lives on the assessments router
    (``GET /api/v1/assessments/{id}/question-charts``), beside ``/report`` and
    ``/questionnaire-preview``, because it is a *report* read addressed by the
    marketplace assessment. It is built here because all the chart machinery —
    the frozen source, the registry, the spec contract — already lives in this
    module, and splitting it would put two copies of the state precedence in the
    tree.

    The questionnaire chain is keyed by the M2 assessment, so ``resolve_m2`` is
    injected: the caller resolves marketplace → M2 through its own owner-checked
    path, and a caller never supplies an M2 id, a campaign id or a snapshot id.

    The report's questionnaire section is a fixed structure (Q01–Q13). A
    question that was never measured is therefore a row that says so, not a
    missing row: a reader comparing two assessments must see the same thirteen
    questions, and a section that silently shrank would read as "nothing to
    report here" instead of "this was not measured".

    Two levels of disclosure, deliberately separated:

    * the **inventory** — wording, response kind, construct, instrument gate,
      assigned report sections and whether a frozen snapshot exists — is read
      through the ordinary EE-01 service. It names no count and no distribution.
    * a **spec** is converted only when the server's synthetic-preview switch is
      on, and only through the preview-authorized service, exactly as
      ``chart-previews`` does. With the switch off this cannot produce a chart
      no matter what the caller asks for.

    Nothing here admits a finding: every row carries ``admission.status=HELD``,
    and a row that gains a spec keeps ``real_reportable=false``.
    """
    from sitewise.core.exceptions import AssessmentError
    from sitewise.project1 import chart_question_source as cqs
    from sitewise.project1.chart_spec import ChartRefused, from_ee01
    from sitewise.project1.explanation_registry import load_registry, raw_question

    actor = user.user_id
    registry = load_registry()
    preview_enabled = bool(settings.cq_synthetic_preview_enabled)

    binding = None
    binding_code = None
    m2_id = None
    try:
        m2_id = resolve_m2()
    except AssessmentError:
        # 404/403 is the ownership verdict. It must reach the caller unchanged:
        # reporting "no measurement" for another account's assessment would
        # confirm that the id exists.
        raise
    except Exception as exc:  # noqa: BLE001 - a named state, not a 500
        # An unreadable M2 link degrades the section with a reason. It is not
        # "no measurement": we did not look successfully.
        binding_code = getattr(exc, 'code', None) or type(exc).__name__

    if binding_code is None and not m2_id:
        # The record exists and is owned, but no confirmed M2 business statement
        # is bound, so no campaign can exist. This is the report's own
        # NO_M2_LINK state, reported rather than guessed at.
        binding_code = 'NO_M2_LINK'
    elif m2_id:
        try:
            binding = service.explanation_binding(actor, UUID(str(m2_id)))
        except CqRefused as exc:
            if exc.code in _AUTHORIZATION_REFUSALS:
                raise
            binding_code = exc.code
        except Exception as exc:  # noqa: BLE001 - a named state, not a 500
            binding_code = type(exc).__name__

    campaign_id = (binding or {}).get('campaign_id')

    # Same selection policy as ``chart-previews``: newest cutoff per slot, with
    # the number of competing revisions reported so a reader can see that the
    # evidence was chosen rather than assume it was unique.
    latest: dict[str, dict] = {}
    competing: dict[str, int] = {}
    for entry in (binding or {}).get('snapshots') or []:
        slot = entry.get('slot_id')
        if not slot:
            continue
        competing[slot] = competing.get(slot, 0) + 1
        current = latest.get(slot)
        if current is None or _snapshot_order(entry) > _snapshot_order(current):
            latest[slot] = entry

    preview_service = get_ee01_preview_service(user) if preview_enabled else None

    questions = []
    for question_id in registry.questions:
        try:
            source = cqs.source_for(question_id)
        except ChartRefused as exc:
            questions.append({
                'question_id': question_id,
                'state': 'CONTRACT_UNAVAILABLE',
                'reason_code': exc.code,
                'chart_supported': False,
            })
            continue

        entry = registry.question(question_id)
        item = source.question
        # ``QuestionEntry`` carries only what the renderer needs, so the
        # declared research objective is read from the same verified bytes
        # rather than opening a second, unchecked path to the contract.
        declared = raw_question(question_id) or {}
        frozen = latest.get(question_id)
        row = {
            'question_id': question_id,
            'title': str(item.get('stem') or ''),
            'construct_id': str(item.get('construct') or ''),
            'response_kind': str(item.get('type') or ''),
            'report_sections': list(source.report_sections),
            'instrument_gate': source.gate,
            'chart_supported': source.supported,
            'research_objective': str(declared.get('research_objective') or ''),
            'permitted_claim': (entry.permitted_claim if entry else ''),
            'prohibited_inference': (entry.prohibited_inference if entry else ''),
            'coverage_limitation': str(item.get('coverage_limitation') or ''),
            'state': None,
            'reason_code': None,
            'snapshot': None,
            'denominator': None,
            'spec': None,
            'admission': {'status': 'HELD', 'real_reportable': False},
            # Filled below, once the row's spec (and therefore the evidence hash
            # the narrative must match) is known.
            'explanation': None,
        }

        if frozen is not None:
            row['snapshot'] = {
                'snapshot_id': frozen.get('snapshot_id'),
                'cutoff': frozen.get('cutoff'),
                'question_version': frozen.get('question_version'),
                'admission_state': frozen.get('admission_state'),
                'candidates': competing.get(question_id, 1),
                'selection': SELECTION_POLICY,
            }

        # The state is a statement about this question, and the first true
        # statement wins. An unchartable contract comes first: it can never be
        # drawn, whatever evidence exists, so it must not be reported as
        # "not measured" — Q10 arrives only as per-feature slots (`Q10:<feature>`,
        # CX-11: EE-01 has no per-feature denominator), which never match a
        # question-level key, and calling that "nothing was measured" would be
        # false about a question that was asked. Then: nothing measured beats a
        # gate, a gate beats a routing outcome (it cannot be interpreted at all),
        # and a routing skip beats "measured but withheld" (V=0 is not a cohort).
        if not source.supported:
            row['state'] = 'NOT_CHARTABLE'
            row['reason_code'] = 'CHART_TYPE_UNSUPPORTED'
        elif frozen is None:
            row['state'] = 'NOT_MEASURED'
            row['reason_code'] = binding_code or 'NO_FROZEN_SNAPSHOT'
        elif source.render_state_override:
            row['state'] = source.render_state_override
            row['reason_code'] = source.gate or 'INSTRUMENT_GATE'
        elif str(frozen.get('admission_state') or '') == 'NOT_SHOWN':
            row['state'] = 'NOT_SHOWN'
            row['reason_code'] = 'NOT_SHOWN'
        else:
            row['state'] = 'MEASURED_HELD'
            row['reason_code'] = 'PUBLICATION_WITHHELD'

        if (preview_service is not None and frozen is not None
                and source.supported and campaign_id and m2_id):
            # The state the binding already decided. A routing skip is a fact
            # about the cohort, recorded in the store, so the spec below may
            # never upgrade it to "measured" — that is the difference between
            # "nobody was asked" and "the answers are withheld".
            prior_state = row['state']
            try:
                # The EE-01 store is keyed by the M2 assessment, not by the
                # marketplace record this route is addressed by.
                snapshot = preview_service.read(
                    actor, m2_id, campaign_id, frozen['snapshot_id'])
                readback = preview_service.report_readback(
                    actor, m2_id, campaign_id, frozen['snapshot_id'])
                if source.render_state_override:
                    override = source.render_state_override
                elif str(snapshot.get('status')) == 'NOT_SHOWN':
                    override = None
                else:
                    override = 'SYNTHETIC_PREVIEW_ONLY'
                spec = from_ee01(
                    snapshot, readback,
                    dict(source.question,
                         report_sections=list(source.report_sections)),
                    title=f'{question_id} · '
                          f'{source.question.get("construct") or "diagnostic"}',
                    labels=source.labels,
                    render_state_override=override,
                )
            except CqRefused as exc:
                if exc.code in _AUTHORIZATION_REFUSALS:
                    raise
                row['reason_code'] = exc.code
            except ChartRefused as exc:
                row['reason_code'] = exc.code
            except ValueError as exc:
                logger.warning('question chart %s refused: %s: %s',
                               question_id, type(exc).__name__, str(exc)[:400])
                row['reason_code'] = getattr(exc, 'code', 'CHART_SPEC_INVALID')
            else:
                # The row's state is taken from the spec the contract actually
                # produced, not from the fact that a conversion succeeded.
                # A refused measurement still converts to a spec — `from_ee01`
                # emits the counts with a `NOT_SHOWN` or a missing-stimulus
                # render state — so calling every converted row "measured"
                # labelled Q02 (S=0, V=0) and Q05 (no approved stimulus) as
                # measured, which is the one thing their contracts deny.
                render = str(getattr(spec, 'render_state', '') or '')
                if prior_state == 'NOT_SHOWN' or render == 'NOT_SHOWN':
                    # A routing skip outranks a successful conversion: the
                    # question was never presented, so there is no cohort.
                    row['state'] = 'NOT_SHOWN'
                    row['reason_code'] = 'NOT_SHOWN'
                elif render in ('SYNTHETIC_PREVIEW_ONLY', 'RENDERABLE'):
                    row['state'] = 'MEASURED'
                    row['reason_code'] = None
                elif render == 'UNAVAILABLE_MISSING_APPROVED_STIMULUS':
                    row['state'] = 'UNAVAILABLE_MISSING_APPROVED_STIMULUS'
                    row['reason_code'] = source.gate or render
                elif render == 'UNAUTHORIZED_CLAIM':
                    row['state'] = 'UNAUTHORIZED_CLAIM'
                    row['reason_code'] = render
                else:
                    # `WITHHELD_NOT_AUTHORIZED`, `NOT_ESTIMABLE` and anything
                    # else the contract invents: the evidence exists and may not
                    # be disclosed as a distribution.
                    row['state'] = 'MEASURED_HELD'
                    row['reason_code'] = render or 'PUBLICATION_WITHHELD'
                row['spec'] = spec.model_dump(mode='json')
                row['denominator'] = {
                    'q': snapshot.get('q'), 's': snapshot.get('s'),
                    'a': snapshot.get('a'), 'v': snapshot.get('v'),
                }

        # The narrative slot, read through the same service that produced the
        # spec above so the two name the same evidence hash. A row with no spec
        # still gets a state: "no explanation" and "no chart" are separate
        # facts, and the report prints both.
        row['explanation'] = _row_explanation(
            user, service, preview_service,
            m2_id=m2_id, campaign_id=campaign_id, entry=frozen,
            question_id=question_id,
            drawable_hash=(row['spec'] or {}).get('evidence_context_hash')
            if row['spec'] else None)
        questions.append(row)

    # Resolve the frozen release, never the current Stage 4 design pool. A pool
    # may change after fielding; it is not the instrument respondents answered.
    dynamic_binding={'status':'UNAVAILABLE','reason_code':binding_code}
    research_limitations=[]
    technical_summary=None
    objective_explanations={'state':'UNAVAILABLE','objectives':[]}
    objective_bundle=None
    if m2_id and binding and binding.get('release_id'):
        try:
            from sqlalchemy import text
            from sitewise.domain.customer_questionnaire import digest
            with service.connection(actor) as connection:
                release=connection.execute(text('SELECT r.* FROM cq_manifest_releases r '
                    'JOIN cq_campaigns c ON c.release_id=r.id WHERE c.id=:c '
                    'AND c.assessment_id=:a AND c.owner_user_id=:u'),
                    {'c':campaign_id,'a':m2_id,'u':actor}).mappings().one()
                released=release['manifest_json']
                adopted_design=((release['policy_json'].get('confirmed_pool_transitions') or {}).get('design') or {})
                adopted_requirements=(adopted_design.get('ready_set_policy') or {}).get('requirements') or []
                research_limitations=[r['requirement_id']+': '+r['construct']+' — '+r['unavailable_reason']
                    for r in adopted_requirements if r.get('unavailable_reason')]
                if released.get('synthetic_test'):
                    research_limitations.insert(0,'Synthetic technical testing only. These responses do not establish customer demand or market preference; production report admission remains held.')
                    research_limitations.append('EVIDENCE_INSUFFICIENT submissions do not establish complete six-objective coverage. O02 alternative versions retain separate response codes and measurements; no psychometric equivalence is claimed.')
                if str(release['id'])!=str(binding['release_id']) or digest(released)!=release['manifest_hash']:
                    raise CqRefused('REPORT_RELEASE_INTEGRITY_INVALID',503)
                assignments={r['slot_id']:r['content_hash'] for r in connection.execute(
                    text('SELECT slot_id,content_hash FROM cq_question_assignments WHERE release_id=:r'),
                    {'r':release['id']}).mappings()}
                for item in released['questions']:
                    if assignments.get(item['id'])!=digest(item):
                        raise CqRefused('REPORT_ASSIGNMENT_INTEGRITY_INVALID',503)
            released_ids={q['id'] for q in released['questions']}
            questions=[q for q in questions if q['question_id'] in released_ids]
            for item in released['questions']:
                if not item['id'].startswith('v7:'):continue
                measurement=item.get('measurement_specification') or {}
                dynamic={'question_id':item['id'],'question_version':item['version'],
                    'title':item['wording']['EN'],'research_objective':item.get('objective_id',item['validation'].get('objective_id','')),
                    'objective_id':item.get('objective_id',item['validation'].get('objective_id')), 'construct_id':measurement.get('construct',''),
                    'question_purpose':item.get('question_purpose',item['validation'].get('question_purpose')),
                    'response_kind':item['validation']['type'],'report_sections':[],
                    'chart_supported':item['validation']['type'] in ('single_select','multi_select','ordinal_single','nominal_single'),
                    'state':'NOT_MEASURED','reason_code':'EE01_AUTHORIZED_QUESTION_VERSION_SNAPSHOT_REQUIRED',
                    'snapshot':None,'spec':None,'denominator':None,
                    'admission':{'status':'HELD','real_reportable':False},
                    'coverage_limitation':'Question-version evidence only; no objective-level aggregation is inferred.'}
                frozen=latest.get(dynamic['question_id'])
                if frozen:
                    dynamic={**dynamic,'state':'MEASURED_HELD',
                        'reason_code':('EE01_QUESTION_VERSION_MEASUREMENT_AUTHORITY_REQUIRED'
                            if str(frozen.get('question_version'))==str(dynamic['question_version'])
                            else 'EE01_QUESTION_VERSION_SNAPSHOT_STALE'),
                        'snapshot':{'snapshot_id':frozen.get('snapshot_id'),
                                    'question_version':frozen.get('question_version')}}
                    if str(frozen.get('question_version'))==str(dynamic['question_version']):
                        try:
                            chart_service=(build_ee01_service(_synthetic_preview(user)) if preview_enabled else service)
                            measured=chart_service.dynamic_chart(actor,UUID(str(m2_id)),UUID(str(campaign_id)),
                                UUID(str(frozen['snapshot_id'])))
                            spec=measured['spec']
                            snap=measured['snapshot']
                            if preview_enabled and spec.get('source_provenance')=='SYNTHETIC_TEST':
                                from sitewise.project1.explanation_technical import offline_report_fixture
                                try:dynamic['offline_explanation']=offline_report_fixture(snap,spec)
                                except WorkflowHeld as exc:
                                    dynamic['offline_explanation']={'state':'UNAVAILABLE','reason_code':str(exc)}
                            dynamic['objective_evidence']={
                                'question_id':item['id'],'question_version':item['version'],
                                'question_text':item['wording']['EN'],'purpose':dynamic.get('question_purpose'),
                                'construct':measurement.get('construct'),'measurement_specification':measurement,
                                'measurement_rules':item['validation'].get('measurement_rules',{}),
                                'substantive_codes':item['validation'].get('substantive_codes',[]),
                                'exclusive_codes':item['validation'].get('exclusive_codes',[]),
                                'snapshot_id':str(snap['id']),'fingerprint':snap['fingerprint'],
                                'state':'NOT_SHOWN' if spec.get('render_state')=='NOT_SHOWN' else 'MEASURED',
                                'counts':{k:snap[k] for k in ('q','s','a','v')},'response_states':snap.get('counts_json') or {},
                                'options':spec.get('options',[]),'origin':spec.get('source_provenance')}
                            # Preview disclosure is distinct from production report admission.
                            # Match the fixed-item inventory contract: MEASURED means drawable,
                            # while spec.admission still holds synthetic production findings.
                            drawable=spec.get('render_state') in ('RENDERABLE','SYNTHETIC_PREVIEW_ONLY')
                            dynamic.update(spec=spec,admission=measured['admission'],
                                state=('MEASURED' if drawable else 'NOT_SHOWN'
                                    if spec.get('render_state')=='NOT_SHOWN' else 'MEASURED_HELD'),
                                construct_id=spec.get('construct_id'),
                                response_kind=spec.get('response_kind'),
                                report_sections=spec.get('report_sections'),
                                denominator={k:measured['snapshot'].get(k) for k in ('q','s','a','v')},
                                reason_code=measured['reason_code'])
                        except CqRefused as exc:dynamic['reason_code']=exc.code
                dynamic['explanation']=_row_explanation(
                    user,service,preview_service,m2_id=m2_id,campaign_id=campaign_id,
                    entry=frozen,question_id=dynamic['question_id'],
                    drawable_hash=(dynamic.get('spec') or {}).get('evidence_context_hash'))
                questions.append(dynamic)
            dynamic_binding={'status':'READ','released_question_count':len(released['questions']),
                             'release_id':str(release['id']),'manifest_hash':release['manifest_hash'],
                             'reason_code':None,'fielding_authorized':False}
            # Owner deferred objective synthesis: preserve question-driven
            # measurement/explanation; objective IDs are presentation groups.
            if release['source_class']=='SYNTHETIC_FIXTURE' and preview_enabled:
                # Same owner-bound EE-01 principal and exact frozen campaign.
                with (preview_service or service).connection(actor) as connection:
                    totals=connection.execute(text("""SELECT count(*) AS sessions,
                        count(distinct respondent_user_id) AS respondents,
                        count(*) FILTER (WHERE state='SUBMITTED') AS submitted
                        FROM cq_sessions WHERE campaign_id=:c AND release_id=:r"""),
                        {'c':UUID(str(campaign_id)),'r':release['id']}).mappings().one()
                    receipts=connection.execute(text('SELECT count(*) FROM cq_submission_receipts r JOIN cq_sessions s ON s.id=r.session_id WHERE s.campaign_id=:c AND s.release_id=:r'),
                        {'c':UUID(str(campaign_id)),'r':release['id']}).scalar()
                technical_summary={**dict(totals),'submission_receipts':receipts,
                    'source':'PERSISTED_SYNTHETIC_RUNTIME','campaign_id':str(campaign_id),
                    'release_id':str(release['id']),'production_admitted':False}
        except Exception as exc:
            # Never present the fixed fallback as the release when its frozen
            # inventory could not be verified.
            questions=[]
            dynamic_binding={'status':'UNAVAILABLE','reason_code':getattr(exc,'code',None) or type(exc).__name__}

    return {
        'contract_version': QUESTION_CHARTS_VERSION,
        'dynamic_question_binding':dynamic_binding,
        'research_limitations':research_limitations,
        'technical_summary':technical_summary,
        'objective_explanations':objective_explanations,
        'objective_evidence_bundle':objective_bundle,
        'assessment_id': str(assessment_id),
        'campaign_id': str(campaign_id) if campaign_id else None,
        'binding': {'status': 'READ' if binding else 'UNAVAILABLE',
                    'reason_code': binding_code},
        'preview': {'enabled': preview_enabled,
                    'reason_code': None if preview_enabled
                    else 'SYNTHETIC_PREVIEW_DISABLED'},
        'selection_policy': SELECTION_POLICY,
        'admission': {'status': 'HELD', 'real_reportable': False},
        # Stated once at the envelope as well as per row: a section that shows
        # thirteen "held" rows without saying why reads as thirteen separate
        # defects rather than one governance decision.
        'explanation': {
            'module_enabled': bool(settings.ee01_explanation_enabled),
            'reason_code': (None if settings.ee01_explanation_enabled
                            else 'EXPLANATION_MODULE_HOLD'),
            'message': (None if settings.ee01_explanation_enabled
                        else EXPLANATION_MODULE_MESSAGE),
        },
        'questions': questions,
    }
