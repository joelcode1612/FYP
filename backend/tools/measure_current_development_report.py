"""Persist current synthetic EE-01 diagnostics through existing services."""
import json
from uuid import UUID
from datetime import datetime,timezone
from types import SimpleNamespace
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sqlalchemy import text
from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.api.v1.customer_questionnaire import build_question_charts

if __name__=='__main__':
    out=ROOT/'backend/reports/cp_report05_20261205'
    plan=json.loads((out/'CURRENT_DEVELOPMENT_SESSION_PLAN.json').read_text())
    cid=UUID(plan['campaign_id']);run=UUID(plan['run_id'])
    engine=get_execution().engine
    ee=Ee01Service(engine,SyntheticPreviewAuthorization(run,developer_user_id=OWNER))
    with ee.connection(OWNER) as c:
        submitted=c.execute(text("SELECT count(*) FROM cq_sessions WHERE campaign_id=:c AND state='SUBMITTED'"),{'c':cid}).scalar()
        assert submitted==10,'Wait for nine normal and one qualification-screened submissions'
    cutoff=datetime.now(timezone.utc);measurements=[];charts=[]
    for q in plan['manifest']['questions']:
        snapshot=ee.build_diagnostic(OWNER,ASSESSMENT,cid,q['id'],cutoff,'ACCEPTED_EFFECTIVE_DIAGNOSTIC')
        assert str(snapshot['release_id'])==plan['release_id']
        assert 0<=snapshot['v']<=snapshot['a']<=snapshot['s']<=snapshot['q']
        readback=ee.read(OWNER,ASSESSMENT,cid,UUID(str(snapshot['id'])))
        assert readback['fingerprint']==snapshot['fingerprint']
        chart=ee.dynamic_chart(OWNER,ASSESSMENT,cid,UUID(str(snapshot['id'])))
        measurements.append(snapshot);charts.append(chart)
        (out/'CURRENT_EE01_MEASUREMENTS.json').write_text(json.dumps(measurements,indent=2,default=str),encoding='utf-8')
        (out/'CURRENT_EE01_CHARTS.json').write_text(json.dumps(charts,indent=2,default=str),encoding='utf-8')
        print(json.dumps({'question':q['id'],'snapshot':str(snapshot['id']),
            'q':snapshot['q'],'s':snapshot['s'],'a':snapshot['a'],'v':snapshot['v']},default=str),flush=True)
    report=build_question_charts(ee,SimpleNamespace(user_id=OWNER),
        UUID('25f6e217-4b00-476c-85ef-69ac2eb5c523'),resolve_m2=lambda:ASSESSMENT)
    assert report['campaign_id']==plan['campaign_id'] and len(report['questions'])==11
    (out/'CURRENT_RESEARCH_REPORT_API_READBACK.json').write_text(json.dumps(report,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
    print('Existing report builder returned eleven current question charts; synthetic admission boundary retained')
