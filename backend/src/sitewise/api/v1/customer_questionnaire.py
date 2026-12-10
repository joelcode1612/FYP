"""Authenticated CQ application API; production fielding is default-held."""
import logging
from contextlib import contextmanager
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
    # There is no runtime switch: whether this caller may participate is decided
    # per release by the authority adapter inside the service, not here.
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
    # The configured login may be an existing nonprivileged member of the
    # NOLOGIN role. Ee01Service establishes and verifies that effective role
    # inside every transaction; a privileged login is explicitly refused.
    if url.drivername!='postgresql+psycopg2' or url.database!=settings.ee01_expected_database or not url.username:
        raise HTTPException(503,detail={'code':'EE01_DATABASE_TARGET_UNVERIFIED'})
    return Ee01Service(_ee01_engine(raw),synthetic_preview=synthetic_preview)


@lru_cache(maxsize=2)
def _ee01_engine(raw):
    from sqlalchemy import create_engine
    return create_engine(raw,hide_parameters=True,pool_pre_ping=True)


Ee01=Annotated[object,Depends(get_ee01_service)]


@contextmanager
def _publication_routing_session(actor):
    from sitewise.db.routing_session import routing_session_for
    try:
        with routing_session_for(actor) as session:
            yield session
    except WorkflowHeld as exc:
        raise CqRefused(str(exc),503) from None


def _compile_routing_gates(*, policy, assessment_id, revision, question_ids,
                           expected_versions, actor_id):
    """Compile adopted routing rules into this release's policy.

    Runs on the application principal, in its own short transaction, *before* the
    publication transaction opens: ``p1_cq_publisher`` holds no privilege on
    schema ``project1``, and widening it so it could read design records would
    undo the separation DD-096 introduced. The result is frozen into the release,
    so nothing is re-read while a respondent is answering.
    """
    from sqlalchemy import text
    from sitewise.project1.contracts import WorkflowHeld
    from sitewise.db.m2_session import m2_session_for
    from sitewise.project1 import routing_design_compiler as compiler
    try:
        owner=UUID(str(actor_id))
    except (ValueError,TypeError):
        raise CqRefused('CQ_PUBLICATION_ACTOR_REQUIRED',401) from None
    with m2_session_for(owner) as m2:
        owned=m2.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments '
            'WHERE id=:a AND owner_user_id=:u'),{'a':str(assessment_id),'u':str(owner)}).first()
        if not owned:raise CqRefused('CQ_PUBLICATION_ASSESSMENT_NOT_FOUND',404)
        if tuple(owned)!=(revision,revision):raise CqRefused('CQ_PUBLICATION_SOURCE_STALE',409)
    with _publication_routing_session(owner) as session:
        dynamic=[qid for qid in question_ids if qid.startswith('v7:')]
        if dynamic:
            from copy import deepcopy
            from sitewise.db.m2_session import get_m2_engine
            from sitewise.services.confirmed_routing_policy import assemble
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
    """Publication, deliberately independent of respondent participation.

    Publication and fielding are different operations with different
    principals: publication writes the instrument, it does not field it. Gating
    publication on a respondent switch is what made the Publish Questionnaire
    button permanently dead (DD-096), and the switch itself was retired on
    2026-12-10. The real gate is ``get_publication_engine()``, which refuses
    unless the DSN names ``p1_cq_publisher`` and the declared database, so a
    deployment without the principal fails closed with
    ``CQ_PUBLICATION_TARGET_UNVERIFIED``.
    """
    from sitewise.repositories.cq_repository import PostgresCqStore,get_publication_engine
    from sitewise.services.cq_publication_service import PublicationService
    from sitewise.services.dynamic_cq_publication import DynamicPublicationService
    return DynamicPublicationService(PublicationService(PostgresCqStore(get_publication_engine()),
                              rule_reader=_compile_routing_gates))


def get_collection_state_service():
    """Respondent target, progress and report eligibility (DD-097).

    Runs as ``p1_ee01_runtime`` — the CQ *write* principal — not the publisher
    and not the M2 read-only login. Publishing starts a collection; configuring
    and ending one is a different act with a different principal, which is why
    the migration grants the publisher SELECT only.

    The configured login is allowed to be a nonprivileged member of that NOLOGIN
    role, the same path ``get_cq_engine`` and ``bind_cq_principal`` already use
    for respondent sessions. Requiring the DSN username to literally be the
    role name made every collection read unavailable in the deployed database.

    The *target* is not a second fact. ``CQ_EXECUTION_DATABASE_URL`` and
    ``EE01_DATABASE_URL`` can only ever repeat ``DATABASE_URL``, and when both
    were unset -- the normal local state -- every collection call refused with
    ``CQ_COLLECTION_STATE_TARGET_UNVERIFIED`` even though the role existed and
    the database was the same one. Reading progress, setting a respondent
    target and End Collection were all unavailable for that reason alone.

    So a configured DSN is still validated exactly as before and used, and
    otherwise the authoritative ``DATABASE_URL`` is used and the principal is
    assumed per transaction by ``bind_cq_principal``. Nothing is assumed about
    *authority*: if ``p1_ee01_runtime`` cannot be assumed, the binding refuses
    rather than reading or writing as the wrong principal.
    """
    from sqlalchemy.engine import make_url
    from sitewise.repositories.cq_repository import get_cq_engine
    from sitewise.services.cq_collection_state_service import CollectionStateService
    raw=(settings.cq_execution_database_url.get_secret_value()
         or settings.ee01_database_url.get_secret_value())
    if raw:
        try:
            url=make_url(raw)
        except (ValueError,TypeError):
            raise HTTPException(503,detail={'code':'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'}) from None
        if (url.drivername!='postgresql+psycopg2'
                or url.database!=settings.ee01_expected_database
                or not url.username):
            raise HTTPException(503,detail={'code':'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'})
    else:
        from sitewise.db.targets import verified_research_url
        try:
            verified_research_url(settings.database_url)
        except (ValueError,TypeError):
            raise HTTPException(503,detail={'code':'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'}) from None
    return CollectionStateService(get_cq_engine())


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
    result=call(response,lambda:service.publish(
        str(assessment_id),user.user_id,
        expected_revision=body.expected_revision,
        expected_manifest_hash=body.expected_manifest_hash,
        **({'synthetic_run_id':body.synthetic_run_id} if body.synthetic_run_id else {})))
    # PUB-V2-07: the target the owner configured before publishing is carried
    # into the campaign the publication transaction just created. Separate
    # transaction, separate principal (the publisher may not configure a
    # collection), and after the commit -- so a failure here cannot roll back a
    # written release, and an already-configured campaign is never overwritten.
    campaign=(result or {}).get('campaign') or {}
    if isinstance(result,dict) and campaign.get('campaign_id'):
        try:
            from sitewise.services.cq_publication_target_service import carry_into_campaign
            result['respondent_target']=carry_into_campaign(
                user.user_id,assessment_id,campaign['campaign_id'])
        except Exception as exc:  # noqa: BLE001 - reporting must not fail a publish
            logger.warning('publication target handover failed: %s',type(exc).__name__)
            result['respondent_target']={'carried':False,
                'reason':'HANDOVER_FAILED','detail':type(exc).__name__}
    return result


@router.get('/assessments/{assessment_id}/campaigns/{campaign_id}/distribution')
def distribution_read(assessment_id:UUID,campaign_id:UUID,user:Owner,response:Response):
    """CP08: publication, distribution and respondent counts from records."""
    from sitewise.services import cq_distribution
    return call(response,lambda:cq_distribution.read_distribution(
        assessment_id=assessment_id,campaign_id=campaign_id,owner_user_id=user.user_id))


@router.post('/assessments/{assessment_id}/campaigns/{campaign_id}/distribution/retry')
def distribution_retry(assessment_id:UUID,campaign_id:UUID,user:Owner,response:Response):
    """CP08 Retry Distribution: idempotent re-run of authorisation + distribution.

    Reuses the same transaction boundary and principal as the publish path, so a
    retry can only add missing participant rows -- never a duplicate, never a
    second FIELDING event. An explicitly revoked campaign is reported as revoked
    and is not re-authorised.
    """
    from sitewise.services import cq_distribution
    def run():
        from sitewise.repositories.cq_repository import PostgresCqStore,get_cq_engine
        store=PostgresCqStore(get_cq_engine())
        with store.open(user.user_id) as unit:
            campaign=unit.campaign(campaign_id)
        if (campaign is None or str(campaign['assessment_id'])!=str(assessment_id)
                or str(campaign['owner_user_id'])!=str(user.user_id)):
            raise CqRefused('CQ_CAMPAIGN_NOT_FOUND',404)
        return cq_distribution.run_post_publication(
            assessment_id=assessment_id,campaign=campaign,owner_user_id=user.user_id,store=store)
    return call(response,run)


class PublicationTargetRequest(BaseModel):
    """The respondent target, configured before the campaign exists.

    Same bounds as ``CollectionTarget`` so there is one number and one range: a
    target accepted here and refused by the post-publication control would be two
    configurations wearing one label.
    """
    model_config=ConfigDict(extra='forbid')

    respondent_target:int=Field(ge=1,le=9999)
    request_id:UUID


@router.put('/assessments/{assessment_id}/publication/target')
def publication_set_target(assessment_id:UUID,body:PublicationTargetRequest,
                           user:Owner,response:Response):
    """Persist the respondent target before publication (PUB-V2-07).

    Deliberately independent of respondent participation for the same reason
    publication is: configuring how many respondents a study needs is a planning
    act, not fielding. It writes one row and starts nothing.
    """
    def _set():
        from sitewise.services.cq_publication_target_service import set_target
        return set_target(user.user_id,assessment_id,body.respondent_target,
                          body.request_id)
    return call(response,_set)


@router.get('/assessments/{assessment_id}/publication/target')
def publication_read_target(assessment_id:UUID,user:Owner,response:Response):
    """Read the configured respondent target and where it is bound."""
    def _read():
        from sitewise.services.cq_publication_target_service import read_target
        return read_target(user.user_id,assessment_id)
    return call(response,_read)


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
def measurement_report_readback(assessment_id:UUID,campaign_id:UUID,snapshot_id:UUID,user:Owner,
                                service:Ee01,collection:Collection,response:Response):
    """Report context, admitted only when the collection gate passes.

    The eligibility service is the single backend authority for both the Stage 5
    button and this direct report API. A caller cannot skip the UI and read a
    report before the saved respondent target and the existing integrity,
    readiness and authorization gates pass.
    """
    eligibility=collection.report_eligibility(user.user_id,assessment_id)
    if not eligibility.get('view_report_available'):
        reasons=eligibility.get('reasons') or ['CQ_REPORT_NOT_ELIGIBLE']
        raise CqRefused(reasons[0],409)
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
def availability(user:Actor,service:Service,response:Response):
    """Whether customer participation is open, and whether this account has one.

    Derived at request time, never asserted. The previous body returned a
    constant ``held / PRODUCTION_FIELDING_HOLD``, so a questionnaire that had
    been published and distributed still reported customer participation as
    unavailable -- the endpoint answered a policy question from 2026-11 that the
    release-bound authority has since superseded.

    The two questions are answered separately because they have different
    causes and different remedies:

    * runtime reachability -- is the CQ store answering at all?
    * account eligibility -- does this respondent hold an invitation that the
      release authority currently accepts?

    ``state`` therefore distinguishes the four cases the caller must not
    conflate: ``available`` (at least one usable invitation), ``empty`` (runtime
    fine, this account was never invited), ``unauthorized`` (invited, but the
    authority refuses -- for example a revoked campaign or a release whose
    FIELDING event was withdrawn) and ``unavailable`` (the store or authority
    could not answer).
    """
    response.headers['Cache-Control']='no-store'
    base={'contract_version':'cq-availability/2','production_fielding_authorized':False}
    try:
        listing=service.invitations(user.user_id)
    except CqRefused as exc:
        return {**base,'state':'unavailable','code':exc.code,
            'message':'Customer participation could not be determined from the current release state.',
            'invitation_count':0,'blockers':[exc.code]}
    except SQLAlchemyError:
        # A status probe must answer with a state, not an unhandled 500, but it
        # must not pretend the answer is "held" either: the store being
        # unreachable says nothing about whether fielding is authorised.
        logger.exception('CQ availability probe failed')
        return {**base,'state':'unavailable','code':'CQ_RUNTIME_UNAVAILABLE',
            'message':'The customer questionnaire store is unreachable.',
            'invitation_count':0,'blockers':['CQ_RUNTIME_UNAVAILABLE']}
    invitations=listing.get('invitations') or []
    if invitations:
        # Every element survived `_release(...,'participate')`, so a non-empty
        # list is exactly "this account can open a questionnaire".
        return {**base,'state':'available','code':None,
            'message':'A questionnaire is available to this account.',
            'invitation_count':len(invitations),
            'production_fielding_authorized':any(
                bool(i.get('production_fielding_authorized')) for i in invitations),
            'blockers':[]}
    blockers=[b.get('code') for b in (listing.get('availability_blockers') or []) if b.get('code')]
    if listing.get('state')=='held' or blockers:
        # Invited (or once invited) but refused: an authorisation answer, not a
        # runtime one, and not the same as never being invited.
        return {**base,'state':'unauthorized','code':blockers[0] if blockers else listing.get('code'),
            'message':'Customer participation is not authorised for this account.',
            'invitation_count':0,'blockers':blockers}
    return {**base,'state':'empty','code':'NO_INVITATION_FOR_ACCOUNT',
        'message':'No questionnaire has been distributed to this account.',
        'invitation_count':0,'blockers':[]}


@router.get('/invitations')
def invitations(user:Actor,response:Response,authority=Depends(get_cq_authority)):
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


class ParticipantByEmail(Strict):
    """CP-02: an entrepreneur invites a customer by the address they know.

    The respondent id is resolved server-side against active accounts only. The
    CQ principal cannot read `public.users`, so the lookup runs on the M2 engine
    and the invitation itself still goes through the normal release authority.
    """
    email:str=Field(min_length=3,max_length=254)


@router.post('/campaigns/{campaign_id}/participants/by-email')
def participant_by_email(campaign_id:UUID,body:ParticipantByEmail,user:Owner,service:Service,
                         response:Response):
    def run():
        from sqlalchemy import text as sql
        from sitewise.db.m2_session import get_m2_engine
        address=body.email.strip()
        if '@' not in address:raise CqRefused('CQ_RESPONDENT_NOT_FOUND',404)
        with get_m2_engine().connect() as conn:
            respondent=conn.execute(sql("SELECT user_id FROM public.users "
                "WHERE lower(email)=lower(:e) AND account_status='active'"),{'e':address}).scalar()
        if respondent is None:raise CqRefused('CQ_RESPONDENT_NOT_FOUND',404)
        return service.invite(campaign_id,respondent,user.user_id)
    return call(response,run)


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

    Deliberately independent of respondent participation: reading one's own
    target is not customer fielding, and gating it on a respondent switch is what
    made the Publish button dead (DD-096).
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
    from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
    # Reuse the same verified target/member-role contract as the normal reader.
    # The per-caller capability still requires an existing per-run preview grant.
    return build_ee01_service(SyntheticPreviewAuthorization.for_record(
        developer_user_id=user.user_id))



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
        # A retained constant, not an assertion about a measurement. This route
        # forces ``render_state_override='SYNTHETIC_PREVIEW_ONLY'`` on every
        # slot, so ``from_ee01`` can only emit a held admission here: no slot in
        # this response can be ADMITTED, and the envelope says so once instead of
        # per slot. The question-charts envelope (the production route) derives
        # its status from its rows; this one has nothing to derive from.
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


def _confirmed_concept(bcb) -> dict | None:
    """Confirmed concept/offer/segment for the reader-facing narrative.

    A read-only projection of the persisted business context; ``None`` when the
    row is absent, so the narrative falls back to the question wording rather
    than to an inferred concept.
    """
    if not bcb:
        return None
    from sitewise.project1.explanation_technical import entrepreneur_concept
    try:
        projected = entrepreneur_concept(dict(bcb))
    except (TypeError, ValueError, KeyError):
        return None
    return projected or None


def explanation_context_bundle(user, service=None, *, m2_id, campaign_id, snapshot_id,
                               question_id: str) -> dict | None:
    """Rebuild the exact server-held inputs for a reader-facing explanation.

    The writer and the reader must derive the same context packet from the same
    release assignment, confirmed business context, owner expectation and frozen
    measurement. Returning the question item, concept and response accounting as
    well lets the V2 production writer reuse the approved composition without a
    second implementation of the same binding rules. ``None`` means at least one
    authoritative input is unavailable or mismatched; the caller then refuses.
    """
    # CP08-V4 CP03: this used to return None unless ``cq_synthetic_preview_enabled``
    # was on. That flag defaults to false, and this function is called by the
    # *production* explanation writer (``Ee01ExplanationService.explain``), which
    # turns a None into ``EXPLANATION_CONTEXT_EXECUTION_BINDING_INVALID``. The
    # effect was that real campaigns could not generate explanations at all
    # unless synthetic testing was switched on -- a test-only switch gating
    # application functionality. The synthetic controls that legitimately remain
    # are the endpoint-level gates on the chart-preview and synthetic-inspection
    # routes, which serve developer diagnostics rather than respondents.
    if not m2_id or not campaign_id:
        return None
    actor = user.user_id
    from sqlalchemy import text
    from sitewise.domain.customer_questionnaire import digest
    from sitewise.project1.explanation_context import build_context
    from sitewise.project1.response_accounting import build_accounting
    from sitewise.db.m2_session import get_m2_engine
    try:
        with get_m2_engine().connect() as connection:
            connection.execute(text('SET TRANSACTION READ ONLY'))
            connection.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                               {'actor': str(actor)})
            release = connection.execute(text(
                'SELECT r.* FROM cq_manifest_releases r JOIN cq_campaigns c ON c.release_id=r.id '
                'WHERE c.id=:c AND c.assessment_id=:a AND c.owner_user_id=:u'),
                {'c': campaign_id, 'a': m2_id, 'u': actor}).mappings().one()
            released = release['manifest_json']
            assignment = released.get('assignment') or {}
            item = next((q for q in released.get('questions') or []
                         if q.get('id') == question_id), None)
            if item is None:
                return None
            assigned = connection.execute(text(
                'SELECT content_hash FROM cq_question_assignments WHERE release_id=:r AND slot_id=:s'),
                {'r': release['id'], 's': question_id}).scalar()
            if assigned != digest(item):
                return None
            current = connection.execute(text(
                'SELECT revision, confirmed_revision, owner_user_id FROM public.m2_assessments '
                'WHERE id=:a AND owner_user_id=:u'), {'a': m2_id, 'u': actor}).mappings().one_or_none()
            if not (current and current['revision'] == assignment.get('revision')
                    and current['confirmed_revision'] == assignment.get('revision')
                    and str(current['owner_user_id']) == str(assignment.get('owner_user_id'))):
                return None
            bcb = connection.execute(text(
                'SELECT context_id, assessment_id, owner_user_id, confirmation_id, '
                'assessment_revision, packet_hash, lifecycle_status, packet_json '
                'FROM public.m2_business_contexts WHERE context_id=:context AND assessment_id=:a '
                "AND owner_user_id=:u AND confirmation_id=:confirmation AND assessment_revision=:revision "
                "AND packet_hash=:hash AND lifecycle_status='PERSISTED'"), {
                    'context': assignment.get('context_id'), 'a': m2_id, 'u': actor,
                    'confirmation': assignment.get('confirmation_id'),
                    'revision': assignment.get('revision'),
                    'hash': assignment.get('context_packet_hash')}).mappings().one_or_none()
        if bcb is None:
            return None
        with get_m2_engine().connect() as owner_connection:
            owner_connection.execute(text('SET TRANSACTION READ ONLY'))
            owner_connection.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                                     {'actor': str(actor)})
            decision = owner_connection.execute(text(
                'SELECT DISTINCT ON (d.question_row_id) d.*, q.question_sha256 AS current_question_sha256 '
                'FROM public.m2_qg_v7_pool_decisions d JOIN public.m2_qg_v7_questions q '
                'ON q.question_row_id=d.question_row_id AND q.assessment_id=d.assessment_id '
                'AND q.owner_user_id=d.owner_user_id '
                'WHERE d.assessment_id=:a AND d.owner_user_id=:u AND d.question_row_id=:q '
                'ORDER BY d.question_row_id, d.event_no DESC'), {
                    'a': m2_id, 'u': actor,
                    'q': UUID(question_id.split(':', 1)[1])}).mappings().one_or_none()
        event = dict(decision) if decision else None
        if event and event.get('question_sha256') == event.get('current_question_sha256'):
            event['source_question_sha256'] = event['current_question_sha256']
        chart_service = service or build_ee01_service(_synthetic_preview(user))
        chart = chart_service.dynamic_chart(actor, UUID(str(m2_id)), UUID(str(campaign_id)),
                                            UUID(str(snapshot_id)))
        spec = chart['spec']
        # The approved V2 engine explains both controlled synthetic evidence and
        # genuine adopted customer evidence. The provenance vocabulary is an
        # explicit allow-list, not a wildcard: an unadopted or unrenderable source
        # cannot silently become an explanation input. Report admission stays a
        # separate governed decision and is never inferred from this binding.
        allowed_provenance = {'SYNTHETIC_TEST', 'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'}
        if (spec.get('source_provenance') not in allowed_provenance
                or spec.get('question_id') != question_id
                or str(spec.get('campaign_id')) != str(campaign_id)):
            return None
        context = build_context(assignment=assignment, release_id=str(release['id']),
                                manifest_hash=str(release['manifest_hash']),
                                campaign_id=str(campaign_id),
                                # The expectation binds to the question hash it was
                                # recorded against. Omitting it here downgrades the
                                # binding and changes the context hash, which is
                                # exactly how a "rebuilt" packet stops matching the
                                # one the explanation was written with.
                                question={**item, 'source_question_sha256':
                                          (event or {}).get('source_question_sha256')},
                                expectation=event, bcb=dict(bcb),
                                snapshot=chart['snapshot'], chart_spec=chart['spec'])
        with get_m2_engine().connect() as account_connection:
            account_connection.execute(text('SET TRANSACTION READ ONLY'))
            account_connection.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                                       {'actor': str(actor)})
            accounting = build_accounting(account_connection, campaign_id=campaign_id,
                                          slot_id=question_id, question=item,
                                          snapshot=chart['snapshot'])
        return {
            'context': context,
            'concept': _confirmed_concept(dict(bcb)),
            'accounting': accounting,
            'item': item,
            'assignment': assignment,
            'release_id': str(release['id']),
            'manifest_hash': str(release['manifest_hash']),
            'revision': int(assignment['revision']),
        }
    except (WorkflowHeld, CqRefused, KeyError, TypeError, ValueError, StopIteration):
        return None


def explanation_context_for(user, service, *, m2_id, campaign_id, snapshot_id,
                           question_id: str) -> dict | None:
    """Rebuild the context packet a stored reader-facing explanation was bound to."""
    bundle = explanation_context_bundle(
        user, service, m2_id=m2_id, campaign_id=campaign_id,
        snapshot_id=snapshot_id, question_id=question_id)
    return bundle['context'] if bundle else None


def _row_explanation(user, service, preview_service, *, m2_id, campaign_id,
                     entry, question_id: str, drawable_hash: str | None,
                     explanation_context: dict | None = None,
                     concept: dict | None = None) -> dict:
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
            expected_context_hash=entry.get('context_hash'),
            explanation_context=explanation_context)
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
    prompt_version = result.get('prompt_version')
    from sitewise.project1.explanation_context import PROMPT_VERSION as CONTEXT_PROMPT_VERSION
    from sitewise.project1.explanation_technical import ENTREPRENEUR_VERSIONS
    # Both context-bound prompts bind the narrative to the context packet, not to
    # the raw chart hash, so the comparison has to use the same value for both.
    context_bound = prompt_version in (CONTEXT_PROMPT_VERSION, *ENTREPRENEUR_VERSIONS)
    expected_drawable_hash = ((explanation_context or {}).get('context_hash')
        if context_bound else drawable_hash)
    if drawable_hash and context_hash != expected_drawable_hash:
        # The narrative and the drawn chart name different evidence. Printing it
        # under this chart would attach one measurement's prose to another's
        # bars, so the row reports the divergence instead of the prose.
        return _explanation_state('CHART_EXPLANATION_HASH_MISMATCH',
                                  state='BINDING_MISMATCH',
                                  context_hash=context_hash)
    envelope = _explanation_state(None, state='BOUND',
        context_hash=drawable_hash or context_hash, result=result)
    if prompt_version == CONTEXT_PROMPT_VERSION:
        from sitewise.project1.explanation_context import persisted_context_view
        try:
            envelope['context_aware_explanation'] = persisted_context_view(result, explanation_context)
        except WorkflowHeld as exc:
            return _explanation_state(str(exc), state='BINDING_MISMATCH')
    elif prompt_version in ENTREPRENEUR_VERSIONS:
        # The reader-facing narrative. Its sections are the model's own text,
        # formatted deterministically by the client; the audit result stays in
        # ``result`` for traceability and is not shown as report prose.
        from sitewise.project1.explanation_context import persisted_entrepreneur_view
        try:
            envelope['entrepreneur_explanation'] = persisted_entrepreneur_view(
                result, explanation_context, concept)
        except WorkflowHeld as exc:
            return _explanation_state(str(exc), state='BINDING_MISMATCH')
    return envelope


def build_question_charts(service, user, assessment_id, *, resolve_m2) -> dict:
    """Read the verified published inventory and question-specific evidence.

    Marketplace/M2 ownership, release and assignment integrity, snapshot
    selection, ChartSpec admission and synthetic preview checks remain separate
    authorities. The registry supplies existing fixed-item chart contracts;
    it never substitutes its catalogue for the released questionnaire. Final
    rows follow the persisted manifest order, including additional questions.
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
                # F02 / CP-R03: the row's admission is the one the spec carries,
                # not the literal asserted when the row was created. A converted
                # spec always names its own admission and the gates that hold
                # it; leaving the literal beside it meant every fixed item
                # reported a bare `HELD` with no reason, which reads the same
                # whether the section is not reportable, the floor is unset or
                # the gate is open.
                spec_admission = (row['spec'] or {}).get('admission')
                if isinstance(spec_admission, dict) and spec_admission.get('status'):
                    row['admission'] = spec_admission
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
    released_inventory_provenance=None
    research_limitations=[]
    technical_summary=None
    objective_explanations={'state':'UNAVAILABLE','objectives':[]}
    objective_bundle=None
    context_assignment=None
    confirmed_bcb=None
    v7_expectations={}
    current_confirmation=False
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
                context_assignment=released.get('assignment') or {}
                adopted_design=((release['policy_json'].get('confirmed_pool_transitions') or {}).get('design') or {})
                adopted_requirements=(adopted_design.get('ready_set_policy') or {}).get('requirements') or []
                research_limitations=[r['requirement_id']+': '+r['construct']+' — '+r['unavailable_reason']
                    for r in adopted_requirements if r.get('unavailable_reason')]
                if released.get('synthetic_test'):
                    research_limitations.insert(0,'Synthetic technical testing only. These responses do not establish customer demand or market preference; production report admission remains held.')
                    research_limitations.append('EVIDENCE_INSUFFICIENT submissions do not establish complete six-objective coverage. O02 alternative versions retain separate response codes and measurements; no psychometric equivalence is claimed.')
                if str(release['id'])!=str(binding['release_id']) or digest(released)!=release['manifest_hash']:
                    raise CqRefused('REPORT_RELEASE_INTEGRITY_INVALID',503)
                current=connection.execute(text('SELECT revision,confirmed_revision,owner_user_id '
                    'FROM public.m2_assessments WHERE id=:a AND owner_user_id=:u'),
                    {'a':m2_id,'u':actor}).mappings().one_or_none()
                current_confirmation=bool(current and current['revision']==context_assignment.get('revision')
                    and current['confirmed_revision']==context_assignment.get('revision')
                    and str(current['owner_user_id'])==str(context_assignment.get('owner_user_id'))
                    and str(m2_id)==str(context_assignment.get('assessment_id')))
                if current_confirmation:
                    bcb=connection.execute(text("SELECT context_id,assessment_id,owner_user_id,confirmation_id,"
                        "assessment_revision,packet_hash,lifecycle_status,packet_json "
                        "FROM public.m2_business_contexts WHERE context_id=:context "
                        "AND assessment_id=:a AND owner_user_id=:u AND confirmation_id=:confirmation "
                        "AND assessment_revision=:revision AND packet_hash=:hash "
                        "AND lifecycle_status='PERSISTED'"),{
                            'context':context_assignment.get('context_id'),'a':m2_id,'u':actor,
                            'confirmation':context_assignment.get('confirmation_id'),
                            'revision':context_assignment.get('revision'),
                            'hash':context_assignment.get('context_packet_hash')}).mappings().one_or_none()
                    confirmed_bcb=dict(bcb) if bcb else None
                # Read the newest authoritative owner decision per V7 question.
                # Missing/deferred schema yields an explicit unavailable comparison;
                # no frontend or release-manifest value is treated as an expectation.
                # Owner decisions belong to the existing M2 read connection.
                # The restricted EE-01 reader has no access to this table.
                from sitewise.db.m2_session import get_m2_engine
                with get_m2_engine().connect() as owner_connection:
                    owner_connection.execute(text('SET TRANSACTION READ ONLY'))
                    owner_connection.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                                             {'actor': str(actor)})
                    pool_table=owner_connection.execute(text("SELECT to_regclass('public.m2_qg_v7_pool_decisions')")).scalar()
                    decisions=owner_connection.execute(text("SELECT DISTINCT ON (d.question_row_id) d.*, "
                        "q.question_sha256 AS current_question_sha256 "
                        "FROM public.m2_qg_v7_pool_decisions d JOIN public.m2_qg_v7_questions q "
                        "ON q.question_row_id=d.question_row_id AND q.assessment_id=d.assessment_id "
                        "AND q.owner_user_id=d.owner_user_id WHERE d.assessment_id=:a AND d.owner_user_id=:u "
                        "ORDER BY d.question_row_id,d.event_no DESC"),{'a':m2_id,'u':actor}).mappings().all() if pool_table and current_confirmation else []
                    for decision in decisions:
                        event=dict(decision)
                        if event.get('question_sha256')==event.get('current_question_sha256'):
                            event['source_question_sha256']=event['current_question_sha256']
                        v7_expectations['v7:'+str(event['question_row_id'])]=event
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
                context_packet = None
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
                            # Context-aware demo only exists inside the already
                            # governed synthetic preview route. It is a deterministic
                            # template and never writes or admits a result.
                            if (preview_enabled and context_assignment and confirmed_bcb
                                    and spec.get('source_provenance')=='SYNTHETIC_TEST'):
                                try:
                                    from sitewise.project1.explanation_context import build_context, deterministic_demo
                                    event=v7_expectations.get(item['id'])
                                    bound_event=(event if event and event.get('source_question_sha256') else None)
                                    # The context packet is rebuilt here so the
                                    # persisted explanation can be re-validated.
                                    # It must be rebuilt from the SAME inputs the
                                    # write used, or its ``context_hash`` will
                                    # not equal the stored ``context_id`` and
                                    # every genuine result is refused as
                                    # EXPLANATION_CONTEXT_RESULT_BINDING_INVALID.
                                    # The writer
                                    # (tools/md03156_explanations.py) calls
                                    # ``build_context`` without ``routing`` or
                                    # ``admission``; both are hashed when
                                    # supplied, so passing them here changed the
                                    # hash and silently downgraded the section to
                                    # the deterministic offline template.
                                    context_packet=build_context(
                                        assignment=context_assignment,release_id=str(release['id']),
                                        manifest_hash=str(release['manifest_hash']),
                                        campaign_id=str(campaign_id),
                                        question={**item,'source_question_sha256':(
                                            bound_event or {}).get('source_question_sha256')},
                                        expectation=bound_event,bcb=confirmed_bcb,
                                        snapshot=snap,chart_spec=spec)
                                    dynamic['context_aware_explanation']=deterministic_demo(context_packet)
                                    dynamic['context_aware_explanation']['context_hash']=context_packet['context_hash']
                                    dynamic['context_aware_explanation']['context_version']=context_packet['context_version']
                                except (WorkflowHeld, ValueError, KeyError, TypeError) as exc:
                                    dynamic['context_aware_explanation']={'state':'UNAVAILABLE',
                                        'reason_code':str(exc)[:96], 'admitted':False,
                                        'real_reportable':False}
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
                    drawable_hash=(dynamic.get('spec') or {}).get('evidence_context_hash'),
                    explanation_context=context_packet,
                    concept=_confirmed_concept(confirmed_bcb))
                if dynamic['explanation'].get('context_aware_explanation'):
                    dynamic['context_aware_explanation'] = dynamic['explanation']['context_aware_explanation']
                if dynamic['explanation'].get('entrepreneur_explanation'):
                    dynamic['entrepreneur_explanation'] = dynamic['explanation']['entrepreneur_explanation']
                questions.append(dynamic)
            from sitewise.services import report_inventory_provenance as provenance
            # The released inventory is built from the verified release manifest
            # through the existing ``released_report_rows`` ordering (reused
            # verbatim inside ``build_inventory``). Every row it returns is a
            # released question, so the design/evidence distinction is explicit
            # rather than inferred by a consumer.
            released_inventory_provenance = provenance.build_inventory(
                released_questions=released['questions'], measured_rows=questions)
            questions = released_inventory_provenance['released_questions']
            dynamic_binding={'status':'READ','released_question_count':len(released['questions']),
                             'assessment_id':str(m2_id),
                             'release_id':str(release['id']),'manifest_hash':release['manifest_hash'],
                             'reason_code':None,'fielding_authorized':False}
            # Question measurements/explanations stay independent. Objective
            # identities remain metadata, not report aggregation groups.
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

    # A registry catalogue is not a published questionnaire. Do not present
    # its fixed inventory as a release when the actual release was unreadable.
    if dynamic_binding['status'] != 'READ':
        questions = []
    # The envelope must not assert a verdict its own rows contradict. Each row
    # already carries the admission the measurement produced; the envelope
    # summarises them instead of stating HELD unconditionally. Today A10 holds
    # every claim, so this reads HELD -- but it reads it rather than asserting
    # it, and a row that is later admitted is no longer invisible here.
    row_admissions = [q.get('admission') for q in questions
                      if isinstance(q.get('admission'), dict)]
    admitted_rows = [a for a in row_admissions if a.get('status') == 'ADMITTED']
    if not row_admissions:
        envelope_admission = {'status': 'HELD', 'real_reportable': False,
                              'reason_code': 'NO_RELEASED_QUESTION_ADMITTED',
                              'admitted_rows': 0, 'rows': 0}
    elif len(admitted_rows) == len(row_admissions):
        envelope_admission = {'status': 'ADMITTED', 'real_reportable': True,
                              'admitted_rows': len(admitted_rows),
                              'rows': len(row_admissions)}
    elif admitted_rows:
        # Some sections may be shown while others are held. That is a partial
        # report, not a blocked one and not a complete one.
        envelope_admission = {'status': 'PARTIAL', 'real_reportable': False,
                              'admitted_rows': len(admitted_rows),
                              'rows': len(row_admissions)}
    else:
        envelope_admission = {'status': 'HELD', 'real_reportable': False,
                              'admitted_rows': 0, 'rows': len(row_admissions)}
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
        'admission': envelope_admission,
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
        # The provenance of every identity this section shows. Kept beside the
        # rows so a consumer does not re-derive (and drift from) the
        # released-vs-design classification the backend already made.
        'released_inventory_provenance': released_inventory_provenance,
    }
