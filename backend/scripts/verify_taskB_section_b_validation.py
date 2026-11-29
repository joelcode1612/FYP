"""Task B — does Section B composition now produce a runtime-valid answer definition?

D-20 was that `validation` on a released additional item carried none of the seven
fields `classify_answer` reads, so the first respondent answer raised `KeyError`.
The correction derives them in `build_additional_item` from what the candidate
declares, and refuses the candidate when its declarations are insufficient.

This script exercises all five structured formats and the refusal cases. It does not
touch the database and does not need a release: it checks the composition output and
then feeds that output to the runtime's own classifier, which is the consumer that
was failing.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_taskB_section_b_validation.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.domain.customer_questionnaire import classify_answer  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.services.questionnaire_composition import (  # noqa: E402
    build_additional_item, runtime_validation,
)

REQUIRED = ('id', 'type', 'codes', 'substantive_codes', 'exclusive_codes',
            'option_to_state_map', 'max_selections')

RESULTS: list[tuple[bool, str, str]] = []


def record(ok: bool, label: str, detail: str = '') -> None:
    RESULTS.append((bool(ok), label, detail))
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'  [{detail}]' if detail else ''))


def candidate(fmt: str, codes: list[str], *, abstention: str | None = None,
              labels: list[str] | None = None) -> dict:
    labels = labels or [f'option {code}' for code in codes]
    return {
        'candidate_id': str(uuid4()),
        'question': 'TEST ONLY composed question',
        'response_format': fmt,
        'response_codes': codes,
        'options': [{'code': code, 'label': label, 'order': index}
                    for index, (code, label) in enumerate(zip(codes, labels))],
        'abstention_code': abstention,
        'objective_id': 'TEST-OBJ-A1',
        'review': {'decision': 'APPROVE_FOR_REVIEW'},
    }


def main() -> int:
    formats = [
        ('SINGLE_CHOICE', ['ONE', 'TWO', 'THREE'], None, 'nominal_single'),
        ('BINARY_CHOICE', ['YES', 'NO'], None, 'nominal_single'),
        ('MULTIPLE_CHOICE', ['A', 'B', 'C'], None, 'multi_select'),
        ('ORDERED_SCALE', ['LOW', 'MID', 'HIGH'], None, 'ordinal_single'),
        ('NUMERIC_RANGE_OPTIONS', ['LT_5', 'FIVE_TO_10', 'GT_10'], None,
         'ordinal_single'),
    ]

    for fmt, codes, abstention, expected_type in formats:
        print(f'\n=== {fmt} ===')
        item = build_additional_item(candidate(fmt, codes, abstention=abstention),
                                     order=1)
        validation = item
        missing = [field for field in REQUIRED if field not in validation]
        record(not missing, f'{fmt}: the seven runtime fields are present',
               f'missing={missing}' if missing else ','.join(REQUIRED))
        record(validation['type'] == expected_type,
               f'{fmt}: maps to the runtime answer shape', validation['type'])
        record(validation['codes'] == codes, f'{fmt}: codes preserve the candidate order',
               str(validation['codes']))
        record(set(validation['option_to_state_map']) == set(codes),
               f'{fmt}: every code has an answer state',
               str(validation['option_to_state_map']))
        record(validation['max_selections'] == (len(codes) if fmt == 'MULTIPLE_CHOICE' else 1),
               f'{fmt}: selection cap follows the format',
               str(validation['max_selections']))

        # The consumer that was raising KeyError.
        multi = validation['type'] == 'multi_select'
        value = [codes[0], codes[1]] if multi else codes[0]
        try:
            state, _reason = classify_answer(validation, value, {})
            ok, detail = True, state
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f'{type(exc).__name__}: {exc}'
        record(ok and state == 'ANSWERED_SUBSTANTIVE',
               f'{fmt}: a valid answer is classified substantive', detail)

        try:
            state, reason = classify_answer(validation, ['NOT_A_CODE'], {})
            ok, detail = True, f'{state}/{reason}'
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f'{type(exc).__name__}: {exc}'
        record(ok and state == 'INVALID' and reason == 'E_UNKNOWN_CODE',
               f'{fmt}: an invalid answer is refused', detail)

    # -- a declared abstention becomes a refusal, and nothing else does --------
    print('\n=== abstention route ===')
    with_abstention = build_additional_item(
        candidate('SINGLE_CHOICE', ['YES', 'NO', 'PNS'], abstention='PNS'), order=1)
    record(with_abstention['option_to_state_map']['PNS'] == 'REFUSED',
           'a declared abstention maps to REFUSED',
           str(with_abstention['option_to_state_map']))
    record(with_abstention['substantive_codes'] == ['YES', 'NO'],
           'the abstention is excluded from substantive_codes',
           str(with_abstention['substantive_codes']))
    state, _ = classify_answer(with_abstention, 'PNS', {})
    record(state == 'REFUSED', 'the runtime classifies it as a refusal', state)

    undeclared = build_additional_item(
        candidate('SINGLE_CHOICE', ['YES', 'NO', 'PNS']), order=1)
    record(undeclared['option_to_state_map']['PNS'] == 'ANSWERED_SUBSTANTIVE',
           'an undeclared option is NOT guessed to be a refusal',
           'no abstention_code means no REFUSED route, recorded rather than invented')

    # -- refusals --------------------------------------------------------------
    print('\n=== admission refusals ===')
    cases = [
        ('unsupported format', candidate('LIKERT_9', ['A', 'B']),
         'CQ_ADDITIONAL_FORMAT_UNSUPPORTED'),
        ('codes disagree with options',
         {**candidate('SINGLE_CHOICE', ['A', 'B']),
          'options': [{'code': 'A', 'label': 'a'}]},
         'CQ_ADDITIONAL_CODES_DISAGREE_WITH_OPTIONS'),
        ('abstention is not a code',
         candidate('SINGLE_CHOICE', ['A', 'B'], abstention='C'),
         'CQ_ADDITIONAL_ABSTENTION_NOT_A_CODE'),
        ('fewer than two codes', candidate('SINGLE_CHOICE', ['A']),
         'CQ_ADDITIONAL_CODES_INCOMPLETE'),
    ]
    for label, payload, expected in cases:
        try:
            runtime_validation(payload)
            record(False, f'refused: {label}', 'accepted anyway')
        except WorkflowHeld as exc:
            record(str(exc) == expected, f'refused: {label}', str(exc))

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
