"""Read-only AO03 approval and frozen-context comparison."""
import runpy,json
from pathlib import Path
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_environment_only')
from sqlalchemy import text
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.qg_v7_store import _bind
from sitewise.project1.qg_v7_input import load_confirmed_context,_current_justification_hashes
from sitewise.services.restored_v3_review import SOURCE_SHA,CATALOGUE_VERSION
owner='32ef694a-69b0-4863-a77f-b9cf6c056b56';aid='15ad0136-6b51-4ce7-aeb8-762f7db41119'
engine=get_m2_engine();ctx=load_confirmed_context(engine,actor_id=owner,assessment_id=aid)
current=ctx['packet'];rows=[]
with engine.connect() as c:
    _bind(c,owner)
    approvals=c.execute(text("select * from public.m2_restored_v3_justification_decisions where assessment_id=:a and objective_id='AO03' order by decided_at desc"),{'a':aid}).mappings().all()
    for approval in approvals:
        historical=c.execute(text("select packet_json from public.m2_business_contexts where assessment_id=:a and confirmation_id=:conf and packet_hash=:h and lifecycle_status='PERSISTED' order by created_at desc limit 1"),{'a':aid,'conf':str(approval['confirmation_id']),'h':str(approval['context_packet_hash'])}).scalar()
        from sitewise.services.restored_objective_applicability import revalidate_ao03
        scoped=revalidate_ao03(c,approval,current)
        conditions={'APPROVED':approval['decision']=='APPROVED','RULES_SOURCE_MATCH':approval['rules_source_sha256']==SOURCE_SHA,
            'CATALOGUE_MATCH':approval['objective_catalogue_version']==CATALOGUE_VERSION,
            'FULL_JUSTIFICATION_HASH_MATCH':approval['justification_sha256']==_current_justification_hashes(current).get(approval['finding_key'])}
        rows.append({'approval':dict(approval),'admission_id':None,'conditions':conditions,'scoped_revalidation':scoped,
            'historical_packet':historical})
out=Path('var/cp_qg_objective_20261204')
(out/'AO03_FROZEN_CONTEXT_COMPARISON.json').write_text(json.dumps({'current_binding':{k:v for k,v in ctx.items() if k!='packet' and k!='items'},'current_packet':current,'approvals':rows},indent=2,default=str,ensure_ascii=False),encoding='utf-8')
def brief(p):
    return {'fixed':(p.get('restored_v3') or {}).get('fixed'),
        'adaptive':(p.get('restored_v3') or {}).get('adaptive'),
        'property':(p.get('restored_v3') or {}).get('property'),
        'details':(p.get('restored_v3') or {}).get('details'),
        'finding':[r for r in p.get('deterministic_findings',[]) if r.get('map')=='AO03'],
        'readiness':[r for r in p.get('measurement_readiness',[]) if r.get('id')=='AO03']}
print(json.dumps({'current':brief(current),'approvals':[{'revision':r['approval']['assessment_revision'],
    'confirmation_id':r['approval']['confirmation_id'],'decision_id':r['approval']['decision_id'],
        'conditions':r['conditions'],'scoped_revalidation':r['scoped_revalidation']} for r in rows]},default=str,ensure_ascii=True))
