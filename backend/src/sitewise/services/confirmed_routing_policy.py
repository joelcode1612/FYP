"""Resolve reviewed routing dispositions into an immutable release policy bundle.

Independent-question confirmation is a distinct owner event, never adoption of
an unresolved abstention or a fabricated conditional rule.
"""
import json
from dataclasses import asdict
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1 import routing_design_store as store
from sitewise.project1.routing_design_context import build_confirmed_pool_context
from sitewise.project1.routing_design_contract import validate_design_candidate
from sitewise.project1.routing_design_engine import compile_confirmed_pool_design,transition_digest,TransitionRefused


def _pool(engine,actor_id,assessment_id,expected_revision):
    from sitewise.project1.qg_v7_input import load_confirmed_context
    from sitewise.db.m2_session import m2_session_for
    from sitewise.services.confirmed_question_pool import build
    binding=load_confirmed_context(engine,actor_id=actor_id,assessment_id=assessment_id)
    if binding['revision']!=expected_revision:raise WorkflowHeld('RD_CURRENT_REVISION_REQUIRED')
    with m2_session_for(actor_id) as session:
        pool=build(session=session,actor_id=actor_id,assessment_id=assessment_id,
            revision=expected_revision,confirmation_id=binding['confirmation_id'])
    return build_confirmed_pool_context(pool),pool


def confirm_independent(session,engine,*,actor_id,assessment_id,candidate_id,expected_revision,receipt):
    if not isinstance(receipt,str) or not 8<=len(receipt.strip())<=200:
        raise WorkflowHeld('RD_ADOPTION_RECEIPT_REQUIRED')
    context,_=_pool(engine,actor_id,assessment_id,expected_revision)
    row=session.execute(text('SELECT * FROM project1.routing_design_candidates WHERE id=:id AND assessment_id=:a FOR UPDATE'),
        {'id':str(candidate_id),'a':str(assessment_id)}).mappings().one_or_none()
    if not row:raise WorkflowHeld('RD_CANDIDATE_NOT_FOUND')
    payload=row['payload']
    if (row['status']!='UNDER_REVIEW' or row['decision']!='ABSTAIN_NEEDS_REVIEW'
        or payload.get('abstention_code')!='INDEPENDENT_QUESTION'
        or row['context_digest']!=context.digest()):
        raise WorkflowHeld('RD_INDEPENDENCE_CONFIRMATION_NOT_ELIGIBLE')
    q=next((q for q in context.questions if q.question_id==row['question_id']),None)
    if not q or row['question_version']!=q.question_version:
        raise WorkflowHeld('RD_BINDING_CONFIRMED_POOL_STALE')
    validate_design_candidate(payload,context,'ABSTAIN_NEEDS_REVIEW')
    detail={'independent_question_confirmed':True,'context_digest':context.digest(),
        'question_id':q.question_id,'question_version':q.question_version,
        'authority_scope':'QUESTION_APPLIES_WITHOUT_RESPONSE_DEPENDENCY','fielding_authorized':False}
    ident=session.execute(text('INSERT INTO project1.routing_design_events(candidate_id,from_status,to_status,actor,receipt,detail) VALUES(:id,\'UNDER_REVIEW\',\'UNDER_REVIEW\',:actor,:receipt,CAST(:detail AS jsonb)) RETURNING id'),
        {'id':str(candidate_id),'actor':'user:'+str(actor_id),'receipt':receipt.strip(),'detail':json.dumps(detail)}).scalar_one()
    return {'confirmation_event_id':str(ident),'question_id':q.question_id,'independent_confirmed':True,
        'candidate_status':'UNDER_REVIEW','conditional_rule_created':False,'fielding_authorized':False}


def assemble(session,engine,*,actor_id,assessment_id,expected_revision):
    context,pool=_pool(engine,actor_id,assessment_id,expected_revision)
    rows=session.execute(text('SELECT * FROM project1.routing_design_candidates WHERE assessment_id=:a AND context_digest=:ctx ORDER BY created_at,id'),
        {'a':str(assessment_id),'ctx':context.digest()}).mappings().all()
    selected={};authority_ids=[];blockers=[]
    for q in context.questions:
        eligible=[]
        for row in rows:
            if row['question_id']!=q.question_id or row['question_version']!=q.question_version:continue
            if row['decision']=='PROPOSE' and row['status']=='ADOPTED':
                rules=session.execute(text('SELECT * FROM project1.routing_design_rules WHERE candidate_id=:c AND status=\'ACTIVE\' AND is_test_only=false'),{'c':row['id']}).mappings().all()
                if len(rules)!=1:continue
                rule=rules[0]
                binding={k:(str(rule[k]) if k=='assessment_id' else rule[k]) for k in
                    ('assessment_id','assessment_revision','business_context_id','objective_id','question_id','question_version')}
                expected=store.binding_fingerprint(conditions=rule['conditions'],operator=rule['logical_operator'],
                    effects=row['payload'].get('routing_effects') or [],binding=binding,
                    stimulus_versions=rule.get('stimulus_versions') or {})
                if expected!=rule['binding_fingerprint'] or rule['assessment_revision']!=expected_revision:continue
                eligible.append((row,str(rule['id'])))
            elif row['decision']=='ABSTAIN_NEEDS_REVIEW' and row['status']=='UNDER_REVIEW' and row['payload'].get('abstention_code')=='INDEPENDENT_QUESTION':
                event=session.execute(text('SELECT id,detail FROM project1.routing_design_events WHERE candidate_id=:c AND actor=:actor AND detail->>\'independent_question_confirmed\'=\'true\' ORDER BY id DESC LIMIT 1'),
                    {'c':row['id'],'actor':'user:'+str(actor_id)}).mappings().one_or_none()
                if event and event['detail'].get('context_digest')==context.digest() and event['detail'].get('question_version')==q.question_version:
                    eligible.append((row,str(event['id'])))
        if len(eligible)!=1:
            blockers.append({'question_id':q.question_id,'reason':'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED','available':len(eligible)})
        else:
            row,authority=eligible[0];selected[q.question_id]=validate_design_candidate(row['payload'],context,row['decision']);authority_ids.append(authority)
    if blockers:return {'ready':False,'blockers':blockers,'bundle':None}
    try:design=compile_confirmed_pool_design(context,list(selected.values()),revision=expected_revision)
    except TransitionRefused as exc:raise WorkflowHeld(str(exc)) from None
    return {'ready':True,'blockers':[],'bundle':{'design':asdict(design),'design_digest':transition_digest(design),
        'context_digest':context.digest(),'question_versions':{q.question_id:q.question_version for q in context.questions},
        'adoption_ids':authority_ids,'pool_confirmation_id':pool['confirmation_id'],
        'fielding_authorized':False}}
