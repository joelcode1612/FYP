"""Read-only generation previews for all catalogue identities; no grant/dispatch."""
import runpy,json
from pathlib import Path
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_environment_only')
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.objective_identity import permanent_definitions,additional_definitions
from sitewise.services.qg_v7_execution import prepare
from sitewise.project1.contracts import WorkflowHeld
owner='32ef694a-69b0-4863-a77f-b9cf6c056b56';aid='15ad0136-6b51-4ce7-aeb8-762f7db41119'
engine=get_m2_engine();results=[]
for oid,definition in {**permanent_definitions(),**additional_definitions()}.items():
    row={'objective_id':oid,'name':definition['name'],'catalogue':definition}
    try:
        preview=prepare(engine,actor_id=owner,assessment_id=aid,objective_ids=[oid],quantity=1)
        row.update(ready_for_consent=preview['ready_for_consent'],
            prepared_calls=len(preview['manifest']['calls']),
            requests=preview['manifest']['requests'],held=preview['manifest']['held'])
    except WorkflowHeld as exc:
        row.update(ready_for_consent=False,prepared_calls=0,error_code=str(exc))
    results.append(row)
    print(json.dumps(row,ensure_ascii=True))
out=Path('var/cp_qg_objective_20261204')
(out/'ALL_13_CURRENT_READ_ONLY_PREVIEWS.json').write_text(json.dumps(results,indent=2,ensure_ascii=False),encoding='utf-8')
