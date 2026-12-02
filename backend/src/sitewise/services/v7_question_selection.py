"""Owner-bound V7 selection events, separate from immutable review decisions."""
from uuid import uuid4
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.qg_v7 import GeneratedQuestion
from sitewise.project1.qg_v7_input import build_input
from sitewise.project1.qg_v7_store import _bind
from sitewise.services import question_provenance

TABLE = 'public.m2_qg_v7_pool_decisions'

def adopted(conn):
    return conn.execute(text("SELECT to_regclass(:t)"), {'t': TABLE}).scalar() is not None

def current(engine, *, actor_id, assessment_id):
    source, provenance = build_input(engine, actor_id=actor_id,
                                    assessment_id=assessment_id, bank='customer')
    return source, provenance

def rows(conn, *, actor_id, assessment_id):
    from sitewise.services.live_question_revision import annotate
    records=[dict(r) for r in conn.execute(text("""
      SELECT q.*, r.execution_mode, r.model_provider, r.model_requested, r.bcb_fingerprint,
             r.context_packet_hash, r.receipt_json
        FROM public.m2_qg_v7_questions q JOIN public.m2_qg_v7_runs r USING(run_id)
        JOIN public.m2_assessments a ON a.id=q.assessment_id
       WHERE q.assessment_id=:a AND q.owner_user_id=:u AND a.owner_user_id=:u
       ORDER BY q.created_at, q.question_row_id
    """), {'a': str(assessment_id), 'u': str(actor_id)}).mappings()]
    return annotate(conn,records,assessment_id)

def events(conn, assessment_id):
    if not adopted(conn):
        return {}
    return {str(r['question_row_id']): dict(r) for r in conn.execute(text("""
      SELECT DISTINCT ON (question_row_id) * FROM public.m2_qg_v7_pool_decisions
       WHERE assessment_id=:a ORDER BY question_row_id,event_no DESC
    """), {'a': str(assessment_id)}).mappings()}

def requirements(conn, *, actor_id, assessment_id):
    from sitewise.services import objective_resolution
    connection = conn.connection() if callable(conn.connection) else conn
    cur = connection.connection.cursor()
    try:
        records = objective_resolution.collect(cur, actor_id=actor_id, assessment_id=assessment_id)
    finally:
        cur.close()
    resolved = objective_resolution.resolve_from_records(records)
    return {str(o['qg_identity']):o['evidence_requirement'] for o in resolved['objectives']}

def reasons(row, source, provenance, conn=None, requirement=None):
    out=[]
    if row.get('superseded_by_question_id'):out.append('QUESTION_VERSION_SUPERSEDED')
    if requirement != "QUESTIONNAIRE": out.append("OBJECTIVE_NOT_QUESTIONNAIRE_ELIGIBLE")
    if question_provenance.eligibility(row) != 'ELIGIBLE': out.append('PROVENANCE_NOT_ELIGIBLE')
    if row['state'] != 'APPROVED': out.append('NOT_APPROVED')
    if str(row['bcb_fingerprint']) != str(provenance['bcb_fingerprint']): out.append('NEEDS_REVALIDATION')
    objective=next((o for o in source.objectives if o.objective_id==row['objective_id']),None)
    if objective is None or not objective.eligible(): out.append('OBJECTIVE_NOT_ELIGIBLE')
    if conn is not None:
        from sitewise.services.qg_v7_generation import _authority
        try:
            _authority(conn, assessment_id=provenance['assessment_id'],
                       confirmation_id=provenance['confirmation_id'],
                       revision=provenance['revision'], objective_id=row['objective_id'])
        except WorkflowHeld:
            out.append('OBJECTIVE_APPROVAL_NOT_CURRENT')
    body=GeneratedQuestion.model_validate(row['question_json'])
    # Verify the immutable stored document, without adding newly optional fields
    # to historical questions before calculating their original digest.
    if digest(row['question_json']) != row['question_sha256']: out.append('QUESTION_DIGEST_MISMATCH')
    if not (row['receipt_json'] or {}).get('validation'): out.append('VALIDATION_RECEIPT_MISSING')
    return out

def project(row, event, source, provenance, conn=None, requirement=None):
    blocked=reasons(row,source,provenance,conn,requirement)
    body=row['question_json']
    bound=bool(event and event['assessment_revision']==provenance['revision']
        and str(event['confirmation_id'])==str(provenance['confirmation_id'])
        and event['context_packet_hash']==provenance['bcb_fingerprint']
        and event['question_sha256']==row['question_sha256'])
    selected=bound and event['action'] in ('SELECT','CONFIRM')
    if bound and event['action'] in ('SELECT','CONFIRM'):
        codes=event['expected_option_codes']
        if (not codes or not set(codes)<= {o['code'] for o in body['options']}
            or not body['min_selections']<=len(codes)<=body['max_selections']
            or (len(codes)>1 and any(o.get('exclusive') and o['code'] in codes for o in body['options']))):
            blocked.append('OWNER_INTENTION_INVALID')
    confirmed=bound and event['action']=='CONFIRM' and not blocked
    options=[{**o,'order':i,'order_source':'PERSISTED_V7'} for i,o in enumerate(body['options'])]
    return {**body, 'v7_question':body, 'limitations':'; '.join(body['limitations']),
        'manual_revision':row.get('manual_revision'),
        'superseded_by_question_id':row.get('superseded_by_question_id'),
        **({'source':'MANUAL','origin':'MANUAL','provenance':'MANUAL_AUTHORED','source_kind':'MANUAL','answer_origin':'MANUAL_CORRECTION_OF_LIVE'}
           if row.get('manual_revision') else {}),
        'reporting_basis':('HYPOTHETICAL_CUSTOMER_PREFERENCE' if body.get('question_purpose')=='EXPLORATION'
                          else 'CONFIRMED_BUSINESS_PLAN' if body.get('question_purpose')=='VALIDATION'
                          else 'UNCLASSIFIED_HISTORICAL'),
        'potential_improvement_only':body.get('question_purpose')=='EXPLORATION',
        'justification':body['rationale'], 'options':options, 'candidate_id':'v7:'+str(row['question_row_id']),
        'question_row_id':str(row['question_row_id']), 'assessment_id':str(row['assessment_id']),
        'question_version':row['question_sha256'],
        'response_codes':[o['code'] for o in body['options']],
        'objective_id':row['objective_id'], 'question':body['stem'],
        'assessment_revision':row['assessment_revision'],
        'confirmation_id':str(row['confirmation_id']),
        'context_packet_hash':row['bcb_fingerprint'],
        'execution_mode':row['execution_mode'], 'model_requested':row['model_requested'],
        'run_id':str(row['run_id']), 'model_provider':row['model_provider'],
        'dispatched':row['execution_mode']=='LIVE',
        'candidate_state':'VALIDATED' if not any(x in blocked for x in ('QUESTION_DIGEST_MISMATCH','VALIDATION_RECEIPT_MISSING')) else 'VALIDATION_REQUIRED',
        'structural_status':'STRUCTURALLY_VALID' if 'QUESTION_DIGEST_MISMATCH' not in blocked else 'INVALID',
        'provenance_status':'SOURCE_BOUND' if 'VALIDATION_RECEIPT_MISSING' not in blocked else 'UNVERIFIED', 'semantic_status':'UNDER_REVIEW',
        'review':{'decision':'APPROVE_FOR_REVIEW' if row['state']=='APPROVED' else row['state'],
                  'reviewed':row['state']!='UNDER_REVIEW',
                  'expected_option_codes':event['expected_option_codes'] if bound else []},
        'selected':bool(selected), 'selection_confirmed':bool(confirmed),
        'eligible_for_selection':not blocked, 'selection_blockers':blocked,
        'fielding_authorized':False, 'scientifically_accepted':False}

def read(engine, *, actor_id, assessment_id):
    source,p=current(engine,actor_id=actor_id,assessment_id=assessment_id)
    with engine.connect() as conn:
        _bind(conn,actor_id)
        es=events(conn,assessment_id)
        req=requirements(conn,actor_id=actor_id,assessment_id=assessment_id)
        candidates=[project(r,es.get(str(r['question_row_id'])),source,p,conn,req.get(r['objective_id']))
                    for r in rows(conn,actor_id=actor_id,assessment_id=assessment_id)]
        return {'schema_adopted':adopted(conn), 'revision':p['revision'],
                'confirmation_id':p['confirmation_id'],
                'candidates':[c for c in candidates if not c.get('superseded_by_question_id')
                              and not question_provenance.is_test_double(c)],
                'historical_candidates':[c for c in candidates if c.get('superseded_by_question_id')],
                'excluded_test_candidates':[c for c in candidates if question_provenance.is_test_double(c)]}

def record(engine, *, actor_id, assessment_id, row_id, expected_revision,
           confirmation_id, action, expected_option_codes, rationale):
    source,p=current(engine,actor_id=actor_id,assessment_id=assessment_id)
    if expected_revision!=p['revision'] or str(confirmation_id)!=str(p['confirmation_id']):
        raise WorkflowHeld('V7_SELECTION_CONTEXT_STALE')
    if action not in ('SELECT','CONFIRM','DESELECT') or not rationale.strip():
        raise WorkflowHeld('V7_SELECTION_INVALID_ACTION')
    with engine.begin() as conn:
        _bind(conn,actor_id)
        if not adopted(conn): raise WorkflowHeld('V7_SELECTION_SCHEMA_NOT_ADOPTED')
        # Serialize decisions and prevent a declaration save racing confirmation.
        a=conn.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments WHERE id=:a AND owner_user_id=:u FOR UPDATE'),
            {'a':str(assessment_id),'u':str(actor_id)}).mappings().first()
        if not a or a['revision']!=expected_revision or a['confirmed_revision']!=expected_revision:
            raise WorkflowHeld('V7_SELECTION_CONTEXT_STALE')
        row=next((r for r in rows(conn,actor_id=actor_id,assessment_id=assessment_id)
                  if str(r['question_row_id'])==str(row_id)),None)
        if row is None: raise WorkflowHeld('V7_QUESTION_NOT_FOUND')
        req=requirements(conn,actor_id=actor_id,assessment_id=assessment_id)
        if action!='DESELECT' and reasons(row,source,p,conn,req.get(row['objective_id'])): raise WorkflowHeld('V7_QUESTION_NOT_ELIGIBLE')
        codes=list(dict.fromkeys(expected_option_codes))
        body=GeneratedQuestion.model_validate(row['question_json'])
        if action!='DESELECT' and (not codes or not set(codes)<= {o.code for o in body.options}
            or not body.min_selections<=len(codes)<=body.max_selections
            or (len(codes)>1 and any(o.exclusive and o.code in codes for o in body.options))):
            raise WorkflowHeld('V7_OWNER_INTENTION_REQUIRED')
        previous=events(conn,assessment_id).get(str(row_id))
        if action=='CONFIRM' and (not previous or previous['action'] not in ('SELECT','CONFIRM')
            or previous['assessment_revision']!=expected_revision
            or str(previous['confirmation_id'])!=str(confirmation_id)
            or previous['context_packet_hash']!=p['bcb_fingerprint']):
            raise WorkflowHeld('V7_SELECTION_REQUIRED')
        event_id=str(uuid4())
        import json
        conn.execute(text("""INSERT INTO public.m2_qg_v7_pool_decisions
          (event_id,question_row_id,assessment_id,owner_user_id,confirmation_id,
           assessment_revision,context_packet_hash,question_sha256,action,expected_option_codes,rationale)
          VALUES (:e,:q,:a,:u,:c,:r,:h,:s,:action,CAST(:codes AS jsonb),:why)"""),
          {'e':event_id,'q':str(row_id),'a':str(assessment_id),'u':str(actor_id),
           'c':str(confirmation_id),'r':expected_revision,'h':p['bcb_fingerprint'],
           's':row['question_sha256'],'action':action,'codes':json.dumps(codes),'why':rationale})
    return {'event_id':event_id,'question_id':'v7:'+str(row_id),'action':action,
            'fielding_authorized':False,'scientifically_accepted':False}
