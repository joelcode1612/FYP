"""Persist actual EE-01 snapshots and inspect the normal report chart builder."""
import runpy,json
from pathlib import Path
from uuid import UUID
from datetime import datetime,timezone
from types import SimpleNamespace
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sqlalchemy import text
from sitewise.repositories.cq_repository import get_cq_engine
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.api.v1.customer_questionnaire import build_question_charts,get_ee01_service
out=Path('var/egd_24_pool_20261204');plan=json.loads((out/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
owner=UUID(plan['owner_user_id']);aid=UUID(plan['assessment_id']);cid=UUID(plan['campaign_id']);run=UUID(plan['run_id'])
cap=SyntheticPreviewAuthorization(run,developer_user_id=owner);service=Ee01Service(get_cq_engine(),cap)
with service.connection(owner) as c:
    completed=c.execute(text("select count(*) from cq_sessions where campaign_id=:c and state='SUBMITTED'"),{'c':cid}).scalar()
    assert completed==60,'Wait for all 60 actual submissions; no partial final snapshot'
cutoff=datetime.now(timezone.utc);measurements=[];charts=[]
for q in plan['manifest']['questions']:
    snapshot=service.build_diagnostic(owner,aid,cid,q['id'],cutoff,'ACCEPTED_EFFECTIVE_DIAGNOSTIC')
    assert snapshot['release_id']==plan['release_id']
    Q,S,A,V=(snapshot[k] for k in ('q','s','a','v'))
    assert 0<=V<=A<=S<=Q==60
    assert all(0<=cell['x']<=V for cell in snapshot['cells'])
    reloaded=service.read(owner,aid,cid,UUID(snapshot['id']))
    assert reloaded['fingerprint']==snapshot['fingerprint']
    chart=service.dynamic_chart(owner,aid,cid,UUID(snapshot['id']))
    measurements.append(snapshot);charts.append(chart)
    (out/'EE01_PERSISTED_MEASUREMENTS.json').write_text(json.dumps(measurements,indent=2,default=str),encoding='utf-8')
    (out/'EE01_DYNAMIC_CHARTS.json').write_text(json.dumps(charts,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'question':q['id'],'q':Q,'s':S,'a':A,'v':V,'snapshot_id':snapshot['id'],
        'render_state':chart['spec']['render_state']},default=str),flush=True)
report=build_question_charts(get_ee01_service(),SimpleNamespace(user_id=owner),
    UUID('bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2'),resolve_m2=lambda:aid)
(out/'ACTUAL_REPORT_QUESTION_CHARTS.json').write_text(json.dumps(report,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
assert report['campaign_id']==str(cid)
assert report['dynamic_question_binding']['release_id']==plan['release_id']
assert len(report['questions'])==24
assert all(r['admission'].get('real_reportable') is False for r in report['questions'])
print(json.dumps({'report_questions':len(report['questions']),'drawable':sum(bool(r.get('spec')) for r in report['questions']),
    'campaign_id':report['campaign_id'],'research_limitations':report['research_limitations']},default=str))
