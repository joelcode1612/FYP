"""Re-verify the ready-set branching under the re-bound EGD-CS policy.

The design is round-tripped through `transition_design_from_dict`, which runs the
unloosened `validate_transition_design` -> `_validate_ready_set_policy` over the
adopted policy. Branching is then driven through the real ready-set interpreter.
"""
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.project1.routing_design_engine import (
    RecordedTransitionAnswer, TransitionReleaseAuthority, _execute_ready_set,
    transition_design_from_dict, transition_digest,
)

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14
FORMAT_QUESTION = 'v7:10becdb2-bbee-5035-a1f8-113da5499dcd'


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


with routing_session_for(str(OWNER), write=True) as session:
    bundle = api.confirmed_pool_policy(ASSESSMENT, REVISION, _User(OWNER), session,
                                       Response())['bundle']
    session.commit()

design = transition_design_from_dict(bundle['design'])
fingerprint = transition_digest(design)
print('validator            ', 'ACCEPTED (round-trip + validate_transition_design)')
print('design_digest matches', fingerprint == bundle['design_digest'])
print('execution_mode       ', design.execution_mode)
print('question_count       ', len(design.questions))

questions = {q.question_id: q for q in design.questions}
fmt = questions[FORMAT_QUESTION]
print('format question codes', fmt.codes)
print('derived facts        ', [(r['fact_id'], r['source_question_id']) for r in design.derived_facts])

authority = TransitionReleaseAuthority(
    design_digest=fingerprint, configuration_id=design.configuration_id,
    revision=design.revision, receipt='acceptance-branching-probe', policies=())

print('\n-- branching --')
for label, code in (('DINE_IN', 'DINE_IN'), ('TAKEAWAY', 'TAKEAWAY'),
                    ('EQUAL_PREFERENCE', 'EQUAL_PREFERENCE'), ('NEITHER', 'NEITHER'),
                    ('CANNOT_JUDGE', 'CANNOT_JUDGE'),
                    ('PREFER_NOT_TO_ANSWER', 'PREFER_NOT_TO_ANSWER')):
    if code not in fmt.codes:
        print(f'{label:20} NOT IN CODEBOOK')
        continue
    answers = (RecordedTransitionAnswer(FORMAT_QUESTION, (code,), 'evt-' + code),)
    try:
        out = _execute_ready_set(design, authority=authority, answers=answers,
                                 fingerprint=fingerprint)
        ready = [q for q in out['ready_set']]
        derived = out['derived_fact_states']
        print(f'{label:20} status={out["status"]:18} ready={ready} derived={derived}')
    except Exception as exc:  # noqa: BLE001 - report the exact refusal
        print(f'{label:20} REFUSED {type(exc).__name__}: {str(exc)[:160]}')
