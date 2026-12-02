"""Append-only interpretation corrections over existing LIVE question versions.

Reuses current question rows, owner review and selection APIs. The companion
lineage table is deliberately additive; absence is a hold, never a write bypass.
"""
from copy import deepcopy
from uuid import UUID,uuid5
import json
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld,digest
from sitewise.project1.qg_v7 import GeneratedQuestion
from sitewise.project1.qg_v7_store import _bind

TABLE='public.m2_qg_live_question_revisions'


def adopted(conn):
    return bool(conn.execute(text('SELECT to_regclass(:t) IS NOT NULL'),{'t':TABLE}).scalar())


def lineage(conn,assessment_id):
    if not adopted(conn): return []
    return [dict(r) for r in conn.execute(text(f'SELECT * FROM {TABLE} WHERE assessment_id=:a ORDER BY created_at,revision_id'),
        {'a':str(assessment_id)}).mappings()]


def annotate(conn,rows,assessment_id):
    links=lineage(conn,assessment_id)
    parents={str(r['parent_question_id']):r for r in links}
    children={str(r['child_question_id']):r for r in links}
    out=[]
    for row in rows:
        q=dict(row);ident=str(q['question_row_id'])
        if ident in parents:q['superseded_by_question_id']=str(parents[ident]['child_question_id'])
        if ident in children:
            r=children[ident]
            q['manual_revision']={'revision_id':str(r['revision_id']),
                'parent_question_id':str(r['parent_question_id']),'parent_sha256':r['parent_sha256'],
                'child_sha256':r['child_sha256'],'correction_kind':r['correction_kind'],
                'rationale':r['rationale'],'validation':r['validation_json'],'origin':'MANUAL_CORRECTION_OF_LIVE'}
            q['origin']='MANUAL'
            q['provenance']='MANUAL_AUTHORED'
        out.append(q)
    return out


def corrected_body(body,interpretation):
    if not isinstance(interpretation,str) or not 16<=len(interpretation.strip())<=2000:
        raise WorkflowHeld('QG_REVISION_INTERPRETATION_INVALID')
    interpretation=interpretation.strip();new=deepcopy(body)
    if not new.get('legacy_candidate',{}).get('fixed_measurement'):
        raise WorkflowHeld('QG_REVISION_LEGACY_MEASUREMENT_REQUIRED')
    new['measurement_rules']['interpretation']=interpretation
    new['legacy_candidate']['fixed_measurement']['interpretation']=interpretation
    new['legacy_candidate']['construct_interpretation']=interpretation
    new['temp_key']='TMP_REV_'+digest({'parent':digest(body),'interpretation':interpretation})[:40].upper()
    GeneratedQuestion.model_validate(new)
    if body['options']!=new['options'] or body['stem']!=new['stem']:
        raise WorkflowHeld('QG_REVISION_UNEXPECTED_WORDING_CHANGE')
    from sitewise.project1.qg_fixed_options import FixedOptionCandidate
    FixedOptionCandidate.model_validate(new['legacy_candidate'])
    return new


def revise_interpretation(engine,*,actor_id,assessment_id,parent_question_id,expected_sha256,
                          expected_revision,interpretation,rationale):
    if not isinstance(rationale,str) or not 8<=len(rationale.strip())<=1000:
        raise WorkflowHeld('QG_REVISION_RATIONALE_REQUIRED')
    from sitewise.project1.qg_v7_input import load_confirmed_context
    context=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    if context['revision']!=expected_revision:raise WorkflowHeld('QG_REVISION_CONTEXT_STALE')
    with engine.begin() as conn:
        _bind(conn,actor_id)
        if not adopted(conn):raise WorkflowHeld('QG_LIVE_REVISION_SCHEMA_NOT_ADOPTED')
        a=conn.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments WHERE id=:a AND owner_user_id=:u FOR UPDATE'),
            {'a':str(assessment_id),'u':str(actor_id)}).mappings().one_or_none()
        if not a or a['revision']!=expected_revision or a['confirmed_revision']!=expected_revision:
            raise WorkflowHeld('QG_REVISION_CONTEXT_STALE')
        parent=conn.execute(text('SELECT q.*,r.execution_mode,r.bcb_fingerprint FROM public.m2_qg_v7_questions q JOIN public.m2_qg_v7_runs r USING(run_id) WHERE q.question_row_id=:q AND q.assessment_id=:a AND q.owner_user_id=:u FOR UPDATE OF q'),
            {'q':str(parent_question_id),'a':str(assessment_id),'u':str(actor_id)}).mappings().one_or_none()
        if not parent:raise WorkflowHeld('QG_V7_QUESTION_NOT_FOUND')
        if (parent['execution_mode']!='LIVE' or parent['assessment_revision']!=expected_revision
            or str(parent['confirmation_id'])!=str(context['confirmation_id'])
            or parent['bcb_fingerprint']!=context['context_packet_hash']):
            raise WorkflowHeld('QG_REVISION_PROVENANCE_NOT_CURRENT')
        if parent['question_sha256']!=expected_sha256 or digest(parent['question_json'])!=expected_sha256:
            raise WorkflowHeld('QG_REVISION_PARENT_DIGEST_MISMATCH')
        body=corrected_body(parent['question_json'],interpretation);sha=digest(body)
        child=uuid5(UUID(str(parent_question_id)),sha)
        existing=conn.execute(text(f'SELECT child_question_id,child_sha256 FROM {TABLE} WHERE parent_question_id=:p'),
            {'p':str(parent_question_id)}).mappings().one_or_none()
        if existing:
            if str(existing['child_question_id'])!=str(child) or existing['child_sha256']!=sha:
                raise WorkflowHeld('QG_REVISION_PARENT_ALREADY_SUPERSEDED')
            return {'question_row_id':str(child),'state':'UNDER_REVIEW','already_existed':True}
        conn.execute(text('INSERT INTO public.m2_qg_v7_questions(question_row_id,run_id,assessment_id,owner_user_id,confirmation_id,assessment_revision,objective_id,temp_key,question_sha256,question_json) VALUES(:id,:run,:a,:u,:c,:r,:o,:key,:sha,CAST(:body AS jsonb))'),
            {'id':str(child),'run':parent['run_id'],'a':str(assessment_id),'u':str(actor_id),
             'c':parent['confirmation_id'],'r':expected_revision,'o':parent['objective_id'],
             'key':body['temp_key'],'sha':sha,'body':json.dumps(body,ensure_ascii=False)})
        validation={'result':'VALID','scope':'INTERPRETATION_ONLY','wording_unchanged':True,
            'codebook_unchanged':True,'denominator_unchanged':True,'owner_approval_required':True}
        conn.execute(text(f'INSERT INTO {TABLE}(revision_id,parent_question_id,child_question_id,owner_user_id,assessment_id,parent_sha256,child_sha256,correction_kind,rationale,validation_json) VALUES(:id,:p,:c,:u,:a,:ps,:cs,\'MEASUREMENT_INTERPRETATION\',:why,CAST(:v AS jsonb))'),
            {'id':str(uuid5(child,'revision')),'p':str(parent_question_id),'c':str(child),'u':str(actor_id),
             'a':str(assessment_id),'ps':expected_sha256,'cs':sha,'why':rationale.strip(),'v':json.dumps(validation)})
    return {'question_row_id':str(child),'parent_question_id':str(parent_question_id),
        'question_sha256':sha,'state':'UNDER_REVIEW','origin':'MANUAL_CORRECTION_OF_LIVE',
        'already_existed':False,'approval_inherited':False,'selection_inherited':False}
