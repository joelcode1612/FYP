"""HTTP surface for QG explanations. Read-only, one route.

There is deliberately no POST here. An explanation of a proposal is a pure
function of the persisted record, so there is nothing for a caller to submit and
nothing to write. A POST would imply the caller could ask for a different
explanation, which is the one thing this capability must not offer.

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
from sqlalchemy.exc import SQLAlchemyError

from sitewise.api.v1.m2_route import M2SourceRoute
from sitewise.dependencies import AuthenticatedUser, M2Session, require_entrepreneur
from sitewise.project1 import qg_explanation_service as service

router = APIRouter(route_class=M2SourceRoute)
Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]

NO_STORE = {'Cache-Control': 'no-store'}


def _engine(session: M2Session):
    """The engine behind the owner-scoped session, for a read that binds its own actor."""
    bind = getattr(session, 'bind', None)
    return getattr(bind, 'engine', bind)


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

    if result['explanation_state'] == 'REFUSED':
        raise HTTPException(409, detail={
            'code': result['refusal_code'] or 'QG_EXPLANATION_NOT_GROUNDED',
            'grounding': result['grounding'],
        })

    return result
