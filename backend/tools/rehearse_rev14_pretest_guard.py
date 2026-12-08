"""Rehearse narrow authority extension under rollback, then guarded apply.

No RLS policy or role/grant changes; ordinary ADOPTED authority is unchanged.
"""
import json,hashlib,sys
from datetime import datetime,timezone,timedelta
from uuid import UUID,uuid4
from prepare_rev14_human_pretest import OUT,CAMPAIGN,RESPONDENT
from adaptive_delivery_preflight import OWNER,ASSESSMENT
from sitewise.db.m2_session import get_m2_engine,bind_m2_actor
from sitewise.domain.customer_questionnaire import digest
from sqlalchemy import text


def build():
    before=(OUT/'AUTHORITY_GUARD_BEFORE.sql').read_text()
    old="r.manifest_hash=NEW.manifest_hash AND r.source_class='ADOPTED'"
    assert old in before
    after=before.replace(old,"""r.manifest_hash=NEW.manifest_hash AND (
   r.source_class='ADOPTED' OR (
    r.source_class='SYNTHETIC_FIXTURE' AND NEW.scope='FIELDING'
    AND NEW.policy_json->>'version'='CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1'
    AND NEW.policy_json->>'development_only'='true'
    AND NEW.policy_json->>'production_fielding_authorized'='false'
    AND NEW.policy_json->>'research_mode'='COGNITIVE_PRETEST'
    AND NEW.policy_json->>'campaign_id'=NEW.campaign_id::text
    AND NEW.policy_json->>'owner_user_id'=NEW.owner_user_id::text
    AND NEW.policy_json->>'release_id'=NEW.release_id::text
    AND NEW.policy_json->>'manifest_hash'=NEW.manifest_hash
    AND NEW.policy_json->>'synthetic_instrument_run_id'=r.manifest_json#>>'{synthetic_test,run_id}'
    AND jsonb_typeof(NEW.policy_json->'respondent_user_ids')='array'
    AND jsonb_array_length(NEW.policy_json->'respondent_user_ids')=1
    AND EXISTS(SELECT 1 FROM public.users u
      WHERE u.user_id::text=NEW.policy_json#>>'{respondent_user_ids,0}'
        AND u.user_id<>NEW.owner_user_id AND u.account_status='active')
    AND (NEW.policy_json->>'expires_at')::timestamptz<=now()+interval '24 hours'
    AND (NEW.action='REVOKE' OR (NEW.policy_json->>'expires_at')::timestamptz>now())
    AND NEW.policy_json#>>'{consent_notice,human_development_pretest}'='true'
    AND NEW.policy_json#>>'{consent_notice,approval_state}'='APPROVED'
    AND NEW.policy_json#>>'{consent_notice,approved_for_scope}'='true'
    AND jsonb_typeof(NEW.policy_json#>'{consent_notice,disclosures}')='array'
    AND jsonb_array_length(NEW.policy_json#>'{consent_notice,disclosures}')>=6
   ))""")
    (OUT/'AUTHORITY_GUARD_BOUNDED_PRETEST.sql').write_text(after)
    return before,after


def main(apply=False):
    before,after=build();engine=get_m2_engine();results=[]
    with engine.connect() as c:
        t=c.begin()
        try:
            assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('Final_Location_Analysis',5432)
            current=c.scalar(text("SELECT pg_get_functiondef('public.cq_release_authority_guard()'::regprocedure)"))
            assert current==before,'Guard changed by another task; reconcile first'
            c.execute(text(after));bind_m2_actor(c,OWNER)
            rid=c.scalar(text('SELECT release_id FROM cq_campaigns WHERE id=:c'),{'c':CAMPAIGN})
            mh=c.scalar(text('SELECT manifest_hash FROM cq_manifest_releases WHERE id=:r'),{'r':rid})
            p={'version':'CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1','development_only':True,
               'production_fielding_authorized':False,'research_mode':'COGNITIVE_PRETEST',
               'campaign_id':str(CAMPAIGN),'owner_user_id':str(OWNER),'release_id':str(rid),'manifest_hash':mh,
               'respondent_user_ids':[str(RESPONDENT)],'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
               'synthetic_instrument_run_id':'5e4fec68-fc53-5e66-8300-f36e5e12ceb9',
               'consent_notice':{'human_development_pretest':True,'approval_state':'APPROVED','approved_for_scope':True,'disclosures':[{}]*6}}
            sql=text("INSERT INTO cq_release_authority_events(event_id,campaign_id,release_id,assessment_id,owner_user_id,manifest_hash,scope,action,policy_json,policy_hash,receipt) VALUES(:id,:c,:r,:a,:u,:mh,:scope,'AUTHORIZE',CAST(:p AS jsonb),:ph,'ROLLBACK REHEARSAL ONLY; no live permission')")
            cases=[('valid_bounded',{},'FIELDING',True),('production_promotion',{'production_fielding_authorized':True},'FIELDING',False),
                   ('customer_demand',{'research_mode':'CUSTOMER_DEMAND_SURVEY'},'FIELDING',False),
                   ('measurement_scope',{},'MEASUREMENT',False),('report_scope',{},'REPORT_MAPPING',False),
                   ('unbounded_recipients',{'respondent_user_ids':[str(RESPONDENT),str(OWNER)]},'FIELDING',False),
                   ('expired',{'expires_at':(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()},'FIELDING',False),
                   ('wrong_release_binding',{'manifest_hash':'0'*64},'FIELDING',False)]
            for name,changes,scope,allowed in cases:
                candidate={**p,**changes};sp=c.begin_nested();accepted=False
                try:
                    c.execute(sql,{'id':uuid4(),'c':CAMPAIGN,'r':rid,'a':ASSESSMENT,'u':OWNER,'mh':mh,
                                   'scope':scope,'p':json.dumps(candidate),'ph':digest(candidate)})
                    accepted=True
                except Exception:
                    accepted=False
                finally:sp.rollback()
                assert accepted==allowed,(name,accepted)
                results.append({'case':name,'accepted':accepted,'expected':allowed,'status':'PASS'})
        finally:t.rollback()
    with engine.connect() as c:
        assert c.scalar(text("SELECT pg_get_functiondef('public.cq_release_authority_guard()'::regprocedure)"))==before
    (OUT/'AUTHORITY_GUARD_ROLLBACK_REHEARSAL.json').write_text(json.dumps({'results':results,'transaction':'ROLLED_BACK','original_function_restored':True},indent=2))
    if apply:
        with engine.begin() as c:
            assert c.scalar(text("SELECT pg_get_functiondef('public.cq_release_authority_guard()'::regprocedure)"))==before
            c.execute(text(after))
        (OUT/'AUTHORITY_GUARD_APPLICATION.json').write_text(json.dumps({'status':'APPLIED_AFTER_ROLLBACK_REHEARSAL','before_sha256':hashlib.sha256(before.encode()).hexdigest(),'after_sha256':hashlib.sha256(after.encode()).hexdigest(),'rls_policies_changed':0,'grants_changed':0,'frozen_releases_changed':0},indent=2))
    print(json.dumps({'rehearsal_passed':len(results),'all_test_rows_rolled_back':True,'narrow_extension_applied':apply}))


if __name__=='__main__':main('--apply' in sys.argv)
