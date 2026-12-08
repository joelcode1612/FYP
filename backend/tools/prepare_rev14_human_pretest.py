"""Owner-approved bounded human development test; no production authority."""
import json
from datetime import datetime,timezone,timedelta
from uuid import UUID
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sqlalchemy import text
from sitewise.db.m2_session import get_m2_engine
from sitewise.domain.customer_questionnaire import digest
from sitewise.services.dynamic_cq_release import verify
from sitewise.services.cq_production_authority import record_human_pretest,HUMAN_PRETEST_POLICY

OUT=ROOT/'backend/reports/rev14_human_pretest_20261206'
CAMPAIGN=UUID('d7d74886-3e6d-4456-84f0-7f628a708ef2')
RESPONDENT=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')


def prepare():
    OUT.mkdir(exist_ok=True)
    notice={'contract_version':'consent-notice/1','scope':'CONTROLLED_HUMAN_DEVELOPMENT_PRETEST',
        'human_development_pretest':True,'approval_state':'APPROVED','approved_for_scope':True,
        'approval_basis':'OWNER_EXPLICIT_REV14_BOUNDED_HUMAN_TEST_20261206',
        'disclosures':[
            {'id':'purpose','statement':'This is an optional SiteWise application-development test, not a customer research study. Please use a test profile rather than personal facts.'},
            {'id':'voluntariness','statement':'You may decline participation, refuse a question, pause, resume or end participation. Missing required test evidence may prevent a complete questionnaire result; it does not remove your right to stop.'},
            {'id':'what_is_collected','statement':'The local development database records the signed-in account identifier, selected answer options and revisions, question presentations, saved progress and submission receipt.'},
            {'id':'report_use','statement':'These answers are labelled human development pretest, excluded from ordinary customer-demand findings and not used for AI explanations or production reporting.'},
            {'id':'confidentiality','statement':'Records are held in the existing local FYP development database and accessible to the owner and authorized development operators. No precise location is requested and no new cloud generation or explanation request is part of this test.'},
            {'id':'withdrawal_and_retention','statement':'You can withdraw from this test through the questionnaire controls. Records are retained in the existing development database for FYP verification until manual cleanup; this test does not promise automatic deletion or a new retention service.'}],
        'blocked_decisions':[],'pending_disclosures':[]}
    notice['notice_hash']=digest(notice)
    with get_m2_engine().begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one()==('Final_Location_Analysis',5432)
        row=c.execute(text('SELECT r.* FROM cq_manifest_releases r JOIN cq_campaigns x ON x.release_id=r.id WHERE x.id=:c AND x.assessment_id=:a AND x.owner_user_id=:u'),{'c':CAMPAIGN,'a':ASSESSMENT,'u':OWNER}).mappings().one()
        assert str(row['id'])=='889cb1ae-4628-5365-b968-6db9aa35f96d'
        assert row['manifest_hash']=='13529c91a64fb63c18dc9fca90871017c87bb490af5bf20f8e6a8c26ffc0e85a'
        verify(row['manifest_json'],row['policy_json'])
        b=row['policy_json']['confirmed_pool_transitions']
        assert b['design']['execution_mode']=='EGD_CS_READY_SET/1' and b['execution_policy_adoption_id']=='c14adcaa-f737-45ee-b05d-9e89a94183f2'
        prior=c.execute(text("SELECT event_id,policy_json FROM cq_release_authority_events WHERE campaign_id=:c AND scope='FIELDING' ORDER BY event_no DESC LIMIT 1"),{'c':CAMPAIGN}).mappings().first()
        if prior and prior['policy_json'].get('version')==HUMAN_PRETEST_POLICY:
            result={'event_id':str(prior['event_id']),'policy':prior['policy_json'],'already_recorded':True}
        else:
            assert not c.scalar(text('SELECT 1 FROM cq_sessions WHERE campaign_id=:c AND respondent_user_id=:u'),{'c':CAMPAIGN,'u':RESPONDENT}),'PRESERVE_EXISTING_RESPONDENT_SESSION'
            result=record_human_pretest(c,actor_id=OWNER,assessment_id=ASSESSMENT,campaign_id=CAMPAIGN,
                respondent_id=RESPONDENT,expires_at=datetime.now(timezone.utc)+timedelta(hours=23),notice=notice,
                receipt='Owner expressly authorizes revision14 normal Surveys human development-pretest for tabhello account only, device87a63d4e; no public fielding, customer evidence or cloud requests.')
    (OUT/'BOUNDED_PARTICIPATION_AUTHORITY.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    from sitewise.api.v1.customer_questionnaire import get_cq_service,get_cq_authority
    service=get_cq_service(get_cq_authority())
    invitation=service.invite(CAMPAIGN,RESPONDENT,OWNER)
    invitations=service.invitations(RESPONDENT)
    assert any(str(x['campaign_id'])==str(CAMPAIGN) and x['participant_kind']=='HUMAN_DEVELOPMENT_PRETEST' for x in invitations['invitations'])
    (OUT/'NORMAL_SURVEYS_INVITATION_READBACK.json').write_text(json.dumps(invitations,default=str,indent=2),encoding='utf-8')
    print(json.dumps({'authority_event':result['event_id'],'campaign_id':str(CAMPAIGN),'respondent_user_id':str(RESPONDENT),'normal_surveys_invitation':'READY','session_created':False,'production_fielding_authorized':False}))


if __name__=='__main__':prepare()
