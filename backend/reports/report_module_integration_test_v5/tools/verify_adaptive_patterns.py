"""CP-R07 — read-only verification of the five adaptive patterns P01-P05.

Drives the PURE transition engine (`execute_test_transitions`) with the same
synthetic fixtures the AR_CP073 fixture module uses, and writes the observed
outcome of every scenario to `adaptive_pattern_evidence.json`.

This tool touches no database, dispatches no provider request, and writes no
row. The authority objects it builds are `INTERNAL_TEST_ONLY` and carry a
non-scientific receipt; they are unit-test authorities, never adoption of the
actual instrument. Run from `backend/`:

    .venv/Scripts/python.exe reports/report_module_integration_test_v5/tools/verify_adaptive_patterns.py
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, replace
from pathlib import Path

sys.path.insert(0, os.path.join(os.getcwd(), 'src'))

from sitewise.project1.routing_design_engine import (  # noqa: E402
    AnswerCondition as C,
    AuthorizedTerminalPolicy as Policy,
    QuestionTransition as E,
    RecordedTransitionAnswer as A,
    TransitionDesign as D,
    TransitionQuestion as InternalQ,
    TransitionTerminal as T,
    TransitionTestAuthority as Authority,
    TransitionRefused,
    execute_test_transitions as execute,
    transition_digest,
)

SCIENTIFIC_RECEIPT = 'UNIT-TEST-ONLY-NOT-SCIENTIFIC-ADOPTION'


def Q(question_id, codes, **kwargs):
    kwargs.setdefault('resolution_codes', tuple(c for c in codes if c not in {'UNSURE', 'REFUSED'}))
    return InternalQ(question_id, codes, **kwargs)


def base_fixture():
    return D('SYN-CP073', 1, 'a',
             (Q('a', ('YES', 'NO', 'UNSURE', 'REFUSED')), Q('b', ('YES', 'NO'))),
             (E('a', 'b'), E('b', 'done')),
             (T('done', 'NORMAL_COMPLETE', 'SYN_REQUIRED_ANSWERED'),))


def authority(d, policies=()):
    return Authority(transition_digest(d), d.configuration_id, d.revision,
                     SCIENTIFIC_RECEIPT, policies)


def a(q='a', *codes):
    return A(q, codes or ('YES',), 'SYN-EVENT-' + q)


def run(d, answers=(), policies=()):
    return execute(d, authority=authority(d, policies), configuration_id=d.configuration_id,
                   revision=d.revision, answers=answers)


def attempt(fn):
    """Return (outcome_dict | None, refusal_code | None)."""
    try:
        return fn(), None
    except TransitionRefused as exc:
        return None, str(exc)


def outcome(d, answers=(), policies=()):
    out = run(d, answers, policies)
    return {'status': out['status'], 'next_question_id': out.get('next_question_id'),
            'can_submit': out.get('can_submit'),
            'unresolved_mandatory': out.get('unresolved_mandatory'),
            'trace': [{'question_id': t.get('question_id'), 'state': t.get('state')}
                      for t in out.get('trace', [])]}


# --------------------------------------------------------------------------- #
# P01 — Screen-out                                                            #
# --------------------------------------------------------------------------- #
def p01():
    d = D('SYN-CP073', 1, 'a', (Q('a', ('ELIGIBLE', 'INELIGIBLE', 'NO', 'STOP')),),
          (E('a', 'end'),), (T('end', 'SCREEN_OUT', 'SYN_POLICY_OUTCOME', 'syn-policy'),))
    authorized = (Policy('syn-policy', 'SCREEN_OUT', (C('a', 'EQ', 'INELIGIBLE'),)),)
    scenarios = []

    out, code = attempt(lambda: outcome(d, (a('a', 'INELIGIBLE'),), authorized))
    scenarios.append({
        'label': 'authorized screen-out on a qualification answer',
        'expected': "status SCREEN_OUT",
        'refusal': code, 'observed': out,
        'ok': code is None and out is not None and out['status'] == 'SCREEN_OUT',
    })

    out, code = attempt(lambda: outcome(d, (a('a', 'NO'),), authorized))
    scenarios.append({
        'label': 'negative business interest is NOT screen authority',
        'expected': 'refused AR_TERMINATION_UNAUTHORIZED (an unmatched screen terminal never completes)',
        'refusal': code, 'observed': out,
        'ok': code == 'AR_TERMINATION_UNAUTHORIZED',
    })

    out, code = attempt(lambda: outcome(d, (a('a', 'INELIGIBLE'),)))
    scenarios.append({
        'label': 'screen-out without an adopted stopping policy',
        'expected': 'refused AR_TERMINATION_UNAUTHORIZED',
        'refusal': code, 'observed': out,
        'ok': code == 'AR_TERMINATION_UNAUTHORIZED',
    })
    return d, scenarios


# --------------------------------------------------------------------------- #
# P02 — Conditional branching                                                 #
# --------------------------------------------------------------------------- #
def p02():
    d = base_fixture()
    d = replace(d, transitions=(E('a', 'b', (C('a', 'EQ', 'YES'),)),
                                E('a', 'done', (C('a', 'EQ', 'NO'),)), E('b', 'done')),
                questions=(d.questions[0], replace(d.questions[1],
                           applicability=(C('a', 'EQ', 'YES'),))))
    scenarios = []

    out, code = attempt(lambda: outcome(d, (a('a', 'YES'),)))
    scenarios.append({
        'label': "answer YES on 'a' routes to the dependent question",
        'expected': "next_question_id == 'b'",
        'refusal': code, 'observed': out,
        'ok': code is None and out is not None and out['next_question_id'] == 'b',
    })

    out, code = attempt(lambda: outcome(d, (a('a', 'NO'),)))
    scenarios.append({
        'label': "answer NO on 'a' routes straight to completion",
        'expected': "status NORMAL_COMPLETE (the other branch is taken)",
        'refusal': code, 'observed': out,
        'ok': code is None and out is not None and out['status'] == 'NORMAL_COMPLETE',
    })
    return d, scenarios


# --------------------------------------------------------------------------- #
# P03 — Question skipping                                                     #
# --------------------------------------------------------------------------- #
def p03():
    d = base_fixture()
    d = replace(d, questions=(d.questions[0], replace(d.questions[1],
                applicability=(C('a', 'EQ', 'YES'),))))
    scenarios = []

    out, code = attempt(lambda: outcome(d, (a('a', 'NO'),)))
    skipped = out and [t for t in out['trace'] if t['state'] == 'SKIP_NOT_APPLICABLE']
    scenarios.append({
        'label': 'an inapplicable question is skipped, not answered negatively',
        'expected': "trace records 'b' as SKIP_NOT_APPLICABLE and completes normally",
        'refusal': code, 'observed': out,
        'ok': code is None and out is not None and out['status'] == 'NORMAL_COMPLETE'
              and skipped == [{'question_id': 'b', 'state': 'SKIP_NOT_APPLICABLE'}],
    })

    chain = D('skip-chain', 1, 'a',
              (Q('a', ('YES', 'NO')),
               Q('b', ('YES', 'NO'), applicability=(C('a', 'EQ', 'YES'),)),
               Q('c', ('YES', 'NO'), applicability=(C('b', 'EQ', 'YES'),))),
              (E('a', 'b'), E('b', 'c'), E('c', 'end')),
              (T('end', 'NORMAL_COMPLETE', 'All applicable questions completed'),))
    out, code = attempt(lambda: outcome(chain, (a('a', 'NO'),)))
    chain_skipped = out and [t['question_id'] for t in out['trace']
                             if t['state'] == 'SKIP_NOT_APPLICABLE']
    scenarios.append({
        'label': 'explicitly routed-out prerequisite propagates without a fabricated answer',
        'expected': "both 'b' and 'c' SKIP_NOT_APPLICABLE, only 'a' resolved, NORMAL_COMPLETE",
        'refusal': code, 'observed': out,
        'ok': code is None and chain_skipped == ['b', 'c']
              and [t['question_id'] for t in out['trace'] if t['state'] == 'RESOLVED'] == ['a'],
    })
    return d, scenarios


# --------------------------------------------------------------------------- #
# P04 — Early completion                                                      #
# --------------------------------------------------------------------------- #
def p04():
    d = D('SYN-CP073', 1, 'a', (Q('a', ('ELIGIBLE', 'INELIGIBLE', 'NO', 'STOP')),),
          (E('a', 'end'),), (T('end', 'EARLY_COMPLETE', 'SYN_POLICY_OUTCOME', 'syn-policy'),))
    authorized = (Policy('syn-policy', 'EARLY_COMPLETE', (C('a', 'EQ', 'STOP'),)),)
    scenarios = []

    out, code = attempt(lambda: outcome(d, (a('a', 'STOP'),), authorized))
    scenarios.append({
        'label': 'authorized early completion on the adopted stop condition',
        'expected': 'status EARLY_COMPLETE',
        'refusal': code, 'observed': out,
        'ok': code is None and out is not None and out['status'] == 'EARLY_COMPLETE',
    })

    # An early policy must not skip an unresolved mandatory measurement.
    guarded = base_fixture()
    guarded = replace(guarded,
                      transitions=(E('a', 'done', (C('a', 'EQ', 'NO'),)),
                                   E('a', 'b', (C('a', 'EQ', 'YES'),)), E('b', 'done')),
                      terminals=(T('done', 'EARLY_COMPLETE', 'SYN_STOP', 'syn-policy'),))
    guard_policy = (Policy('syn-policy', 'EARLY_COMPLETE', (C('a', 'EQ', 'NO'),)),)
    out, code = attempt(lambda: outcome(guarded, (a('a', 'NO'),), guard_policy))
    scenarios.append({
        'label': 'early completion cannot override an outstanding mandatory measurement',
        'expected': 'refused AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED',
        'refusal': code, 'observed': out,
        'ok': code == 'AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED',
    })
    return d, scenarios


# --------------------------------------------------------------------------- #
# P05 — Normal completion                                                     #
# --------------------------------------------------------------------------- #
def p05():
    d = base_fixture()
    scenarios = []

    out, code = attempt(lambda: outcome(d, (a(), a('b'))))
    scenarios.append({
        'label': 'completion once every required question is answered',
        'expected': 'status NORMAL_COMPLETE with no unresolved mandatory items',
        'refusal': code, 'observed': out,
        'ok': code is None and out is not None and out['status'] == 'NORMAL_COMPLETE'
              and not out['unresolved_mandatory'],
    })

    # A premature jump to the terminal is not completion.
    guarded = base_fixture()
    guarded = replace(guarded, transitions=(E('a', 'done', (C('a', 'EQ', 'NO'),)),
                                            E('a', 'b', (C('a', 'EQ', 'YES'),)), E('b', 'done')))
    out, code = attempt(lambda: outcome(guarded, (a('a', 'NO'),)))
    scenarios.append({
        'label': 'a jump past a mandatory measurement is refused, not completed',
        'expected': 'refused AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED',
        'refusal': code, 'observed': out,
        'ok': code == 'AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED',
    })
    return d, scenarios


PATTERNS = [
    ('P01', 'Screen-out', p01),
    ('P02', 'Conditional branching', p02),
    ('P03', 'Question skipping', p03),
    ('P04', 'Early completion', p04),
    ('P05', 'Normal completion', p05),
]


def main():
    evidence = {
        'contract': 'sitewise-adaptive-pattern-evidence/1',
        'authority': SCIENTIFIC_RECEIPT,
        'scope': 'INTERNAL_TEST_ONLY',
        'note': ('Pure-engine replay of synthetic fixtures. No DB write, no provider '
                 'dispatch. These are mechanics proofs, never adoption of the actual instrument.'),
        'patterns': [],
    }
    overall = True
    for pid, name, fn in PATTERNS:
        d, scenarios = fn()
        passed = all(s['ok'] for s in scenarios)
        overall = overall and passed
        evidence['patterns'].append({
            'pattern': pid,
            'name': name,
            'design_digest': transition_digest(d),
            'configuration_id': d.configuration_id,
            'revision': d.revision,
            'questions': [q.question_id for q in d.questions],
            'scenarios': scenarios,
            'verdict': 'PASS' if passed else 'FAIL',
        })
        print(f"{pid} {name:<24} {'PASS' if passed else 'FAIL'}  "
              f"({sum(1 for s in scenarios if s['ok'])}/{len(scenarios)} scenarios)")
        for s in scenarios:
            mark = 'ok  ' if s['ok'] else 'FAIL'
            detail = s['refusal'] or (s['observed'] or {}).get('status')
            print(f"    [{mark}] {s['label']}: {detail}")

    evidence['verdict'] = 'PASS' if overall else 'FAIL'
    out_path = Path(__file__).resolve().parent.parent / 'adaptive_pattern_evidence.json'
    out_path.write_text(json.dumps(evidence, indent=2, default=str), encoding='utf-8')
    print(f"\nwrote {out_path}")
    print(f"overall: {evidence['verdict']}")
    return 0 if overall else 1


if __name__ == '__main__':
    raise SystemExit(main())
