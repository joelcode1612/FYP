"""Read back the bound whole-pool design and its EGD-CS policy."""
import json
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.project1 import routing_design_engine as engine

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


with routing_session_for(str(OWNER), write=True) as session:
    design = api.confirmed_pool_policy(ASSESSMENT, REVISION, _User(OWNER), session, Response())
    contract = api.execution_contract(ASSESSMENT, REVISION, _User(OWNER), session, Response())
    session.commit()

print('== policy readback ==')
print('ready            ', design.get('ready'))
print('blockers         ', design.get('blockers'))
bundle = design.get('bundle') or {}
print('design_digest    ', bundle.get('design_digest'))
print('context_digest   ', bundle.get('context_digest'))
print('policy adoption  ', bundle.get('execution_policy_adoption_id'))
print('catalogue adopts ', bundle.get('evidence_catalogue_adoption_ids'))
print('terminal_policies', bundle.get('terminal_policies'))
print('fielding_auth    ', bundle.get('fielding_authorized'))
print('bundle keys      ', sorted(bundle.keys()))

print('\n== execution contract ==')
print('ready            ', contract.get('ready'))
print('blockers         ', contract.get('blockers'))
for key in ('policy', 'execution_policy', 'ready_set', 'manifest_sha256',
            'policy_digest', 'question_count', 'requirement_count'):
    value = contract.get(key)
    if value is not None:
        text = json.dumps(value, default=str)
        print(f'{key:17}', text[:300])
print('contract keys    ', sorted(contract.keys()))
