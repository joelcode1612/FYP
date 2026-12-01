"""One explicitly authorized actual evaluation. Default only prepares, never dispatches.

No retry or model switch. Existing TokenHarbor adapter and existing PostgreSQL
attempt ledger are used; backup and all reservations precede the one call.
"""
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import UUID
from sqlalchemy import text

from current_preflight import HERE, BACKEND, ACTOR, ASSESSMENT, build
sys.path.insert(0, str(BACKEND / 'src'))
from sitewise.core import config
from sitewise.project1 import budget, qg_authorization, qg_attempt
from sitewise.project1 import spending
from sitewise.project1.contracts import canonical, digest, WorkflowHeld
from sitewise.project1.provider import TokenHarbor, ENDPOINT
from sitewise.project1.prompts import Prompt
from sitewise.project1.ledger import PostgresAttemptLedger
from sitewise.project1.runs import ensure_run
from sitewise.project1.qg_v7_input import _bind
from sitewise.project1.qg_candidate_v03 import VERSION, ActualOutput, validate_actual, persist_held, read_latest

MODEL = 'deepseek-v4.1-flash-1017'
MAX_TOKENS = 12000
COST_CEILING_USD = 0.50
ATTEMPT_KEY = 'QG03-ACTUAL-ONE-ATTEMPT-20261201'

def save(path, body):
    path.write_text(json.dumps(body,indent=2,ensure_ascii=False,default=str)+'\n',encoding='utf-8')

def backup(db, out):
    """Full recoverable archive plus preexisting budget file, before ANY DB write."""
    url=db.url
    archive=out/'project1_pg18_migrated_tests.dump'
    binaries=Path(r'C:\Program Files\PostgreSQL\18\bin')
    env=dict(os.environ,PGPASSWORD=url.password or '')
    subprocess.run([str(binaries/'pg_dump.exe'),'-h',url.host or '127.0.0.1','-p',str(url.port),'-U',url.username,'-d',url.database,'-Fc','-f',str(archive)],env=env,check=True,capture_output=True,timeout=300)
    toc=subprocess.run([str(binaries/'pg_restore.exe'),'--list',str(archive)],check=True,capture_output=True,text=True)
    (out/'restore_contents.txt').write_text(toc.stdout,encoding='utf-8')
    subprocess.run([str(binaries/'pg_restore.exe'),'--file',str(out/'recoverable.sql'),str(archive)],check=True,capture_output=True,timeout=300)
    bp=budget.state_path()
    if bp.exists():
        shutil.copy2(bp,out/'budget_state.before.json')
    receipt={'archive':str(archive),'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'bytes':archive.stat().st_size,'toc_read':True,'archive_decode':True,'restore_to_database':'NOT_RUN'}
    save(out/'backup.json',receipt)
    return receipt

def prepare():
    source,context,db=build()
    terms=spending.require_dispatch_terms()
    if MAX_TOKENS > terms['max_output_tokens'] or COST_CEILING_USD > terms['cost_ceiling_usd']:
        raise WorkflowHeld('QG03_DISPATCH_TERMS_EXCEED_ADOPTED')
    # Only compact data is dispatched; full sealed definitions remain locally pinned.
    source['input_sha256_note']='The required output input_sha256 is supplied in evaluation_policy.input_sha256; it fingerprints the full source_data excluding evaluation_policy.'
    prompt=Prompt(VERSION,'You are a bounded customer questionnaire candidate evaluator.',(HERE/'QG_V7_CANDIDATE_03.txt').read_text(encoding='utf-8'))
    # Pin the hash outside source_data so it has no circular self-reference.
    source_hash=digest(source)
    envelope={'source_data':source,'evaluation_policy':{'input_sha256':source_hash,'generation_held':True,'authority':'USER_AUTHORIZED_ONE_ACTUAL_EVALUATION_ONLY','max_attempts':1,'scientific_acceptance':False}}
    evidence=json.loads((HERE/'provider_evidence.json').read_text(encoding='utf-8'))
    allowed={m['id'] for m in evidence['captured_models'] if m['id'].startswith(('mimo-','deepseek-'))}
    if MODEL not in allowed or MODEL != evidence['selected_model']:
        raise WorkflowHeld('QG03_MODEL_NOT_IN_CAPTURED_ALLOWLIST')
    adapter=TokenHarbor(config.settings.tokenharbor_api_key,enabled=True,model=MODEL,max_tokens=MAX_TOKENS,identity_exception=False,structured_mode=config.settings.tokenharbor_structured_mode,timeout=config.provider_timeout_seconds())
    messages=prompt.messages(envelope,ActualOutput.model_json_schema())
    payload=adapter.prepare_payload(messages,ActualOutput)
    with db.connect() as conn:
        _bind(conn,ACTOR)
        admission=conn.execute(text('''SELECT admission_id,objective_id,source_fingerprint,confirmation_id,confirmation_revision
            FROM public.m2_bdj_objective_admissions WHERE assessment_id=:a AND objective_id='O1'
            AND confirmation_id=:c AND confirmation_revision=:r AND decision='WORTH_RESEARCHING'
            ORDER BY created_at DESC LIMIT 1'''),{'a':ASSESSMENT,'c':context['confirmation_id'],'r':context['revision']}).mappings().one()
        measure=conn.execute(text('''SELECT measurement_id,measurement_version FROM public.m2_qg_authorizations
            WHERE assessment_id=:a AND objective_admission_id=:ad ORDER BY issued_at DESC LIMIT 1'''),{'a':ASSESSMENT,'ad':str(admission['admission_id'])}).mappings().one()
    facts={'provider':'tokenharbor','model':MODEL,'model_requested':MODEL,'model_current_availability':'UNVERIFIED_NO_PROBE',
        'max_tokens':MAX_TOKENS,'cost_ceiling_usd':COST_CEILING_USD,'no_retry':True,'no_model_switch':True,
        'spending_terms':terms,'cost_control':'ADOPTED_PRE_DISPATCH_REFUSAL_THRESHOLD_NOT_PROVIDER_ENFORCED_MONETARY_CAP',
        'payload_bytes':len(json.dumps(payload).encode()),'payload_sha256':digest(payload),'input_sha256':source_hash,
        'prompt_version':prompt.version,'prompt_sha256':prompt.fingerprint,'binding':source['binding'],
        'baseline_candidates':13,'authority_conflict_counts':source['authority_conflict_counts'],'generation':'HELD_NO_QUESTIONS',
        'budget_remaining':budget.remaining(),'provider_configured':config.tokenharbor_available(),
        'evaluation_admission_id':str(admission['admission_id']),
        'historical_measurement_identity':dict(measure),'scientific_approval':False,
        'instrument_id_semantics':'m2_qg_v7_runs.instrument_id records BCB entrepreneur instrument FK only; receipt.customer_candidate_bank pins sealed customer source',
        'bcb_fingerprint_semantics':'bcb_fingerprint is the verified persisted context_packet_hash, identical to existing V7 adapter convention; not a newly inferred business-source fingerprint'}
    save(HERE/'actual.dispatch_preflight.json',facts)
    save(HERE/'actual.input.json',source)
    save(HERE/'actual.output.schema.json',ActualOutput.model_json_schema())
    save(HERE/'prompt.manifest.json',{'version':VERSION,'sha256':prompt.fingerprint,'production_active':False})
    return source,context,db,prompt,adapter,payload,messages,dict(admission),dict(measure),facts

def execute(expected_hash, *, resume_predispatch=False):
    source,context,db,prompt,adapter,payload,messages,admission,measure,facts=prepare()
    if facts['payload_sha256'] != expected_hash:
        raise WorkflowHeld('QG03_APPROVED_PAYLOAD_DRIFT')
    if not config.tokenharbor_available() or budget.remaining()<1:
        raise WorkflowHeld('QG03_PROVIDER_OR_BUDGET_UNAVAILABLE')
    # Exclusive durable guard is intentionally never removed, including errors.
    out=HERE/'actual_execution'
    if resume_predispatch:
        prior=json.loads((out/'receipt.json').read_text(encoding='utf-8'))
        if prior.get('execution') is not None or prior.get('global_budget_reservation') or prior.get('postgres_attempt'):
            raise WorkflowHeld('QG03_RESUME_FORBIDDEN_DISPATCH_OR_RESERVATION_EXISTS')
        if not prior.get('authorization_id'):
            raise WorkflowHeld('QG03_RESUME_BINDING_MISMATCH')
        # Preserve the genuine failure as immutable local evidence; no lock is removed.
        shutil.copy2(out/'receipt.json',out/'predispatch_local_failure.receipt.json')
        backup_receipt=prior['backup']
        archive=Path(backup_receipt['archive'])
        if hashlib.sha256(archive.read_bytes()).hexdigest() != backup_receipt['sha256']:
            raise WorkflowHeld('QG03_BACKUP_HASH_MISMATCH')
    else:
        fd=os.open(str(HERE/'ONE_ATTEMPT_LOCK'),os.O_WRONLY|os.O_CREAT|os.O_EXCL)
        os.write(fd,b'One actual evaluation authorized; never automatically retry.\n');os.close(fd)
        out.mkdir(exist_ok=False)
        backup_receipt=backup(db,out)
    receipt={**facts,'started_at':datetime.now(timezone.utc).isoformat(),'fielding_authorized':False,'scientific_acceptance':False,
        'customer_candidate_bank':source['bank'],'actual_input':source,'backup':backup_receipt}
    if resume_predispatch:
        receipt['continued_after_local_predispatch_failure']=True
        receipt['prior_authorization_id']=prior['authorization_id']
        receipt['prior_payload_sha256']=prior['payload_sha256']
        receipt['continuation_reason']='Corrected registered-vs-unresolved source statuses and verify signature before any reservation or provider dispatch; changed prompt requires a new exact-bound unconsumed authorization.'
    save(out/'receipt.json',receipt)
    kwargs={'actor_id':ACTOR,'assessment_id':ASSESSMENT,'confirmation_id':context['confirmation_id'],
        'assessment_revision':context['revision'],'source_fingerprint':admission['source_fingerprint'],
        'context_id':context['context_id'],'context_packet_hash':context['context_packet_hash'],'objective_id':'O1',
        'objective_admission_id':str(admission['admission_id']),**measure,'prompt_version':prompt.version,'prompt_sha256':prompt.fingerprint}
    request_id=digest({'one_attempt':ATTEMPT_KEY,'payload':facts['payload_sha256']})
    attempt=None;ledger=None;reserved=False
    try:
        auth=qg_authorization.issue(db,**kwargs,ttl=timedelta(hours=1),request_id=UUID(request_id[:32]))
        receipt['authorization_id']=str(auth['authorization_id'])
        verify_kwargs={k:v for k,v in kwargs.items() if k not in ('confirmation_id','assessment_revision')}
        qg_authorization.verify(db,authorization_id=auth['authorization_id'],**verify_kwargs)
        run_id=ensure_run(db,UUID(ACTOR),UUID(ASSESSMENT),context['revision'],source_fingerprint=facts['input_sha256'],policy_fingerprint=digest({'prompt':prompt.fingerprint,'model':MODEL,'request':facts['payload_sha256'],'one_attempt':ATTEMPT_KEY}))
        ledger=PostgresAttemptLedger(db,UUID(ACTOR),run_id)
        slot=budget.reserve(scenario=ATTEMPT_KEY,request_id=request_id);reserved=True
        receipt['global_budget_reservation']={'slot':slot,'request_id':request_id}
        receipt['qg_authorization_reservation']=qg_attempt.reserve(db,actor_id=ACTOR,authorization_id=auth['authorization_id'],assessment_id=ASSESSMENT,confirmation_id=context['confirmation_id'],assessment_revision=context['revision'],objective_decision_id=None)
        attempt=ledger.reserve('QG',prompt.version,prompt.fingerprint,facts['payload_sha256'])
        receipt['postgres_attempt']={'run_id':str(run_id),'attempt_no':attempt,'reserved_before_dispatch':True}
        save(out/'receipt.json',receipt)
        # Fresh currentness read after all reservations; no second provider call anywhere.
        from sitewise.project1.qg_v7_input import load_confirmed_context
        fresh=load_confirmed_context(db,actor_id=ACTOR,assessment_id=ASSESSMENT)
        if (fresh['confirmation_id'],fresh['revision'],fresh['context_packet_hash']) != (context['confirmation_id'],context['revision'],context['context_packet_hash']):
            raise WorkflowHeld('QG03_SOURCE_MOVED_BEFORE_DISPATCH')
        raw=adapter.complete(messages,ActualOutput)
        receipt['execution']=adapter.last_execution
        raw_dict=raw.model_dump(mode='json') if hasattr(raw,'model_dump') else raw
        save(out/'provider.output.json',raw_dict)
        output=validate_actual(source,raw_dict)
        receipt['output']=output.model_dump(mode='json')
        receipt['output_sha256']=digest(receipt['output'])
        receipt['outcome']='VALIDATED_HELD_EVALUATION'
        ledger.finish(attempt,'returned',digest(receipt['output']),model_returned=adapter.last_execution.get('model_returned'),provider_response_status=adapter.last_execution.get('http_status'))
        receipt['attempt_receipt_recorded']=True
        budget.settle(request_id=request_id,outcome='COMPLETED',run_id=str(run_id),attempt_no=attempt,usage=adapter.last_execution.get('usage'),provider_reported_cost=adapter.last_execution.get('provider_reported_cost'))
        receipt['persisted_run_id']=persist_held(db,actor_id=ACTOR,source=source,context=context,output=output.model_dump(mode='json'),receipt=receipt,authorization_id=auth['authorization_id'])
        readback=read_latest(db,actor_id=ACTOR,assessment_id=ASSESSMENT)
        if readback['output'] != receipt['output']:
            raise WorkflowHeld('QG03_PERSISTED_RELOAD_MISMATCH')
        save(out/'database.readback.json',readback)
        receipt['database_reload_verified']=True
    except Exception as exc:
        receipt['outcome']='HELD_OR_FAILED_NO_RETRY'
        receipt['error_type']=type(exc).__name__
        receipt['error_code']=str(exc) if isinstance(exc,WorkflowHeld) else 'LOCAL_OPERATION_FAILED'
        receipt['execution']=adapter.last_execution
        if ledger and attempt and not receipt.get('attempt_receipt_recorded'):
            ledger.finish(attempt,'unknown_outcome' if (adapter.last_execution or {}).get('dispatch_attempted') else 'rejected',None,
                model_returned=(adapter.last_execution or {}).get('model_returned'),provider_response_status=(adapter.last_execution or {}).get('http_status'))
        if reserved:
            accounting=budget.read_state().get('settlements',{})
            if request_id not in accounting:
                execution=adapter.last_execution or {}
                # A failed transport after dispatch has unknown outcome; never call it a provider refusal.
                outcome=('NOT_DISPATCHED' if not execution.get('dispatch_attempted') else
                         'PROVIDER_REFUSED' if execution.get('http_status') is not None else 'TRANSPORT_FAILED')
                budget.settle(request_id=request_id,outcome=outcome,run_id=str(run_id),attempt_no=attempt,usage=execution.get('usage'),provider_reported_cost=execution.get('provider_reported_cost'),detail=receipt['error_code'])
        save(out/'receipt.json',receipt)
        print(json.dumps({'outcome':receipt['outcome'],'error_type':receipt['error_type'],'error_code':receipt['error_code'],'receipt':str(out/'receipt.json')},indent=2))
        return 1
    save(out/'receipt.json',receipt)
    print(json.dumps({'outcome':receipt['outcome'],'run_id':receipt['persisted_run_id'],'database_reload_verified':True,'generated_questions':0,'receipt':str(out/'receipt.json')},indent=2))
    return 0

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--execute-approved-payload-sha256');parser.add_argument('--resume-before-any-reservation-or-dispatch',action='store_true');args=parser.parse_args()
    if args.execute_approved_payload_sha256:
        raise SystemExit(execute(args.execute_approved_payload_sha256,resume_predispatch=args.resume_before_any_reservation_or_dispatch))
    *_,facts=prepare();print(json.dumps(facts,indent=2))
