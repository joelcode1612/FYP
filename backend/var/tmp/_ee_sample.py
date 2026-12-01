import json, os
from sqlalchemy import create_engine
from sitewise.project1 import qg_explanation_service as service
OWNER='32ef694a-69b0-4863-a77f-b9cf6c056b56'
eng=create_engine(os.environ['M2_DATABASE_URL'],hide_parameters=True)
r=service.explain_candidate(eng,actor_id=OWNER,assessment_id='1ec3e873-265d-4c45-a4ed-1a121bfd66c5',candidate_id='0a52b3b9-ead4-51f4-bb95-eb9e0b82afe1')
e=r['explanation']
print('state      :',r['explanation_state'],'grounded:',r['grounded'],'authority:',r['authority'])
for k in ('schema_version','response_format','decision','format_adequacy','stem_option_alignment','measurement_requirements_satisfied','recommended_action','origin','output_sha256'):
    print(f'{k:34s}:',e.get(k))
print('requirement_findings:',len(e['requirement_findings']))
from collections import Counter
print('finding statuses:',Counter(f['status'] for f in e['requirement_findings']))
print('grounding checks:',[(g['code'],g['passed']) for g in r['grounding']])
