"""CP-ARD-38 — walk the source-to-rule-to-routing-to-EE-01-to-report chain.

How the eight paths are defined
-------------------------------
The directive asks for "Paths A–H" without restating the enumeration, and the
record available here does not contain it. Rather than guess at eight labels and
present them as the directive's, this file defines eight paths as the links of
the chain the directive *does* name, and says so:

======  =====================================================================
``A``   governed source -> fixed-core rule
``B``   governed source -> persisted additional rule
``C``   fixed-core rule -> routing decision object
``D``   additional rule -> routing decision object
``E``   routing decision -> respondent question progression
``F``   routing decision -> EE-01 measurement
``G``   EE-01 -> report, empty state
``H``   EE-01 -> report, populated state
======  =====================================================================

Two of these links are **expected to fail**, and the script exits non-zero if
they start passing without a change of record:

``D`` and ``E``
    The routing engine cannot read an adopted rule. ``cq_runtime.route`` takes no
    persistence handle and resolves gates by name against a frozen map, so an
    adopted additional rule has no way in. That is the finding in
    ``CP-ARD-38_PROGRESSION_FINDING.md``, and CP-ARD-35's output is a *derived
    projection* because of it.

A chain report that printed eight PASS rows would therefore be false. The verdict
this script is designed to produce is "six links verified, two broken, and the
break is named".

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_cp38_chain.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import os
import sys
import uuid
from decimal import Decimal
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

RETEST = BACKEND / 'scripts' / 'adaptive_routing_retest.py'

#: Paths whose expected verdict is FAIL, because the link genuinely does not
#: exist. Listed so a regression that silently "fixes" one is caught as loudly as
#: a regression that breaks a working one.
EXPECTED_BROKEN = {'D', 'E'}

rows: list[dict] = []


def record(path: str, link: str, ok: bool, evidence: str) -> None:
    rows.append({'path': path, 'link': link, 'ok': ok, 'evidence': evidence})


def _load_retest():
    spec = importlib.util.spec_from_file_location('adaptive_routing_retest', RETEST)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _profile_env() -> dict[str, str]:
    values: dict[str, str] = {}
    path = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        values[key.strip()] = value.strip()
    return values


def main() -> int:
    for key, value in _profile_env().items():
        os.environ[key] = value

    retest = _load_retest()
    from sitewise.domain.cq_runtime import route
    from sitewise.project1 import adaptive_design_cards as cards
    from sitewise.project1 import routing_design_engine as engine
    from sitewise.project1.chart_spec import MeasurementCounts, percent_of

    contract, _sha, _nbytes, _spec, _candidate, policy = retest.load_inputs()

    # -- A: governed source -> fixed-core rule ------------------------------
    items = contract['items']
    gates = policy['item_show_gate']
    predicates = policy['gate']['token_predicates']
    ungated = [i['id'] for i in items if i['id'] not in gates]
    unregistered = [q for q in gates.values() if q not in predicates]
    record('A', 'governed source -> fixed-core rule',
           len(items) == 13 and not ungated and not unregistered,
           f'{len(items)} items, {len(gates)} gates, '
           f'unregistered={unregistered[:3]} ungated={ungated[:3]}')

    fixed_cards = cards.fixed_core_designs()
    record('A', 'fixed core renders one card per governed item',
           [c.questions[0] for c in fixed_cards] == [i['id'] for i in items],
           f'{len(fixed_cards)} cards')

    # The card's rule text must be derived from the policy's own clauses. A gate
    # whose clause list is empty would make the card print nothing; a gate that
    # is undecided must say so rather than print a proposal.
    open_routing = cards._open_routing()
    undecided_stated = all(
        c.rule.startswith('Not decided')
        for c in fixed_cards if c.questions[0] in open_routing)
    record('A', 'open show gates are stated, not resolved',
           undecided_stated and open_routing == {'Q09', 'Q10'},
           f'open={sorted(open_routing)}')

    # -- B: governed source -> persisted additional rule --------------------
    from sqlalchemy import create_engine, text
    from sqlmodel import Session

    engine_db = create_engine(os.environ['DATABASE_URL'], future=True)
    with Session(engine_db) as session:
        candidates = session.execute(text("""
            SELECT call_id, status, semantic_state, is_test_only_flag
              FROM (SELECT c.call_id, c.status, c.semantic_state,
                           false AS is_test_only_flag
                      FROM project1.routing_design_candidates c) t
        """)).mappings().all()
        rules = session.execute(text("""
            SELECT r.question_id, r.effect, r.is_test_only, r.adoption_receipt,
                   r.binding_fingerprint, r.status, c.call_id
              FROM project1.routing_design_rules r
              JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
        """)).mappings().all()

    r4 = [c for c in candidates if c['call_id'] == 'R4-03']
    # Only an ACTIVE rule is in force. CP-ARD-43 retired the original TEST ONLY
    # rule, which had named the governed question Q05, and kept it as history —
    # so counting every test-only row would now count a rule that is not in force.
    fixture = [r for r in rules if r['is_test_only'] and r['status'] == 'ACTIVE']
    retired = [r for r in rules if r['is_test_only'] and r['status'] == 'SUPERSEDED']
    record('B', 'governed source -> persisted additional rule',
           bool(r4) and len(fixture) == 1
           and fixture[0]['adoption_receipt'].startswith('TESTONLY-')
           and not fixture[0]['question_id'].startswith('Q0'),
           f'candidates={len(candidates)} rules={len(rules)} '
           f'active_test_only={len(fixture)} retired={len(retired)}')
    record('B', 'the retired TEST ONLY rule is kept as history',
           len(retired) == 1, f'{len(retired)} superseded test-only rule(s)')
    record('B', 'the pretest candidate is persisted but not adopted',
           bool(r4) and r4[0]['status'] == 'CANDIDATE'
           and r4[0]['semantic_state'] == 'UNRESOLVED',
           f'{r4[0]["status"]}/{r4[0]["semantic_state"]}' if r4 else 'absent')
    record('B', 'the adopted rule carries a binding fingerprint',
           bool(fixture) and len(fixture[0]['binding_fingerprint']) == 64,
           fixture[0]['binding_fingerprint'][:12] if fixture else 'absent')

    # -- C: fixed-core rule -> routing decision object ---------------------
    paths = retest.scenarios(contract, policy)

    # The decision object is asserted on ``route()`` itself, not on the retest's
    # trace. The trace stores a nine-key projection of each decision, so measuring
    # the shape there would answer a different question and would report the
    # projection's shape as the runtime's.
    manifest = retest.build_manifest(contract, policy)
    raw_decisions, _effective = route(manifest, policy, {},
                                     retest.exposures_for(manifest), retest.A2)
    raw_keys = set().union(*(set(d) for d in raw_decisions)) if raw_decisions else set()
    trace_keys: set[str] = set()
    decisions_total = 0
    for path in paths:
        for step in path['steps']:
            for decision in step['decisions']:
                trace_keys |= set(decision)
                decisions_total += 1
    record('C', 'the runtime decision object is a fixed 11-key shape',
           len(raw_keys) == 11 and bool(raw_decisions),
           f'{len(raw_keys)} keys: {sorted(raw_keys)}')
    # The trace is not the decision object: it drops ``runtime_version``,
    # ``context_digest`` and ``value``, and adds one derived field, ``explain``,
    # which is a rendering of the gate verdict and not a new fact. Asserting the
    # exact difference keeps that from drifting silently in either direction.
    record('C', 'the retest trace adds only a derived explanation',
           (trace_keys - raw_keys) == {'explain'}
           and (raw_keys - trace_keys) == {'runtime_version', 'context_digest', 'value'},
           f'added={sorted(trace_keys - raw_keys)} '
           f'dropped={sorted(raw_keys - trace_keys)}')

    # Every decision must land in exactly one of the eight derived states. The
    # projection is run with the manifest each path was built from, because the
    # state depends on declared stimuli and authority.
    unknown = 0
    states: dict[str, int] = {}
    projected: list[dict] = []
    for path in paths:
        manifest = retest.build_manifest(
            contract, policy, q02_policy=path['q02_policy'],
            optional_context=path['optional_context'],
            delivered=tuple(path['delivered_stimuli'] or ()))
        exposures = retest.exposures_for(manifest)
        for step in path['steps']:
            for row in engine.project(step['decisions'], manifest=manifest,
                                      policy=policy, exposures=exposures,
                                      authorized=manifest['authorized_question_ids']):
                projected.append(row)
                states[row['state']] = states.get(row['state'], 0) + 1
                if row['state'] not in engine.STATES:
                    unknown += 1
    record('C', 'every decision maps into the eight-state vocabulary',
           unknown == 0 and len(engine.STATES) == 8,
           f'{unknown} unknown, {len(states)} of {len(engine.STATES)} states '
           f'occur in the trace')

    # -- D: additional rule -> routing decision object ---------------------
    # Expected broken, and the break is in the wiring rather than the engine: the
    # projection *can* apply a rule when a caller passes ``rules=``, but no module
    # under ``src/sitewise`` imports the engine at all, so nothing in the
    # application ever supplies one.
    rule_question = fixture[0]['question_id'] if fixture else None
    importers = _engine_importers()
    record('D', 'additional rule -> routing decision object',
           bool(importers),
           f'no application module imports routing_design_engine '
           f'(searched {_import_scope()}); the adopted rule governs '
           f'{rule_question}, and route() resolves that gate from the frozen '
           f'policy map without ever consulting the rules table')

    # -- E: routing decision -> respondent progression ---------------------
    # Expected broken, and structural rather than a missing check.
    params = list(inspect.signature(route).parameters)
    persistence = [p for p in params
                   if any(word in p.lower() for word in ('session', 'conn', 'db', 'repo'))]
    record('E', 'routing decision -> respondent progression',
           bool(persistence),
           f'route{tuple(params)} admits no persistence handle, so a rule cannot '
           f'reach the interpreter that decides what a respondent is shown')

    # -- F: routing decision -> EE-01 measurement --------------------------
    funnel = MeasurementCounts(I='UNKNOWN_NOT_ENUMERABLE', Q=10, S=8, A=6, V=4)
    shown_rule = all(row['shown'] == (row['state'] not in engine.NOT_SHOWN_STATES)
                     for row in projected)
    # ``answered`` is read from the prior decision, not inferred from the state.
    # The one invariant that must hold is that an answer cannot exist for a
    # question that was not shown: if it did, A could exceed S and the funnel's
    # own monotonicity contract would be violated downstream.
    answered_implies_shown = all(row['shown'] for row in projected if row['answered'])
    record('F', 'routing decision -> EE-01 measurement',
           shown_rule and answered_implies_shown and percent_of(1, 0) is None
           and percent_of(1, 3) == Decimal('33.3333')
           and funnel.V == 4 and funnel.A >= funnel.V,
           f'{len(projected)} projected rows; shown == (state not in NOT_SHOWN); '
           f'answered implies shown; percent_of(1,0)={percent_of(1, 0)} '
           f'percent_of(1,3)={percent_of(1, 3)}')
    record('F', 'the projection emits no funnel field of its own',
           not ({'I', 'Q', 'S', 'A', 'V'} & set(projected[0])),
           f'row keys={sorted(projected[0])}')

    # -- G and H: the report, in both states ------------------------------
    owner, fixtures = _fixtures_and_owner()
    client, engine_sa, app = _client(owner)
    try:
        empty = client.get(f'/api/v1/routing-design/assessments/'
                           f'{fixtures["TEST-ONLY-ARD-EMPTY"]["m2_id"]}/designs')
        populated = client.get(f'/api/v1/routing-design/assessments/'
                               f'{fixtures["TEST-ONLY-ARD-POP"]["m2_id"]}/designs')
    finally:
        engine_sa.dispose()
        app.dependency_overrides.clear()
    engine_db.dispose()

    empty_body = empty.json() if empty.status_code == 200 else {'counts': {}}
    record('G', 'EE-01 -> report, empty state',
           empty.status_code == 200 and empty_body['counts'].get('fixed_core') == 13
           and empty_body['counts'].get('additional') == 0,
           f'{empty.status_code} {empty_body.get("counts")}')

    pop_body = populated.json() if populated.status_code == 200 else {'counts': {},
                                                                      'designs': []}
    additional = [d for d in pop_body.get('designs') or []
                  if d['kind'] == 'ADDITIONAL']
    record('H', 'EE-01 -> report, populated state',
           populated.status_code == 200
           and pop_body['counts'].get('additional') == 2
           and pop_body['counts'].get('applied_additional') == 0
           and all(not d['applied'] for d in additional),
           f'{populated.status_code} {pop_body.get("counts")}')

    return _report()


def _import_scope() -> str:
    return 'src/sitewise/**/*.py'


def _engine_importers() -> list[str]:
    """Application modules that import the routing-design engine.

    Searched over the package rather than over a hand-written list of files: a
    list would go stale the moment someone adds a runtime module, and the claim
    being made is about the whole application, not about four files.
    """
    root = BACKEND / 'src' / 'sitewise'
    found: list[str] = []
    for path in root.rglob('*.py'):
        try:
            source = path.read_text(encoding='utf-8')
        except OSError:
            continue
        if 'routing_design_engine' in source:
            found.append(str(path.relative_to(root)))
    return found


def _fixtures_and_owner() -> tuple[str, dict[str, dict]]:
    import psycopg2

    from tests.project1 import _authoritative_db as auth
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT,
                            dbname=os.environ['M2_EXPECTED_DATABASE'],
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT user_id FROM public.users WHERE lower(email) = %s",
                    ('tabhello1612@gmail.com',))
        owner = str(cur.fetchone()[0])
        cur.execute("""
            SELECT a.property_id, l.m2_assessment_id
              FROM public.assessment a
              JOIN public.m2_assessment_links l
                ON l.marketplace_assessment_id = a.assessment_id
               AND l.revoked_at IS NULL
             WHERE a.property_id IN ('TEST-ONLY-ARD-EMPTY', 'TEST-ONLY-ARD-POP')
        """)
        fixtures = {row[0]: {'m2_id': str(row[1])} for row in cur.fetchall()}
    conn.close()
    return owner, fixtures


def _client(owner: str):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlmodel import Session

    from sitewise.db.session import get_db
    from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
    from sitewise.main import app
    from types import SimpleNamespace

    user = AuthenticatedUser(
        token=SimpleNamespace(claims={'aal': 'aal1', 'sub': owner}),
        profile=SimpleNamespace(user_id=uuid.UUID(owner), role='entrepreneur',
                                account_status='active',
                                email='tabhello1612@gmail.com'))

    engine_sa = create_engine(os.environ['DATABASE_URL'], future=True)

    def _session():
        with Session(engine_sa) as session:
            yield session

    app.dependency_overrides[require_entrepreneur] = lambda: user
    app.dependency_overrides[get_db] = _session
    return TestClient(app), engine_sa, app


def _report() -> int:
    width = max(len(r['link']) for r in rows)
    print(f'{"path":<6}{"link":<{width}}  verdict  evidence')
    for row in rows:
        expected_ok = row['path'] not in EXPECTED_BROKEN
        verdict = 'PASS' if row['ok'] else 'FAIL'
        note = '' if row['ok'] == expected_ok else '   <-- UNEXPECTED'
        print(f'{row["path"]:<6}{row["link"]:<{width}}  {verdict:<8} {row["evidence"]}{note}')

    broken = sorted({r['path'] for r in rows if not r['ok']})
    unexpected = [r for r in rows if r['ok'] != (r['path'] not in EXPECTED_BROKEN)]
    print()
    print(f'links verified {len(rows) - sum(1 for r in rows if not r["ok"])}'
          f' of {len(rows)}; broken at {", ".join(broken) or "none"}')
    if unexpected:
        print('UNEXPECTED VERDICTS:')
        for row in unexpected:
            print(f'  {row["path"]} {row["link"]}: {"PASS" if row["ok"] else "FAIL"}')
        return 1
    print('VERDICT: the chain is verified from source to report, and the '
          'routing-to-progression link is broken exactly where '
          'CP-ARD-38_PROGRESSION_FINDING.md says it is.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
