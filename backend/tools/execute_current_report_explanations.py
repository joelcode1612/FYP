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


def context_preflight():
    """Read-only rehearsal of the actual context-aware engine input. No runs/calls."""
    from sqlalchemy import text
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.project1.explanation_context import build_context
    from sitewise.project1.explanation_technical import CONTEXT_PROMPT_VERSION
    from sitewise.project1.explanation_prompt import build_request
    from sitewise.domain.customer_questionnaire import digest as release_digest
    folder = ROOT/'backend/reports/cp_report05_20261205'
    plan = json.loads((folder/'CURRENT_DEVELOPMENT_SESSION_PLAN.json').read_text())
    snapshots = json.loads((folder/'CURRENT_EE01_MEASUREMENTS.json').read_text())
    manifest = json.loads((folder/'CP16_BOUNDED_CLOUD_VERIFICATION_MANIFEST_20261206.json').read_text())
    selected = {q['question_id'] for q in manifest['question_scope']}
    cid = UUID(plan['campaign_id'])
    ee = Ee01Service(get_execution().engine, SyntheticPreviewAuthorization(
        UUID(plan['run_id']), developer_user_id=OWNER))
    with get_m2_engine().connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        c.execute(text("SELECT set_config('project1.actor_id',:actor,true)"), {'actor':str(OWNER)})
        release = dict(c.execute(text('SELECT r.* FROM cq_manifest_releases r JOIN cq_campaigns c '
            'ON c.release_id=r.id WHERE r.id=:r AND c.id=:c AND c.assessment_id=:a AND c.owner_user_id=:u'),
            {'r':UUID(plan['release_id']), 'c':cid, 'a':ASSESSMENT, 'u':OWNER}).mappings().one())
        assert release_digest(release['manifest_json']) == release['manifest_hash']
        assignment = release['manifest_json']['assignment']
        current = c.execute(text('SELECT revision,confirmed_revision FROM m2_assessments WHERE id=:a AND owner_user_id=:u'),
            {'a':ASSESSMENT, 'u':OWNER}).mappings().one()
        assert current['revision'] == current['confirmed_revision'] == assignment['revision'] == 14
        bcb = dict(c.execute(text('SELECT * FROM m2_business_contexts WHERE context_id=:c AND assessment_id=:a AND owner_user_id=:u'),
            {'c':assignment['context_id'], 'a':ASSESSMENT, 'u':OWNER}).mappings().one())
        decisions = c.execute(text('SELECT DISTINCT ON (d.question_row_id) d.*, q.question_sha256 AS current_question_sha256 '
            'FROM m2_qg_v7_pool_decisions d JOIN m2_qg_v7_questions q ON q.question_row_id=d.question_row_id '
            'AND q.assessment_id=d.assessment_id AND q.owner_user_id=d.owner_user_id '
            'WHERE d.assessment_id=:a AND d.owner_user_id=:u ORDER BY d.question_row_id,d.event_no DESC'),
            {'a':ASSESSMENT, 'u':OWNER}).mappings().all()
        expectations = {'v7:'+str(d['question_row_id']):dict(d) for d in decisions}
    provider = TokenHarbor(settings.tokenharbor_api_key, enabled=True,
        structured_mode=settings.tokenharbor_structured_mode, max_tokens=1600, max_input_bytes=15000)
    assert provider.mode == 'json_schema'
    results = []
    for item in release['manifest_json']['questions']:
        qid = item['id']
        if qid not in selected:
            continue
        saved = next(s for s in snapshots if s['slot_id'] == qid)
        sid = UUID(str(saved['id']))
        chart = ee.dynamic_chart(OWNER, ASSESSMENT, cid, sid)
        event = expectations[qid]
        assert event['question_sha256'] == event['current_question_sha256']
        context = build_context(assignment=assignment, release_id=str(release['id']),
            manifest_hash=release['manifest_hash'], campaign_id=str(cid),
            question={**item,'source_question_sha256':event['current_question_sha256']},
            expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'])
        readback = ee.report_readback(OWNER, ASSESSMENT, cid, sid)
        service = Ee01ExplanationService(ee, technical_interpretation=True,
            authorized_prompt_version=CONTEXT_PROMPT_VERSION, explanation_context=context)
        _, registry, question, packet = service.prepare(OWNER, ASSESSMENT, cid, sid,
            task_mode='CLAIM_EXPLANATION', context_hash=readback['context_hash'], question_id=qid)
        bundle = ee.dynamic_question_registry(OWNER, ASSESSMENT, cid, sid)
        binding = ExplanationPromptBinding(bundle.raw_entry, prompt_version=CONTEXT_PROMPT_VERSION)
        messages = binding.messages(packet, output_type(packet).model_json_schema())
        body = provider.prepare_payload(messages, output_type(packet))
        base = baseline(packet)
        own = service._own_tokens(packet, question) | set(packet['approved_response_labels']) | {context['comparison']['state']}
        checks = validate_authoritative(base, packet=packet, baseline=base,
            effective_state='TECHNICAL_TEST_AUTHORIZED', allowed_claim_ids={packet['technical_interpretation']['claim_id']},
            allowed_numbers=_numbers_in(packet), own_tokens=own,
            prompt_version=CONTEXT_PROMPT_VERSION, authority_markers=no_authority())
        assert all(f.passed for f in checks), [f.as_record() for f in checks if not f.passed]
        results.append({'question_id':qid,'snapshot_id':str(sid),'context_hash':context['context_hash'],
            'source_fingerprint':packet['source_fingerprint'],'comparison':context['comparison']['state'],
            'request_payload_sha256':digest(body),'prompt_sha256':binding.fingerprint,
            'request_bytes':len(json.dumps(body).encode('utf-8')),
            'baseline_validation':'PASS_V01_V10','expectation_binding':context['expectation']['binding']})
    assert len(results) == 3
    from decimal import Decimal
    maximum_cost = Decimal(3) * (Decimal(15000) * Decimal('0.30') + Decimal(1600) * Decimal('1.20')) / Decimal(1000000)
    assert maximum_cost <= Decimal('0.02') and all(r['request_bytes'] <= 15000 for r in results)
    output = {'mode':'READ_ONLY_PREFLIGHT','cloud_calls':0,'database_writes':0,
        'model':provider.model,'maximum_output_tokens':1600,'maximum_request_bytes':15000,
        'conservative_token_bound':'One token per serialized input byte; no cache/pass discount assumed.',
        'maximum_three_call_usage_usd':str(maximum_cost),'hard_total_cap_usd':'0.02','requests':results}
    (folder/'FINAL_CONTEXT_ENGINE_PREFLIGHT.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    print(json.dumps(output,indent=2))


if __name__=='__main__':
    import sys
    if '--context-preflight' in sys.argv:
        context_preflight()
        raise SystemExit(0)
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
