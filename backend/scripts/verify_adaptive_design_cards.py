"""Verify the Adaptive Questionnaire Design cards against a real database.

What is actually being checked
------------------------------
Not "the endpoint returns JSON". The failure modes this file exists for are the
ones that look like a good report:

* a card that prints an internal gate token instead of a sentence;
* a card that presents a *proposed* predicate as a settled rule (CUST03 lists
  Q09 and Q10 as open decisions while the executable policy supplies concrete
  predicates for them);
* a card that presents a TEST ONLY fixture, or a stale rule, as an applied design;
* a card with an empty field where a governed value exists, or an invented value
  where none does;
* a design that disappears when the assessment moves on, instead of being shown
  as no longer current.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_adaptive_design_cards.py \
        project1_pg18_test_rdapi
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

CLONE = sys.argv[1] if len(sys.argv) > 1 else 'project1_pg18_test_rdapi'
sys.argv = [sys.argv[0], CLONE]

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _load_verification():
    path = BACKEND / 'scripts' / 'verify_routing_design_api.py'
    spec = importlib.util.spec_from_file_location('verify_routing_design_api', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    v = _load_verification()
    if v.run() != 0:
        print('CP-ARD-34 verification failed; refusing to verify cards on it')
        return 1

    from sitewise.project1 import adaptive_design_cards as cards_module

    # The seeded rules were adopted at revision 7; the verification run leaves the
    # assessment at 8, which makes them stale. Rewind so both states can be seen.
    conn = v._admin_connect()
    with conn.cursor() as cur:
        cur.execute('UPDATE public.m2_assessments SET revision = 7, '
                    'confirmed_revision = 7 WHERE id = %s', (v.ASSESSMENT_A,))

    client, engine, app = v.build_client(v.OWNER_A)
    base = f'/api/v1/routing-design/assessments/{v.ASSESSMENT_A}'

    response = client.get(f'{base}/designs')
    record('the designs read succeeds', response.status_code == 200,
           f'{response.status_code} {response.text[:160]}')
    if response.status_code != 200:
        conn.close()
        return _report()
    body = response.json()
    designs = body['designs']

    # -- the fixed core ------------------------------------------------------
    fixed = [d for d in designs if d['kind'] == 'FIXED_CORE']
    record('one card per governed fixed-core question',
           len(fixed) == 13, str(len(fixed)))
    record('the fixed-core cards cover Q01..Q13 exactly',
           [d['questions'][0] for d in fixed] == [f'Q{i:02d}' for i in range(1, 14)],
           str([d['questions'][0] for d in fixed]))

    by_question = {d['questions'][0]: d for d in fixed}

    # -- open routing is stated, never resolved by the card -------------------
    for question in ('Q09', 'Q10'):
        rule = by_question[question]['rule']
        record(f'{question} is reported as an open routing decision',
               rule.startswith('Not decided'), rule[:90])

    # -- no internal code leaks into a prose field ---------------------------
    policy = cards_module._policy()
    tokens = set((policy.get('gate') or {}).get('token_predicates') or {})
    fact_codes = set(cards_module.FACT_LABELS)
    value_codes = set(cards_module.VALUE_LABELS)
    prose = ('title', 'rule', 'contribution', 'limitation')

    leaked: list[str] = []
    for design in designs:
        for field in prose:
            text = design.get(field) or ''
            for code in tokens | fact_codes | value_codes:
                # Only code-shaped tokens: 'MENU' and 'FEATURES' are also ordinary
                # English words and may legitimately appear in governed prose.
                if '_' not in code:
                    continue
                if code in text:
                    leaked.append(f'{design["design_id"]}.{field}:{code}')
    record('no gate token or fact code appears in a prose field',
           not leaked, str(leaked[:5]))

    # -- the six fields are all present -------------------------------------
    missing: list[str] = []
    for design in designs:
        for field in ('title', 'rule', 'contribution', 'limitation'):
            if not (design.get(field) or '').strip():
                missing.append(f'{design["design_id"]}.{field}')
        if not design.get('questions'):
            missing.append(f'{design["design_id"]}.questions')
        if not design.get('objectives'):
            # Legitimate for a fixed-core item that feeds no fixed objective
            # (Q01/Q02/Q11/Q13), but never for an additional design.
            if design['kind'] == 'ADDITIONAL':
                missing.append(f'{design["design_id"]}.objectives')
    record('every design carries its six fields', not missing, str(missing[:6]))

    # -- finding R-1: no fixed-core objective edge is asserted ---------------
    # R-1 records that no verified question-to-objective mapping exists, and the
    # design context asserts no fixed-question objective edge. A fixed-core card
    # that named an objective would therefore be asserting an edge the repository
    # has decided it cannot assert. Additional designs are different: R-1 requires
    # every proposal to name its objectives explicitly, so they must have one.
    record('no fixed-core card asserts an objective edge',
           all(not d['objectives'] for d in fixed),
           str([(d['questions'], d['objectives']) for d in fixed
                if d['objectives']]))
    record('every fixed-core card records the mapping as not established',
           all(d['provenance'].get('objective_mapping') == 'NOT_ESTABLISHED_R1'
               for d in fixed),
           str([d['provenance'].get('objective_mapping') for d in fixed][:3]))

    # -- additional designs --------------------------------------------------
    additional = [d for d in designs if d['kind'] == 'ADDITIONAL']
    record('the persisted records appear as additional designs',
           len(additional) >= 2, str(len(additional)))

    applied = [d for d in additional if d['applied']]
    # The seeded designs route additional questions now, not governed ones: CP-ARD-43
    # made an additional rule on a governed fixed-core question impossible. The
    # assertion is that the adopted, current rule is applied and that it routes an
    # additional identity — not that it happens to be Q05.
    record('an adopted current rule is applied',
           bool(applied) and all(not q.startswith('Q0') for d in applied
                                 for q in d['questions']),
           str([(d['questions'], d['applied']) for d in additional]))

    test_only = [d for d in additional if d['test_only']]
    record('the TEST ONLY rule is labelled', bool(test_only),
           str(len(test_only)))
    record('a TEST ONLY rule is never reported as applied',
           all(not d['applied'] for d in test_only),
           str([(d['questions'], d['applied']) for d in test_only]))

    proposed = [d for d in additional if not d['applied'] and not d['test_only']]
    record('a proposed design is present and marked not applied',
           bool(proposed), str([(d['questions'], d['not_applied_reason'])
                                for d in proposed]))

    # -- no raw machinery ----------------------------------------------------
    forbidden_keys = {'gate', 'token', 'gate_token', 'binding_fingerprint',
                      'receipt', 'adoption_receipt', 'payload', 'conditions'}
    exposed: set[str] = set()
    for design in designs:
        exposed |= (set(design) & forbidden_keys)
    record('a card exposes no raw routing material',
           not exposed, str(sorted(exposed)))

    # -- the assessment moves on; nothing may still claim to be applied ------
    with conn.cursor() as cur:
        cur.execute('UPDATE public.m2_assessments SET revision = 8, '
                    'confirmed_revision = 8 WHERE id = %s', (v.ASSESSMENT_A,))
    moved = client.get(f'{base}/designs').json()['designs']
    moved_additional = [d for d in moved if d['kind'] == 'ADDITIONAL']
    record('after the assessment moves, no additional design is applied',
           all(not d['applied'] for d in moved_additional),
           str([(d['questions'], d['applied']) for d in moved_additional]))
    # Every additional design that is not applied must say why. The reason differs
    # by design (stale, TEST ONLY, merely proposed), so the invariant is that a
    # reason exists — not that one particular reason is used.
    record('every non-applied additional design states why',
           all((d['not_applied_reason'] or '').strip()
               for d in moved_additional if not d['applied']),
           str([(d['questions'], d['applied'], d['not_applied_reason'])
                for d in moved_additional]))
    record('the design that was applied is now explained as no longer current',
           any('no longer current' in (d['not_applied_reason'] or '')
               for d in moved_additional),
           str([d['not_applied_reason'] for d in moved_additional]))

    # -- the fixed core is not affected by the assessment revision -----------
    moved_fixed = [d for d in moved if d['kind'] == 'FIXED_CORE']
    record('the fixed core is unchanged by the revision move',
           [d['rule'] for d in moved_fixed] == [d['rule'] for d in fixed])

    conn.close()
    engine.dispose()
    app.dependency_overrides.clear()
    return _report()


def _report() -> int:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail and not ok else ''))
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
