"""Read-only current approval versus frozen release scope distinction."""
import runpy,json
from pathlib import Path
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.project1.qg_v7_input import load_confirmed_context,_restored_justifications
from sitewise.db.m2_session import get_m2_engine
from sqlalchemy import text
p=json.loads(Path('var/egd_24_pool_20261204/PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
a=UUID(p['owner_user_id']);aid=UUID(p['assessment_id']);engine=get_m2_engine()
ctx=load_confirmed_context(engine,actor_id=a,assessment_id=aid)
with engine.connect() as c:
    c.execute(text("select set_config('project1.actor_id',:u,true)"),{'u':str(a)})
    rows=_restored_justifications(c,assessment_id=aid,packet=ctx['packet'])
out={'revision':ctx['revision'],'current_approved_applicable_objectives':rows,
    'release_additional_question_count':sum(str(q['objective_id']).startswith('AO') for q in p['manifest']['questions']),
    'execution_extension':'DEFERRED_BY_OWNER_CP_QG_13B','historical_release_obligations_changed':False}
Path('var/egd_24_pool_20261204/evidence_completeness/CURRENT_ADDITIONAL_APPROVAL_READBACK.json').write_text(json.dumps(out,indent=2,default=str),encoding='utf-8')
print(json.dumps({'currently_approved_applicable':list(rows),'released_additional_questions':out['release_additional_question_count']}))
