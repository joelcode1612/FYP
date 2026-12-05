"""Bounded genuine technical explanations through existing ledger/validator/store."""
import json
from dataclasses import asdict
from types import SimpleNamespace
from uuid import UUID
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sitewise.core.config import settings
from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.services.ee01_explanation_service import Ee01ExplanationService
from sitewise.services.explanation_read_service import ExplanationReadService
from sitewise.project1.explanation_store import PostgresExplanationStore
from sitewise.project1.explanation_technical import PROMPT_VERSION,baseline,output_type
from sitewise.project1.explanation_live import ExplanationPromptBinding,prepare_dispatch
from sitewise.project1.explanation_execution import validate_authoritative
from sitewise.services.ee01_explanation_service import _numbers_in
from sitewise.project1.provider import TokenHarbor
from sitewise.project1.contracts import digest,no_authority
from sitewise.project1.runs import ensure_run

if __name__=='__main__':
    folder=ROOT/'backend/reports/cp_report05_20261205/current_technical_explanations'
    folder.mkdir(exist_ok=True)
    plan=json.loads((folder.parent/'CURRENT_DEVELOPMENT_SESSION_PLAN.json').read_text())
    snapshots=json.loads((folder.parent/'CURRENT_EE01_MEASUREMENTS.json').read_text())
    run=UUID(plan['run_id']);cid=UUID(plan['campaign_id'])
    ee=Ee01Service(get_execution().engine,SyntheticPreviewAuthorization(run,developer_user_id=OWNER))
    # Dedicated operator execution of already granted restricted role. Preserve
    # the application's read-only explanation store DSN and all role privileges.
    reader=make_url(settings.explanation_store_database_url.get_secret_value())
    assert reader.database=='Final_Location_Analysis' and reader.port==5432
    opts=dict(reader.query)
    if 'options' in opts:
        remaining=opts['options'].replace('-c default_transaction_read_only=on','').strip()
        if remaining:opts['options']=remaining
        else:opts.pop('options')
    engine=create_engine(reader.set(query=opts),hide_parameters=True,pool_pre_ping=True)
    store=PostgresExplanationStore(engine,actor_id=str(OWNER),role='p1ai_runtime',
        allowed_databases=frozenset({'Final_Location_Analysis'}),allowed_port=5432)
    service=Ee01ExplanationService(ee,technical_interpretation=True)
    selected={'v7:78d3c3fc-342f-5e4c-aceb-e13b951c19ec','v7:b6a9e66b-9725-543b-bc55-587372e13b67','v7:b2a78522-53fc-5505-8e62-7e22dae945b0'}
    entries=[]
    provider=TokenHarbor(settings.tokenharbor_api_key,enabled=True,
        structured_mode=settings.tokenharbor_structured_mode,timeout=90,max_tokens=8000,max_input_bytes=64000)
    for snap in snapshots:
        qid=snap['slot_id']
        if qid not in selected:continue
        sid=UUID(str(snap['id']));readback=ee.report_readback(OWNER,ASSESSMENT,cid,sid)
        _,registry,question,packet=service.prepare(OWNER,ASSESSMENT,cid,sid,
            task_mode='CLAIM_EXPLANATION',context_hash=readback['context_hash'],question_id=qid)
        bundle=ee.dynamic_question_registry(OWNER,ASSESSMENT,cid,sid)
        binding=ExplanationPromptBinding(bundle.raw_entry,prompt_version=PROMPT_VERSION)
        schema=output_type(packet)
        body=provider.prepare_payload(binding.messages(packet,schema),schema)
        findings=validate_authoritative(baseline(packet),packet=packet,baseline=baseline(packet),
            effective_state='TECHNICAL_TEST_AUTHORIZED',allowed_claim_ids={packet['technical_interpretation']['claim_id']},
            allowed_numbers=_numbers_in(packet),own_tokens=service._own_tokens(packet,question)|set(packet['approved_response_labels']),
            prompt_version=PROMPT_VERSION,authority_markers=no_authority())
        assert all(f.passed for f in findings)
        entries.append({'question_id':qid,'snapshot_id':str(sid),'context_hash':readback['context_hash'],
            'snapshot_fingerprint':packet['snapshot_hash'],'payload_sha256':digest(body),
            'packet':packet,'entry':bundle.raw_entry})
    assert len(entries)==3
    manifest={'scope':'AUTHORIZED_SYNTHETIC_TECHNICAL_INTERPRETATION/1','assessment_id':str(ASSESSMENT),
        'revision':14,'release_id':plan['release_id'],'campaign_id':str(cid),'synthetic_run_id':str(run),
        'maximum_calls':3,'maximum_output_tokens_per_call':8000,'automatic_retries':False,
        'prompt_version':PROMPT_VERSION,'real_reportable':False,
        'requests':[{k:e[k] for k in ('question_id','snapshot_id','context_hash','snapshot_fingerprint','payload_sha256')} for e in entries]}
    mh=digest(manifest)
    (folder/'EXECUTION_MANIFEST.json').write_text(json.dumps({'manifest':manifest,'sha256':mh},indent=2),encoding='utf-8')
    receipt='Owner-authorized current questionnaire report demonstration; exact three-question synthetic technical manifest '+mh
    results=[]
    for e in entries:
        stem=e['question_id'][3:];result_path=folder/(stem+'.result.json');marker=folder/(stem+'.attempt.json')
        if result_path.exists():results.append(json.loads(result_path.read_text()));continue
        if marker.exists():raise RuntimeError('EXISTING_EXPLANATION_ATTEMPT_REQUIRES_READBACK_NOT_REDISPATCH')
        work=ensure_run(engine,OWNER,ASSESSMENT,14,e['snapshot_fingerprint'],policy_fingerprint=digest({'manifest':mh,'payload':e['payload_sha256']}))
        call_provider=provider.with_max_tokens(8000);call_provider.evidence_path=str(folder/(stem+'.provider-response.json'))
        dispatch=prepare_dispatch(engine=engine,actor_id=OWNER,run_id=work,operator_receipt=receipt,
            source_fingerprint=e['snapshot_fingerprint'],entry=e['entry'],provider=call_provider,prompt_version=PROMPT_VERSION)
        marker.write_text(json.dumps({'run_id':str(work),'manifest':mh,'automatic_retry':False}),encoding='utf-8')
        svc=Ee01ExplanationService(ee,store=store,dispatch=dispatch,execution_authorized=True,
            authorized_prompt_version=PROMPT_VERSION,report_sections=('R12',),technical_interpretation=True)
        try:
            result=svc.explain(OWNER,ASSESSMENT,cid,UUID(e['snapshot_id']),task_mode='CLAIM_EXPLANATION',
                claim_ids=[],context_hash=e['context_hash'],question_id=e['question_id'])
            result['database_readback']=ExplanationReadService(ee,store).read(OWNER,ASSESSMENT,cid,
                UUID(e['snapshot_id']),e['question_id'],expected_context_hash=e['context_hash'])
        except Exception as exc:result={'error':type(exc).__name__,'code':str(exc),'run_id':str(work)}
        result['question_id']=e['question_id']
        result_path.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8');results.append(result)
        print(json.dumps({'question':e['question_id'],'result_id':result.get('result_id'),'error':result.get('code')},default=str),flush=True)
    (folder/'EXECUTION_RESULTS.json').write_text(json.dumps(results,indent=2,default=str),encoding='utf-8')
