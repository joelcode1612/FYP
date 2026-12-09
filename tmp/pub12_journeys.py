"""PUB12 — verify EGD-CS adoption and drive complete respondent journeys.

Journeys are driven through the real ready-set interpreter on the compiled,
validated design until a terminal status is reached. This proves normal
completion rather than stopping at AWAITING_ANSWER.
"""
import json
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.project1.routing_design_engine import (
    RecordedTransitionAnswer, TransitionReleaseAuthority, _execute_ready_set,
    transition_design_from_dict, transition_digest,
)

M2 = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REV = 14


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


with routing_session_for(str(OWNER), write=True) as s:
    bundle = api.confirmed_pool_policy(M2, REV, _User(OWNER), s, Response())['bundle']
    contract = api.execution_contract(M2, REV, _User(OWNER), s, Response())

design = transition_design_from_dict(bundle['design'])
fingerprint = transition_digest(design)
policy = design.ready_set_policy

print('== EGD-CS adoption ==')
print('ready_set_policy_adopted ', contract.get('ready_set_policy_adopted'))
print('manifest_sha256          ', contract.get('adopted_manifest_sha256'))
print('stopping_policy_id       ', contract.get('adopted_stopping_policy_id'))
print('terminal_policy_kinds    ', contract.get('adopted_terminal_policy_kinds'))
print('execution_mode           ', design.execution_mode)
print('catalogue_digest         ', policy.catalogue_digest)
print('catalogue_version        ', policy.catalogue_version)
print('requirements             ', len(policy.requirements),
      '(mandatory', sum(1 for r in policy.requirements if r.mandatory), ')')
print('mappings / rules         ', len(policy.mappings), '/', len(policy.question_rules))
print('hard_dependencies        ', policy.hard_dependencies)
print('derived nodes            ', [r['fact_id'] for r in design.derived_facts])
print('question_bindings        ', len(contract.get('question_bindings') or {}))
print('evidence requirements    ', sorted(r.requirement_id for r in policy.requirements))

questions = {q.question_id: q for q in design.questions}
# Substantive codes come from the adopted mapping, never invented here.
substantive = {}
for m in policy.mappings:
    substantive.setdefault(m.question_id, list(m.substantive_codes))

authority = TransitionReleaseAuthority(
    design_digest=fingerprint, configuration_id=design.configuration_id,
    revision=design.revision, receipt='pub12-journey-probe', policies=())


def run_journey(label, forced):
    answers = []
    seen = set()
    out = None
    for step in range(len(questions) + 3):
        out = _execute_ready_set(design, authority=authority,
                                 answers=tuple(answers), fingerprint=fingerprint)
        if out['status'] != 'AWAITING_ANSWER':
            break
        qid = out['next_question_id']
        if qid in seen:
            raise SystemExit(f'{label}: ready set revisited {qid}')
        seen.add(qid)
        codes = forced.get(qid)
        if codes is None:
            pool = [c for c in substantive.get(qid, []) if c in questions[qid].codes]
            codes = (pool[0],) if pool else tuple(questions[qid].codes[:1])
        answers.append(RecordedTransitionAnswer(qid, tuple(codes), f'{label}-evt-{step}'))
    return out, answers


def summarise(label, out, answers):
    print(f'\n-- {label} --')
    print('status                ', out['status'])
    print('can_submit            ', out['can_submit'])
    print('answered              ', len(answers))
    print('derived states        ', out['derived_fact_states'])
    print('unresolved mandatory  ', out['unresolved_mandatory'])
    print('ready_set (left)      ', out['ready_set'])
    unresolved = [e for e in out['evidence'] if e['state'] not in ('RESOLVED', 'INAPPLICABLE')]
    print('evidence not resolved ', [(e['requirement_id'], e['state']) for e in unresolved] or 'none')
    skipped = [t['question_id'] for t in out['trace'] if t['state'] == 'SKIP_NOT_APPLICABLE']
    print('withheld (not asked)  ', skipped)
    print('presented questions   ', len([t for t in out['trace'] if t['state'] == 'ATTEMPT_RESOLVED']))


fmt = 'v7:10becdb2-bbee-5035-a1f8-113da5499dcd'
cases = {
    'J1 dine-in': {fmt: ('DINE_IN',)},
    'J2 takeaway': {fmt: ('TAKEAWAY',)},
    'J3 equal preference': {fmt: ('EQUAL_PREFERENCE',)},
    'J4 neither': {fmt: ('NEITHER',)},
    'J5 cannot judge': {fmt: ('CANNOT_JUDGE',)},
    'J6 prefer not to answer': {fmt: ('PREFER_NOT_TO_ANSWER',)},
}

results = {}
for label, forced in cases.items():
    out, answers = run_journey(label.replace(' ', '-'), forced)
    summarise(label, out, answers)
    results[label] = out['status']

print('\n== journey verdicts ==')
for label, status in results.items():
    print(f'{label:26} {status}')
