"""Respondent journey verification for the adopted eleven-question design.

Pure evaluation only: ``execute_test_transitions`` takes an INTERNAL_TEST_ONLY
authority and persists nothing, so no synthetic response can reach production
research data. Each journey is driven to its terminal state by the design's own
``next_question_id``, never by a hardcoded question order.
"""
from __future__ import annotations

import sys
from collections import OrderedDict

sys.path.insert(0, 'src')

from sitewise.db.session import engine  # noqa: E402
from sitewise.db.m2_session import get_m2_engine  # noqa: E402
from sitewise.project1.routing_design_engine import (  # noqa: E402
    AnswerCondition,
    AuthorizedTerminalPolicy,
    RecordedTransitionAnswer as A,
    TransitionTestAuthority,
    bind_ready_set_policy,
    execute_test_transitions,
    ready_set_policy_from_dict,
    transition_design_from_dict,
    transition_digest,
)
from sitewise.services.confirmed_routing_policy import (  # noqa: E402
    _pool,
    assemble,
    derive_default_execution_policy,
)
from sqlalchemy.orm import Session  # noqa: E402
from uuid import UUID  # noqa: E402

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14
BRANCH = 'v7:10becdb2-bbee-5035-a1f8-113da5499dcd'
FOLLOW_A = 'v7:9dd49272-803b-58d3-b12f-974e78a1266b'   # TAKEAWAY / EQUAL_PREFERENCE
FOLLOW_B = 'v7:9fa760b7-85c3-5692-b52e-4faa543a9ebd'   # DINE_IN / EQUAL_PREFERENCE


def load_design():
    """The design as the runtime sees it: policy bound, exactly as adopted."""
    with Session(engine) as s:
        context, _ = _pool(get_m2_engine(), OWNER, ASSESSMENT, REVISION)
        base = assemble(s, engine=get_m2_engine(), actor_id=OWNER,
                        assessment_id=ASSESSMENT, expected_revision=REVISION,
                        include_execution_policy=False)
        draft = derive_default_execution_policy(
            s, get_m2_engine(), actor_id=OWNER, assessment_id=ASSESSMENT,
            expected_revision=REVISION)
    policy = ready_set_policy_from_dict(draft['policy'])
    terminals = tuple(
        AuthorizedTerminalPolicy(v['policy_id'], v['kind'],
                                 tuple(AnswerCondition(**c) for c in v['conditions']))
        for v in draft['terminal_policies'])
    return bind_ready_set_policy(
        transition_design_from_dict(base['bundle']['design']),
        context, policy, terminals)


def substantive_codes(design):
    """First substantive code per question, from the adopted evidence catalogue."""
    by_question = {}
    for mapping in design.ready_set_policy.mappings:
        codes = [str(c) for c in (mapping.substantive_codes or ())]
        if codes and mapping.question_id not in by_question:
            by_question[mapping.question_id] = codes
    return by_question


def run_journey(design, branch_code, codes):
    authority = TransitionTestAuthority(
        transition_digest(design), design.configuration_id, design.revision,
        'JOURNEY-VERIFICATION-ONLY', ())
    answers = []
    answered = set()
    result = None
    for _ in range(40):
        result = execute_test_transitions(
            design, authority=authority, configuration_id=design.configuration_id,
            revision=design.revision, answers=tuple(answers))
        if result['status'] not in ('IN_PROGRESS', 'AWAITING_ANSWER'):
            break
        nxt = result.get('next_question_id')
        if not nxt or nxt in answered:
            break
        if nxt == BRANCH:
            code = branch_code
        else:
            available = codes.get(nxt) or []
            code = available[0] if available else None
        if not code:
            break
        answered.add(nxt)
        answers.append(A(nxt, (code,), f'{nxt}-ev'))
    return result, [a.question_id for a in answers]


def main():
    design = load_design()
    codes = substantive_codes(design)
    journeys = OrderedDict([
        ('J1_DINE_IN', 'DINE_IN'),
        ('J2_TAKEAWAY', 'TAKEAWAY'),
        ('J3_EQUAL_PREFERENCE', 'EQUAL_PREFERENCE'),
        ('J4_NEITHER', 'NEITHER'),
        ('J5_CANNOT_JUDGE', 'CANNOT_JUDGE'),
        ('J6_PREFER_NOT_TO_ANSWER', 'PREFER_NOT_TO_ANSWER'),
    ])
    print(f'design digest: {transition_digest(design)[:24]}...')
    print(f'questions: {len(design.questions)}')
    print()
    for name, code in journeys.items():
        result, order = run_journey(design, code, codes)
        elig = result.get('eligibility') or {}
        print(f'{name}')
        print(f'  status={result["status"]} can_submit={result["can_submit"]} '
              f'unresolved={result.get("unresolved_mandatory")}')
        print(f'  answered={len(order)} followA={elig.get(FOLLOW_A)} '
              f'followB={elig.get(FOLLOW_B)}')


if __name__ == '__main__':
    main()
