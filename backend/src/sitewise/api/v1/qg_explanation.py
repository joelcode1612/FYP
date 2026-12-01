"""HTTP surface for QG explanations. Read-only, plus audit-confirmation routes.

There is deliberately no POST that produces an explanation. An explanation of a
proposal is a pure function of the persisted record, so there is nothing for a
caller to submit and nothing to re-derive differently. A POST that asked for an
explanation would imply the caller could ask for a *different* one, which is the
one thing this capability must not offer.

The two POSTs that do exist cannot change an explanation. They record that a
person saw it (``DISPLAYED``) or reviewed it (``OWNER_REVIEWED``) — facts the
server cannot observe for itself, and facts that cannot be inferred from an API
response. Recording them is append-only and is a no-op until the audit migration
is installed, so neither route can fail an otherwise healthy read.

Status codes
------------
``200``  an explanation was rendered and every grounding check passed
``200``  an explanation was withheld, with a ``refusal_code`` naming why
``404``  the candidate does not exist, or belongs to another owner
``409``  an explanation was rendered but failed a grounding check

The 404-not-403 choice is the same one ``qg_candidate_read`` makes: a foreign
owner's candidate id must not be distinguishable from a missing one, or the route
becomes an existence oracle. The 409 is a conflict rather than a 500 because the
record is not broken — the explanation and the record disagree, and that is a
state a reviewer has to see rather than a retry.
"""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from sitewise.api.v1.m2_route import M2SourceRoute
from sitewise.dependencies import AuthenticatedUser, M2Session, require_entrepreneur
from sitewise.project1 import qg_explanation_audit as audit
from sitewise.project1 import qg_explanation_service as service

router = APIRouter(route_class=M2SourceRoute)
Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]

NO_STORE = {'Cache-Control': 'no-store'}


def _engine(session: M2Session):
    """The engine behind the owner-scoped session, for a read that binds its own actor."""
    bind = getattr(session, 'bind', None)
    return getattr(bind, 'engine', bind)


def _provenance(engine, *, actor_id, assessment_id, candidate_id) -> dict:
    """The persisted candidate identity the explanation was computed from.

    Read separately from the explanation itself because the readback result
    deliberately carries only what a consumer needs; an audit row additionally
    needs the source fingerprint and candidate digest it was derived from.
    """
    try:
        with engine.connect() as conn:
            conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                         {'a': str(actor_id)})
            row = conn.execute(text(
                'select source_fingerprint, context_packet_hash, output_sha256, '
                'assessment_revision from public.m2_qg_candidates '
                'where candidate_id = :c and assessment_id = :s'),
                {'c': str(candidate_id), 's': str(assessment_id)}).mappings().first()
        return dict(row) if row else {}
    except Exception:  # noqa: BLE001 - provenance absence is reported by the adapter
        return {}


def _record(engine, *, user, assessment_id, candidate_id, result) -> dict:
    """Record the served fact, and say so honestly when it could not be recorded."""
    store = audit.engine_from_settings()
    if store is None:
        return audit.AuditRecord(False, reason=audit.TARGET_UNDECLARED).as_dict()
    provenance = _provenance(engine, actor_id=user.user_id,
                             assessment_id=assessment_id, candidate_id=candidate_id)
    return audit.record_explanation(
        store, actor_id=user.user_id, result=result, provenance=provenance).as_dict()


class AuditEventRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    audit_id: UUID


@router.get('/assessments/{assessment_id}/qg-candidates/{candidate_id}/explanation')
def explain_qg_candidate(assessment_id: UUID, candidate_id: UUID, user: Owner,
                         session: M2Session, response: Response):
    """Explain one persisted QG candidate, or say precisely why it cannot be explained."""
    try:
        result = service.explain_candidate(
            _engine(session), actor_id=user.user_id, assessment_id=assessment_id,
            candidate_id=candidate_id)
    except SQLAlchemyError:
        raise HTTPException(503, detail={'code': 'QG_EXPLANATION_READ_UNAVAILABLE'})

    if result['refusal_code'] == service.WITHHELD_NOT_FOUND:
        # Same shape as a missing row on purpose: no existence oracle.
        raise HTTPException(404, detail={'code': service.WITHHELD_NOT_FOUND})

    response.headers.update(NO_STORE)

    recorded = _record(_engine(session), user=user, assessment_id=assessment_id,
                       candidate_id=candidate_id, result=result)

    if result['explanation_state'] == 'REFUSED':
        raise HTTPException(409, detail={
            'code': result['refusal_code'] or 'QG_EXPLANATION_NOT_GROUNDED',
            'grounding': result['grounding'],
            'audit': recorded,
        })

    return {**result, 'audit': recorded}


@router.post('/assessments/{assessment_id}/qg-candidates/{candidate_id}/explanation/displayed')
def confirm_displayed(assessment_id: UUID, candidate_id: UUID, body: AuditEventRequest,
                      user: Owner, response: Response):
    """Record that the frontend actually presented this explanation.

    This is the only proof of display the system accepts. It is not inferred from
    the GET above: a response that reached a client which then failed to render it
    is not a displayed explanation, and treating delivery as display would make
    the distinction the audit exists to preserve meaningless.
    """
    response.headers.update(NO_STORE)
    store = audit.engine_from_settings()
    if store is None:
        return {'contract_version': audit.AUDIT_CONTRACT, 'recorded': False,
                'reason': audit.TARGET_UNDECLARED, 'audit_id': str(body.audit_id)}
    record = audit.record_event(store, actor_id=user.user_id, audit_id=body.audit_id,
                                event_kind=audit.EVENT_DISPLAYED,
                                detail={'surface': 'stage4-question-review',
                                        'candidate_id': str(candidate_id)})
    return {**record.as_dict(), 'audit_id': str(body.audit_id)}
