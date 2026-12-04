"""Current normal report evidence -> exact objective synthesis consent proposal.

Read-only by default. No provider.complete, run reservation or result writes.
"""
import json,runpy
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.api.v1.customer_questionnaire import build_question_charts,get_ee01_service
from sitewise.project1.objective_explanation import prepare_request
out=Path('var/egd_24_pool_20261204/objective_explanation');out.mkdir(exist_ok=True)
plan=json.loads(Path('var/egd_24_pool_20261204/PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
report=build_question_charts(get_ee01_service(),SimpleNamespace(user_id=UUID(plan['owner_user_id'])),
    UUID('bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2'),resolve_m2=lambda:UUID(plan['assessment_id']))
(out/'REPORT_API_READBACK.json').write_text(json.dumps(report,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
assert report['campaign_id']==plan['campaign_id']
source=report.get('objective_evidence_bundle')
if not source:raise RuntimeError(str(report['objective_explanations']))
request=prepare_request(source)
(out/'EXACT_REQUEST.json').write_text(json.dumps(request,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
(out/'EXECUTION_MANIFEST.json').write_text(json.dumps({**request['manifest'],'manifest_sha256':request['manifest_sha256']},indent=2,default=str),encoding='utf-8')
print(json.dumps({**request['manifest'],'manifest_sha256':request['manifest_sha256']},default=str))
