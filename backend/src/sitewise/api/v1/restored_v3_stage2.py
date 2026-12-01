"""Explicit owner-approved versioned transition; no old answers are copied."""
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import text
from sitewise.api.v1.m2_route import M2SourceRoute
from sitewise.dependencies import AuthenticatedUser,require_entrepreneur,get_m2_scoped_db
from sitewise.repositories.m2_repository import SqlModelM2Repository
from sitewise.repositories.m2_context_bindings import bind_restricted_principal
from sitewise.modules.decision_engine.domain.restored_v3_stage2 import VERSION
from sitewise.db.session import engine

router=APIRouter(route_class=M2SourceRoute)
class SwitchRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    marketplace_assessment_id:UUID
    expected_revision:int=Field(ge=0,strict=True)

@router.post('/assessments/{assessment_id}/restored-v3-switch')
def switch(assessment_id:UUID,body:SwitchRequest,
    user:Annotated[AuthenticatedUser,Depends(require_entrepreneur)],session=Depends(get_m2_scoped_db)):
    try:
        with engine.connect() as main:
            owned=main.execute(text('SELECT assessment_id FROM public.assessment WHERE assessment_id=:id AND user_id=:owner'),{'id':body.marketplace_assessment_id,'owner':user.user_id}).first()
        if not owned:raise HTTPException(404,'Assessment not found.')
        bind_restricted_principal(session,user.user_id)
        repo=SqlModelM2Repository(session)
        old=repo.get_assessment_for_update(assessment_id,user.user_id)
        if not old:raise HTTPException(404,'Assessment not found.')
        active=session.execute(text('SELECT * FROM public.m2_assessment_links WHERE marketplace_assessment_id=:id AND user_id=:owner AND revoked_at IS NULL FOR UPDATE'),{'id':body.marketplace_assessment_id,'owner':user.user_id}).mappings().first()
        if not active:raise HTTPException(409,'The active questionnaire binding changed. Reload before switching.')
        target=session.execute(text("SELECT * FROM public.m2_instrument_versions WHERE code='M2V3_RESTORED' AND version_tag=:v AND approval_state='AUTHORIZED'"),{'v':VERSION}).mappings().first()
        if not target:raise HTTPException(409,'The approved Restored V3 registration is not available.')
        if str(active['m2_assessment_id'])!=str(assessment_id):
            current=repo.get_assessment(active['m2_assessment_id'],user.user_id)
            if current and current['instrument_id']==target['id']:
                return {'m2_assessment_id':current['id'],'replayed':True,'historical_assessment_id':assessment_id}
            raise HTTPException(409,'The active questionnaire binding changed. Reload before switching.')
        if old['instrument_id']==target['id']:
            return {'m2_assessment_id':assessment_id,'replayed':True}
        if old['revision']!=body.expected_revision:raise HTTPException(409,'The old questionnaire changed. Reload before switching.')
        fresh=repo.create_assessment(target['id'],user.user_id)
        session.execute(text("UPDATE public.m2_assessment_links SET revoked_at=now(),revoked_by=:owner,revoke_reason='OWNER_APPROVED_RESTORED_V3_VERSIONED_SWITCH' WHERE link_id=:id AND revoked_at IS NULL"),{'owner':user.user_id,'id':active['link_id']})
        session.execute(text('INSERT INTO public.m2_assessment_links(m2_assessment_id,marketplace_assessment_id,user_id,created_by) VALUES(:m2,:mp,:owner,:owner)'),{'m2':fresh['id'],'mp':body.marketplace_assessment_id,'owner':user.user_id})
        session.commit()
        return {'m2_assessment_id':fresh['id'],'historical_assessment_id':assessment_id,'replayed':False,'instrument_version':VERSION,'historical_answers_preserved':True}
    finally:session.rollback()
