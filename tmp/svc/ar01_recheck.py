import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
r=httpx.get(base+'/confirmed-pool-input',params={'expected_revision':19},headers=h,timeout=120)
print('confirmed-pool-input',r.status_code)
d=r.json()
Path('tmp/svc/ar01_pool_input.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
checks={
 'revision':d.get('revision'),
 'confirmation_id':d.get('confirmation_id'),
 'confirmed_question_count':d.get('confirmed_question_count'),
 'excluded_question_count':d.get('excluded_question_count'),
 'context_packet_hash':d.get('context_packet_hash'),
 'generation_scope_id':d.get('generation_scope_id'),
 'adaptive_context_digest':d.get('adaptive_context_digest'),
 'prompt_version':(d.get('prompt') or {}).get('prompt_version'),
 'prompt_registration':d.get('prompt_registration'),
 'adaptive_execution_state':d.get('adaptive_execution_state'),
 'blockers':d.get('blockers'),
 'ready_for_cloud_dispatch':d.get('ready_for_cloud_dispatch'),
 'adoption_is_automatic':d.get('adoption_is_automatic'),
 'reuse_existing_results':d.get('reuse_existing_results'),
 'recovery_required':d.get('recovery_required'),
 'derived_fact_count':d.get('derived_fact_count'),
}
for k,v in checks.items(): print(f'  {k:28}',json.dumps(v)[:220])
print('\n  pool_binding.question_count:',(d.get('pool_binding') or {}).get('question_count'))
print('  pool_binding.versions:',len((d.get('pool_binding') or {}).get('question_versions') or {}))
