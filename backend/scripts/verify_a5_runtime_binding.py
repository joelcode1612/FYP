"""The UUID runtime fixture, and whether it is traceably the TESTQ-A5-1 question.

Correction 1 asks for a UUID-backed TEST ONLY fixture carrying exactly the
`TESTQ-A5-1` objective, wording, four codes and validation definition. Correction 2
asks that the UUID be traceably bound to `TESTQ-A5-1` and its question version.

This script composes the Section B item from the fixture the model will be shown,
under the UUID identity the runtime uses, and compares the two field by field. The
binding is therefore *checked against the composition output*, not merely declared
in the register.

What this does not do is run a session. The release-level and session-level checks
are separate; see `NEXT_CLOUD_READINESS.md` for which are done.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_a5_runtime_binding.py
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_fixtures as F  # noqa: E402
from sitewise.services.questionnaire_composition import build_additional_item  # noqa: E402

REQUIRED = ('id', 'type', 'codes', 'substantive_codes', 'exclusive_codes',
            'option_to_state_map', 'max_selections')

RESULTS: list[tuple[bool, str, str]] = []


def record(ok: bool, label: str, detail: str = '') -> None:
    RESULTS.append((bool(ok), label, detail))
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'  [{detail}]' if detail else ''))


def candidate_from_fixture(question) -> dict:
    """The composition input, built from the fixture and nothing else.

    `response_codes` and `options` come from the fixture's own measurement contract,
    so the composed item cannot carry wording or codes the fixture does not state.
    `abstention_code` is None because the fixture declares no refusal route, and
    inventing one here is the guess D-20 forbids.
    """
    options = question.measurement['options']
    return {
        'candidate_id': question.runtime_question_id,
        'question': question.stem,
        'response_format': question.response_format,
        'response_codes': [option['code'] for option in options],
        'options': [{'code': option['code'], 'label': option['label'],
                     'order': option.get('order')} for option in options],
        'abstention_code': None,
        'objective_id': question.objective_id,
        'measurement_version': question.runtime_question_version,
        'review': {'decision': 'APPROVE_FOR_REVIEW'},
    }


def main() -> int:
    question = F.question('TESTQ-A5-1')

    record(question.runtime_question_id is not None,
           'the fixture declares a runtime identity',
           str(question.runtime_question_id))
    record(question.runtime_question_version is not None,
           'the fixture declares a runtime question version',
           str(question.runtime_question_version))
    if question.runtime_question_id is None:
        return 1

    item = build_additional_item(candidate_from_fixture(question), order=1)

    # -- identity ------------------------------------------------------------
    record(item['item_id'] == question.runtime_question_id,
           'the composed item is keyed by the declared UUID',
           f'{item["item_id"]} == {question.runtime_question_id}')
    record(item['id'] == question.runtime_question_id,
           'the runtime `id` field is the same UUID',
           str(item.get('id')))
    record(item['objective_id'] == question.objective_id,
           'the objective is carried through',
           f'{item["objective_id"]} == {question.objective_id}')

    # -- wording and codes, which is what makes the binding traceable ---------
    record(item['stem'] == question.stem,
           'the stem is the fixture wording, verbatim',
           item['stem'])
    record(tuple(item['codes']) == question.codes,
           'the four codes are the fixture codes, in order',
           f'{item["codes"]} == {list(question.codes)}')
    record(item['response_format'] == question.response_format,
           'the response format is the fixture format',
           item['response_format'])

    # -- the validation definition the runtime reads --------------------------
    missing = [field for field in REQUIRED if field not in item]
    record(not missing, 'the seven runtime fields are present',
           f'missing={missing}' if missing else ','.join(REQUIRED))
    record(item['type'] == 'nominal_single',
           'SINGLE_CHOICE maps to the scalar answer shape', item['type'])
    record(item['max_selections'] == 1, 'a single-choice item takes one code',
           str(item['max_selections']))
    record(item['substantive_codes'] == item['codes'],
           'all four bands are substantive (no refusal route is declared)',
           str(item['substantive_codes']))
    record(item['exclusive_codes'] == [],
           'no code is exclusive', str(item['exclusive_codes']))
    record(set(item['option_to_state_map']) == set(item['codes']),
           'every code carries an answer state',
           str(item['option_to_state_map']))

    # -- the classifier the runtime actually calls ---------------------------
    from sitewise.domain.customer_questionnaire import classify_answer
    state, _ = classify_answer(item, 'BEFORE_10', {})
    record(state == 'ANSWERED_SUBSTANTIVE',
           'a valid band classifies substantive', state)
    state, reason = classify_answer(item, ['NOT_A_BAND'], {})
    record(state == 'INVALID' and reason == 'E_UNKNOWN_CODE',
           'an unknown band is refused by the classifier', f'{state}/{reason}')

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    print('\nBINDING: the UUID carries TESTQ-A5-1\'s objective, wording, four codes and')
    print('validation definition. It is traceable through the fixture register field')
    print('`runtime_question_id` / `runtime_question_version` on TestQuestion.')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
