"""Owner-authorized exact policy adoption and synthetic publication, no answers."""
import runpy,json
from pathlib import Path
from uuid import UUID,uuid5,NAMESPACE_URL
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sqlalchemy.orm import Session
from sitewise.db.session import engine
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import confirmed_routing_policy as policy
from sitewise.api.v1.customer_questionnaire import get_publication_service
out=Path('var/egd_24_pool_20261204');owner=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
aid=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
manifest='ea9d05f2e501f90332746718003a2fe794ae9036ae3eac9ffcac6d8f62853d50'
run=uuid5(NAMESPACE_URL,'sitewise:20261204:egd24:sixty:owner-authorized')
def save(name,value):(out/name).write_text(json.dumps(value,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
with Session(engine) as session:
    adoption=policy.adopt_execution_policy(session,get_m2_engine(),actor_id=owner,
        assessment_id=aid,expected_revision=51,manifest_sha256=manifest,
        approve_evidence_catalogue=True,
        receipt='Owner authorizes exact EGD24 A-D policy for synthetic technical release only; O03/O05 unresolved, no production authority.')
    session.commit()
save('EGD_POLICY_ADOPTION_RECEIPT.json',adoption)
service=get_publication_service()
preview=service.preview(str(aid),owner,synthetic_run_id=run)
save('SYNTHETIC_PUBLICATION_PREVIEW.json',preview)
assert preview['publication_eligible'] and preview['question_count']==24
design=preview['manifest']['policy_version']
result=service.publish(str(aid),owner,expected_revision=51,
    expected_manifest_hash=preview['manifest_hash'],synthetic_run_id=run)
save('SYNTHETIC_PUBLICATION_RECEIPT.json',result)
print(json.dumps({'run_id':str(run),'release_id':result['release_id'],
    'campaign':result.get('campaign'),'state':result['state'],'source_class':result['source_class'],
    'manifest_hash':result['manifest_hash'],'questions':result['question_count'],
    'adoption':adoption},default=str))
