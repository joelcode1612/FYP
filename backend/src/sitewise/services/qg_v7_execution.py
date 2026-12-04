"""Reuse exact owner-bound single-use consent for individual legacy requests.

Existing registry consent tables and guards remain unchanged. Each request
has its own input/intent binding, authorization and one-way consumption.
"""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4, uuid5, UUID

from sqlalchemy import text

from sitewise.project1 import ai_processing_consent, provider, qg_authorization
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.qg_v7 import PERMANENT
PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT'

TABLE = 'public.m2_qg_v7_execution_consents'
CONTRACT = 'qg-v7-execution-consent/1'
DATA_SHARED = ['objective_relevant_confirmed_bcb_projection', 'research_objective_definitions',
               'legacy_candidate_measurement_contract', 'individual_measurement_intent',
               'source_refs_and_binding_metadata', 'measurement_applicable_uncertainties']


def _bind(conn, actor_id):
    from sitewise.services.qg_v7_generation import _bind as bind
    bind(conn, actor_id)


def adopted(conn):
    return bool(conn.execute(text('SELECT to_regclass(:t) IS NOT NULL'), {'t': TABLE}).scalar())


def _require_schema(conn):
    if not adopted(conn):
        raise WorkflowHeld('QG_V7_REGISTRY_EXECUTION_SCHEMA_NOT_ADOPTED')


def objective_execution_blockers(conn, objective_id):
    """Report deployed consent/authority limitations separately from relevance."""
    if objective_id in PERMANENT:
        return []
    definitions=conn.execute(text("""
        SELECT conname,pg_get_constraintdef(oid) AS definition FROM pg_constraint
        WHERE conrelid IN ('public.m2_qg_v7_execution_consents'::regclass,
                          'public.m2_qg_authorizations'::regclass) AND contype='c'
    """)).mappings().all()
    consent=next((str(r['definition']) for r in definitions
        if r['conname']=='m2_qg_v7_execution_consents_objective_id_check'),'')
    authority=next((str(r['definition']) for r in definitions
        if r['conname']=='m2_qg_authorizations_authority_present'),'')
    nullable=conn.execute(text("""SELECT is_nullable FROM information_schema.columns
        WHERE table_schema='public' AND table_name='m2_qg_v7_execution_consents'
          AND column_name='registry_authority_id'""")).scalar()
    blockers=[]
    if not ("'"+objective_id+"'") in consent and 'AO0[1-7]' not in consent:
        blockers.append('QG_ADDITIONAL_EXECUTION_CONSENT_SCHEMA_UNSUPPORTED')
    if 'ADDITIONAL_ASSESSMENT_OBJECTIVE' not in authority or nullable!='YES':
        blockers.append('QG_ADDITIONAL_EXECUTION_AUTHORITY_SCHEMA_UNSUPPORTED')
    return blockers


def execution_limits(output_token_limit=4000):
    from sitewise.core import config
    if type(output_token_limit) is not int or output_token_limit not in (4000,8000):
        raise WorkflowHeld('LEGACY_QG_OUTPUT_LIMIT_NOT_SUPPORTED')
    return {'maximum_output_tokens':output_token_limit,
            'maximum_input_bytes':provider.MAX_INPUT_BYTES,
            'timeout_seconds':config.provider_timeout_seconds(),
            'maximum_concurrency':10,'automatic_retries':False}


def call_binding(source, provenance, authority, model, objective_id=None):
    prompt = PROMPTS[PROMPT_KEY]
    call = {'assessment_id':source.binding.assessment_id,
            'confirmation_id':source.binding.confirmation_id,
            'revision':source.binding.revision, 'context_id':provenance['context_id'],
            'bcb_fingerprint':source.binding.bcb_fingerprint,
            'objective_id':objective_id or source.policy.selected_objective_ids[0],
            'registry_authority_id':authority['registry_authority_id'],
            'input_sha256':digest({'source':source.model_dump(mode='json', by_alias=True),'execution_limits':getattr(source,'execution_limits',execution_limits())}),
            'prompt_version':prompt.version, 'prompt_sha256':prompt.fingerprint,
            'endpoint':provider.ENDPOINT,'model':model,
            'quantity':source.policy.requested_count}
    if call['objective_id'] not in PERMANENT:
        call['restored_decision_id'] = authority['decision_id']
        call['measurement_intent_id'] = source.payload['individual_request']['measurement_intent_id']
    return call


def prepare(engine, *, actor_id, assessment_id, objective_ids, quantity=5, model=None, question_counts=None, request_purposes=None, output_token_limit=4000):
    """Read-only manifest. Missing stimulus holds only its own objective."""
    from sitewise.services.qg_v7_generation import _authority, ALLOWED_MODELS
    model = model or provider.MODEL
    if model not in ALLOWED_MODELS or not 1 <= quantity <= 20:
        raise WorkflowHeld('QG_V7_INVALID_EXECUTION_REQUEST')
    # Permanent objectives come from the registry; an approved additional
    # objective is eligible only when the current source says so (relevance,
    # owner approval, applicability and measurement readiness). Refusing every
    # non-permanent id made a selectable additional objective impossible to
    # generate for; accepting an ineligible one would dispatch a measurement the
    # declaration does not support. The source is the one authority for both.
    if not objective_ids:
        raise WorkflowHeld('QG_V7_REGISTRY_OBJECTIVE_REQUIRED')
    from sitewise.project1.qg_v7_input import build_input as _build_input
    _source, _provenance = _build_input(engine, actor_id=actor_id,
                                        assessment_id=assessment_id, bank='customer')
    _eligible = {o.objective_id for o in _source.objectives if o.eligible()}
    _unknown = [oid for oid in objective_ids if oid not in _eligible]
    if _unknown:
        raise WorkflowHeld('QG_V7_REGISTRY_OBJECTIVE_REQUIRED')
    from sitewise.services.legacy_qg_generation import prepare_requests
    requests,held=prepare_requests(engine,actor_id=actor_id,assessment_id=assessment_id,
        objective_ids=objective_ids,quantity=quantity,question_counts=question_counts,request_purposes=request_purposes)
    calls=[];request_details=[]
    with engine.connect() as conn:
        _bind(conn,actor_id)
        schema=adopted(conn)
        for source,p,info in requests:
            blockers=objective_execution_blockers(conn,info['objective_id'])
            if blockers:
                held.append({**info,'scope':'EXECUTION_SCHEMA','reason':blockers[0],
                    'blockers':blockers})
                continue
            source.execution_limits={**execution_limits(output_token_limit),'maximum_concurrency':min(10,len(requests))}
            authority=_authority(conn,assessment_id=assessment_id,confirmation_id=p['confirmation_id'],
                                 revision=p['revision'],objective_id=info['objective_id'],
                                 restored_decisions=p.get('restored_decisions'))
            calls.append(call_binding(source,p,authority,model))
            request_details.append(info)
    eligible=list(dict.fromkeys(info['objective_id'] for _,_,info in requests))
    manifest = {'contract_version':CONTRACT,'owner_user_id':str(actor_id),
        'assessment_id':str(assessment_id),'calls':calls,'held':held,
        'data_shared':DATA_SHARED,'entire_context_packet':False,
        'execution_limits':{**execution_limits(output_token_limit),'maximum_concurrency':min(10,len(requests))},'spending_limit_enforced':False,
        'maximum_cost':None,'authorization_bindings_are_per_objective':True,
        'max_calls':len(calls),'requests':request_details,'execution_mode':'CONCURRENT_INDIVIDUAL','maximum_concurrency':min(10,len(requests)),'selected_objective_ids':eligible,'maximum_questions':len(calls),'requested_question_count':quantity,'maximum_questions_per_call':1,'max_attempts_per_call':1,'automatic_retries':False,
        'fielding_authorized':False,'question_approval':False}
    return {'manifest':manifest,'manifest_sha256':digest(manifest),
            'schema_adopted':schema,'ready_for_consent':schema and bool(calls)}


def grant(engine, *, actor_id, assessment_id, objective_ids, quantity, model,
          manifest_sha256, granted, request_id, question_counts=None, request_purposes=None, output_token_limit=4000):
    """Persist only an explicit consent to the exact current manifest."""
    if granted is not True:
        return {'granted':False,'consent_ids':[]}
    preview = prepare(engine,actor_id=actor_id,assessment_id=assessment_id,
                      objective_ids=objective_ids,quantity=quantity,model=model,question_counts=question_counts,request_purposes=request_purposes,output_token_limit=output_token_limit)
    if preview['manifest_sha256'] != manifest_sha256:
        raise WorkflowHeld('QG_V7_CONSENT_MANIFEST_CHANGED')
    if not preview['manifest']['calls']:
        raise WorkflowHeld('QG_V7_NO_READY_OBJECTIVE')
    now = datetime.now(timezone.utc)
    consent_ids=[]
    with engine.begin() as conn:
        _bind(conn,actor_id)
        _require_schema(conn)
        for index,call in enumerate(preview['manifest']['calls']):
            consent_id=str(uuid4())
            block={'contract_version':CONTRACT,'granted':True,
                   'granted_by':str(actor_id),'manifest_sha256':manifest_sha256,
                   'data_shared':DATA_SHARED,'entire_context_packet':False,
                   'max_attempts':1,'automatic_retries':False,'call':call}
            block['consent_digest']=ai_processing_consent.consent_digest(block)
            conn.execute(text(f"""INSERT INTO {TABLE}
                (consent_id,owner_user_id,assessment_id,confirmation_id,assessment_revision,
                 context_id,context_packet_hash,objective_id,registry_authority_id,restored_decision_id,input_sha256,
                 prompt_version,prompt_sha256,model,endpoint,quantity,manifest_sha256,
                 consent_digest,consent_block,request_id,expires_at)
                VALUES (:id,:u,:a,:c,:r,:ctx,:h,:o,:reg,:restored,:input,:pv,:ph,:model,:endpoint,:q,
                        :manifest,:digest,CAST(:block AS jsonb),:request,:expires)"""),
                {'id':consent_id,'u':str(actor_id),'a':str(assessment_id),
                 'c':call['confirmation_id'],'r':call['revision'],'ctx':call['context_id'],
                 'h':call['bcb_fingerprint'],'o':call['objective_id'],'reg':call['registry_authority_id'],
                 'restored':call.get('restored_decision_id'),'input':call['input_sha256'],'pv':call['prompt_version'],'ph':call['prompt_sha256'],
                 'model':call['model'],'endpoint':call['endpoint'],'q':call['quantity'],
                 'manifest':manifest_sha256,'digest':block['consent_digest'],
                 'block':json.dumps(block),'request':str(uuid5(UUID(str(request_id)),str(index))),'expires':now+timedelta(hours=1)})
            consent_ids.append({'request_number':preview['manifest']['requests'][index]['request_number'],
                                'objective_id':call['objective_id'],'consent_id':consent_id})
    return {'granted':True,'consent_ids':consent_ids,'manifest_sha256':manifest_sha256,
            'dispatched':False,'fielding_authorized':False}


def issue(engine, *, actor_id, source, provenance, authority, model, consent_id, objective_id=None):
    """Issue through the existing ledger only after exact consent verification."""
    call=call_binding(source,provenance,authority,model,objective_id=objective_id)
    with engine.begin() as conn:
        _bind(conn,actor_id)
        _require_schema(conn)
        blockers=objective_execution_blockers(conn,call['objective_id'])
        if blockers:
            raise WorkflowHeld(blockers[0])
        if consent_id is None:
            # The existing Stage 4 client does not carry grant ids. Resolve
            # only a previously granted, exact input/prompt/model permission;
            # this never creates consent or borrows a V6 proposal grant.
            consent_id = conn.execute(text(f"""SELECT consent_id FROM {TABLE}
                WHERE owner_user_id=:u AND assessment_id=:a AND confirmation_id=:c
                  AND objective_id=:o AND input_sha256=:input AND prompt_sha256=:prompt
                  AND model=:model AND endpoint=:endpoint AND quantity=:q
                  AND context_packet_hash=:hash AND consumed_at IS NULL
                  AND revoked_at IS NULL AND expires_at>now()
                ORDER BY granted_at DESC LIMIT 1"""),
                {'u':str(actor_id),'a':call['assessment_id'],'c':call['confirmation_id'],
                 'o':call['objective_id'],'input':call['input_sha256'],'prompt':call['prompt_sha256'],
                 'model':model,'endpoint':call['endpoint'],'q':call['quantity'],'hash':call['bcb_fingerprint']}).scalar()
            if consent_id is None:
                raise WorkflowHeld('QG_V7_EXECUTION_CONSENT_REQUIRED')
        row=conn.execute(text(f"SELECT * FROM {TABLE} WHERE consent_id=:id AND owner_user_id=:u FOR UPDATE"),
                         {'id':str(consent_id),'u':str(actor_id)}).mappings().one_or_none()
        if not row or row['revoked_at'] or row['expires_at'] <= datetime.now(timezone.utc):
            raise WorkflowHeld('QG_V7_EXECUTION_CONSENT_NOT_VALID')
        if row['consumed_at']:
            raise WorkflowHeld('QG_CONSENT_ALREADY_CONSUMED')
        block=row['consent_block']
        if (block.get('contract_version') != CONTRACT or block.get('granted') is not True
                or block.get('granted_by') != str(actor_id) or block.get('call') != call
                or block.get('max_attempts') != 1 or block.get('automatic_retries') is not False
                or block.get('data_shared') != DATA_SHARED
                or block.get('consent_digest') != ai_processing_consent.consent_digest(block)
                or block['consent_digest'] != row['consent_digest']):
            raise WorkflowHeld('QG_V7_EXECUTION_CONSENT_BINDING_MISMATCH')
        existing=conn.execute(text('SELECT authorization_id,consumed_at FROM public.m2_qg_authorizations WHERE v7_consent_id=:id'),
                              {'id':str(consent_id)}).mappings().one_or_none()
        if existing:
            if existing['consumed_at']:
                raise WorkflowHeld('QG_AUTHORIZATION_CONSUMED')
            return {'authorization_id':str(existing['authorization_id']),'v7_consent_id':str(consent_id)}
        aid=str(uuid4())
        objective=next(o for o in source.objectives if o.objective_id==call['objective_id'])
        spec=objective.approved_measurement or {}
        conn.execute(text("""INSERT INTO public.m2_qg_authorizations
            (authorization_id,assessment_id,confirmation_id,assessment_revision,source_fingerprint,
             context_id,context_packet_hash,objective_id,objective_kind,measurement_basis,
             measurement_id,measurement_version,prompt_version,prompt_sha256,issued_by,expires_at,
             request_id,purpose,scope,consent_version,consent_digest,v7_consent_id,restored_decision_id)
             VALUES (:id,:a,:c,:r,:source,:ctx,:h,:o,:kind,:basis,:mid,:mv,:pv,:ph,:u,:expires,
                     :request,:purpose,:scope,:cv,:digest,:consent,:restored)"""),
             {'id':aid,'a':call['assessment_id'],'c':call['confirmation_id'],'r':call['revision'],
              'source':authority['source_fingerprint'],'ctx':call['context_id'],'h':call['bcb_fingerprint'],
              'o':call['objective_id'],'kind':authority['objective_kind'],'basis':objective.measurement_basis,
              'mid':spec.get('measurement_id'),'mv':spec.get('measurement_version'),
              'pv':call['prompt_version'],'ph':call['prompt_sha256'],'u':str(actor_id),
              'expires':row['expires_at'],'request':str(uuid4()),'purpose':qg_authorization.QG_PURPOSE,
              'scope':qg_authorization.QG_SCOPE,'cv':CONTRACT,'digest':row['consent_digest'],
              'consent':str(consent_id),'restored':call.get('restored_decision_id')})
    return {'authorization_id':aid,'v7_consent_id':str(consent_id),'restored_decision_id':call.get('restored_decision_id')}
