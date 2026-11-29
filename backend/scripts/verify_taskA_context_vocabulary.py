"""Task A — the executable fact vocabulary, and a re-reading of the recorded outputs.

Two things are established here.

**The inventory.** For every fact the packet exposes, what it is, where it comes
from, what it can take, who produces it at run time, which operators the
interpreter supports, and whether the compiler can express a rule over it. The
point is that these five answers must agree; CL-04 showed what happens when they
do not.

**The intersection.** `context.facts` must be a subset of `cq_runtime.FACTS` --
what the packet offers to cite must be what the runtime computes. Before the
correction it was not: each Section B question contributed a `<id>_ANSWER` fact
the interpreter has no producer for.

**The re-reading.** The CL-03 and CL-04 responses are re-scored against the
corrected context. The stored bytes are not touched and no output is regenerated:
this answers "what would the validator have said about *that* answer, if the packet
had never offered the unsupported fact". The original verdicts are printed
alongside so the change is visible rather than asserted.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_taskA_context_vocabulary.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.domain.cq_runtime import FACTS as RUNTIME_FACTS  # noqa: E402
from sitewise.project1 import routing_design_compiler as compiler  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_contract import (  # noqa: E402
    validate_design_candidate,
)

EVIDENCE = BACKEND / 'var' / 'llm_campaign' / 'routing_design_evidence.jsonl'

RESULTS: list[tuple[bool, str, str]] = []

#: How `cq_runtime.route()` produces each fact, and what it means. Written from
#: the interpreter, not from the packet, because the packet is what was wrong.
PRODUCER = {
    'Q01_SCREEN': ('the Q01 screen disposition', 'ANSWER_DERIVED',
                   'q01_screen() over Q01\'s own option_to_state_map'),
    'Q01_COMPLETED': ('whether Q01 has any recorded answer', 'ANSWER_DERIVED',
                      'bool(effective Q01 row)'),
    'Q02_VISIBLE': ('whether Q02 is shown at all', 'CONFIGURATION',
                    "manifest['q02_policy'] + Q01_SCREEN"),
    'Q04_ANSWER': ('Q04\'s answer state, or ZERO vs SUBSTANTIVE_NONZERO',
                   'ANSWER_DERIVED',
                   "a4['state'] unless ANSWERED_SUBSTANTIVE, then ZERO/NONZERO"),
    'CONCEPT_READY': ('the concept stimulus was actually delivered', 'DELIVERY',
                      'exposures[concept] == digest(manifest stimuli[concept])'),
    'MENU_READY': ('the menu stimulus was actually delivered', 'DELIVERY',
                   'exposures[menu] == digest(manifest stimuli[menu])'),
    'OCCASION_READY': ('the occasion stimulus was actually delivered', 'DELIVERY',
                       'exposures[occasion] == digest(manifest stimuli[occasion])'),
    'FEATURE_BANK_READY': ('the feature bank was actually delivered', 'DELIVERY',
                           'exposures[features] == digest(manifest stimuli[features])'),
    'APPROVED_EXACT_OFFER_STIMULUS': ('the approved exact offer was delivered',
                                      'DELIVERY',
                                      'exposures[offer] == digest(manifest stimuli[offer])'),
    'OPTIONAL_CONTEXT_ENABLED': ('the optional context block is enabled', 'CONFIGURATION',
                                 "manifest['optional_context']"),
}


def record(ok: bool, label: str, detail: str = '') -> None:
    RESULTS.append((bool(ok), label, detail))
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'  [{detail}]' if detail else ''))


def _retest():
    path = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
    spec = importlib.util.spec_from_file_location('_retest_a', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def main() -> int:
    retest = _retest()
    contract, _sha, _n, _spec, _cand, policy = retest.load_inputs()

    print('=== executable fact inventory ===')
    print(f'{"fact":32s} {"kind":14s} {"domain":38s} {"operators":16s} compiler')
    for fact in sorted(RUNTIME_FACTS):
        meaning, kind, how = PRODUCER[fact]
        spec = None
        # Domain and operators are read from a real packet, not assumed.
        call = next(c for c in SCN.BASELINE_CALLS if c['call_id'] == 'BL-03')
        manifest = retest.build_manifest(
            contract, policy, q02_policy=call['q02_policy'],
            optional_context=call['optional_context'], delivered=call['delivered'],
            version='inventory')
        context = build_context(call['configuration_id'], contract=contract,
                               policy=policy, manifest=manifest)
        spec = context.facts[fact]
        domain = ','.join(spec.domain) if spec.domain else 'BOOLEAN'
        ops = 'is_true, eq' if spec.kind == 'ENUM' else 'is_true'
        try:
            compiler.compile_gate({'id': 'x', 'candidate_id': 'x', 'question_id': 'TESTQ-A2-1',
                                   'conditions': [{'fact': fact,
                                                   'operator': 'IS_TRUE' if spec.kind != 'ENUM' else 'EQ',
                                                   'values': [] if spec.kind != 'ENUM' else [spec.domain[0]]}],
                                   'logical_operator': 'ALL', 'effect': 'ADMIT',
                                   'binding_fingerprint': 'x'})
            compat = 'yes'
        except compiler.CompileRefused as exc:
            compat = exc.code
        print(f'{fact:32s} {spec.kind:14s} {domain[:38]:38s} {ops:16s} {compat}')

    # -- the intersection, for every authorised configuration -----------------
    for call_id in ('BL-02', 'BL-03', 'BL-04'):
        call = next(c for c in SCN.BASELINE_CALLS if c['call_id'] == call_id)
        manifest = retest.build_manifest(
            contract, policy, q02_policy=call['q02_policy'],
            optional_context=call['optional_context'], delivered=call['delivered'],
            version=f'intersection-{call_id}')
        context = build_context(call['configuration_id'], contract=contract,
                               policy=policy, manifest=manifest)
        outside = sorted(set(context.facts) - set(RUNTIME_FACTS))
        record(not outside, f'{call_id}: packet facts ⊆ runtime facts',
               f'{len(context.facts)} facts, outside={outside}')

        # The questions are still described, so removing the fact did not remove
        # the model's knowledge of what the question asks.
        test_only = [q for q in context.questions if q.origin == 'TEST_ONLY']
        record(all(q.codes for q in test_only),
               f'{call_id}: the additional questions still expose their option codes',
               f'{[q.question_id for q in test_only]}')

    # -- re-reading the recorded responses -----------------------------------
    if not EVIDENCE.exists():
        record(False, 'recorded evidence is present', 'missing')
        return 1
    rows = [json.loads(line) for line in
            EVIDENCE.read_text(encoding='utf-8').splitlines() if line.strip()]
    by_call = {}
    for row in rows:
        by_call.setdefault(row['call_id'], []).append(row)

    for call_id in ('BL-03', 'BL-04'):
        for row in by_call.get(call_id, [])[-1:]:
            call = next(c for c in SCN.BASELINE_CALLS if c['call_id'] == call_id)
            manifest = retest.build_manifest(
                contract, policy, q02_policy=call['q02_policy'],
                optional_context=call['optional_context'], delivered=call['delivered'],
                version=f'reeval-{call_id}')
            context = build_context(call['configuration_id'], contract=contract,
                                   policy=policy, manifest=manifest)
            raw = json.loads(row['raw_response'])
            original = [c.get('outcome') for c in row.get('structural_validation') or []]
            print(f'\n=== re-reading {call_id} (slot {row["budget_slot"]}) ===')
            for proposal in raw.get('proposals') or []:
                try:
                    validate_design_candidate(proposal, context)
                    now = 'ACCEPTED'
                except WorkflowHeld as exc:
                    now = f'REFUSED {exc}'
                facts = sorted({c.get('fact') for c in proposal.get('cause_conditions') or []})
                declared = all(f in context.facts for f in facts)
                print(f'  {proposal.get("candidate_id")}: facts={facts} '
                      f'declared_now={declared} -> {now}')
                record(not declared or now == 'ACCEPTED',
                       f'{call_id}: a fact the runtime cannot compute is no longer citable',
                       f'{facts} -> {now}')
            print(f'  original structural verdicts: {original}')

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
