"""Existing authorized synthetic mechanism; reuse accounts, create no answers."""
import json
from uuid import UUID,uuid5
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sqlalchemy import text
from sitewise.db.m2_session import get_m2_engine
from sitewise.db.models import cq_runtime_schema as db
from sitewise.domain.customer_questionnaire import digest
from sitewise.services.cq_synthetic_binding import record_campaign_binding

if __name__=='__main__':
    out=ROOT/'backend/reports/cp_report05_20261205'
    publication=json.loads((out/'CURRENT_DEVELOPMENT_PUBLICATION_RECEIPT.json').read_text())
    m=publication['manifest'];run=UUID(m['synthetic_test']['run_id'])
    rid=UUID(publication['release_id']);cid=UUID(publication['campaign']['campaign_id'])
    receipt='Owner-authorized Kota14 exact11 synthetic development; existing nonhuman accounts, separate sessions; preserve history; no production research.'
    cases=[]
    with get_m2_engine().begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('Final_Location_Analysis',5432)
        users=c.execute(text("SELECT DISTINCT u.user_id FROM users u JOIN cq_sessions s ON s.respondent_user_id=u.user_id JOIN cq_synthetic_cases x ON x.session_id=s.id WHERE u.account_status='suspended' AND (u.email LIKE '%@test.invalid' OR u.email LIKE '%@example.invalid') ORDER BY u.user_id LIMIT 12")).scalars().all()
        assert len(users)==12,'TWELVE_EXISTING_SUSPENDED_NONHUMAN_ACCOUNTS_REQUIRED'
        plan={'release_id':str(rid),'campaign_id':str(cid),'account_ids':[str(u) for u in users]}
        if not c.scalar(text('SELECT 1 FROM cq_synthetic_import_runs WHERE run_id=:r'),{'r':run}):
            c.execute(text('INSERT INTO cq_synthetic_import_runs(run_id,owner_user_id,package_sha256,plan_sha256,operator_receipt,manifest_json) VALUES(:r,:u,:h,:h,:receipt,CAST(:m AS jsonb))'),{'r':run,'u':OWNER,'h':digest(plan),'receipt':receipt,'m':json.dumps(plan)})
            c.execute(text("INSERT INTO cq_synthetic_preview_grants(run_id,developer_user_id,principal_source,profile_anchor_sha256,operator_receipt) VALUES(:r,:u,'EXISTING_VERIFIED_APP_PROFILE',:h,:receipt)"),{'r':run,'u':OWNER,'h':digest(str(OWNER)),'receipt':receipt})
            c.execute(text('INSERT INTO cq_synthetic_execution_grants(run_id,developer_user_id,operator_receipt) VALUES(:r,:u,:receipt)'),{'r':run,'u':OWNER,'receipt':receipt})
            campaign=c.execute(text('SELECT * FROM cq_campaigns WHERE id=:c'),{'c':cid}).mappings().one()
            record_campaign_binding(c,run_id=run,campaign=campaign,release_id=rid,manifest_hash=publication['manifest_hash'])
        for i,uid in enumerate(users):
            sid=uuid5(run,str(uid));key=f'kota14-{i:02d}';profile='OWNER_MANUAL' if i==0 else 'SCREEN_OUT' if i==1 else 'NONRESPONSE' if i==2 else 'VARIED_SUBSTANTIVE'
            source={'run_id':str(run),'case_key':key,'scenario':'NORMAL','release_id':str(rid),'manifest_hash':publication['manifest_hash'],
                'origin':'SYNTHETIC_TEST','real_reportable':False,'profile':profile,'operator_receipt':receipt,
                'consent_semantics':'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT'}
            if not c.scalar(text('SELECT 1 FROM cq_sessions WHERE id=:s'),{'s':sid}):
                assert not c.scalar(text('SELECT 1 FROM cq_sessions WHERE campaign_id=:c AND respondent_user_id=:u'),{'c':cid,'u':uid})
                c.execute(db.participants.insert().values(campaign_id=cid,respondent_user_id=uid))
                c.execute(db.sessions.insert().values(id=sid,campaign_id=cid,release_id=rid,respondent_user_id=uid,locale='EN',revision=0,state='ACTIVE',consented=False,consent_version=None))
                c.execute(text("INSERT INTO cq_synthetic_cases(session_id,run_id,case_key,scenario,source_json,source_sha256) VALUES(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),{'s':sid,'r':run,'k':key,'j':json.dumps(source),'h':digest(source)})
                control={**source,'source_class':'SYNTHETIC_FIXTURE','synthetic_run_id':str(run),'session_id':str(sid),
                    'assessment_id':str(ASSESSMENT),'campaign_id':str(cid),'owner_user_id':str(OWNER),'respondent_user_id':str(uid),
                    'bank_version':m['bank_version'],'instrument_version':m['version'],'routing_version':m['policy_version'],
                    'consent_version':m['consent_version'],'consent_hash':digest(m['consent_text']['EN']),
                    'research_mode':'DEVELOPER_PREVIEW','eligibility':'ELIGIBLE','qualification_version':'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
                c.execute(db.controls.insert().values(session_id=sid,research_mode='DEVELOPER_PREVIEW',eligibility='ELIGIBLE',qualification_version=control['qualification_version'],source_json=control,source_hash=digest(control)))
            answers={}
            for j,q in enumerate(m['questions']):
                rules=q['validation']['measurement_rules'];codes=rules['denominator_codes'];code=codes[(i+j)%len(codes)]
                if 'OFFICE_WORKER' in q['codes']:code='NOT_OFFICE_WORKER' if profile=='SCREEN_OUT' else 'PREFER_NOT_TO_SAY' if profile=='NONRESPONSE' else 'OFFICE_WORKER'
                answers[q['id']]=[code] if q['measurement_specification']['response_format']=='MULTIPLE_CHOICE' else code
            cases.append({'session_id':str(sid),'respondent_user_id':str(uid),'case_key':key,'profile':profile,'answers':answers})
    result={'run_id':str(run),'release_id':str(rid),'campaign_id':str(cid),'assessment_id':str(ASSESSMENT),
        'owner_user_id':str(OWNER),'manifest_hash':publication['manifest_hash'],'manifest':m,'cases':cases,
        'origin':'SYNTHETIC_TEST','real_reportable':False,'answers_inserted':0,'accounts_created':0}
    (out/'CURRENT_DEVELOPMENT_SESSION_PLAN.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'run_id':str(run),'sessions_prepared':len(cases),'manual_session':cases[0]['session_id'],'accounts_created':0,'answers_inserted':0}))
