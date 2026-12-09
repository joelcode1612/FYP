"""Inspect the deterministic EGD-CS policy draft without truncating it."""
import json
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


with routing_session_for(str(OWNER), write=True) as session:
    draft = api.execution_policy_draft(ASSESSMENT, REVISION, _User(OWNER), session, Response())

policy = draft['policy']
print('manifest_digest     ', draft.get('manifest_digest'))
print('catalogue_digest    ', policy['catalogue_digest'])
print('counts              ', 'requirements', len(policy['requirements']),
      '| rules', len(policy['question_rules']), '| mappings', len(policy['mappings']))
print('fact requirements   ', [r['requirement_id'] for r in policy['requirements']
                               if r['requirement_id'].startswith('EV_FACT')])
print('hard_dependencies   ', policy['hard_dependencies'])
print('EVIDENCE_ONLY nodes ', [r['question_id'] for r in policy['question_rules']
                               if r['item_obligation'] == 'EVIDENCE_ONLY'])
print('DERIVED mappings    ', [(m['question_id'], m['requirement_id'], m['substantive_codes'])
                               for m in policy['mappings'] if m['question_id'].startswith('DERIVED:')])
print('terminal_policies   ', draft.get('terminal_policies'))
print('draft keys          ', sorted(draft.keys()))
print('patterns            ', json.dumps(draft.get('pattern_report')
                                          or draft.get('patterns'), default=str)[:1200])
