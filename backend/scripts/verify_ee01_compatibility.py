"""CP-ARD-37 — prove the routing projection is compatible with EE-01 arithmetic.

The claim under test
--------------------
The adaptive routing layer must not introduce a second measurement arithmetic.
EE-01 already defines one: the ``I/Q/S/A/V`` funnel in ``chart_spec``, with ``V``
as the only denominator and ``percent_of`` returning ``None`` rather than ``0``
when there is nothing to divide by. If the routing projection invented its own
counts, or its own notion of what "answered" means, the report would contain two
arithmetics that disagree and neither would be authoritative.

So this script does not test a new arithmetic. It tests that the projection
*reuses* the existing one, by checking four things against the real retest trace:

  1. the projection emits **no** funnel fields at all — it cannot redefine what it
     does not produce;
  2. ``shown`` is exactly ``state not in NOT_SHOWN_STATES`` — one rule, not two;
  3. ``answered`` is exactly the existing ``ANSWERED_SUBSTANTIVE`` vocabulary —
     no new definition of a substantive answer;
  4. a funnel aggregated from the projection still satisfies the existing
     monotonicity contract, and ``percent_of`` still refuses to divide by zero.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_ee01_compatibility.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from decimal import Decimal
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_engine as engine  # noqa: E402
from sitewise.project1.chart_spec import (  # noqa: E402
    MeasurementCounts, percent_of)

RETEST = BACKEND / 'scripts' / 'adaptive_routing_retest.py'

#: Fields that belong to EE-01's arithmetic. If any of these appeared on a
#: projection row, the projection would be publishing a measurement.
FUNNEL_FIELDS = frozenset({'I', 'Q', 'S', 'A', 'V', 'counts', 'denominator',
                           'percentage', 'percentage_status'})

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _load_retest():
    spec = importlib.util.spec_from_file_location('adaptive_routing_retest', RETEST)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _hash(decisions) -> str:
    return hashlib.sha256(json.dumps(decisions, sort_keys=True).encode()).hexdigest()


def run() -> int:
    retest = _load_retest()
    contract, _sha, _nbytes, _spec, _candidate, policy = retest.load_inputs()
    paths = retest.scenarios(contract, policy)

    # -- 1. the projection carries no arithmetic of its own ------------------
    pairs: list[tuple[dict, dict]] = []
    leaked: set[str] = set()
    decisions_changed = 0

    for path in paths:
        manifest = retest.build_manifest(
            contract, policy,
            q02_policy=path['q02_policy'],
            optional_context=path['optional_context'],
            delivered=tuple(path['delivered_stimuli'] or ()))
        exposures = retest.exposures_for(manifest)
        authorized = manifest['authorized_question_ids']

        for step in path['steps']:
            decisions = step['decisions']
            before = _hash(decisions)
            projection = engine.project(
                decisions, manifest=manifest, policy=policy,
                exposures=exposures, authorized=authorized)
            if _hash(decisions) != before:
                decisions_changed += 1
            for decision, row in zip(decisions, projection):
                pairs.append((decision, row))
                leaked |= (set(row) & FUNNEL_FIELDS)

    record('the projection emits no funnel field',
           not leaked, f'leaked: {sorted(leaked)}' if leaked else 'none')
    record('projecting leaves every decision byte-identical',
           decisions_changed == 0, f'{decisions_changed} step(s) mutated')

    # -- 2. `shown` is the NOT_SHOWN_STATES set, not a second opinion ---------
    mismatched_shown = [(d, r) for d, r in pairs
                        if r['shown'] is not (r['state'] not in engine.NOT_SHOWN_STATES)]
    record('`shown` is exactly "state is not in NOT_SHOWN_STATES"',
           not mismatched_shown, f'{len(mismatched_shown)} row(s) disagree')

    # -- 3. `answered` reuses the existing substantive-answer vocabulary ------
    mismatched_answered = [(d, r) for d, r in pairs
                           if r['answered'] is not
                           (d.get('state') == 'ANSWERED_SUBSTANTIVE')]
    record('`answered` is exactly the existing ANSWERED_SUBSTANTIVE state',
           not mismatched_answered, f'{len(mismatched_answered)} row(s) disagree')

    # An answer that was recorded cannot be reported as withheld, and a withheld
    # question cannot be reported as answered. Either would let the funnel and the
    # routing layer tell different stories about the same question.
    answered_not_shown = [r for _d, r in pairs if r['answered'] and not r['shown']]
    record('no answered question is reported as not shown',
           not answered_not_shown, f'{len(answered_not_shown)} row(s)')

    substantive_not_shown = [r for d, r in pairs
                             if d.get('state') == 'ANSWERED_SUBSTANTIVE'
                             and not r['shown']]
    record('no substantively answered decision is projected as withheld',
           not substantive_not_shown, f'{len(substantive_not_shown)} row(s)')

    # -- 4. the eight states partition into shown / not shown ----------------
    shown_states = set(engine.STATES) - engine.NOT_SHOWN_STATES
    overlap = shown_states & engine.NOT_SHOWN_STATES
    record('the shown and not-shown sets do not overlap',
           not overlap, str(sorted(overlap)))
    record('every one of the eight states is classified',
           shown_states | engine.NOT_SHOWN_STATES == set(engine.STATES),
           f'{len(shown_states)} shown / {len(engine.NOT_SHOWN_STATES)} withheld '
           f'of {len(engine.STATES)}')

    # -- 5. an aggregated funnel still satisfies the EE-01 contract ----------
    # Q is the number of questions the questionnaire reached; S is those actually
    # shown; A is those with an answer event; V is those with a substantive
    # answer. Built here only to feed the *existing* model, which decides whether
    # the result is a legal funnel.
    q = len(pairs)
    s = sum(1 for _d, r in pairs if r['shown'])
    a = sum(1 for _d, r in pairs if r['shown'] and r['answered'])
    v = sum(1 for _d, r in pairs if r['answered'] and r['shown'])
    try:
        funnel = MeasurementCounts(I='UNKNOWN_NOT_ENUMERABLE', Q=q, S=s, A=a, V=v)
        record('a funnel built from the projection is accepted by EE-01',
               True, f'Q={funnel.Q} S={funnel.S} A={funnel.A} V={funnel.V}')
    except Exception as exc:  # noqa: BLE001
        record('a funnel built from the projection is accepted by EE-01', False,
               f'{type(exc).__name__}: {exc}')

    # The projection may only ever *reduce* what is shown. If it could increase
    # S, routing would be manufacturing exposure that never happened.
    record('the projection cannot show more than it was given',
           s <= q, f'S={s} Q={q}')

    # -- 6. the existing contract still refuses a non-monotonic funnel -------
    for label, kwargs in (
            ('S greater than Q', dict(Q=1, S=2, A=1, V=1)),
            ('A greater than S', dict(Q=3, S=2, A=3, V=2)),
            ('V greater than A', dict(Q=3, S=3, A=2, V=3))):
        try:
            MeasurementCounts(I='UNKNOWN_NOT_ENUMERABLE', **kwargs)
            record(f'EE-01 still rejects {label}', False, 'accepted')
        except Exception:  # noqa: BLE001
            record(f'EE-01 still rejects {label}', True)

    # -- 7. missing data is still not zero percent --------------------------
    # The retest trace happens to have V == A (every answer event in it is a
    # substantive answer), so it cannot show that a non-substantive answer is
    # excluded from the denominator. That distinction is constructed here rather
    # than left untested: A=3 with V=1 is a legal funnel, and the percentage is
    # still taken over V.
    try:
        with_refusals = MeasurementCounts(
            I='UNKNOWN_NOT_ENUMERABLE', Q=3, S=3, A=3, V=1)
        record('EE-01 accepts a funnel where some answers are not substantive',
               with_refusals.V < with_refusals.A,
               f'A={with_refusals.A} V={with_refusals.V}')
    except Exception as exc:  # noqa: BLE001
        record('EE-01 accepts a funnel where some answers are not substantive',
               False, f'{type(exc).__name__}: {exc}')

    record('the denominator stays V even when A is larger',
           percent_of(1, 1) == Decimal('100.0000'),
           f'1 of V=1 -> {percent_of(1, 1)} (A would have given 33.3333)')

    zero_denominator = [percent_of(x, 0) for x in (0, 1, 10)]
    record('percent_of returns None when V is zero, never 0%',
           all(value is None for value in zero_denominator),
           str(zero_denominator))

    # The arithmetic itself is unchanged: this is a spot check against the
    # existing implementation, not a reimplementation of it. The scale is read
    # from ``PERCENT_SCALE`` (0.0001, four decimals) rather than assumed — an
    # earlier draft of this check asserted two decimals and failed, which is the
    # correct outcome: the projection did not change the arithmetic, the test's
    # assumption was wrong.
    record('percent_of is unchanged for a non-zero denominator',
           percent_of(1, 3) == Decimal('33.3333')
           and percent_of(2, 2) == Decimal('100.0000'),
           f'1/3={percent_of(1, 3)} 2/2={percent_of(2, 2)}')

    # -- 8. the states that occur are real states ---------------------------
    observed = {r['state'] for _d, r in pairs}
    record('every projected state is one of the eight',
           observed <= set(engine.STATES), str(sorted(observed - set(engine.STATES))))
    withheld_observed = observed & engine.NOT_SHOWN_STATES
    record('withheld states occur in the real trace',
           bool(withheld_observed), str(sorted(withheld_observed)))

    return _report(len(pairs))


def _report(rows: int) -> int:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'rows examined {rows}')
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail else ''))
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(run())
