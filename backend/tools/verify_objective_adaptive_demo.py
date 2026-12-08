"""Append two cases to the existing release; preserve seven prior journeys.

Coverage is an explicit audit of the technical catalogue, not a new router or
a claim that its objectives are the original business research objectives.
"""
import json
from uuid import UUID,uuid4,uuid5
from dataclasses import replace
from sqlalchemy import text
from adaptive_delivery_preflight import ROOT,OWNER
from prepare_adaptive_technical_demo import OUT,RUN,AID,CID,IDS
from sitewise.db.m2_session import get_m2_engine
from sitewise.db.models import cq_runtime_schema as db
from sitewise.domain.customer_questionnaire import digest
from sitewise.api.v1.synthetic_execution import get_execution

DEST=OUT/'objective_verification'
RECEIPT='Owner objective-completeness verification 2026-12-06: append negative-evaluation and insufficient-core cases; same technical release; preserve all previous sessions.'
OBJECTIVES={'TECH.CHANNEL':['TECH.CHANNEL'],'TECH.APP':['TECH.APP'],'TECH.COUNTER':['TECH.COUNTER']}


def coverage(view):
    evidence={x['requirement_id']:x for x in view['adaptive_execution']['evidence']}
    return [{'objective_id':oid,'required_requirements':reqs,
             'states':{r:evidence[r]['state'] for r in reqs},
             'coverage':'INAPPLICABLE' if all(evidence[r]['state']=='INAPPLICABLE' for r in reqs) else
                        'SUFFICIENT' if all(evidence[r]['state'] in ('RESOLVED','INAPPLICABLE') for r in reqs) else 'INSUFFICIENT',
             'proof':{r:evidence[r]['proof'] for r in reqs}} for oid,reqs in OBJECTIVES.items()]


def main():
    DEST.mkdir(exist_ok=True)
    plan=json.loads((OUT/'PERSISTED_DEMO_REGISTRATION.json').read_text());cases=[]
    with get_m2_engine().begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('Final_Location_Analysis',5432)
        users=c.execute(text("SELECT DISTINCT u.user_id FROM users u JOIN cq_sessions s ON s.respondent_user_id=u.user_id JOIN cq_synthetic_cases x ON x.session_id=s.id WHERE u.account_status='suspended' AND (u.email LIKE '%@test.invalid' OR u.email LIKE '%@example.invalid') AND NOT EXISTS(SELECT 1 FROM cq_participants p WHERE p.campaign_id=:c AND p.respondent_user_id=u.user_id) ORDER BY u.user_id LIMIT 2"),{'c':CID}).scalars().all()
        # Reruns read the existing deterministic cases rather than add accounts.
        for index,profile in enumerate(('NEGATIVE_CORE_SUFFICIENT','NEGATIVE_CORE_INSUFFICIENT')):
            key='objective-'+profile.lower()
            existing=c.execute(text('SELECT s.id FROM cq_sessions s JOIN cq_synthetic_cases x ON x.session_id=s.id WHERE x.run_id=:r AND x.case_key=:k'),{'r':RUN,'k':key}).scalar()
            if existing:cases.append({'session_id':str(existing),'profile':profile,'case_key':key});continue
            assert len(users)==2
            uid=users[index];sid=uuid5(RUN,key)
            source={'run_id':str(RUN),'case_key':key,'scenario':'NORMAL','release_id':plan['release_id'],
                    'manifest_hash':plan['manifest_hash'],'origin':'SYNTHETIC_TEST','real_reportable':False,
                    'profile':profile,'operator_receipt':RECEIPT,'consent_semantics':'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT'}
            c.execute(db.participants.insert().values(campaign_id=CID,respondent_user_id=uid))
            c.execute(db.sessions.insert().values(id=sid,campaign_id=CID,release_id=UUID(plan['release_id']),respondent_user_id=uid,locale='EN',revision=0,state='ACTIVE',consented=False,consent_version=None))
            c.execute(text("INSERT INTO cq_synthetic_cases(session_id,run_id,case_key,scenario,source_json,source_sha256) VALUES(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),{'s':sid,'r':RUN,'k':key,'j':json.dumps(source),'h':digest(source)})
            m=plan['manifest']
            control={**source,'source_class':'SYNTHETIC_FIXTURE','synthetic_run_id':str(RUN),'session_id':str(sid),
                     'assessment_id':str(AID),'campaign_id':str(CID),'owner_user_id':str(OWNER),'respondent_user_id':str(uid),
                     'bank_version':m['bank_version'],'instrument_version':m['version'],'routing_version':m['policy_version'],
                     'consent_version':m['consent_version'],'consent_hash':digest(m['consent_text']['EN']),
                     'research_mode':'DEVELOPER_PREVIEW','eligibility':'ELIGIBLE','qualification_version':'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
            c.execute(db.controls.insert().values(session_id=sid,research_mode='DEVELOPER_PREVIEW',eligibility='ELIGIBLE',qualification_version=control['qualification_version'],source_json=control,source_hash=digest(control)))
            # Append provenance using the existing DEVELOPER_ACTION vocabulary.
            rk={'id':str(sid)}
            c.execute(text("INSERT INTO cq_synthetic_import_records(run_id,table_name,source_key,source_key_hash,record_key,record_key_hash,source_sha256,imported_sha256,record_kind,origin,real_reportable) VALUES(:r,'cq_sessions',CAST(:k AS jsonb),:h,CAST(:k AS jsonb),:h,:src,:src,'DEVELOPER_ACTION','SYNTHETIC_TEST',false)"),{'r':RUN,'k':json.dumps(rk),'h':digest(rk),'src':digest(source)})
            cases.append({'session_id':str(sid),'profile':profile,'case_key':key})
    service=get_execution();results=[]
    for case in cases:
        path=DEST/(case['case_key']+'.json')
        if path.exists():results.append(json.loads(path.read_text()));continue
        sid=UUID(case['session_id']);trace=[]
        def op(name,v=None,**kw):
            body={} if name in ('read','history') else {'revision':v['revision'],'manifest_hash':plan['manifest_hash'],**kw}
            result=service.execute(OWNER,RUN,sid,name,**body)
            trace.append({'operation':name,'result':result,'objective_coverage':coverage(result) if result.get('adaptive_execution') else None})
            return result
        try:
            v=op('read');assert v['revision']==0,'Inspect partial trace before any retry'
            before=coverage(v)
            v=op('consent',v,request_id=uuid4(),consented=True,version=v['manifest']['consent_version'])
            sequence=[];negative_snapshot=None
            values=[('qualification','YES'),('channel','APP'),('app','DIFFICULT' if case['profile']=='NEGATIVE_CORE_SUFFICIENT' else 'REFUSED'),('scope','SHORT')]
            for key,code in values:
                assert v['next_slot_id']==IDS[key]
                v=op('present',v);sequence.append(IDS[key]);display=UUID(str(v['presentation']['display_id']))
                v=op('rendered',v,display_id=display)
                v=op('answer',v,request_id=uuid4(),display_id=display,slot_id=IDS[key],value=code)
                if key=='app':negative_snapshot={'status':v['adaptive_execution']['status'],'next_question':v['next_slot_id'],'coverage':coverage(v)}
            if case['profile']=='NEGATIVE_CORE_SUFFICIENT':
                assert negative_snapshot['next_question']==IDS['scope']
                assert v['adaptive_execution']['status']=='EARLY_COMPLETE'
                assert all(x['coverage'] in ('SUFFICIENT','INAPPLICABLE') for x in coverage(v))
                v=op('submit',v,request_id=uuid4())
            else:
                # Optional detail cannot substitute for missing APP evidence.
                if v['next_slot_id']==IDS['detail']:
                    v=op('present',v);sequence.append(IDS['detail']);display=UUID(str(v['presentation']['display_id']))
                    v=op('rendered',v,display_id=display)
                    v=op('answer',v,request_id=uuid4(),display_id=display,slot_id=IDS['detail'],value='NONE')
                assert v['adaptive_execution']['status']=='EVIDENCE_INSUFFICIENT' and not v['can_submit']
            restored=op('read');history=op('history')
            result={'case':case,'release_id':plan['release_id'],'manifest_hash':plan['manifest_hash'],
                    'scope':'Explicit audit mapping for existing TECH.CHANNEL/APP/COUNTER constructs; qualification and feedback choice are procedural; detail is supplementary, not a selected mandatory objective',
                    'objective_requirements':OBJECTIVES,'before':before,'after_negative_answer':negative_snapshot,
                    'after':coverage(restored),'question_sequence':sequence,'final_view':restored,'history':history,'trace':trace}
            path.write_text(json.dumps(result,default=str,indent=2),encoding='utf-8');results.append(result)
            print(case['profile']+' '+v['adaptive_execution']['status'],flush=True)
        except Exception as exc:
            (DEST/(case['case_key']+'.failure.json')).write_text(json.dumps({'error':str(exc),'trace':trace},default=str,indent=2),encoding='utf-8')
            raise
    (DEST/'OBJECTIVE_COVERAGE_RESULTS.json').write_text(json.dumps(results,default=str,indent=2),encoding='utf-8')


if __name__=='__main__':main()
