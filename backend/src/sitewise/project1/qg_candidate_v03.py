"""Additive source-only QG evaluation, separate from Draft 02 and AR runtime.

This first actual binding is held: it does not grant baseline source authority,
invent missing charges/location, or turn historical SIMQG into scientific proof.
"""
from typing import Literal
import json
import uuid
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.qg_v7_input import _bind, load_confirmed_context

VERSION = 'qg-v7-offline-03-candidate'
class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
class Evaluation(Strict):
    question_id: str
    decision: Literal['HOLD']
    reason: str = Field(min_length=1, max_length=350)
    source_refs: list[str] = Field(min_length=1)
class Coverage(Strict):
    objective_id: str
    potential: Literal['UNCERTAIN']
    approved: Literal['ABSENT']
    reason: str = Field(min_length=1, max_length=350)
    source_refs: list[str] = Field(min_length=1)
class Hold(Strict):
    objective_id: str
    requirement: str = Field(min_length=1, max_length=350)
    source_refs: list[str] = Field(min_length=1)
class ActualOutput(Strict):
    contract_version: Literal['qg-v7-offline-03-candidate']
    input_sha256: str
    question_evaluations: list[Evaluation] = Field(min_length=13, max_length=13)
    objective_coverage: list[Coverage] = Field(min_length=6, max_length=6)
    generated_questions: list[dict] = Field(max_length=0)
    unresolved_requirements: list[Hold] = Field(min_length=1)
    unresolved_conflict_refs: list[str] = Field(min_length=15, max_length=15)
    fielding_authorized: Literal[False]
    scientific_acceptance: Literal[False]

def validate_actual(source, output):
    out = ActualOutput.model_validate(output)
    def check(ok, code):
        if not ok:
            raise WorkflowHeld(code)
    check(out.input_sha256 == digest(source), 'QG03_INPUT_BINDING_MISMATCH')
    check([q.question_id for q in out.question_evaluations] == [q['id'] for q in source['baseline_questions']], 'QG03_BASELINE_COMPLETENESS')
    check([o.objective_id for o in out.objective_coverage] == [f'O{i:02}' for i in range(1,7)], 'QG03_FIXED_OBJECTIVE_COMPLETENESS')
    conflict_ids = {c['conflict_id'] for c in source['authority_conflicts']}
    unresolved_ids = {c['conflict_id'] for c in source['authority_conflicts'] if not c['resolution'].startswith('RESOLVED')}
    check(len(out.unresolved_conflict_refs) == len(set(out.unresolved_conflict_refs)) and set(out.unresolved_conflict_refs) == unresolved_ids, 'QG03_AUTHORITY_CONFLICTS')
    permitted = conflict_ids | {q['source_ref'] for q in source['baseline_questions']} | {f['source_ref'] for f in source['confirmed_facts']} | {'registry:P1-OBJECTIVE-REGISTRY-1.0', 'policy:QG03_HELD_ACTUAL_BINDING', 'stage3:current_decisions'}
    for row in [*out.question_evaluations, *out.objective_coverage, *out.unresolved_requirements]:
        check(set(row.source_refs) <= permitted, 'QG03_FABRICATED_SOURCE_REFERENCE')
    for hold in out.unresolved_requirements:
        check(hold.objective_id in {f'O{i:02}' for i in range(1,7)}, 'QG03_UNAUTHORIZED_ADDITIONAL_OBJECTIVE')
    return out

def persist_held(engine, *, actor_id, source, context, output, receipt, authorization_id):
    """One truthful LIVE run; no questions invented for an empty model result."""
    run_id = uuid.uuid5(uuid.NAMESPACE_URL, 'sitewise:qg03:'+str(authorization_id))
    with engine.begin() as conn:
        _bind(conn, actor_id)
        current = conn.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments WHERE id=:a AND owner_user_id=:owner FOR UPDATE'), {'a':context['assessment_id'],'owner':str(actor_id)}).mappings().one()
        if current['confirmed_revision'] != context['revision'] or current['revision'] != context['revision']:
            raise WorkflowHeld('QG03_REVISION_MOVED_AFTER_DISPATCH')
        conn.execute(text('''INSERT INTO public.m2_qg_v7_runs
            (run_id,assessment_id,owner_user_id,confirmation_id,assessment_revision,context_id,context_packet_hash,bcb_fingerprint,
             instrument_id,instrument_version,bank_fingerprint,input_sha256,output_sha256,prompt_version,prompt_sha256,
             qg_authorization_id,execution_mode,model_provider,model_requested,model_returned,contract_version,input_adapter_version,receipt_json)
            VALUES (:run,:assessment,:owner,:confirmation,:revision,:context,:packet,:packet,:instrument,:iv,:bank,:input,:output,
                    :pv,:ph,:auth,'LIVE','tokenharbor',:model,:returned,:version,'QG03-CUSTOMER-SOURCE-ONLY/1',CAST(:receipt AS jsonb))'''),
            {'run':str(run_id),'assessment':context['assessment_id'],'owner':str(actor_id),'confirmation':context['confirmation_id'],
             'revision':context['revision'],'context':context['context_id'],'packet':context['context_packet_hash'],
             # This FK describes the CONFIRMED BCB entrepreneur instrument only.
             # Customer candidate bank identity is separately sealed in receipt/input.
             'instrument':str(context['instrument']['id']),'iv':str(context['instrument']['version_tag']),
             'bank':source['bank']['sha256'],'input':digest(source),'output':digest(output),
             'pv':receipt['prompt_version'],'ph':receipt['prompt_sha256'],'auth':str(authorization_id),
             'model':receipt['model_requested'],'returned':receipt['execution'].get('model_returned'),
             'version':VERSION,'receipt':json.dumps(receipt,ensure_ascii=False,default=str)})
    return str(run_id)

def read_latest(engine, *, actor_id, assessment_id):
    current_context = load_confirmed_context(engine, actor_id=actor_id,
                                             assessment_id=assessment_id)
    with engine.connect() as conn:
        _bind(conn, actor_id)
        a = conn.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments WHERE id=:a AND owner_user_id=:owner'), {'a':str(assessment_id),'owner':str(actor_id)}).mappings().one_or_none()
        if a is None:
            raise WorkflowHeld('QG03_ASSESSMENT_NOT_FOUND')
        if a['revision'] != a['confirmed_revision']:
            raise WorkflowHeld('QG03_CURRENT_REVISION_NOT_CONFIRMED')
        row = conn.execute(text('''SELECT run_id,assessment_revision,confirmation_id,contract_version,created_at,receipt_json
            FROM public.m2_qg_v7_runs WHERE assessment_id=:a AND owner_user_id=:owner AND contract_version=:v
            AND assessment_revision=:r AND confirmation_id=:confirmation
            AND context_id=:context AND context_packet_hash=:packet
            ORDER BY created_at DESC LIMIT 1'''),
            {'a':str(assessment_id),'owner':str(actor_id),'v':VERSION,'r':a['confirmed_revision'],
             'confirmation':current_context['confirmation_id'],'context':current_context['context_id'],
             'packet':current_context['context_packet_hash']}).mappings().one_or_none()
    if row is None:
        return {'contract_version':VERSION,'status':'NOT_RUN','output':None,'fielding_authorized':False}
    receipt = row['receipt_json']
    if isinstance(receipt,str):
        receipt=json.loads(receipt)
    return {'contract_version':VERSION,'status':'PERSISTED_HELD_EVALUATION','run_id':str(row['run_id']),
            'assessment_revision':row['assessment_revision'],'confirmation_id':str(row['confirmation_id']),
            'created_at':str(row['created_at']),'output':receipt['output'],'model_provider':'tokenharbor',
            'model_requested':receipt['model_requested'],'fielding_authorized':False,'scientific_acceptance':False}
