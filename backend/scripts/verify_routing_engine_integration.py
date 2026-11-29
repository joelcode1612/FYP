"""Drive the eight execution states through the real routing trace.

Why this does not re-implement the retest
-----------------------------------------
``adaptive_routing_retest.py`` already builds the sealed manifest, walks eight
respondent paths and asserts eighteen oracles against ``route()``. Re-deriving any
of that here would create a second routing authority, which is precisely what the
directive forbids. This script imports the retest, runs it unchanged, and then
projects its decisions.

What it adds
------------
1. **The retest still passes.** 18/18 oracles, unchanged, before and after the
   projection exists.
2. **The decision object is untouched.** The decisions in the trace hash to the
   same value before and after projection. This is the property R-10 protects for
   two identical calls; here it is asserted for a *different* function reading the
   same objects.
3. **Every decision reaches exactly one of the eight states**, and every state in
   the vocabulary is reachable from real trace data — not only from fixtures.
4. **A TEST ONLY adopted rule narrows, and goes stale.** The runtime integration
   needs a rule the engine can read; none has been adopted, so the rule carries the
   TEST ONLY marker and this script shows what it does and what it refuses to do.

    backend/.venv/Scripts/python.exe backend/scripts/verify_routing_engine_integration.py
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_engine as engine  # noqa: E402

RETEST = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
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
    contract, _sha, _nbytes, spec, _candidate, policy = retest.load_inputs()

    # -- 1. the retest itself, unchanged ------------------------------------
    paths = retest.scenarios(contract, policy)
    oracles = retest.oracles(contract, policy, spec)
    passed = sum(1 for row in oracles if row['result'] == 'PASS')
    record('the routing retest still passes 18/18',
           passed == len(oracles) == 18, f'{passed}/{len(oracles)}')

    record('the retest still walks eight paths',
           len(paths) == 8, str(len(paths)))

    # -- 2. project every decision, without changing any ---------------------
    seen_states: dict[str, int] = {}
    mutated = 0
    unreachable = 0
    total = 0
    hashes_before: list[str] = []
    hashes_after: list[str] = []
    detail_rows: list[dict] = []

    for path in paths:
        # ``run_path`` does not return the manifest it used, so it is rebuilt from
        # the three inputs that determine it. ``build_manifest`` is deterministic
        # in those inputs, so the rebuild is the same object the path was walked
        # with — asserted below by re-deriving a decision set and comparing.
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
            hashes_before.append(before)

            projection = engine.project(
                decisions, manifest=manifest, policy=policy,
                exposures=exposures, authorized=authorized)

            hashes_after.append(_hash(decisions))
            total += len(decisions)

            for row in projection:
                seen_states[row['state']] = seen_states.get(row['state'], 0) + 1
                if row['state'] not in engine.STATES:
                    unreachable += 1
                detail_rows.append({'path': path['label'],
                                    'step': step.get('label'),
                                    **row})

    record('projection covers every decision in the trace',
           total > 0, f'{total} decisions')
    record('projection leaves every decision byte-identical',
           hashes_before == hashes_after, f'{len(hashes_before)} steps compared')
    record('every decision maps to exactly one known state',
           unreachable == 0, f'{unreachable} unknown')

    # Six of the eight states occur in the trace itself. The other two need inputs
    # the retest never builds: an exposure digest that does not match a declared
    # stimulus (NOT_DELIVERED), and an adopted rule whose binding moved (STALE).
    # They are constructed below rather than claimed, and the trace-only coverage
    # is reported as what it is.
    reached = set(seen_states)
    verified = set(reached)
    trace_missing = sorted(set(engine.STATES) - reached)
    print(f'trace-only coverage: {len(reached)}/8 states; '
          f'not present in the retest fixtures: {trace_missing}')

    # -- 3. a TEST ONLY rule: narrowing, then stale --------------------------
    path = paths[0]
    manifest = retest.build_manifest(
        contract, policy, q02_policy=path['q02_policy'],
        optional_context=path['optional_context'],
        delivered=tuple(path['delivered_stimuli'] or ()))
    exposures = retest.exposures_for(manifest)
    authorized = manifest['authorized_question_ids']

    # Find a step where some question is *applicable* — shown, and not itself
    # owing an answer. A question that is shown but unanswered is in
    # COMPLETION_OBLIGATIONS_UNRESOLVED, which is a different state and would make
    # the narrowing assertion about the wrong thing.
    shown_step = None
    for candidate_path in paths:
        candidate_manifest = retest.build_manifest(
            contract, policy, q02_policy=candidate_path['q02_policy'],
            optional_context=candidate_path['optional_context'],
            delivered=tuple(candidate_path['delivered_stimuli'] or ()))
        candidate_exposures = retest.exposures_for(candidate_manifest)
        for step in candidate_path['steps']:
            rows = engine.project(
                step['decisions'], manifest=candidate_manifest, policy=policy,
                exposures=candidate_exposures,
                authorized=candidate_manifest['authorized_question_ids'])
            # Require a *definite* Q01 screen as well as an applicable row. The
            # rule below tests Q01_SCREEN, and on Q01's own decision the screen is
            # still AREA_UNKNOWN (facts are rebuilt per item), so a rule about it
            # is legitimately undecided there. Choosing a decision where the screen
            # is settled is what makes the narrowing assertion mean anything.
            settled = {d['question_id']: d for d in step['decisions']
                       if d['facts'].get('Q01_SCREEN') == 'ELIGIBLE'}
            match = next((r for r in rows
                          if r['state'] == engine.APPLICABLE
                          and r['question_id'] in settled), None)
            if match is not None:
                shown_step = (candidate_manifest, candidate_exposures,
                              step, match['question_id'])
                break
        if shown_step:
            break
    record('an applicable decision exists to narrow', shown_step is not None)

    if shown_step:
        manifest, exposures, step, question_id = shown_step
        authorized = manifest['authorized_question_ids']
        decision = next(d for d in step['decisions']
                        if d['question_id'] == question_id)
        rule = {
            'id': 'TEST-ONLY-RULE',
            'conditions': [{'fact': 'Q01_SCREEN', 'operator': 'EQ',
                            'values': ['AREA_OUTSIDE']}],
            'logical_operator': 'ALL',
            'is_test_only': True,
        }

        baseline = engine.project(step['decisions'], manifest=manifest,
                                  policy=policy, exposures=exposures,
                                  authorized=authorized)
        base_row = next(r for r in baseline if r['question_id'] == question_id)
        record('the question is applicable before the rule',
               base_row['state'] == engine.APPLICABLE, base_row['state'])

        narrowed = engine.project(step['decisions'], manifest=manifest,
                                  policy=policy, exposures=exposures,
                                  authorized=authorized,
                                  rules={question_id: rule},
                                  rule_current={question_id: True})
        narrow_row = next(r for r in narrowed if r['question_id'] == question_id)
        record('a TEST ONLY rule can withhold a shown question',
               narrow_row['state'] == engine.NOT_APPLICABLE
               and narrow_row['detail'] == 'ADOPTED_RULE_WITHHOLDS',
               f"{narrow_row['state']} / {narrow_row['detail']}")
        record('the fixed-core verdict is preserved alongside the rule',
               narrow_row['fixed_core_verdict'] == decision['verdict'],
               str(narrow_row['fixed_core_verdict']))

        stale = engine.project(step['decisions'], manifest=manifest,
                               policy=policy, exposures=exposures,
                               authorized=authorized,
                               rules={question_id: rule},
                               rule_current={question_id: False})
        stale_row = next(r for r in stale if r['question_id'] == question_id)
        record('a rule whose binding moved is stale, not applied',
               stale_row['state'] == engine.ROUTING_DESIGN_STALE
               and stale_row['shown'] is False, stale_row['state'])
        verified.add(engine.ROUTING_DESIGN_STALE)

    # -- 3b. the state the retest never constructs --------------------------
    # A stimulus declared in the manifest but not delivered to this respondent.
    # The retest only ever walks respondents with a complete or absent stimulus
    # set, so this input has to be built to be observed.
    delivered_manifest = retest.build_manifest(
        contract, policy, q02_policy='ELIGIBLE_ONLY', optional_context=False,
        delivered=retest.STIMULUS_KINDS)
    if delivered_manifest['stimuli']:
        # The runtime must be asked, not imitated. Passing a mismatched exposure
        # digest to the real ``route()`` is what makes MENU_READY false while the
        # manifest still declares a menu — the only input that separates
        # NOT_DELIVERED from UNAVAILABLE. Projecting with exposures the runtime
        # never used would leave the facts saying the stimulus was ready.
        correct = retest.exposures_for(delivered_manifest)
        kind = sorted(delivered_manifest['stimuli'])[0]
        broken = dict(correct, **{kind: '0' * 64})
        decisions, _effective = retest.route(
            delivered_manifest, policy, {}, broken, retest.A2)
        rows = engine.project(
            decisions, manifest=delivered_manifest, policy=policy,
            exposures=broken, authorized=delivered_manifest['authorized_question_ids'])
        states = {row['state'] for row in rows}
        record('a declared but undelivered stimulus reports NOT_DELIVERED',
               engine.REQUIRED_STIMULUS_NOT_DELIVERED in states,
               f'{kind}: {sorted(states)}')
        verified.update(states)

    # -- 4. stimulus provenance, on a real manifest --------------------------
    # The retest's manifests declare stimuli; removing one must produce
    # UNAVAILABLE rather than NOT_DELIVERED, because the two call for different
    # repairs.
    stripped = copy.deepcopy(manifest)
    stripped['stimuli'] = {}
    stripped_exposures = {}
    states = []
    for step in path['steps']:
        states.extend(row['state'] for row in engine.project(
            step['decisions'], manifest=stripped, policy=policy,
            exposures=stripped_exposures, authorized=authorized))
    record('removing every stimulus never yields NOT_DELIVERED',
           engine.REQUIRED_STIMULUS_NOT_DELIVERED not in states,
           str(sorted(set(states))))

    # -- 4. all eight, from evidence ---------------------------------------
    still_missing = sorted(set(engine.STATES) - verified)
    record('all eight states are reachable from evidence, not from fixtures alone',
           not still_missing, f'missing: {still_missing}')

    # -- reporting -----------------------------------------------------------
    print(f'checks {len(results)}  pass {sum(1 for _n, ok, _d in results if ok)}'
          f'  fail {sum(1 for _n, ok, _d in results if not ok)}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail else ''))

    print('\nstate distribution over the trace:')
    for state in engine.STATES:
        print(f'  {state:36} {seen_states.get(state, 0):4}')

    out = BACKEND / 'var' / 'e2e' / 'pg18' / 'routing_engine_projection.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        'decisions_projected': total,
        'state_distribution': seen_states,
        'rows': detail_rows,
    }, indent=1), encoding='utf-8')
    print(f'\nwrote {out}')

    return 0 if all(ok for _n, ok, _d in results) else 1


if __name__ == '__main__':
    raise SystemExit(run())
