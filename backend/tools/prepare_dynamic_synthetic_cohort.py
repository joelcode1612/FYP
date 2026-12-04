"""Owner-authorized operator setup only; answers always use the CQ API."""
import ast, csv, json, sys
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid5, NAMESPACE_URL
from sqlalchemy import create_engine, text
sys.path.insert(0,'src')
from sitewise.domain.customer_questionnaire import digest
from sitewise.services.cq_release_builder import release_rows, release_id_for
from sitewise.services.dynamic_cq_release import verify
from sitewise.services.cq_synthetic_binding import record_campaign_binding
from sitewise.db.models import cq_runtime_schema as db

OWNER=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ASSESSMENT=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
SOURCE=UUID('8597e328-988e-5b23-84c7-7df5bd8279c0')
RUN=uuid5(NAMESPACE_URL,'sitewise:20261203:eleven-sixty-owner-authorized')
OUT=Path('var/stage5_ar_20261203/synthetic_sixty_eleven')
RECEIPT='Owner LIVE-EE01 instruction 3 December 2026: 60 existing synthetic accounts; exact eleven-question counterpart; no production authority.'

def prepare():
    # Reuse the existing local operator configuration; never log credentials.
    tree=ast.parse(Path('var/e2e/pg18/synthetic_cohort_20261125.py').read_text())
    dsn=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign)
        and any(isinstance(t,ast.Name) and t.id=='OPERATOR_DSN' for t in n.targets))
    operator=create_engine(dsn)
    selected=list(csv.DictReader((OUT/'SELECTED_ACCOUNTS.csv').open(encoding='utf-8')))
    assert len(selected)==60 and len({r['respondent_user_id'] for r in selected})==60
    with operator.begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('project1_pg18_migrated_tests',5544)
        c.execute(text("SELECT set_config('project1.actor_id',:u,true)"),{'u':str(OWNER)})
        original=c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),{'r':SOURCE}).mappings().one()
        assert original['source_class']=='ADOPTED' and digest(original['manifest_json'])==original['manifest_hash']
        m=deepcopy(original['manifest_json']);policy=deepcopy(original['policy_json'])
        assert len(m['questions'])==11 and m['assignment']['revision']==44
        m['synthetic_test']={'run_id':str(RUN),'source_release_id':str(SOURCE),
            'source_manifest_hash':original['manifest_hash'],'origin':'SYNTHETIC_TEST','real_reportable':False}
        m['title']='SYNTHETIC TECHNICAL TEST — eleven-question questionnaire'
        m['consent_text']={'EN':'Simulated nonhuman test consent only. Not human respondent consent or customer demand evidence.'}
        m['consent_version']=digest(m['consent_text']);m['consent_notice_hash']=m['consent_version']
        m['version']=digest([original['manifest_hash'],str(RUN),'SYNTHETIC_TEST'])
        verify(m,policy)
        rid=release_id_for(digest(m));cid=uuid5(RUN,'campaign')
        rows=release_rows(m,policy,release_id=rid,source_class='SYNTHETIC_FIXTURE')
        assert m['questions']==original['manifest_json']['questions'] and policy==original['policy_json']
        if not c.scalar(text('SELECT 1 FROM cq_manifest_releases WHERE id=:r'),{'r':rid}):
            c.execute(db.releases.insert().values(**rows['release']))
            c.execute(db.assignments.insert(),rows['assignments'])
            c.execute(db.campaigns.insert().values(id=cid,assessment_id=ASSESSMENT,owner_user_id=OWNER,release_id=rid))
        plan={'source_release_id':str(SOURCE),'release_id':str(rid),'campaign_id':str(cid),
            'account_ids':[r['respondent_user_id'] for r in selected]}
        if not c.scalar(text('SELECT 1 FROM cq_synthetic_import_runs WHERE run_id=:r'),{'r':RUN}):
            c.execute(text('INSERT INTO cq_synthetic_import_runs(run_id,owner_user_id,package_sha256,plan_sha256,operator_receipt,manifest_json) '
                'VALUES(:r,:u,:h,:h,:receipt,CAST(:m AS jsonb))'),
                {'r':RUN,'u':OWNER,'h':digest(plan),'receipt':RECEIPT,'m':json.dumps(plan)})
            c.execute(text("INSERT INTO cq_synthetic_preview_grants(run_id,developer_user_id,principal_source,profile_anchor_sha256,operator_receipt) VALUES(:r,:u,'EXISTING_VERIFIED_APP_PROFILE',:h,:receipt)"),
                {'r':RUN,'u':OWNER,'h':digest(str(OWNER)),'receipt':RECEIPT})
            c.execute(text('INSERT INTO cq_synthetic_execution_grants(run_id,developer_user_id,operator_receipt) VALUES(:r,:u,:receipt)'),{'r':RUN,'u':OWNER,'receipt':RECEIPT})
            campaign=c.execute(text('SELECT * FROM cq_campaigns WHERE id=:c'),{'c':cid}).mappings().one()
            record_campaign_binding(c,run_id=RUN,campaign=campaign,release_id=rid,manifest_hash=digest(m))
        cases=[]
        for i,row in enumerate(selected):
            uid=UUID(row['respondent_user_id']);sid=uuid5(RUN,str(uid));key=f'cohort-{i:02d}'
            user=c.execute(text('SELECT email,account_status FROM users WHERE user_id=:u'),{'u':uid}).mappings().one()
            assert user['email']==row['email'] and user['email'].endswith('@example.invalid') and user['account_status']=='active'
            profile='STRONG_POSITIVE' if i<15 else 'MODERATE_POSITIVE' if i<30 else 'MIXED' if i<42 else 'LOW_INTEREST' if i<54 else 'NEGATIVE_NONE'
            existing=c.execute(text('SELECT id FROM cq_sessions WHERE campaign_id=:c AND respondent_user_id=:u'),{'c':cid,'u':uid}).scalars().all()
            if existing:assert existing==[sid]
            else:
                c.execute(db.participants.insert().values(campaign_id=cid,respondent_user_id=uid))
                c.execute(db.sessions.insert().values(id=sid,campaign_id=cid,release_id=rid,respondent_user_id=uid,
                    locale='EN',revision=0,state='ACTIVE',consented=False,consent_version=None))
                source={'run_id':str(RUN),'case_key':key,'scenario':'NORMAL','release_id':str(rid),
                    'manifest_hash':digest(m),'origin':'SYNTHETIC_TEST','real_reportable':False,
                    'consent_semantics':'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT','profile':profile,'operator_receipt':RECEIPT}
                c.execute(text('INSERT INTO cq_synthetic_cases(session_id,run_id,case_key,scenario,source_json,source_sha256) '
                    "VALUES(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),{'s':sid,'r':RUN,'k':key,'j':json.dumps(source),'h':digest(source)})
                control={**source,'source_class':'SYNTHETIC_FIXTURE','synthetic_run_id':str(RUN),
                    'session_id':str(sid),'assessment_id':str(ASSESSMENT),'campaign_id':str(cid),
                    'owner_user_id':str(OWNER),'respondent_user_id':str(uid),'bank_version':m['bank_version'],
                    'instrument_version':m['version'],'routing_version':m['policy_version'],
                    'consent_version':m['consent_version'],'consent_hash':digest(m['consent_text']['EN']),
                    'research_mode':'DEVELOPER_PREVIEW','eligibility':'ELIGIBLE','qualification_version':'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
                c.execute(db.controls.insert().values(session_id=sid,research_mode='DEVELOPER_PREVIEW',eligibility='ELIGIBLE',
                    qualification_version=control['qualification_version'],source_json=control,source_hash=digest(control)))
            answers={}
            for j,q in enumerate(m['questions']):
                codes=q['codes'];labels=q['labels']['EN'];interest='interest' in q['measurement_specification']['construct'].lower() and q['type']=='ordinal_single'
                selected_code=codes[(i+j)%len(codes)]
                if interest:
                    patterns={'STRONG_POSITIVE':['very interested'],'MODERATE_POSITIVE':['somewhat interested'],
                        'LOW_INTEREST':['not very interested','somewhat uninterested','not interested'],
                        'NEGATIVE_NONE':['very uninterested','not at all interested','not interested','not very interested']}.get(profile,[])
                    selected_code=next((code for phrase in patterns for code in codes if labels[code].lower().strip()==phrase),selected_code)
                elif profile=='NEGATIVE_NONE':
                    selected_code=next((code for code in codes if any(t in labels[code].lower() for t in ['none','no preference','neither'])),selected_code)
                answers[q['id']]=selected_code
            cases.append({'session_id':str(sid),'respondent_user_id':str(uid),'case_key':key,'profile':profile,'answers':answers})
    result={'run_id':str(RUN),'campaign_id':str(cid),'release_id':str(rid),'assessment_id':str(ASSESSMENT),
        'owner_user_id':str(OWNER),'manifest_hash':digest(m),'manifest':m,'cases':cases,'origin':'SYNTHETIC_TEST',
        'real_reportable':False,'production_fielding_granted':False}
    (OUT/'PREPARED_RUNTIME.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['run_id','campaign_id','release_id','origin','real_reportable']}))

if __name__=='__main__':prepare()
