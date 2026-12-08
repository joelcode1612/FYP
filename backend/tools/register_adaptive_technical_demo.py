"""Append-only operator registration using existing synthetic fixture tables.

No LIVE QG record, confirmation, BCB or production adoption is fabricated.
Technical review/adoption receipts are bound into the existing run registry.
"""
import json
from uuid import UUID, uuid5
from prepare_adaptive_technical_demo import prepare, OUT, RUN, AID, CID, RECEIPT, OWNER
from adaptive_delivery_preflight import ASSESSMENT
from sqlalchemy import text
from sitewise.db.m2_session import get_m2_engine
from sitewise.db.models import cq_runtime_schema as db
from sitewise.domain.customer_questionnaire import digest
from sitewise.services.dynamic_cq_release import SOURCE_HASH, verify
from sitewise.services.cq_release_builder import release_rows, release_id_for
from sitewise.services.cq_synthetic_binding import record_campaign_binding


def register():
    reviewed=prepare()
    # These are technical operator receipts, not cloud or scientific approval IDs.
    routing_ref='DEVELOPER_ACTION:'+str(RUN)+':ROUTING'
    catalogue_ref='DEVELOPER_ACTION:'+str(RUN)+':CATALOGUE'
    policy_ref='DEVELOPER_ACTION:'+str(RUN)+':EGD'
    bundle={'design':reviewed['design'],'design_digest':reviewed['design_digest'],
            'adoption_ids':[routing_ref],'evidence_catalogue_adoption_ids':[catalogue_ref],
            'execution_policy_adoption_id':policy_ref,'terminal_policies':reviewed['terminal_policies'],
            'question_versions':{q['id']:q['version'] for q in reviewed['questions']},
            'authority_kind':'OWNER_AUTHORIZED_DETERMINISTIC_TECHNICAL_FIXTURE',
            'authority_run_id':str(RUN),'review_receipt':RECEIPT,'scientific_acceptance':False}
    policy={'version':'TransitionDesign/'+reviewed['design_digest'],'q01_option_state_map':{},
            'confirmed_pool_transitions':bundle}
    consent={'EN':'Simulated nonhuman technical test only. Not human informed consent or customer research evidence.'}
    identity=digest({'review':reviewed['design_digest'],'questions':reviewed['questions'],'run':str(RUN)})
    manifest={'contract_version':'cq-dynamic-manifest/1','builder_version':'cq-dynamic-manifest/1',
        'lane':'ENTREPRENEUR_SPECIFIC','version':identity,'bank_version':'technical-'+identity[:48],
        'spec_version':'cq-dynamic-manifest/1','title':'SYNTHETIC TECHNICAL DEMO — takeaway collection',
        'locales':['EN'],'questions':reviewed['questions'],
        'authorized_question_ids':[q['id'] for q in reviewed['questions']],
        'source_hash':SOURCE_HASH,'policy_hash':digest(policy),'policy_version':policy['version'],
        'assignment':{'assessment_id':str(AID),'owner_user_id':str(OWNER),'revision':1,
                      'authority_kind':'SEPARATE_TECHNICAL_FIXTURE_NO_BUSINESS_CONFIRMATION'},
        'consent_text':consent,'consent_version':digest(consent),'consent_notice_hash':digest(consent),
        'stimuli':{},'stimulus_order':[],'optional_context':False,'mode':'C0','q02_policy':'UNDECIDED',
        'synthetic_test':{'run_id':str(RUN),'origin':'SYNTHETIC_TEST','real_reportable':False,
                          'execution_policy_adoption_id':policy_ref}}
    verify(manifest,policy)
    rid=release_id_for(digest(manifest));rows=release_rows(manifest,policy,release_id=rid,source_class='SYNTHETIC_FIXTURE')
    profiles=['BRANCH_FULL','SKIP_FULL','EARLY','NORMAL','SCREEN','NONRESPONSE','REVISION','DEVELOPER_MANUAL_RESERVED']
    engine=get_m2_engine()
    with engine.begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('Final_Location_Analysis',5432)
        c.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:k,0))'),{'k':'technical-demo-'+str(RUN)})
        # Isolated fixture assessment, deliberately unconfirmed; cannot modify or
        # supersede the current Kota business declaration or report campaign.
        if not c.scalar(text('SELECT 1 FROM m2_assessments WHERE id=:a'),{'a':AID}):
            instrument=c.scalar(text('SELECT instrument_id FROM m2_assessments WHERE id=:a AND owner_user_id=:u'),{'a':ASSESSMENT,'u':OWNER})
            assert instrument
            c.execute(text('INSERT INTO m2_assessments(id,owner_user_id,instrument_id,revision,confirmed_revision) VALUES(:a,:u,:i,1,NULL)'),{'a':AID,'u':OWNER,'i':instrument})
        users=c.execute(text("SELECT DISTINCT u.user_id FROM users u JOIN cq_sessions s ON s.respondent_user_id=u.user_id JOIN cq_synthetic_cases x ON x.session_id=s.id WHERE u.account_status='suspended' AND (u.email LIKE '%@test.invalid' OR u.email LIKE '%@example.invalid') ORDER BY u.user_id LIMIT 8")).scalars().all()
        assert len(users)==8,'EIGHT_EXISTING_NONHUMAN_ACCOUNTS_REQUIRED'
        registry={'classification':'TEST_ONLY / NOT_FIELD_DATA','origin':'SYNTHETIC_TEST','real_reportable':False,
                  'effective_mode':'DEVELOPER_PREVIEW','authority_kind':bundle['authority_kind'],
                  'routing_adoption_receipt':routing_ref,'catalogue_adoption_receipt':catalogue_ref,
                  'execution_policy_adoption_receipt':policy_ref,'reviewed_instrument':reviewed,
                  'release_id':str(rid),'campaign_id':str(CID),'account_ids':[str(u) for u in users]}
        if not c.scalar(text('SELECT 1 FROM cq_synthetic_import_runs WHERE run_id=:r'),{'r':RUN}):
            c.execute(text('INSERT INTO cq_synthetic_import_runs(run_id,owner_user_id,package_sha256,plan_sha256,operator_receipt,manifest_json) VALUES(:r,:u,:h,:h,:receipt,CAST(:m AS jsonb))'),{'r':RUN,'u':OWNER,'h':digest(registry),'receipt':RECEIPT,'m':json.dumps(registry)})
            c.execute(text("INSERT INTO cq_synthetic_preview_grants(run_id,developer_user_id,principal_source,profile_anchor_sha256,operator_receipt) VALUES(:r,:u,'EXISTING_VERIFIED_APP_PROFILE',:h,:receipt)"),{'r':RUN,'u':OWNER,'h':digest(str(OWNER)),'receipt':RECEIPT})
            c.execute(text('INSERT INTO cq_synthetic_execution_grants(run_id,developer_user_id,operator_receipt) VALUES(:r,:u,:receipt)'),{'r':RUN,'u':OWNER,'receipt':RECEIPT})
        else:
            prior=c.execute(text('SELECT manifest_json FROM cq_synthetic_import_runs WHERE run_id=:r'),{'r':RUN}).scalar_one()
            assert prior==registry,'EXISTING_RUN_MUST_NOT_BE_REDEFINED'
        existing=c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),{'r':rid}).mappings().first()
        if existing:
            assert existing['manifest_json']==manifest and existing['policy_json']==policy
        else:
            c.execute(db.banks.insert().values(**rows['bank']))
            c.execute(db.releases.insert().values(**rows['release']))
            c.execute(db.assignments.insert(),rows['assignments'])
            c.execute(db.campaigns.insert().values(id=CID,assessment_id=AID,owner_user_id=OWNER,release_id=rid))
            campaign=c.execute(text('SELECT * FROM cq_campaigns WHERE id=:c'),{'c':CID}).mappings().one()
            record_campaign_binding(c,run_id=RUN,campaign=campaign,release_id=rid,manifest_hash=digest(manifest))
        cases=[]
        for i,(uid,profile) in enumerate(zip(users,profiles)):
            sid=uuid5(RUN,str(uid));key='technical-'+profile.lower()
            source={'run_id':str(RUN),'case_key':key,'scenario':'NORMAL','release_id':str(rid),
                    'manifest_hash':digest(manifest),'origin':'SYNTHETIC_TEST','real_reportable':False,
                    'profile':profile,'operator_receipt':RECEIPT,'consent_semantics':'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT'}
            if not c.scalar(text('SELECT 1 FROM cq_sessions WHERE id=:s'),{'s':sid}):
                c.execute(db.participants.insert().values(campaign_id=CID,respondent_user_id=uid))
                c.execute(db.sessions.insert().values(id=sid,campaign_id=CID,release_id=rid,respondent_user_id=uid,locale='EN',revision=0,state='ACTIVE',consented=False,consent_version=None))
                c.execute(text("INSERT INTO cq_synthetic_cases(session_id,run_id,case_key,scenario,source_json,source_sha256) VALUES(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),{'s':sid,'r':RUN,'k':key,'j':json.dumps(source),'h':digest(source)})
                control={**source,'source_class':'SYNTHETIC_FIXTURE','synthetic_run_id':str(RUN),'session_id':str(sid),
                         'assessment_id':str(AID),'campaign_id':str(CID),'owner_user_id':str(OWNER),'respondent_user_id':str(uid),
                         'bank_version':manifest['bank_version'],'instrument_version':identity,'routing_version':policy['version'],
                         'consent_version':manifest['consent_version'],'consent_hash':digest(consent['EN']),
                         'research_mode':'DEVELOPER_PREVIEW','eligibility':'ELIGIBLE','qualification_version':'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
                c.execute(db.controls.insert().values(session_id=sid,research_mode='DEVELOPER_PREVIEW',eligibility='ELIGIBLE',qualification_version=control['qualification_version'],source_json=control,source_hash=digest(control)))
            cases.append({'session_id':str(sid),'case_key':key,'profile':profile})
    result={'run_id':str(RUN),'assessment_id':str(AID),'release_id':str(rid),'campaign_id':str(CID),
            'manifest_hash':digest(manifest),'manifest':manifest,'policy':policy,'cases':cases,
            'registration':'EXISTING_OPERATOR_SYNTHETIC_FIXTURE_MECHANISM','production_fielding_authorized':False}
    (OUT/'PERSISTED_DEMO_REGISTRATION.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:result[k] for k in ['run_id','assessment_id','release_id','campaign_id','registration']}))
    return result


if __name__=='__main__':register()
