"""Prepare or explicitly execute question-level synthetic EE-01 explanations.

Default is read-only preparation. --execute requires the exact manifest hash and
an explicit operator consent receipt. Existing grants, runner, ledger, provider,
validator and result store are reused; no migrations or respondent writes.
"""
from pathlib import Path
import sys,os,json,argparse,time
from uuid import UUID
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor

BACKEND=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BACKEND/'src'),str(BACKEND/'tools'),str(BACKEND)]
from pg18_serve_8093 import load_environment,ENV_FILE,assert_target
load_environment(ENV_FILE)
from dotenv import dotenv_values
for k,v in dotenv_values(BACKEND/'.env').items():
    if v and (k.startswith('SUPABASE_') or k.startswith('TOKENHARBOR_')):os.environ[k]=v

from sqlalchemy import create_engine,text
from types import SimpleNamespace
from sitewise.core.config import settings
from sitewise.api.v1.customer_questionnaire import build_question_charts
from sitewise.repositories.cq_repository import get_cq_engine
from sitewise.api.v1.ee01_explanation import _explanation_store
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.ee01_explanation_service import Ee01ExplanationService
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.services.synthetic_execution_service import SyntheticExecutionService
from sitewise.project1.explanation_technical import PROMPT_VERSION,baseline,output_type
from sitewise.project1.explanation_live import ExplanationPromptBinding,prepare_dispatch
from sitewise.project1.explanation_contracts import ExplanationOutput
from sitewise.project1.provider import TokenHarbor,ModelRunner,MODEL,ENDPOINT
from sitewise.project1.contracts import digest,WorkflowHeld
from sitewise.project1.runs import ensure_run

PLAN=BACKEND/'var/stage5_ar_20261203/synthetic_sixty_eleven/PREPARED_RUNTIME.json'
OUT=PLAN.parent/'explanation_live_technical_v2'
MAX_OUTPUT=6000
TIMEOUT=90
WORKERS=3
MARKETPLACE=UUID('bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2')


def marketplace(plan):
    """Plan-supplied marketplace assessment; falls back to the original demo."""
    return UUID(plan.get('marketplace_assessment_id') or MARKETPLACE)


def components(plan):
    actor=UUID(plan['owner_user_id']);who=SimpleNamespace(user_id=actor)
    cap=SyntheticPreviewAuthorization(UUID(plan['run_id']),developer_user_id=actor)
    ee=Ee01Service(get_cq_engine(),cap)
    service=Ee01ExplanationService(ee,technical_interpretation=True)
    return actor,who,ee,service


def prepare(plan):
    assert_target()
    actor,who,ee,service=components(plan)
    grants=SyntheticExecutionService(get_cq_engine()).cases(actor,UUID(plan['run_id']))
    if {str(c['session_id']) for c in grants['cases']}!={c['session_id'] for c in plan['cases']}:
        raise WorkflowHeld('EXPLANATION_SYNTHETIC_CASE_GRANT_MISMATCH')
    with ee.connection(actor) as c:
        states=dict(c.execute(text('SELECT state,count(*) FROM cq_sessions WHERE campaign_id=:c GROUP BY state'),{'c':UUID(plan['campaign_id'])}).all())
        # Completeness is answer coverage, not submission. A session whose governed
        # ready set reported EVIDENCE_INSUFFICIENT keeps its answers and its
        # rendered exposures, so it still contributes to every EE-01 denominator;
        # it simply cannot be submitted. Requiring SUBMITTED for all cases would
        # discard those respondents from the explanation cohort for a reason that
        # has nothing to do with the evidence being explained.
        complete=c.execute(text('SELECT count(*) FROM cq_sessions s WHERE s.campaign_id=:c '
            'AND (SELECT count(*) FROM cq_effective_answers a WHERE a.session_id=s.id)='
            "(SELECT count(*) FROM jsonb_array_elements(CAST(:q AS jsonb))))"),
            {'c':UUID(plan['campaign_id']),'q':json.dumps([q['id'] for q in plan['manifest']['questions']])}).scalar()
    if complete!=len(plan['cases']):raise WorkflowHeld('EXPLANATION_SYNTHETIC_COHORT_INCOMPLETE')
    if set(states)-{'SUBMITTED','ACTIVE'}:raise WorkflowHeld('EXPLANATION_SYNTHETIC_COHORT_INCOMPLETE')
    inventory=build_question_charts(ee,who,marketplace(plan),resolve_m2=lambda:UUID(plan['assessment_id']))
    if inventory['campaign_id']!=plan['campaign_id']:raise WorkflowHeld('EXPLANATION_CAMPAIGN_CHANGED')
    rows=[q for q in inventory['questions'] if q['question_id'].startswith('v7:')]
    if len(rows)!=len(plan['manifest']['questions']) or {q['question_id'] for q in rows}!={q['id'] for q in plan['manifest']['questions']}:
        raise WorkflowHeld('EXPLANATION_QUESTION_POOL_CHANGED')
    provider=TokenHarbor(settings.tokenharbor_api_key,enabled=True,
        structured_mode=settings.tokenharbor_structured_mode,timeout=TIMEOUT,
        identity_exception=False,max_tokens=MAX_OUTPUT,max_input_bytes=64000)
    entries=[];withheld=[];existing_results=[]
    with ee.connection(actor) as c:
        release=c.execute(text('SELECT policy_json,manifest_hash FROM cq_manifest_releases WHERE id=:r'),{'r':UUID(plan['release_id'])}).mappings().one()
    if release['manifest_hash']!=plan['manifest_hash']:raise WorkflowHeld('EXPLANATION_RELEASE_MANIFEST_CHANGED')
    revision=release['policy_json']['confirmed_pool_transitions']['design']['revision']
    from sitewise.services.explanation_read_service import ExplanationReadService
    from sitewise.domain.cq_runtime import CqRefused
    reader=ExplanationReadService(ee,_explanation_store(who))
    for row in rows:
        spec=row['spec']
        if not spec:raise WorkflowHeld('EXPLANATION_MEASUREMENT_UNAVAILABLE')
        if spec.get('render_state')=='NOT_SHOWN':
            withheld.append({'question_id':row['question_id'],'reason':'NOT_SHOWN_NO_OBSERVATIONS','spec':spec})
            continue
        sid=UUID(spec['chart_id'].split(':')[1])
        try:
            existing=reader.read(actor,UUID(plan['assessment_id']),UUID(plan['campaign_id']),sid,
                row['question_id'],expected_context_hash=spec['evidence_context_hash'])
            if existing['execution_kind']=='AI_ATTEMPTED' and existing['outcome']=='AI_VALIDATED':
                existing_results.append({'question_id':row['question_id'],'result_id':existing['result_id']})
                continue
        except CqRefused as exc:
            if exc.code!='EXPLANATION_RESULT_NOT_FOUND':raise
        rb,registry,question,packet=service.prepare(actor,UUID(plan['assessment_id']),UUID(plan['campaign_id']),sid,
            task_mode='CLAIM_EXPLANATION',context_hash=spec['evidence_context_hash'],question_id=row['question_id'])
        bundle=ee.dynamic_question_registry(actor,UUID(plan['assessment_id']),UUID(plan['campaign_id']),sid)
        binding=ExplanationPromptBinding(bundle.raw_entry,prompt_version=PROMPT_VERSION)
        messages=binding.messages(packet,{})
        bound_type=output_type(packet)
        schema=ModelRunner.output_schema(bound_type)
        output_limit=8000 if row['question_id']=='v7:fdd4b1b6-5889-57ae-a63a-1cd6f5a3f5b5' else MAX_OUTPUT
        payload=provider.with_max_tokens(output_limit).prepare_payload(messages,bound_type,schema=schema)
        import httpx,hashlib
        body=httpx.Request('POST',ENDPOINT,json=payload).content
        from sitewise.project1.explanation_execution import validate_authoritative
        from sitewise.services.ee01_explanation_service import _numbers_in
        from sitewise.project1.contracts import no_authority
        validation=validate_authoritative(baseline(packet),packet=packet,baseline=baseline(packet),
            effective_state='TECHNICAL_TEST_AUTHORIZED',allowed_claim_ids={packet['technical_interpretation']['claim_id']},
            allowed_numbers=_numbers_in(packet),own_tokens=service._own_tokens(packet,question)|set(packet['approved_response_labels']),
            prompt_version=PROMPT_VERSION,authority_markers=no_authority())
        if any(not v.passed for v in validation):raise WorkflowHeld('EXPLANATION_TECHNICAL_PREFLIGHT_VALIDATION_FAILED')
        entries.append({'question_id':row['question_id'],'snapshot_id':str(sid),
            'context_hash':packet['context_id'],'snapshot_fingerprint':packet['snapshot_hash'],
            'question_version':packet['measurement_ruleset_id'],'prompt_sha256':binding.fingerprint,
            'max_output_tokens':output_limit,'payload_bytes':len(body),'payload_sha256':hashlib.sha256(body).hexdigest(),
            'packet':packet,'entry':bundle.raw_entry,'messages':messages,'schema':schema})
    manifest={'version':'ee01-synthetic-technical-execution/1','owner_user_id':str(actor),
        'assessment_id':plan['assessment_id'],'marketplace_assessment_id':str(marketplace(plan)),
        'assessment_revision':revision,'withheld_questions':withheld,'existing_results':existing_results,
        'campaign_id':plan['campaign_id'],'release_id':plan['release_id'],'manifest_hash':plan['manifest_hash'],
        'synthetic_run_id':plan['run_id'],'provider':'Token Harbor','endpoint':ENDPOINT,'model':MODEL,
        'prompt_version':PROMPT_VERSION,'structured_mode':provider.mode,'maximum_calls':len(entries),'maximum_concurrency':WORKERS,
        'max_input_bytes_per_call':64000,'max_output_tokens_per_call':8000,
        'max_aggregate_output_tokens':sum(e['max_output_tokens'] for e in entries),'timeout_seconds':TIMEOUT,
        'automatic_retries':False,'model_substitution':False,
        'monetary_cap_enforced':False,'cost_estimate':None,
        'cost_note':'No verified current account price is available; provider cost is recorded if reported. No monetary spending cap is enforced.',
        'total_payload_bytes':sum(e['payload_bytes'] for e in entries),
        'requests':[{k:e[k] for k in ('question_id','question_version','snapshot_id','context_hash','snapshot_fingerprint','prompt_sha256','max_output_tokens','payload_bytes','payload_sha256')} for e in entries]}
    return manifest,entries,provider


def save_manifest(manifest,entries):
    OUT.mkdir(parents=True,exist_ok=True)
    value={**manifest,'execution_manifest_sha256':digest(manifest),'status':'PREPARED_NOT_DISPATCHED'}
    (OUT/'EXECUTION_MANIFEST.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    for e in entries:(OUT/(e['question_id'][3:]+'.input.json')).write_text(json.dumps(e,indent=2,ensure_ascii=False),encoding='utf-8')
    return value


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,default=PLAN)
    parser.add_argument('--output',type=Path,default=OUT)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--consent-manifest')
    parser.add_argument('--operator-receipt')
    args=parser.parse_args()
    OUT=args.output
    plan=json.loads(args.plan.read_text(encoding='utf-8-sig'))
    manifest,entries,provider=prepare(plan);mh=digest(manifest)
    if not args.execute:
        value=save_manifest(manifest,entries)
        print(json.dumps({k:v for k,v in value.items() if k!='requests'},indent=2))
        return
    if args.consent_manifest!=mh or not args.operator_receipt:
        raise WorkflowHeld('EXPLANATION_FRESH_EXACT_MANIFEST_CONSENT_REQUIRED')
    previous=json.loads((OUT/'EXECUTION_MANIFEST.json').read_text())
    if previous['execution_manifest_sha256']!=mh:raise WorkflowHeld('EXPLANATION_MANIFEST_CHANGED')
    if not settings.tokenharbor_api_key.get_secret_value():raise WorkflowHeld('PROVIDER_UNAVAILABLE')
    actor,who,ee,_=components(plan)
    engine=create_engine(settings.project1_runtime_database_url.get_secret_value(),hide_parameters=True,pool_pre_ping=True)
    batch_start=time.monotonic()
    def execute(e):
        path=OUT/(e['question_id'][3:]+'.result.json')
        if path.exists():return json.loads(path.read_text()) # Never resend a recorded attempt.
        run=ensure_run(engine,actor,UUID(plan['assessment_id']),manifest['assessment_revision'],e['snapshot_fingerprint'],
            policy_fingerprint=digest({'consent_manifest':mh,'request':e['payload_sha256']}))
        call_provider=provider.with_max_tokens(e['max_output_tokens'])
        call_provider.evidence_path=str(OUT/(e['question_id'][3:]+'.provider-response.json'))
        dispatch=prepare_dispatch(engine=engine,actor_id=actor,run_id=run,
            operator_receipt=args.operator_receipt,source_fingerprint=e['snapshot_fingerprint'],
            entry=e['entry'],provider=call_provider,prompt_version=PROMPT_VERSION)
        # Capture the actual provider response/receipt before service validation or
        # serialization can lose a paid result. The engine remains the producer.
        def captured(packet):
            candidate=None
            try:
                candidate=dispatch(packet)
                return candidate
            finally:
                raw={'runner':dispatch.last_execution,'provider':getattr(call_provider,'last_execution',None),
                     'candidate':candidate.model_dump() if hasattr(candidate,'model_dump') else candidate}
                (OUT/(e['question_id'][3:]+'.receipt.json')).write_text(json.dumps(raw,indent=2,default=str),encoding='utf-8')
                captured.last_execution=dispatch.last_execution
        started=datetime.now(timezone.utc);clock=time.monotonic()
        svc=Ee01ExplanationService(ee,store=_explanation_store(who),dispatch=captured,
            execution_authorized=True,authorized_prompt_version=PROMPT_VERSION,
            report_sections=('R12',),technical_interpretation=True)
        try:
            result=svc.explain(actor,UUID(plan['assessment_id']),UUID(plan['campaign_id']),UUID(e['snapshot_id']),
                task_mode='CLAIM_EXPLANATION',claim_ids=[],context_hash=e['context_hash'],question_id=e['question_id'])
            # Read through the same report-facing repository after persistence.
            from sitewise.services.explanation_read_service import ExplanationReadService
            read=ExplanationReadService(ee,_explanation_store(who)).read(actor,UUID(plan['assessment_id']),
                UUID(plan['campaign_id']),UUID(e['snapshot_id']),e['question_id'],expected_context_hash=e['context_hash'])
            result['database_readback']=read
        except Exception as exc:
            result={'error':type(exc).__name__,'code':str(exc),'run_id':str(run)}
        result.update(question_id=e['question_id'],started_at=started.isoformat(),completed_at=datetime.now(timezone.utc).isoformat(),duration_seconds=round(time.monotonic()-clock,3))
        path.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
        return result
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results=list(pool.map(execute,entries))
    inventory=build_question_charts(ee,who,marketplace(plan),resolve_m2=lambda:UUID(plan['assessment_id']))
    (OUT/'REPORT_API_READBACK.json').write_text(json.dumps(inventory,indent=2,default=str))
    summary={'wall_clock_seconds':round(time.monotonic()-batch_start,3),'manifest':mh,'results':results}
    (OUT/'EXECUTION_RESULTS.json').write_text(json.dumps(summary,indent=2,default=str))
    print(json.dumps({'returned':len(results),'persisted':sum(bool(r.get('result_id')) for r in results),'wall_clock_seconds':summary['wall_clock_seconds']}))

if __name__=='__main__':main()
