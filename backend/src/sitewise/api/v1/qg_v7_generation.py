"""Authenticated Stage 4 compatibility URLs.

Generation dispatches the original legacy individual fixed-option service. Existing
V7 storage, review and selection URLs remain compatible with historical data.
"""
from __future__ import annotations

from contextlib import contextmanager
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
    objective_ids: list[str] = Field(min_length=1, max_length=20)
    #: How many *new questions* are wanted. Not how many objectives to attempt.
    quantity: int = Field(strict=True, ge=1, le=20)
    model: str | None = None
    consent_id: UUID | None = None
    question_counts: dict[str,int] | None = None
    request_purposes: dict[str,list[str]] | None = None
    #: A manual retry completes the eligible slots of an earlier campaign. The
    #: server validates the supplied slot plan against that cumulative scope;
    #: this is a binding, not a client-side claim about what is missing.
    recovery_of_campaign_id: UUID | None = None
    output_token_limit: Literal[4000,8000] = 4000


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: str = Field(pattern='^(APPROVED|REJECTED)$')
    note: str | None = Field(default=None, max_length=500)


class BulkDecisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    row_ids: list[UUID] = Field(min_length=1, max_length=50)
    decision: str = Field(pattern='^(APPROVED|REJECTED)$')


class RecoveryAcknowledgement(BaseModel):
    """The owner's decision about dispatches whose outcome the provider never confirmed.

    A dispatch that timed out may or may not have been billed, so its output
    cannot be claimed and its consumed authority cannot be refunded. Without an
    explicit decision the assessment stays held forever; this is that decision,
    and it is deliberately narrow.

    ``authorization_ids`` is the only field the caller owns, and it must name
    exactly the dispatches currently blocking the workflow (see
    ``GET .../qg-v7/generation-status`` → ``blocking_unknown_authorization_ids``).
    ``cumulative_dispatch_ceiling`` is optional: a caller cannot know the plan
    length before previewing, so the server derives it and discloses it in the
    manifest that is then granted.
    """

    model_config = ConfigDict(extra='forbid')
    decision: Literal['ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY']
    authorization_ids: list[UUID] = Field(min_length=1, max_length=200)
    cumulative_dispatch_ceiling: int | None = Field(default=None, ge=0)


class ExecutionPreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    objective_ids: list[str] = Field(min_length=1, max_length=20)
    quantity: int = Field(default=5, ge=1, le=20)
    model: str | None = None
    question_counts: dict[str, int] | None = None
    request_purposes: dict[str,list[str]] | None = None
    recovery_of_campaign_id: UUID | None = None
    output_token_limit: Literal[4000,8000] = 4000
    #: Present only when recovering an assessment whose previous dispatches ended
    #: with an unknown provider outcome. Supplying it is what makes the hold
    #: releasable; omitting it keeps the hold, so an ordinary preview still
    #: refuses rather than silently abandoning anything.
    recovery_acknowledgement: RecoveryAcknowledgement | None = None


class ExecutionConsentRequest(ExecutionPreviewRequest):
    manifest_sha256: str = Field(pattern='^[a-f0-9]{64}$')
    granted: bool
    request_id: UUID


def _execution_kwargs(payload: ExecutionPreviewRequest) -> dict:
    """Serialise the request for the service layer, normalising UUIDs to text.

    The service compares acknowledgement scopes against text ids read from the
    database, so a ``UUID`` would never match. Converting here keeps that
    comparison exact instead of relying on implicit coercion somewhere deeper.
    """
    data = payload.model_dump()
    ack = data.get('recovery_acknowledgement')
    if ack:
        ack['authorization_ids'] = [str(i) for i in ack.get('authorization_ids') or []]
    return data


@router.post('/assessments/{assessment_id}/qg-v7/execution-preview')
def execution_preview(assessment_id: UUID, payload: ExecutionPreviewRequest,
                      user: Owner, engine: M2Engine, response: Response):
    from sitewise.services import qg_v7_execution
    response.headers['Cache-Control'] = 'no-store'
    try:
        return qg_v7_execution.prepare(engine, actor_id=user.user_id,
            assessment_id=assessment_id, **_execution_kwargs(payload))
    except WorkflowHeld as exc:
        raise _refused(exc) from None


@router.post('/assessments/{assessment_id}/qg-v7/execution-consent')
def execution_consent(assessment_id: UUID, payload: ExecutionConsentRequest,
                      user: Owner, engine: M2Engine, response: Response):
    from sitewise.services import qg_v7_execution
    response.headers['Cache-Control'] = 'no-store'
    try:
        return qg_v7_execution.grant(engine, actor_id=user.user_id,
            assessment_id=assessment_id, **_execution_kwargs(payload))
    except WorkflowHeld as exc:
        raise _refused(exc) from None


def _refused(exc: WorkflowHeld) -> HTTPException:
    status = getattr(exc, 'status', 409)
    detail = getattr(exc, 'detail', None) or {}
    code = getattr(exc, 'code', str(exc))
    return HTTPException(status, detail={'code': code, **detail},
                         headers={'Cache-Control': 'no-store'})


@contextmanager
def _single_dispatch(engine, assessment_id):
    """Refuse a second generation pass for one assessment while one is running.

    The web client already holds its own in-flight flag, but the client is not
    the only caller: two tabs, a retry racing a status refresh, or a second
    device can reach this route at once. Each call plans its own campaign, so
    without a server-side guard both would dispatch the same slots -- a
    duplicate generation, which the fallback policy is careful to avoid one gate
    earlier.

    A session-scoped advisory lock is used rather than a table marker because
    the guard must cover the provider calls, which happen outside any single
    transaction. It is released in ``finally`` *and* the connection is closed,
    because a lock left on a pooled connection would outlive the request and
    block the next legitimate pass.

    The lock is keyed on the assessment, not on the confirmation: one assessment
    runs one generation campaign at a time. That is deliberately conservative --
    two scopes for the same assessment are still one dispatch budget.
    """
    from sqlalchemy import text

    key = 'qg-dispatch:' + str(assessment_id)
    connection = engine.connect()
    try:
        held = connection.execute(
            text('SELECT pg_try_advisory_lock(hashtextextended(:k,0))'),
            {'k': key}).scalar()
        if not held:
            raise WorkflowHeld('QG_EXECUTION_ALREADY_IN_PROGRESS')
        try:
            yield
        finally:
            connection.execute(
                text('SELECT pg_advisory_unlock(hashtextextended(:k,0))'),
                {'k': key})
            connection.commit()
    finally:
        connection.close()


@router.post('/assessments/{assessment_id}/qg-v7/generate')
def generate(assessment_id: UUID, payload: GenerateRequest, user: Owner,
             engine: M2Engine, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    try:
        from sitewise.services.legacy_qg_generation import generate as legacy_generate
        with _single_dispatch(engine, assessment_id):
            return legacy_generate(
                engine, actor_id=user.user_id, assessment_id=assessment_id,
                confirmation_id=payload.confirmation_id,
                context_id=payload.context_id,
                objective_ids=payload.objective_ids,
                quantity=payload.quantity, model=payload.model, consent_id=payload.consent_id,
                question_counts=payload.question_counts,
                request_purposes=payload.request_purposes,
                recovery_of_campaign_id=payload.recovery_of_campaign_id,
                output_token_limit=payload.output_token_limit)
    except WorkflowHeld as exc:
        raise _refused(exc) from None


@router.get('/assessments/{assessment_id}/qg-v7/generation-status')
def generation_status(assessment_id:UUID,confirmation_id:UUID,context_id:UUID,
                      user:Owner,engine:M2Engine,response:Response):
    from sitewise.services.qg_generation_status import read
    response.headers['Cache-Control']='no-store'
    try:return read(engine,actor_id=user.user_id,assessment_id=assessment_id,
                    confirmation_id=confirmation_id,context_id=context_id)
    except WorkflowHeld as exc:raise _refused(exc) from None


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
            # Rows from an earlier generation scope are kept for audit but are
            # not current questions. Reported as a count so the exclusion is
            # visible rather than a silent disappearance.
            'previous_generation_question_count': data.get('previous_generation_question_count', 0),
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
    from sitewise.project1.qg_v7_input import PURPOSE_READINESS_VERSION, build_input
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
                    objective_id=objective.objective_id,
                    restored_decisions=provenance.get('restored_decisions'))
            except WorkflowHeld as exc:
                holds[objective.objective_id] = str(exc)

    def readiness(objective):
        """Per-purpose verdicts plus the reason the missing one is missing.

        VALIDATION and EXPLORATION are separate constructs. ``eligible`` is true
        when *any* authorized purpose has its stimulus: holding the objective
        because one purpose is unavailable would suppress a measurement the
        declaration does support.
        """
        validation = bool(objective.measurement_ready)
        exploration = bool(objective.exploration_ready)
        detail = (provenance.get('objective_hold_details') or {}).get(objective.objective_id)
        return {
            'validation_ready': validation,
            'exploration_ready': exploration,
            'exploration_requirements': list(objective.exploration_requirements),
            'ready_purposes': [name for name, ok in
                               (('VALIDATION', validation), ('EXPLORATION', exploration)) if ok],
            'readiness_policy': PURPOSE_READINESS_VERSION,
            # The validation gap is reported even when exploration is usable, so
            # Stage 4 can explain what an exact offer would add.
            'validation_hold_reason': (None if validation
                                       else (detail or 'MISSING_STIMULUS')),
            'hold_reason': (holds.get(objective.objective_id)
                            or (detail if not (validation or exploration) else None)
                            or ('MISSING_STIMULUS'
                                if not (validation or exploration) else None)),
        }

    from sitewise.project1.additional_measurement_intents import coverage
    from sitewise.project1.qg_v7_input import load_confirmed_context
    intent_packet = load_confirmed_context(engine, actor_id=user.user_id, assessment_id=assessment_id)['packet']
    prior_questions = qg_v7_store.read(engine, actor_id=user.user_id, assessment_id=assessment_id)['questions']
    def intent_coverage(objective):
        intents = coverage(objective, intent_packet)
        for intent in intents:
            approved = [q for q in prior_questions if q['state']=='APPROVED'
                and q['question_json'].get('measurement_intent_id')==intent['intent_id']
                and str(q['confirmation_id'])==str(confirmation_id)
                and int(q['assessment_revision'])==int(provenance['revision'])]
            intent['approved_question_count'] = len(approved)
            intent['direct_measurement_count'] = len(approved) if intent['direct_construct_measurement'] else 0
            intent['coverage_status'] = 'APPROVED_ITEM' if approved else 'NO_APPROVED_ITEM'
        return intents
    rows = []
    from sitewise.services.qg_v7_execution import objective_execution_blockers
    with engine.connect() as conn:
        qg_v7_generation._bind(conn,user.user_id)
        execution_holds={o.objective_id:objective_execution_blockers(conn,o.objective_id)
                         for o in source.objectives}
    for o in source.objectives:
        verdict = readiness(o)
        rows.append({
            'objective_id': o.objective_id,
            'name': o.name,
            'construct': o.construct_name,
            'requirements': list(o.measurement_requirements),
            'authorized': o.objective_authorized,
            'execution_ready':not execution_holds[o.objective_id],
            'execution_blockers':execution_holds[o.objective_id],
            'execution_hold_reason':('Additional-objective generation requires support in the existing consent and authorization database contract.'
                if execution_holds[o.objective_id] else None),
            'approved': (o.objective_authorized and o.objective_id not in holds
                         and o.justification_decision in ('PERMANENT','APPROVED')),
            'revalidated': o.applicability_revalidated,
            'measurement_ready': o.measurement_ready,
            **verdict,
            'exact_offer_required': o.exact_offer_required,
            'eligible': (o.eligible()
                         and (o.measurement_ready or o.exploration_ready)
                         and o.objective_id not in holds),
            'execution_consent_required': True,
            'measurement_intents': intent_coverage(o),
            'decision_ref': o.decision_ref,
            'approval_provenance':o.authorization_provenance,
        })
    return {
        'assessment_id': str(assessment_id),
        'confirmation_id': provenance['confirmation_id'],
        'context_id': provenance['context_id'],
        'revision': provenance['revision'],
        'objectives': rows,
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


class ConfirmedSelectionItem(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question_id: str=Field(pattern=r'^v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
    expected_option_codes: list[str]=Field(min_length=1,max_length=50)

class ConfirmedSelectionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    confirmation_id: UUID
    expected_revision: int=Field(ge=0)
    expected_bcb_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_pool_fingerprint: str=Field(pattern=r'^[a-f0-9]{64}$')
    questions: list[ConfirmedSelectionItem]=Field(min_length=1,max_length=200)

@router.post('/assessments/{assessment_id}/qg-v7/confirmed-selection')
def confirmed_selection(assessment_id:UUID,payload:ConfirmedSelectionRequest,user:Owner,engine:M2Engine,response:Response):
    from sitewise.services.v7_question_selection import confirm_pool
    response.headers['Cache-Control']='no-store'
    try:return confirm_pool(engine,actor_id=user.user_id,assessment_id=assessment_id,**payload.model_dump())
    except WorkflowHeld as exc:raise _refused(exc) from None
