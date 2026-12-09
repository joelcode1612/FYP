"""CP04 — inspect why the withheld-applicability correction does or does not fire."""
import json
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.project1.routing_design_engine import (
    RecordedTransitionAnswer, TransitionReleaseAuthority, _execute_ready_set,
    internal_fact_ids, ready_set_dependencies, transition_design_from_dict, transition_digest,
)

M2 = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REV = 14


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


with routing_session_for(str(OWNER), write=False) as s:
    bundle = api.confirmed_pool_policy(M2, REV, _User(OWNER), s, Response())['bundle']

design = transition_design_from_dict(bundle['design'])
fingerprint = transition_digest(design)
policy = design.ready_set_policy
questions = {q.question_id: q for q in design.questions}
rules = {r.question_id: r for r in policy.question_rules}
internal = internal_fact_ids(design)
parents = ready_set_dependencies(design)

substantive = {}
for m in policy.mappings:
    substantive.setdefault(m.question_id, list(m.substantive_codes))

authority = TransitionReleaseAuthority(
    design_digest=fingerprint, configuration_id=design.configuration_id,
    revision=design.revision, receipt='cp04-debug', policies=())

fmt = 'v7:10becdb2-bbee-5035-a1f8-113da5499dcd'
answers = []
for step in range(len(questions) + 3):
    out = _execute_ready_set(design, authority=authority, answers=tuple(answers), fingerprint=fingerprint)
    if out['status'] != 'AWAITING_ANSWER':
        break
    qid = out['next_question_id']
    codes = (fmt == qid) and ('CANNOT_JUDGE',) or None
    if codes is None:
        pool = [c for c in substantive.get(qid, []) if c in questions[qid].codes]
        codes = (pool[0],) if pool else tuple(questions[qid].codes[:1])
    answers.append(RecordedTransitionAnswer(qid, tuple(codes), f'evt-{step}'))

print('status      ', out['status'])
print('reason      ', out['reason'])
print('can_submit  ', out['can_submit'])
print('unresolved_applicability', json.dumps(out.get('unresolved_applicability'), indent=2))
print('\neligibility:')
for q, st in out['eligibility'].items():
    print(f'  {q[:20]:22} {st:28} obligation={rules[q].item_obligation}')
print('\ndependencies of each question:')
for q in sorted(questions):
    print(f'  {q[:20]:22} parents={sorted(parents[q])}')
print('\napplicability conditions:')
for q in sorted(questions):
    print(f'  {q[:20]:22} {[(c.question_id, c.operator, c.code) for c in questions[q].applicability]}')
print('\nderived facts:')
for r in design.derived_facts:
    print('  ', r['fact_id'], '<-', r['source_question_id'])
print('\nanswer codes:', [(a.question_id[:14], a.codes) for a in answers])
