"""Authorized operator grants only; answers must use SyntheticExecutionService."""
import runpy,ast,csv,json
from pathlib import Path
from uuid import UUID,uuid5
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sqlalchemy import create_engine,text
from sitewise.domain.customer_questionnaire import digest
from sitewise.db.models import cq_runtime_schema as db
from sitewise.services.cq_synthetic_binding import record_campaign_binding
out=Path('var/egd_24_pool_20261204')
publication=json.loads((out/'SYNTHETIC_PUBLICATION_RECEIPT.json').read_text(encoding='utf-8'))
rid=UUID(publication['release_id']);cid=UUID(publication['campaign']['campaign_id'])
m=publication['manifest'];run=UUID(m['synthetic_test']['run_id']);owner=UUID(publication['actor_id']);aid=UUID(publication['assessment_id'])
accounts=list(csv.DictReader(Path('var/stage5_ar_20261203/synthetic_sixty_eleven/SELECTED_ACCOUNTS.csv').open(encoding='utf-8')))
assert len(accounts)==60 and len({r['respondent_user_id'] for r in accounts})==60
tree=ast.parse(Path('var/e2e/pg18/synthetic_cohort_20261125.py').read_text(encoding='utf-8'))
dsn=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
    and any(isinstance(t,ast.Name) and t.id=='OPERATOR_DSN' for t in n.targets))
operator=create_engine(dsn,hide_parameters=True)
receipt='Owner 4 December 2026: exact adopted EGD24 synthetic-only release, existing sixty synthetic accounts, new sessions; preserve history.'
cases=[]
with operator.begin() as c:
    assert c.execute(text('select current_database(),inet_server_port()')).one()==('project1_pg18_migrated_tests',5544)
    c.execute(text("select set_config('project1.actor_id',:u,true)"),{'u':str(owner)})
    release=c.execute(text('select * from cq_manifest_releases where id=:r'),{'r':rid}).mappings().one()
    assert release['source_class']=='SYNTHETIC_FIXTURE' and release['manifest_hash']==publication['manifest_hash']
    assert release['policy_json']['confirmed_pool_transitions']['design']['execution_mode']=='EGD_CS_READY_SET/1'
    plan={'release_id':str(rid),'campaign_id':str(cid),'manifest_hash':publication['manifest_hash'],
        'account_ids':[r['respondent_user_id'] for r in accounts]}
    if not c.scalar(text('select 1 from cq_synthetic_import_runs where run_id=:r'),{'r':run}):
        c.execute(text('insert into cq_synthetic_import_runs(run_id,owner_user_id,package_sha256,plan_sha256,operator_receipt,manifest_json) values(:r,:u,:h,:h,:receipt,CAST(:m AS jsonb))'),
            {'r':run,'u':owner,'h':digest(plan),'receipt':receipt,'m':json.dumps(plan)})
        c.execute(text("insert into cq_synthetic_preview_grants(run_id,developer_user_id,principal_source,profile_anchor_sha256,operator_receipt) values(:r,:u,'EXISTING_VERIFIED_APP_PROFILE',:h,:receipt)"),{'r':run,'u':owner,'h':digest(str(owner)),'receipt':receipt})
        c.execute(text('insert into cq_synthetic_execution_grants(run_id,developer_user_id,operator_receipt) values(:r,:u,:receipt)'),{'r':run,'u':owner,'receipt':receipt})
        campaign=c.execute(text('select * from cq_campaigns where id=:c'),{'c':cid}).mappings().one()
        record_campaign_binding(c,run_id=run,campaign=campaign,release_id=rid,manifest_hash=publication['manifest_hash'])
    for i,row in enumerate(accounts):
        uid=UUID(row['respondent_user_id']);sid=uuid5(run,str(uid));key=f'egd-cohort-{i:02d}'
        user=c.execute(text('select email,account_status from users where user_id=:u'),{'u':uid}).mappings().one()
        assert user['email']==row['email'] and row['email'].endswith('@example.invalid') and user['account_status']=='active'
        profile='SUBSTANTIVE' if i<20 else 'NO_PREFERENCE' if i<40 else 'REFUSAL'
        if not c.scalar(text('select 1 from cq_sessions where id=:s'),{'s':sid}):
            assert not c.scalar(text('select 1 from cq_sessions where campaign_id=:c and respondent_user_id=:u'),{'c':cid,'u':uid})
            c.execute(db.participants.insert().values(campaign_id=cid,respondent_user_id=uid))
            c.execute(db.sessions.insert().values(id=sid,campaign_id=cid,release_id=rid,respondent_user_id=uid,
                locale='EN',revision=0,state='ACTIVE',consented=False,consent_version=None))
            source={'run_id':str(run),'case_key':key,'scenario':'NORMAL','release_id':str(rid),
                'manifest_hash':publication['manifest_hash'],'origin':'SYNTHETIC_TEST','real_reportable':False,
                'consent_semantics':'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT','profile':profile,'operator_receipt':receipt}
            c.execute(text("insert into cq_synthetic_cases(session_id,run_id,case_key,scenario,source_json,source_sha256) values(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),
                {'s':sid,'r':run,'k':key,'j':json.dumps(source),'h':digest(source)})
            control={**source,'source_class':'SYNTHETIC_FIXTURE','synthetic_run_id':str(run),
                'session_id':str(sid),'assessment_id':str(aid),'campaign_id':str(cid),'owner_user_id':str(owner),
                'respondent_user_id':str(uid),'bank_version':m['bank_version'],'instrument_version':m['version'],
                'routing_version':m['policy_version'],'consent_version':m['consent_version'],
                'consent_hash':digest(m['consent_text']['EN']),'research_mode':'DEVELOPER_PREVIEW','eligibility':'ELIGIBLE',
                'qualification_version':'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
            c.execute(db.controls.insert().values(session_id=sid,research_mode='DEVELOPER_PREVIEW',eligibility='ELIGIBLE',
                qualification_version=control['qualification_version'],source_json=control,source_hash=digest(control)))
        answers={}
        for j,q in enumerate(m['questions']):
            rules=q['measurement_specification'];codes=rules.get('denominator_codes') or q['codes']
            non=set(rules.get('non_substantive_codes') or [])
            substantive=[v for v in codes if v not in non]
            code=substantive[(i+j)%len(substantive)]
            value=[code] if q['validation']['type']=='multi_select' else code
            if q['id'].startswith('v7:e0e50f4d'):
                value='NO_PREFERENCE' if profile=='NO_PREFERENCE' else None if profile=='REFUSAL' else 'OTHER_BEVERAGES'
            answers[q['id']]=value
        cases.append({'session_id':str(sid),'respondent_user_id':str(uid),'case_key':key,'profile':profile,'answers':answers})
result={'run_id':str(run),'campaign_id':str(cid),'release_id':str(rid),'assessment_id':str(aid),
    'owner_user_id':str(owner),'manifest_hash':publication['manifest_hash'],'manifest':m,'cases':cases,
    'origin':'SYNTHETIC_TEST','real_reportable':False,'production_fielding_granted':False}
(out/'PREPARED_60_RUNTIME.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
print(json.dumps({'run_id':str(run),'sessions_prepared':len(cases),'profile_counts':{'SUBSTANTIVE':20,'NO_PREFERENCE':20,'REFUSAL':20},'answers_inserted':0}))
