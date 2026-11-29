"""Pre-dispatch gate: are the cloud fixtures' dependencies justified *and* compilable?

Owner direction, 2026-11-29: "Before dispatch, verify that the selected cloud
evaluation fixtures contain scientifically justified dependencies supported by the
current runtime compiler."

Two different questions, and both must be yes before a call is spent:

**Justified** — the additional question's dependency is authored in the independent
reference register, which reads no model output, and it is conditional (a rule that
says *when* the question applies) rather than unconditional (no dependency at all).
A question with no dependency has nothing for a model to propose and nothing for the
compiler to compile; sending it would spend a call to discover a fact this script
already knows.

**Compilable** — the reference rule, taken as a rule the runtime would have to
implement, survives ``routing_design_compiler.compile_gate``. The compiler is the
narrow path: only ``ADMIT``, only ``ALL``, only ``IS_TRUE``/``EQ`` over the ten
runtime facts. A rule the reference calls correct but the compiler cannot express
would be a validated proposal that still could not control progression — exactly the
gap this round exists to close, so it is checked here rather than discovered later.

Nothing here opens a socket, reserves an attempt or writes a ledger row.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.domain import cq_runtime  # noqa: E402
from sitewise.project1 import routing_design_compiler as compiler  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1 import routing_design_semantics as SEM  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402

#: The calls the owner prioritised, in order, with the fixture each maps to.
TARGETS = ('BL-02', 'BL-03', 'BL-04')

_GOVERNED = re.compile(r'Q\d{2}')

results: list[tuple[bool, str, str]] = []


def record(ok: bool, label: str, detail: str = '') -> None:
    results.append((bool(ok), label, detail))
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'  [{detail}]' if detail else ''))


def _retest():
    path = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
    spec = importlib.util.spec_from_file_location('_retest_gate', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _as_rule(reference_rule, question_id: str) -> dict:
    """The reference rule in the shape the compiler consumes.

    This is a translation of *identity and conditions* only. It is not an adoption,
    an authorisation or a claim that the model will produce this rule; it asks one
    mechanical question: could the compiler express what the reference says is
    correct?
    """
    return {
        'id': 'gate-probe',
        'candidate_id': 'gate-probe',
        'question_id': question_id,
        'conditions': [{'fact': fact, 'operator': operator, 'values': list(values)}
                       for fact, operator, values in reference_rule.conditions],
        'logical_operator': reference_rule.logical_operator,
        'effect': REF.expected_effect(REF.ADMITTED),
        'binding_fingerprint': 'gate-probe',
    }


def main() -> int:
    retest = _retest()
    contract, _sha, _n, _spec, _cand, policy = retest.load_inputs()
    control_candidates: list[str] = []

    record(True, 'the runtime fact vocabulary the compiler may target',
           f'{len(cq_runtime.FACTS)} facts: {sorted(cq_runtime.FACTS)}')

    for call_id in TARGETS:
        call = next((c for c in SCN.BASELINE_CALLS if c['call_id'] == call_id), None)
        if call is None:
            record(False, f'{call_id}: the fixture exists', 'not in BASELINE_CALLS')
            continue
        print(f'\n=== {call_id} — configuration {call["configuration_id"]} '
              f'({call["label"]}) ===')

        manifest = retest.build_manifest(
            contract, policy, q02_policy=call['q02_policy'],
            optional_context=call['optional_context'], delivered=call['delivered'],
            version=f'gate-{call_id}')
        context = build_context(call['configuration_id'], contract=contract,
                               policy=policy, manifest=manifest)

        additional = [q.question_id for q in context.questions
                      if not _GOVERNED.fullmatch(q.question_id)]
        governed = [q for q in additional if _GOVERNED.fullmatch(q)]
        record(bool(additional) and not governed,
               f'{call_id}: the additional identities are additional, not Q01–Q13',
               f'{additional}')

        # The packet offers each additional question its own `_ANSWER` fact. That
        # fact is real to the model but is *not* one of the ten facts the
        # interpreter computes, so a rule citing it would validate and then fail to
        # compile. Recorded here so the limitation is known before the call rather
        # than discovered after it; it is a compiler capability gap, not a reason to
        # withhold the dispatch.
        outside = sorted(set(context.facts) - set(cq_runtime.FACTS))
        record(True,
               f'{call_id}: facts offered outside the runtime vocabulary are named',
               f'{outside} — citable by the model, not interpretable by the runtime')

        for question_id in additional:
            reference_rule = REF.rule_for_question(question_id)
            if reference_rule is None:
                record(False, f'{call_id}: {question_id} has a reference rule',
                       'no rule in the register')
                continue
            if reference_rule.unconditional:
                # Not a defect: the reference concludes this question has no
                # dependency. The consequence is that it cannot demonstrate
                # control, and a model that invents a dependency for it is wrong.
                record(True,
                       f'{call_id}: {question_id} has no dependency — correctly '
                       f'identified, and not a control candidate',
                       'reference says unconditional; nothing for the compiler')
                continue
            record(True, f'{call_id}: {question_id} has a dependency',
                   f'{reference_rule.logical_operator} '
                   f'{[(f, o, list(v)) for f, o, v in reference_rule.conditions]}')

            # Admissibility is per question, not per fact class. A stimulus fact is
            # a category error only where the stem names no artefact; where it does
            # (A2-1 names the cup, A4-1 names the menu and the price) the stimulus
            # is a genuine precondition and the rule is adoptable. Asserting a
            # blanket "stimulus facts are refused" would be false.
            defects = [SEM.category_defect(fact, question_id)
                       for fact, _o, _v in reference_rule.conditions]
            defects = [d for d in defects if d]
            record(not defects,
                   f'{call_id}: {question_id} conditions are admissible for its construct',
                   f'defects={defects}' if defects else 'no category defect')
            if defects:
                continue
            try:
                gate = compiler.compile_gate(_as_rule(reference_rule, question_id))
            except compiler.CompileRefused as exc:
                record(False, f'{call_id}: {question_id} reference rule compiles',
                       f'refused {exc.code}')
                continue
            record(len(gate.predicate['clauses']) == len(reference_rule.conditions) + 1,
                   f'{call_id}: {question_id} reference rule compiles',
                   f'token {gate.token} clauses={len(gate.predicate["clauses"])}')
            control_candidates.append(
                f'{call_id} / {question_id} / {reference_rule.objective_id}: '
                f'{[(f, o) for f, o, _v in reference_rule.conditions]} '
                f'-> {gate.token}')

    passed = sum(1 for ok, _l, _d in results if ok)
    print(f'\n{passed}/{len(results)} gate checks passed')
    print('\nCONTROL CANDIDATES — questions whose justified dependency the runtime '
          'can adopt and execute:')
    for line in control_candidates or ['  (none)']:
        print('  ' + line)
    Path(BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
         / 'phase6_dependency_gate.json').write_text(
        json.dumps({'checks': [{'ok': ok, 'label': label, 'detail': detail}
                               for ok, label, detail in results],
                    'passed': passed, 'total': len(results)}, indent=2),
        encoding='utf-8')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
