"""Authenticated Stage 4 compatibility URLs.

Generation dispatches the original legacy individual fixed-option service. Existing
V7 storage, review and selection URLs remain compatible with historical data.
"""
from __future__ import annotations

from typing import Annotated,Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from sitewise.api.v1.project1_objective_proposals import (
    AuthorizedProposalStorageEngine,
)
from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
from sitewise.project1 import qg_v7_store
from sitewise.project1.contracts import WorkflowHeld
from sitewise.services import qg_v7_generation

router = APIRouter()

Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]
M2Engine = AuthorizedProposalStorageEngine


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirmation_id: UUID
    context_id: UUID
    #: Research objectives to generate for, e.g. ``["O03"]``. These are objective
    #: ids, not proposal ids: V7 evaluates the objective, not one proposal row.
    objective_ids: list[str] = Field(min_length=1, max_length=7)
    #: How many *new questions* are wanted. Not how many objectives to attempt.
    quantity: int = Field(strict=True, ge=1, le=20)
    model: str | None = None
    consent_id: UUID | None = None
    question_counts: dict[str,int] | None = None
    request_purposes: dict[str,list[str]] | None = None
    output_token_limit: Literal[4000,8000] = 4000


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: str = Field(pattern='^(APPROVED|REJECTED)$')
    note: str | None = Field(default=None, max_length=500)


class BulkDecisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    row_ids: list[UUID] = Field(min_length=1, max_length=50)
    decision: str = Field(pattern='^(APPROVED|REJECTED)$')


class ExecutionPreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    objective_ids: list[str] = Field(min_length=1, max_length=6)
    quantity: int = Field(default=5, ge=1, le=20)
    model: str | None = None
    question_counts: dict[str, int] | None = None
    request_purposes: dict[str,list[str]] | None = None
    output_token_limit: Literal[4000,8000] = 4000


class ExecutionConsentRequest(ExecutionPreviewRequest):
    manifest_sha256: str = Field(pattern='^[a-f0-9]{64}$')
    granted: bool
    request_id: UUID


@router.post('/assessments/{assessment_id}/qg-v7/execution-preview')
def execution_preview(assessment_id: UUID, payload: ExecutionPreviewRequest,
                      user: Owner, engine: M2Engine, response: Response):
    from sitewise.services import qg_v7_execution
    response.headers['Cache-Control'] = 'no-store'
    try:
        return qg_v7_execution.prepare(engine, actor_id=user.user_id,
            assessment_id=assessment_id, **payload.model_dump())
    except WorkflowHeld as exc:
        raise _refused(exc) from None


@router.post('/assessments/{assessment_id}/qg-v7/execution-consent')
def execution_consent(assessment_id: UUID, payload: ExecutionConsentRequest,
                      user: Owner, engine: M2Engine, response: Response):
    from sitewise.services import qg_v7_execution
    response.headers['Cache-Control'] = 'no-store'
    try:
        return qg_v7_execution.grant(engine, actor_id=user.user_id,
            assessment_id=assessment_id, **payload.model_dump())
    except WorkflowHeld as exc:
        raise _refused(exc) from None


def _refused(exc: WorkflowHeld) -> HTTPException:
    status = getattr(exc, 'status', 409)
    detail = getattr(exc, 'detail', None) or {}
    code = getattr(exc, 'code', str(exc))
    return HTTPException(status, detail={'code': code, **detail},
                         headers={'Cache-Control': 'no-store'})


@router.post('/assessments/{assessment_id}/qg-v7/generate')
def generate(assessment_id: UUID, payload: GenerateRequest, user: Owner,
             engine: M2Engine, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        from sitewise.services.legacy_qg_generation import generate as legacy_generate
        return legacy_generate(
            engine, actor_id=user.user_id, assessment_id=assessment_id,
            confirmation_id=payload.confirmation_id,
            context_id=payload.context_id,
            objective_ids=payload.objective_ids,
            quantity=payload.quantity, model=payload.model, consent_id=payload.consent_id, question_counts=payload.question_counts,request_purposes=payload.request_purposes,output_token_limit=payload.output_token_limit)
    except WorkflowHeld as exc:
        raise _refused(exc) from None


@router.get('/assessments/{assessment_id}/qg-v7/questions')
def questions(assessment_id: UUID, user: Owner, engine: M2Engine,
              response: Response):
    """Every persisted V7 question for this assessment, newest run first."""
    response.headers['Cache-Control'] = 'no-store'
    try:
        data = qg_v7_store.read(engine, actor_id=user.user_id,
                                assessment_id=assessment_id)
    except WorkflowHeld as exc:
        raise _refused(exc) from None
    return {'assessment_id': str(assessment_id),
            'runs': [{k: (str(v) if k in ('run_id', 'confirmation_id', 'created_at') else v)
                      for k, v in run.items()} for run in data['runs']],
            'questions': [{**{k: (str(v) if k in ('question_row_id', 'run_id', 'decided_by')
                                  else v) for k, v in q.items()}}
                          for q in data['questions'] if not q.get('superseded_by_question_id')],
            'historical_questions':[{**q,'question_row_id':str(q['question_row_id']),
                'run_id':str(q['run_id']),'decided_by':str(q['decided_by']) if q.get('decided_by') else None}
                for q in data['questions'] if q.get('superseded_by_question_id')]}


@router.get('/assessments/{assessment_id}/qg-v7/objectives')
def objectives(assessment_id: UUID, confirmation_id: UUID, context_id: UUID,
               user: Owner, engine: M2Engine, response: Response):
    """The canonical objectives this assessment can generate for.

    Canonical ids are the registry's (``O01``…``O06``), not the legacy admission
    spelling (``O1``…``O6``) and not ``proposal:<uuid>``. Stage 4 selects with
    these so the generation request names the objective the server evaluates.
    """
    response.headers['Cache-Control'] = 'no-store'
    from sitewise.project1.qg_v7_input import build_input
    try:
        source, provenance = build_input(
            engine, actor_id=user.user_id, assessment_id=assessment_id,
            bank='customer')
    except WorkflowHeld as exc:
        raise _refused(exc) from None
    if str(provenance['confirmation_id']) != str(confirmation_id):
        raise HTTPException(409, detail={'code': 'QG_V7_CONFIRMATION_MISMATCH'})
    if str(provenance['context_id']) != str(context_id):
        raise HTTPException(409, detail={'code': 'QG_V7_CONTEXT_MISMATCH'})
    holds = {}
    with engine.connect() as conn:
        qg_v7_generation._bind(conn,user.user_id)
        for objective in source.objectives:
            try:
                qg_v7_generation._authority(conn,assessment_id=assessment_id,
                    confirmation_id=confirmation_id,revision=provenance['revision'],
                    objective_id=objective.objective_id)
            except WorkflowHeld as exc:
                holds[objective.objective_id] = str(exc)
    return {
        'assessment_id': str(assessment_id),
        'confirmation_id': provenance['confirmation_id'],
        'context_id': provenance['context_id'],
        'revision': provenance['revision'],
        'objectives': [{
            'objective_id': o.objective_id,
            'name': o.name,
            'construct': o.construct_name,
            'requirements': list(o.measurement_requirements),
            'authorized': o.objective_authorized,
            'approved': o.objective_id not in holds,
            'revalidated': o.applicability_revalidated,
            'measurement_ready': o.measurement_ready,
            'exact_offer_required': o.exact_offer_required,
            'eligible': o.eligible() and o.measurement_ready and o.objective_id not in holds,
            'hold_reason': holds.get(o.objective_id) or ('MISSING_STIMULUS' if not o.measurement_ready else None),
            'execution_consent_required': True,
            'decision_ref': o.decision_ref,
        } for o in source.objectives],
        'data_conflicts': provenance['data_conflicts'],
    }


@router.post('/assessments/{assessment_id}/qg-v7/questions/{row_id}/decision')
def decide(assessment_id: UUID, row_id: UUID, payload: DecisionRequest,
           user: Owner, engine: M2Engine, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        row = qg_v7_store.decide(engine, actor_id=user.user_id,
                                 question_row_id=row_id, assessment_id=assessment_id,
                                 decision=payload.decision, note=payload.note)
    except WorkflowHeld as exc:
        raise _refused(exc) from None
    return {'question_row_id': str(row['question_row_id']),
            'state': row['state'], 'objective_id': row['objective_id'],
            'temp_key': row['temp_key']}


@router.post('/assessments/{assessment_id}/qg-v7/questions/decision')
def decide_many(assessment_id: UUID, payload: BulkDecisionRequest, user: Owner,
                engine: M2Engine, response: Response):
    """Bulk review only; this endpoint never selects or confirms pool membership.

    There is no batch artefact because the store has none: every row keeps its
    own decided_by/decided_at, so a bulk action is auditable per question and a
    later single-row change cannot rewrite the group's history.
    """
    response.headers['Cache-Control'] = 'no-store'
    decided, refused = [], []
    for row_id in payload.row_ids:
        try:
            row = qg_v7_store.decide(engine, actor_id=user.user_id,
                                     question_row_id=row_id, assessment_id=assessment_id,
                                     decision=payload.decision)
            decided.append(str(row['question_row_id']))
        except WorkflowHeld as exc:
            refused.append({'question_row_id': str(row_id),
                            'code': getattr(exc, 'code', str(exc))})
    return {'decision': payload.decision, 'decided': decided, 'refused': refused,
            'decided_count': len(decided), 'refused_count': len(refused)}


class PoolSelectionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    confirmation_id: UUID
    action: str = Field(pattern='^(SELECT|CONFIRM|DESELECT)$')
    expected_option_codes: list[str] = Field(default_factory=list, max_length=50)
    rationale: str = Field(min_length=1, max_length=500)


class InterpretationRevisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    expected_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    interpretation: str = Field(min_length=16,max_length=2000)
    rationale: str = Field(min_length=8,max_length=1000)


@router.post('/assessments/{assessment_id}/qg-v7/questions/{row_id}/interpretation-revision')
def interpretation_revision(assessment_id: UUID,row_id: UUID,payload: InterpretationRevisionRequest,
                            user: Owner,engine: M2Engine,response: Response):
    from sitewise.services.live_question_revision import revise_interpretation
    response.headers['Cache-Control']='no-store'
    try:
        return revise_interpretation(engine,actor_id=user.user_id,assessment_id=assessment_id,
            parent_question_id=row_id,**payload.model_dump())
    except WorkflowHeld as exc:raise _refused(exc) from None


@router.get('/assessments/{assessment_id}/qg-v7/selection')
def selection_read(assessment_id: UUID, user: Owner, engine: M2Engine, response: Response):
    from sitewise.services import v7_question_selection
    response.headers['Cache-Control'] = 'no-store'
    try:
        return v7_question_selection.read(engine, actor_id=user.user_id, assessment_id=assessment_id)
    except WorkflowHeld as exc:
        raise _refused(exc) from None


@router.post('/assessments/{assessment_id}/qg-v7/questions/{row_id}/selection')
def selection_record(assessment_id: UUID, row_id: UUID, payload: PoolSelectionRequest,
                     user: Owner, engine: M2Engine, response: Response):
    from sitewise.services import v7_question_selection
    response.headers['Cache-Control'] = 'no-store'
    try:
        return v7_question_selection.record(engine, actor_id=user.user_id,
            assessment_id=assessment_id, row_id=row_id, **payload.model_dump())
    except WorkflowHeld as exc:
        raise _refused(exc) from None
