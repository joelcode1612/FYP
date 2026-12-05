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


def corrected_derived_denominator(body, *, denominator_codes, non_substantive_codes):
    """Build a review candidate; never mutate provider content or persist approval.

    This narrow projection correction intentionally cannot edit wording, option
    order, grounding, legacy provider content, bindings or measurement intent.
    Evidence review and the database lineage guard remain required for admission.
    """
    codes = {option['code'] for option in body['options']}
    included = list(denominator_codes)
    excluded = list(non_substantive_codes)
    if (not included or len(set(included)) != len(included)
            or len(set(excluded)) != len(excluded)
            or set(included) & set(excluded)
            or set(included) | set(excluded) != codes):
        raise WorkflowHeld('QG_REVISION_DENOMINATOR_PARTITION_INVALID')
    new = deepcopy(body)
    new['measurement_rules']['denominator_codes'] = included
    new['measurement_rules']['non_substantive_codes'] = excluded
    new['temp_key'] = 'TMP_REV_' + digest({
        'parent': digest(body), 'denominator': included,
        'non_substantive': excluded})[:40].upper()
    GeneratedQuestion.model_validate(new)
    return new


def adopted(conn):
    return bool(conn.execute(text('SELECT to_regclass(:t) IS NOT NULL'),{'t':TABLE}).scalar())


def corrected_display_order(body, ordered_codes):
    """Correct derived display ordering, preserving the authentic codebook."""
    options={o['code']:o for o in body['options']}
    if len(ordered_codes)!=len(options) or set(ordered_codes)!=set(options):
        raise WorkflowHeld('QG_REVISION_OPTION_PERMUTATION_REQUIRED')
    new=deepcopy(body)
    new['options']=[deepcopy(options[c]) for c in ordered_codes]
    new['temp_key']='TMP_REV_'+digest({'parent':digest(body),'display_order':ordered_codes})[:40].upper()
    GeneratedQuestion.model_validate(new)
    return new


def revalidate_captured_run(engine, *, actor_id, assessment_id, run_id,
                            expected_output_sha256, rationale, complete_capture=None):
    """Admit a complete persisted provider candidate without changing its run.

    No partial-response parsing, cloud dispatch, receipt mutation or inherited
    approval is available here. Current grounding and attribute checks run again.
    """
    from sitewise.services.legacy_qg_generation import prepare_requests, project_candidate, validate_attribute_roles
    from sitewise.project1.qg_fixed_options import validate_fixed_candidate
    if not isinstance(rationale,str) or not 8<=len(rationale.strip())<=1000:
        raise WorkflowHeld('QG_REVISION_RATIONALE_REQUIRED')
    with engine.begin() as conn:
        _bind(conn,actor_id)
        run=conn.execute(text('SELECT * FROM public.m2_qg_v7_runs WHERE run_id=:r AND assessment_id=:a AND owner_user_id=:u'),
            {'r':str(run_id),'a':str(assessment_id),'u':str(actor_id)}).mappings().one_or_none()
        if not run or run['execution_mode']!='LIVE' or run['output_sha256']!=expected_output_sha256:
            raise WorkflowHeld('QG_CAPTURED_SOURCE_BINDING_INVALID')
        raw=run['receipt_json'].get('raw_response')
        info=run['receipt_json'].get('request') or {}
        capture_evidence={}
        if not isinstance(raw,dict) and complete_capture is not None:
            # Read only the original dispatch's recorded bytes. Decode a complete
            # content string; never append bytes or repair an incomplete string.
            import hashlib,re
            from pathlib import Path
            root=Path(__file__).resolve().parents[3]/'var'/'legacy_qg_individual'
            directory=root/str(assessment_id)/str(run['receipt_json']['campaign_id'])/str(info['slot'])
            started=json.loads((directory/'started.json').read_text(encoding='utf-8'))
            captured=(directory/'provider_response.json').read_bytes()
            capture_sha=hashlib.sha256(captured).hexdigest()
            if (capture_sha!=complete_capture['sha256']
                or started['authorization_id']!=str(run['qg_authorization_id'])
                or started['bcb_fingerprint']!=run['bcb_fingerprint']
                or started['prompt_sha256']!=run['prompt_sha256']):
                raise WorkflowHeld('QG_CAPTURED_SOURCE_BINDING_INVALID')
            wire=captured.decode('utf-8')
            match=re.search(r'"content"\s*:\s*',wire)
            if not match:raise WorkflowHeld('QG_COMPLETE_CAPTURE_REQUIRED')
            content,_=json.JSONDecoder().raw_decode(wire,match.end())
            if not isinstance(content,str):raise WorkflowHeld('QG_COMPLETE_CAPTURE_REQUIRED')
            raw=json.loads(content)
            verification=complete_capture['provider_verification']
            provider_id=verification['id']
            if (verification.get('found') is not True or verification['integrity'].get('ok') is not True
                or verification['integrity']['upstream_model']!=run['model_requested']
                or not re.search(r'"id"\s*:\s*"'+re.escape(provider_id)+r'"',wire)):
                raise WorkflowHeld('QG_CAPTURED_PROVIDER_VERIFICATION_REQUIRED')
            capture_evidence={'source_capture_sha256':capture_sha,'provider_verification':verification,
                'authorization_id':str(run['qg_authorization_id']),'fabricated_bytes':0}
        if not isinstance(raw,dict) or not raw.get('question'):
            raise WorkflowHeld('QG_COMPLETE_CAPTURE_REQUIRED')
        oid=info.get('objective_id');purpose=info.get('purpose')
        requests,held=prepare_requests(engine,actor_id=actor_id,assessment_id=assessment_id,
            objective_ids=[oid],quantity=1,question_counts={oid:1},request_purposes={oid:[purpose]})
        if held or len(requests)!=1:raise WorkflowHeld('QG_REVISION_REVALIDATION_HELD')
        source=requests[0][0]
        if (source.binding.revision!=run['assessment_revision']
            or source.binding.confirmation_id!=str(run['confirmation_id'])
            or source.binding.bcb_fingerprint!=run['bcb_fingerprint']):
            raise WorkflowHeld('QG_REVISION_CONTEXT_STALE')
        candidate=validate_fixed_candidate(raw,source.facts,
            supported_formats=frozenset({'SINGLE_CHOICE','BINARY_CHOICE','ORDERED_SCALE','NUMERIC_RANGE_OPTIONS','MULTIPLE_CHOICE'}),
            approved_population=None,period_required=False,population_basis='PROPOSED_NOT_CONFIRMED')
        if candidate.decision!='DRAFT':raise WorkflowHeld('QG_CAPTURED_DRAFT_REQUIRED')
        validate_attribute_roles(candidate,source)
        body=project_candidate(candidate,source,key='TMP_RECOVERED_'+str(run_id).replace('-','').upper()).model_dump(mode='json')
        if body['stem']!=raw['question']:
            raise WorkflowHeld('QG_REVISION_UNEXPECTED_WORDING_CHANGE')
        sha=digest(body);child=uuid5(UUID(str(run_id)),sha)
        if conn.execute(text(f'SELECT 1 FROM {TABLE} WHERE child_question_id=:id'),{'id':str(child)}).scalar():
            return {'question_row_id':str(child),'already_existed':True}
        conn.execute(text('INSERT INTO public.m2_qg_v7_questions(question_row_id,run_id,assessment_id,owner_user_id,confirmation_id,assessment_revision,objective_id,temp_key,question_sha256,question_json) VALUES(:id,:run,:a,:u,:c,:r,:o,:key,:sha,CAST(:body AS jsonb))'),
            {'id':str(child),'run':str(run_id),'a':str(assessment_id),'u':str(actor_id),
             'c':run['confirmation_id'],'r':run['assessment_revision'],'o':oid,'key':body['temp_key'],
             'sha':sha,'body':json.dumps(body,ensure_ascii=False)})
        validation={'result':'VALID','scope':'CAPTURED_REVALIDATION','captured_candidate':raw,
            'validated_candidate':candidate.model_dump(mode='json',by_alias=True),
            'original_run_id':str(run_id),'original_receipt_unchanged':True,'approval_inherited':False}
        validation.update(capture_evidence)
        conn.execute(text(f"INSERT INTO {TABLE}(revision_id,parent_question_id,child_question_id,owner_user_id,assessment_id,parent_sha256,child_sha256,correction_kind,rationale,validation_json) VALUES(:id,NULL,:c,:u,:a,:ps,:cs,'CAPTURED_REVALIDATION',:why,CAST(:v AS jsonb))"),
            {'id':str(uuid5(child,'revision')),'c':str(child),'u':str(actor_id),'a':str(assessment_id),
             'ps':expected_output_sha256,'cs':sha,'why':rationale.strip(),'v':json.dumps(validation)})
        return {'question_row_id':str(child),'state':'UNDER_REVIEW','run_id':str(run_id),
            'question_sha256':sha,'already_existed':False,'approval_inherited':False}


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
                          expected_revision,interpretation,rationale,derived_denominator=None,ordered_codes=None):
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
        body=corrected_body(parent['question_json'],interpretation)
        kind='MEASUREMENT_INTERPRETATION'
        if derived_denominator is not None:
            body=corrected_derived_denominator(body,**derived_denominator)
            kind='DERIVED_DENOMINATOR'
        if ordered_codes is not None:
            if derived_denominator is not None:raise WorkflowHeld('QG_REVISION_ONE_CORRECTION_KIND_REQUIRED')
            body=corrected_display_order(body,ordered_codes)
            kind='DERIVED_ORDERING'
        if derived_denominator is not None or ordered_codes is not None:
            # Revalidate the authentic provider candidate against today's exact
            # confirmed facts; a projection correction cannot waive grounding.
            from sitewise.services.legacy_qg_generation import prepare_requests, validate_attribute_roles
            from sitewise.project1.qg_fixed_options import validate_fixed_candidate
            purpose=body.get('question_purpose') or 'VALIDATION'
            requests, held = prepare_requests(engine,actor_id=actor_id,
                assessment_id=assessment_id,objective_ids=[body['objective_id']],
                quantity=1,question_counts={body['objective_id']:1},
                request_purposes={body['objective_id']:[purpose]})
            if held or len(requests)!=1:raise WorkflowHeld('QG_REVISION_REVALIDATION_HELD')
            source=requests[0][0]
            candidate=validate_fixed_candidate(body['legacy_candidate'],source.facts,
                supported_formats=frozenset({'SINGLE_CHOICE','BINARY_CHOICE','ORDERED_SCALE','NUMERIC_RANGE_OPTIONS','MULTIPLE_CHOICE'}),
                approved_population=None,period_required=False,population_basis='PROPOSED_NOT_CONFIRMED')
            validate_attribute_roles(candidate,source)
        sha=digest(body)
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
            'codebook_unchanged':True,'denominator_unchanged':derived_denominator is None,'owner_approval_required':True}
        validation['scope']=kind
        conn.execute(text(f'INSERT INTO {TABLE}(revision_id,parent_question_id,child_question_id,owner_user_id,assessment_id,parent_sha256,child_sha256,correction_kind,rationale,validation_json) VALUES(:id,:p,:c,:u,:a,:ps,:cs,:kind,:why,CAST(:v AS jsonb))'),
            {'id':str(uuid5(child,'revision')),'p':str(parent_question_id),'c':str(child),'u':str(actor_id),
             'a':str(assessment_id),'ps':expected_sha256,'cs':sha,'kind':kind,'why':rationale.strip(),'v':json.dumps(validation)})
    return {'question_row_id':str(child),'parent_question_id':str(parent_question_id),
        'question_sha256':sha,'state':'UNDER_REVIEW','origin':'MANUAL_CORRECTION_OF_LIVE',
        'already_existed':False,'approval_inherited':False,'selection_inherited':False}
