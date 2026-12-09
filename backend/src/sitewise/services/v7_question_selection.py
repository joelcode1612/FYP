"""Owner-bound V7 selection events, separate from immutable review decisions."""
from uuid import uuid4
from sqlalchemy import text
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.qg_v7 import GeneratedQuestion
from sitewise.project1.qg_v7_input import build_input
from sitewise.project1.qg_v7_store import _bind
from sitewise.services import question_provenance

TABLE = 'public.m2_qg_v7_pool_decisions'
# Owner CP-S4 simplification: advisory until final research review. No publication authority.
DEFERRED_RESEARCH_RULES=frozenset({'OBJECTIVE_NOT_QUESTIONNAIRE_ELIGIBLE',
    'QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED','OBJECTIVE_NOT_ELIGIBLE'})
DEVELOPMENT_POLICY='S4-DEFERRED-RESEARCH-REVIEW/1'

def adopted(conn):
    return conn.execute(text("SELECT to_regclass(:t)"), {'t': TABLE}).scalar() is not None


def _selection_schema_adopted(conn):
    """Probe the decision ledger without assuming a live SQLAlchemy connection.

    A driver-less connection (offline verification, a test double) cannot answer
    the catalogue probe at all, which means it has no selection ledger and
    therefore no confirmed pool to retire.
    """
    try:
        return bool(adopted(conn))
    except (AttributeError, TypeError):
        return False

def current(engine, *, actor_id, assessment_id):
    source, provenance = build_input(engine, actor_id=actor_id,
                                    assessment_id=assessment_id, bank='customer')
    return source, provenance

def rows(conn, *, actor_id, assessment_id):
    from sitewise.services.live_question_revision import annotate
    from sitewise.services.qg_generation_scope import active_question_ids
    records=[dict(r) for r in conn.execute(text("""
      SELECT q.*, r.execution_mode, r.model_provider, r.model_requested, r.bcb_fingerprint,
             r.context_packet_hash, r.receipt_json
        FROM public.m2_qg_v7_questions q JOIN public.m2_qg_v7_runs r USING(run_id)
        JOIN public.m2_assessments a ON a.id=q.assessment_id
       WHERE q.assessment_id=:a AND q.owner_user_id=:u AND a.owner_user_id=:u
       ORDER BY q.created_at, q.question_row_id
    """), {'a': str(assessment_id), 'u': str(actor_id)}).mappings()]
    # A full regeneration opens a new campaign, so the questions of an earlier
    # campaign are history: they must not be re-selected, counted, routed,
    # composed or published. ``None`` means this assessment has no campaign
    # history at all, and every row stays in scope.
    active=active_question_ids(conn, actor_id=actor_id, assessment_id=assessment_id)
    if active is not None:
        records=[r for r in records if str(r['question_row_id']) in active]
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

def compatibility(row, source, provenance, conn=None):
    if str(row['bcb_fingerprint']) == str(provenance['bcb_fingerprint']):
        return {'status':'COMPATIBLE','reasons':[]}
    if conn is None:
        return {'status':'REVIEW_REQUIRED','reasons':['Original source evidence is unavailable for comparison.']}
    from sitewise.project1.qg_v7_input import _restored_facts
    packet=conn.execute(text('SELECT packet_json FROM public.m2_business_contexts '
        'WHERE assessment_id=:a AND owner_user_id=:u AND packet_hash=:h '
        "AND lifecycle_status='PERSISTED' ORDER BY created_at DESC LIMIT 1"),
        {'a':str(row['assessment_id']),'u':str(row['owner_user_id']),'h':row['bcb_fingerprint']}).scalar_one_or_none()
    if not packet or not packet.get('restored_v3'):
        return {'status':'REVIEW_REQUIRED','reasons':['Original source-bound business attributes cannot be resolved; review their measurement dependencies.']}
    body=row['question_json']; legacy=body.get('legacy_candidate') or {}
    refs=legacy.get('used_confirmed_facts') or body.get('source_refs') or []
    original=_restored_facts(packet)
    current_values={f.value for f in source.confirmed_bcb}
    referenced=[f for f in original if f.source_ref in refs]
    if not referenced:
        return {'status':'REVIEW_REQUIRED','reasons':['The original question has no resolvable factual dependency mapping.']}
    changed=[f.value for f in referenced if f.value not in current_values]
    objective=next((o for o in source.objectives if o.objective_id==row['objective_id']),None)
    if objective and not objective.ready_for(body.get('question_purpose')):
        changed.append('Required measurement stimulus is not ready for this question purpose.')
    return {'status':'REVIEW_REQUIRED' if changed else 'COMPATIBLE',
        'reasons':['Original cited premise requires review against the current context: '+v for v in changed]}


def _all_reasons(row, source, provenance, conn=None, requirement=None, *, confirmation=True):
    out=[]
    if row.get('superseded_by_question_id'):out.append('QUESTION_VERSION_SUPERSEDED')
    if requirement != "QUESTIONNAIRE": out.append("OBJECTIVE_NOT_QUESTIONNAIRE_ELIGIBLE")
    if question_provenance.eligibility(row) != 'ELIGIBLE': out.append('PROVENANCE_NOT_ELIGIBLE')
    if row['state'] != 'APPROVED': out.append('NOT_APPROVED')
    if confirmation and compatibility(row,source,provenance,conn)['status']!='COMPATIBLE':
        out.append('QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED')
    objective=next((o for o in source.objectives if o.objective_id==row['objective_id']),None)
    if objective is None: out.append('UNKNOWN_OBJECTIVE_IDENTITY')
    elif not objective.objective_authorized: out.append('OBJECTIVE_NOT_AUTHORIZED')
    if objective is not None and not objective.eligible(): out.append('OBJECTIVE_NOT_ELIGIBLE')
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

def reasons(row,source,provenance,conn=None,requirement=None,*,confirmation=True):
    return [r for r in _all_reasons(row,source,provenance,conn,requirement,confirmation=confirmation)
            if r not in DEFERRED_RESEARCH_RULES]

def advisory_reasons(row,source,provenance,conn=None,requirement=None):
    return [r for r in _all_reasons(row,source,provenance,conn,requirement)
            if r in DEFERRED_RESEARCH_RULES]


def _server_owned_plan(row):
    """The planner's authoritative role/population/applicability for this row.

    Read from the run receipt, never from the generated question body: the QG
    response contract is instructed not to echo measurement-plan fields, so the
    body can never be the source of truth for them. A row generated before the
    plan was persisted simply has no plan, and the adaptive layer must then treat
    it as undeclared rather than guessing a role.
    """
    receipt = row.get('receipt_json')
    if isinstance(receipt, str):
        try:
            import json
            receipt = json.loads(receipt)
        except ValueError:
            receipt = None
    if not isinstance(receipt, dict):
        receipt = {}
    # A per-question snapshot outranks the run-level plan: one run can dispatch
    # several measurements with different roles, so the run receipt alone cannot
    # say which one this row is. The snapshot is the plan that was actually
    # dispatched for this question.
    plan = row.get('question_json', {}).get('declared_measurement_plan')
    if not isinstance(plan, dict) or not plan.get('measurement_role'):
        plan = receipt.get('measurement_plan')
    if not isinstance(plan, dict) or not plan.get('measurement_role'):
        return None
    return {
        'plan_id': plan.get('plan_id'),
        'intent_id': plan.get('intent_id'),
        'objective_id': plan.get('objective_id'),
        'purpose': plan.get('purpose'),
        'measurement_role': plan.get('measurement_role'),
        'evidence_tier': plan.get('evidence_tier'),
        'construct': plan.get('construct'),
        'target_population': plan.get('target_population'),
        'applicability': plan.get('applicability'),
        'applicability_prerequisites': list(plan.get('applicability_prerequisites') or ()),
        'planned_measurements': plan.get('planned_measurements'),
        'approval_ref': 'QG_APPLICATION_PLAN/' + str(plan.get('plan_id')),
    }


def project(row, event, source, provenance, conn=None, requirement=None):
    all_reasons=_all_reasons(row,source,provenance,conn,requirement)
    blocked=[r for r in all_reasons if r not in DEFERRED_RESEARCH_RULES]
    selectable=list(blocked)
    compatible=compatibility(row,source,provenance,conn)
    advisory=[r for r in all_reasons if r in DEFERRED_RESEARCH_RULES]
    compatible={**compatible,'advisory_only':bool(advisory),'deferred_rules':advisory,'policy':DEVELOPMENT_POLICY}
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
                  'expected_option_codes':event['expected_option_codes'] if event and event['question_sha256']==row['question_sha256'] else []},
        'selected':bool(selected), 'selection_confirmed':bool(confirmed),
        'source_pool_id':'bcb:'+str(row['bcb_fingerprint']),
        'source_bcb_fingerprint':row['bcb_fingerprint'],
        'compatibility':compatible,
        'confirmation_blockers':blocked, 'research_advisories':advisory,
        # An advisory is an evidence limitation, not a classification of the
        # question as development-only (owner decision 2026-12-10). Validity is
        # decided by `confirmation_blockers`, which still carries every genuine
        # structural, compatibility, answerability and routing defect.
        'development_only':False,'publication_authorized':False,
        'server_owned_plan':_server_owned_plan(row),
        'eligible_for_selection':not selectable, 'selection_blockers':selectable,
        'fielding_authorized':False, 'scientifically_accepted':False}

def _confirmed_pool_ids(conn, *, actor_id, assessment_id, revision, confirmation_id):
    """Current authoritative confirmed-pool IDs inside the caller's transaction.

    The quantity guard must see the same transaction that will append the new
    selection event; a second connection could observe a stale revision and
    admit a sixteenth question.
    """
    from sqlalchemy.orm import Session
    from sitewise.services import confirmed_question_pool as pool_service
    with Session(bind=conn) as session:
        pool = pool_service.build(
            session=session, actor_id=actor_id, assessment_id=assessment_id,
            revision=revision, confirmation_id=confirmation_id)
    ids = [str(q.get('candidate_id') or '') for q in pool['questions']]
    return [i for i in ids if i], pool_service


def read(engine, *, actor_id, assessment_id):
    source,p=current(engine,actor_id=actor_id,assessment_id=assessment_id)
    with engine.connect() as conn:
        _bind(conn,actor_id)
        es=events(conn,assessment_id)
        req=requirements(conn,actor_id=actor_id,assessment_id=assessment_id)
        candidates=[project(r,es.get(str(r['question_row_id'])),source,p,conn,req.get(r['objective_id']))
                    for r in rows(conn,actor_id=actor_id,assessment_id=assessment_id)]
        return {'pool_fingerprint':pool_fingerprint(es,p), 'bcb_fingerprint':p['bcb_fingerprint'],
                'development_policy':DEVELOPMENT_POLICY,'schema_adopted':adopted(conn), 'revision':p['revision'],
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
        blockers=reasons(row,source,p,conn,req.get(row['objective_id']),confirmation=action=='CONFIRM')
        if action!='DESELECT' and blockers:
            # Report the predicates that actually refused this question. The
            # message used to join ``compatibility()['reasons']`` instead, which
            # is a *different* list: a question that was perfectly compatible but
            # not yet approved refused with an empty reason after the colon, so
            # the owner saw "V7_QUESTION_NOT_ELIGIBLE: " and nothing else. The
            # detail carries the same codes machine-readably.
            raise WorkflowHeld('V7_QUESTION_NOT_ELIGIBLE: '+'; '.join(blockers),
                               detail={'reasons':list(blockers),
                                       'question_state':row.get('state')})
        codes=list(dict.fromkeys(expected_option_codes))
        body=GeneratedQuestion.model_validate(row['question_json'])
        if action!='DESELECT' and (not codes or not set(codes)<= {o.code for o in body.options}
            or not body.min_selections<=len(codes)<=body.max_selections
            or (len(codes)>1 and any(o.exclusive and o.code in codes for o in body.options))):
            raise WorkflowHeld('V7_OWNER_INTENTION_REQUIRED')
        if action=='CONFIRM':
            current_ids,pool_service=_confirmed_pool_ids(
                conn, actor_id=actor_id, assessment_id=assessment_id,
                revision=expected_revision, confirmation_id=confirmation_id)
            fixed_ids=[i for i in current_ids if not i.startswith('v7:')]
            v7_ids={i for i in current_ids if i.startswith('v7:')}
            v7_ids.add('v7:'+str(row_id))
            projected_ids=fixed_ids+sorted(v7_ids)
            pool_service.enforce_maximum_count(
                count=len(projected_ids), fixed_count=len(fixed_ids),
                generated_count=len(v7_ids), question_ids=projected_ids,
                stage='STAGE4_SINGLE_CONFIRMATION')
        previous=events(conn,assessment_id).get(str(row_id))
        if action=='CONFIRM':
            import re
            normalize=lambda value: re.sub(r'\s+',' ',str(value).casefold()).strip()
            signature=lambda question: (normalize(question['stem']),
                tuple((option['code'],normalize(option['label'])) for option in question['options']))
            for other in rows(conn,actor_id=actor_id,assessment_id=assessment_id):
                if str(other['question_row_id'])==str(row_id):continue
                other_event=events(conn,assessment_id).get(str(other['question_row_id']))
                if (other_event and other_event['action']=='CONFIRM'
                    and other_event['assessment_revision']==expected_revision
                    and str(other_event['confirmation_id'])==str(confirmation_id)
                    and other_event['context_packet_hash']==p['bcb_fingerprint']
                    and signature(other['question_json'])==signature(row['question_json'])):
                    raise WorkflowHeld('V7_DUPLICATE_CONFIRMED_QUESTION')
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


def reset_confirmed_pool(engine, *, actor_id, assessment_id, revision, confirmation_id,
                         context_packet_hash, rationale, dry_run=False):
    """Retire the previous active confirmed pool without deleting anything.

    A full regeneration reuses the same confirmation and revision, so the
    owner's earlier SELECT/CONFIRM events would otherwise still satisfy the
    confirmed pool for questions that belong to the previous campaign. Appending
    DESELECT events is the existing, append-only way to make that selection stop
    being current; every question row, decision event and published
    questionnaire is preserved for audit and version history.

    Only a full regeneration may call this. A targeted retry keeps the parent's
    generation scope and must not discard questions it did not ask for.

    ``dry_run`` performs the identical validation and reports what would be
    retired, writing nothing. Generation uses it as a pre-flight so a stale
    revision is refused *before* provider tokens are spent, and then performs
    the real retirement only once the replacement campaign has actually
    persisted a question. Retiring earlier would leave the previous generation
    active (it is still the newest group that persisted questions) while its
    confirmed selections had already been withdrawn -- a failed attempt must
    leave the previous pool exactly as it was.
    """
    import json
    with engine.begin() as conn:
        if not _selection_schema_adopted(conn):
            return {'deselected':0,'schema_adopted':False}
        _bind(conn,actor_id)
        a=conn.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments WHERE id=:a AND owner_user_id=:u FOR UPDATE'),
            {'a':str(assessment_id),'u':str(actor_id)}).mappings().first()
        if not a or a['revision']!=revision or a['confirmed_revision']!=revision:
            raise WorkflowHeld('V7_SELECTION_CONTEXT_STALE')
        previous_events=events(conn,assessment_id)
        if not previous_events:
            return {'deselected':0,'schema_adopted':True}
        # Read the digest directly: the selection projection is already scoped to
        # the active generation, and the reset must be able to retire rows that
        # the *new* campaign scope is about to exclude.
        digests={str(r['question_row_id']):r['question_sha256']
                 for r in conn.execute(text('SELECT question_row_id,question_sha256 '
                     'FROM public.m2_qg_v7_questions WHERE assessment_id=:a'),
                     {'a':str(assessment_id)}).mappings()}
        retire=[]
        for qid,previous in previous_events.items():
            bound=(previous['assessment_revision']==revision
                and str(previous['confirmation_id'])==str(confirmation_id)
                and previous['context_packet_hash']==context_packet_hash)
            if not bound or previous['action'] not in ('SELECT','CONFIRM'):
                continue
            if qid not in digests:
                continue
            retire.append((qid,previous))
        if dry_run:
            return {'deselected':0,'would_deselect':len(retire),'schema_adopted':True,'dry_run':True}
        for qid,previous in retire:
            conn.execute(text("""INSERT INTO public.m2_qg_v7_pool_decisions
                (event_id,question_row_id,assessment_id,owner_user_id,confirmation_id,assessment_revision,
                 context_packet_hash,question_sha256,action,expected_option_codes,rationale)
                VALUES (:e,:q,:a,:u,:c,:r,:h,:s,'DESELECT',CAST(:codes AS jsonb),:why)"""),
                {'e':str(uuid4()),'q':qid,'a':str(assessment_id),'u':str(actor_id),
                 'c':str(confirmation_id),'r':revision,'h':context_packet_hash,
                 's':digests[qid],
                 'codes':json.dumps(list(previous.get('expected_option_codes') or [])),
                 'why':rationale})
    return {'deselected':len(retire),'schema_adopted':True}


def pool_fingerprint(es,p):
    return digest(sorted((qid,str(e['event_id'])) for qid,e in es.items()
        if e['action']=='CONFIRM' and e['assessment_revision']==p['revision']
        and str(e['confirmation_id'])==str(p['confirmation_id']) and e['context_packet_hash']==p['bcb_fingerprint']))


def confirm_pool(engine,*,actor_id,assessment_id,confirmation_id,expected_revision,
                 expected_bcb_fingerprint,expected_pool_fingerprint,questions):
    """Validate a complete replacement before any append; one transaction."""
    import json,re
    source,p=current(engine,actor_id=actor_id,assessment_id=assessment_id)
    if (p['revision']!=expected_revision or str(p['confirmation_id'])!=str(confirmation_id)
        or p['bcb_fingerprint']!=expected_bcb_fingerprint):raise WorkflowHeld('V7_SELECTION_CONTEXT_STALE')
    with engine.begin() as conn:
        _bind(conn,actor_id)
        a=conn.execute(text('SELECT revision,confirmed_revision FROM public.m2_assessments WHERE id=:a AND owner_user_id=:u FOR UPDATE'),
            {'a':str(assessment_id),'u':str(actor_id)}).mappings().first()
        if not a or a['revision']!=expected_revision or a['confirmed_revision']!=expected_revision:raise WorkflowHeld('V7_SELECTION_CONTEXT_STALE')
        if not adopted(conn):raise WorkflowHeld('V7_SELECTION_SCHEMA_NOT_ADOPTED')
        es=events(conn,assessment_id)
        if pool_fingerprint(es,p)!=expected_pool_fingerprint:raise WorkflowHeld('V7_CONFIRMED_POOL_CHANGED')
        current_ids,pool_service=_confirmed_pool_ids(
            conn, actor_id=actor_id, assessment_id=assessment_id,
            revision=expected_revision, confirmation_id=confirmation_id)
        fixed_ids=[i for i in current_ids if not i.startswith('v7:')]
        proposed_ids=['v7:'+str(item['question_id']).removeprefix('v7:')
                      for item in questions]
        pool_service.enforce_maximum_count(
            count=len(fixed_ids)+len(proposed_ids), fixed_count=len(fixed_ids),
            generated_count=len(proposed_ids),
            question_ids=fixed_ids+proposed_ids,
            stage='STAGE4_ATOMIC_CONFIRMATION')
        records={str(r['question_row_id']):r for r in rows(conn,actor_id=actor_id,assessment_id=assessment_id)}
        req=requirements(conn,actor_id=actor_id,assessment_id=assessment_id)
        proposed={};blockers=[];signatures={}
        for item in questions:
            qid=str(item['question_id']).removeprefix('v7:');codes=item['expected_option_codes'];row=records.get(qid)
            codes=list(dict.fromkeys(codes));problems=[]
            if qid in proposed:problems.append('DUPLICATE_QUESTION_ID')
            if row is None:problems.append('V7_QUESTION_NOT_FOUND')
            else:
                problems.extend(reasons(row,source,p,conn,req.get(row['objective_id'])))
                body=GeneratedQuestion.model_validate(row['question_json'])
                if (not codes or not set(codes)<={o.code for o in body.options} or not body.min_selections<=len(codes)<=body.max_selections
                    or len(codes)>1 and any(o.exclusive and o.code in codes for o in body.options)):problems.append('V7_OWNER_INTENTION_REQUIRED')
                normalize=lambda v:re.sub(r'\s+',' ',str(v).casefold()).strip()
                signature=(normalize(body.stem),tuple((o.code,normalize(o.label)) for o in body.options))
                if signature in signatures:problems.append('V7_DUPLICATE_CONFIRMED_QUESTION')
                signatures[signature]=qid
            proposed[qid]=codes
            if problems:blockers.append({'question_id':'v7:'+qid,'codes':problems,
                'reasons':compatibility(row,source,p,conn)['reasons'] if row else ['Question not found.']})
        if blockers:
            exc=WorkflowHeld('V7_POOL_VALIDATION_FAILED');exc.detail={'blockers':blockers,'requested_count':len(questions),
                'compatible_count':len(questions)-len(blockers),'unresolved_count':len(blockers),'previous_pool_preserved':True,
                'message':'; '.join(b['question_id']+': '+', '.join(b['codes'])+' '+ '; '.join(b['reasons']) for b in blockers)}
            raise exc
        for qid in set(proposed)|set(es):
            row=records.get(qid)
            if not row:continue
            previous=es.get(qid)
            bound=previous and previous['assessment_revision']==expected_revision and str(previous['confirmation_id'])==str(confirmation_id) and previous['context_packet_hash']==p['bcb_fingerprint']
            if qid in proposed:
                action='CONFIRM';codes=proposed[qid]
                if bound and previous['action']=='CONFIRM' and set(previous['expected_option_codes'])==set(codes):continue
            elif bound and previous['action'] in ('SELECT','CONFIRM'):action='DESELECT';codes=previous['expected_option_codes']
            else:continue
            conn.execute(text("""INSERT INTO public.m2_qg_v7_pool_decisions
                (event_id,question_row_id,assessment_id,owner_user_id,confirmation_id,assessment_revision,
                 context_packet_hash,question_sha256,action,expected_option_codes,rationale)
                VALUES (:e,:q,:a,:u,:c,:r,:h,:s,:action,CAST(:codes AS jsonb),:why)"""),
                {'e':str(uuid4()),'q':qid,'a':str(assessment_id),'u':str(actor_id),'c':str(confirmation_id),
                 'r':expected_revision,'h':p['bcb_fingerprint'],'s':row['question_sha256'],'action':action,
                 'codes':json.dumps(codes),'why':'Owner-confirmed atomic Stage 4 development selection; '+DEVELOPMENT_POLICY+'. No scientific or publication authority.'})
        return {'requested_count':len(questions),'compatible_count':len(questions),'confirmed_count':len(questions),
            'unresolved_count':0,'question_ids':['v7:'+qid for qid in proposed],
            'pool_fingerprint':pool_fingerprint(events(conn,assessment_id),p),
            'development_policy':DEVELOPMENT_POLICY,'publication_authorized':False,
            'fielding_authorized':False,'scientifically_accepted':False}
