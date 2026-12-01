"""Authenticated source-exact V3 justification review, no instrument activation."""
from typing import Annotated,Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Response
from pydantic import BaseModel,ConfigDict,Field
from sitewise.dependencies import AuthenticatedUser,require_entrepreneur,get_m2_scoped_db
from sitewise.api.v1.m2_route import M2SourceRoute
from sitewise.services.restored_v3_review import RestoredV3Review,ReviewRefused

router=APIRouter(route_class=M2SourceRoute)
Owner=Annotated[AuthenticatedUser,Depends(require_entrepreneur)]

def service(session=Depends(get_m2_scoped_db)): return RestoredV3Review(session)
Service=Annotated[RestoredV3Review,Depends(service)]

class Decision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    confirmation_id:UUID
    assessment_revision:int=Field(strict=True,ge=0)
    context_packet_hash:str=Field(pattern='^[0-9a-f]{64}$')
    justification_sha256:str=Field(pattern='^[0-9a-f]{64}$')
    decision:Literal['APPROVED','REJECTED']

def guarded(call):
    try:return call()
    except ReviewRefused as error:
        raise HTTPException(error.status,detail={'code':error.code,'message':error.code.replace('_',' ').capitalize()},headers={'Cache-Control':'no-store'}) from None

@router.get('/assessments/{assessment_id}/restored-v3-review')
def read(assessment_id:UUID,user:Owner,service:Service,response:Response):
    response.headers['Cache-Control']='no-store'
    return guarded(lambda:service.read(assessment_id,user.user_id))

@router.post('/assessments/{assessment_id}/restored-v3-justifications/{finding_key}/decision')
def decide(assessment_id:UUID,finding_key:str,request:Decision,user:Owner,service:Service,response:Response):
    response.headers['Cache-Control']='no-store'
    return guarded(lambda:service.decide(assessment_id,user.user_id,finding_key,request.model_dump()))

@router.get('/assessments/{assessment_id}/restored-v3-qg-preparation')
def qg_preparation(assessment_id:UUID,user:Owner,service:Service,response:Response):
    response.headers['Cache-Control']='no-store'
    return guarded(lambda:service.qg_preparation(assessment_id,user.user_id))
