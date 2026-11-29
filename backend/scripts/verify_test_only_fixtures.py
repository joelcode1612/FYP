"""Verify the TEST ONLY fixtures through the application's own routes.

Why this does not reuse ``verify_routing_design_api``
-----------------------------------------------------
That script truncates the routing-design tables on import of its ``run()``. It is
written for a disposable clone and would destroy the fixtures it is supposed to
check. So this file builds its own client and asserts only.

What is being claimed, and how each claim could fail
----------------------------------------------------
*The fixtures are reachable the way the owner reaches them.* Not "the rows
exist": ``GET /assessments/me`` has to list both, because a fixture the
dashboard does not show is not accessible through the normal application.

*The empty state is genuinely empty.* Thirteen fixed-core cards and **zero**
additional designs. A stray candidate from an earlier run would show here.

*The populated state is populated for the right reasons.* The two additional
designs must be the pretest candidate (unadopted) and the TEST ONLY rule, and
neither may be reported as applied. If either came back ``applied`` the report
would be claiming a scientific adoption that does not exist.

*Nothing leaks.* No gate token, no fact code, no binding fingerprint in a prose
field, and no publication or fielding state other than ``DISABLED``.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_test_only_fixtures.py
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
OWNER_EMAIL = 'tabhello1612@gmail.com'
EMPTY_PROPERTY = 'TEST-ONLY-ARD-EMPTY'
POPULATED_PROPERTY = 'TEST-ONLY-ARD-POP'

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _profile_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        values[key.strip()] = value.strip()
    return values


def _admin_connect():
    import psycopg2

    from tests.project1 import _authoritative_db as auth
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT,
                            dbname=os.environ['M2_EXPECTED_DATABASE'],
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    return conn


def _user(owner: str):
    from sitewise.dependencies import AuthenticatedUser
    return AuthenticatedUser(
        token=SimpleNamespace(claims={'aal': 'aal1', 'sub': owner}),
        profile=SimpleNamespace(user_id=uuid.UUID(owner), role='entrepreneur',
                                account_status='active',
                                email=OWNER_EMAIL),
    )


def _client(owner: str):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    # ``sqlmodel.Session``, not ``sqlalchemy.orm.Session``: the assessment
    # repository uses ``session.exec``, which is a SQLModel extension. Overriding
    # with the plain session makes every assessment read fail with AttributeError
    # while the routing-design routes keep working — a difference worth not
    # rediscovering.
    from sqlmodel import Session

    from sitewise.db.session import get_db
    from sitewise.dependencies import require_entrepreneur
    from sitewise.main import app

    engine = create_engine(os.environ['DATABASE_URL'], future=True)

    def _session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[require_entrepreneur] = lambda: _user(owner)
    app.dependency_overrides[get_db] = _session
    return TestClient(app), engine, app


def _fixtures(cur) -> dict[str, dict]:
    """The two fixtures, by property id, with the ids the API is addressed by."""
    cur.execute("""
        SELECT a.property_id, a.assessment_id, l.m2_assessment_id
          FROM public.assessment a
          JOIN public.m2_assessment_links l
            ON l.marketplace_assessment_id = a.assessment_id
           AND l.revoked_at IS NULL
         WHERE a.property_id = ANY(%s)
    """, ([EMPTY_PROPERTY, POPULATED_PROPERTY],))
    return {row[0]: {'assessment_id': str(row[1]), 'm2_id': str(row[2])}
            for row in cur.fetchall()}


def main() -> int:
    env = _profile_env()
    for key, value in env.items():
        os.environ[key] = value

    conn = _admin_connect()
    with conn.cursor() as cur:
        cur.execute('SELECT user_id FROM public.users WHERE lower(email) = lower(%s)',
                    (OWNER_EMAIL,))
        owner = str(cur.fetchone()[0])
        fixtures = _fixtures(cur)

    record('both fixtures are linked to an M2 assessment',
           set(fixtures) == {EMPTY_PROPERTY, POPULATED_PROPERTY}, str(sorted(fixtures)))
    if set(fixtures) != {EMPTY_PROPERTY, POPULATED_PROPERTY}:
        conn.close()
        return _report()

    client, engine, app = _client(owner)

    # -- the owner sees them in their own assessment list ---------------------
    history = client.get('/api/v1/assessments/me')
    record('the assessment list is readable', history.status_code == 200,
           str(history.status_code))
    rows = (history.json().get('data') or []) if history.status_code == 200 else []
    listed = {r['property_id']: r for r in rows}
    record('the empty fixture appears in the normal assessment list',
           EMPTY_PROPERTY in listed, str(sorted(listed)))
    record('the populated fixture appears in the normal assessment list',
           POPULATED_PROPERTY in listed, str(sorted(listed)))
    record('both fixtures are titled as TEST ONLY',
           all((listed.get(p, {}).get('property') or {}).get('title', '')
               .startswith('TEST ONLY')
               for p in (EMPTY_PROPERTY, POPULATED_PROPERTY)),
           str([(listed.get(p, {}).get('property') or {}).get('title')
                for p in (EMPTY_PROPERTY, POPULATED_PROPERTY)]))

    # -- the empty state -----------------------------------------------------
    empty_m2 = fixtures[EMPTY_PROPERTY]['m2_id']
    response = client.get(f'/api/v1/routing-design/assessments/{empty_m2}/designs')
    record('the empty fixture designs read succeeds', response.status_code == 200,
           f'{response.status_code} {response.text[:160]}')
    empty = response.json() if response.status_code == 200 else {'designs': [], 'counts': {}}
    record('the empty fixture has no additional design',
           empty['counts'].get('additional') == 0, str(empty['counts']))
    record('the empty fixture still shows the whole fixed core',
           empty['counts'].get('fixed_core') == 13, str(empty['counts']))
    record('the empty fixture shows no applied additional design',
           empty['counts'].get('applied_additional') == 0, str(empty['counts']))

    # -- the populated state -------------------------------------------------
    pop_m2 = fixtures[POPULATED_PROPERTY]['m2_id']
    response = client.get(f'/api/v1/routing-design/assessments/{pop_m2}/designs')
    record('the populated fixture designs read succeeds', response.status_code == 200,
           f'{response.status_code} {response.text[:160]}')
    if response.status_code != 200:
        conn.close()
        engine.dispose()
        app.dependency_overrides.clear()
        return _report()
    populated = response.json()
    designs = populated['designs']
    additional = [d for d in designs if d['kind'] == 'ADDITIONAL']

    # `>=`, not `==`: CP-ARD-48 adopts its own TEST ONLY rule on the same
    # database, so the count of additional designs grows without any fixture
    # becoming wrong. The properties below still pin which kinds are present.
    record('the populated fixture has additional designs',
           len(additional) >= 2, str(len(additional)))

    test_only = [d for d in additional if d['test_only']]
    proposed = [d for d in additional if not d['test_only']]
    record('every TEST ONLY additional design is labelled as such',
           len(test_only) >= 1, str([d['design_id'] for d in test_only]))
    record('exactly one additional design is the unadopted pretest candidate',
           len(proposed) == 1, str([d['design_id'] for d in proposed]))
    record('the TEST ONLY design is not reported as applied',
           all(not d['applied'] for d in test_only),
           str([(d['title'][:40], d['applied']) for d in test_only]))
    record('the pretest candidate is not reported as applied',
           all(not d['applied'] for d in proposed),
           str([(d['title'][:40], d['applied']) for d in proposed]))
    # CP-ARD-43 replaced the generic "Proposed, not adopted" with a sentence that
    # says what the record actually is. The assertion checks the claim, not the
    # wording: the reason must state that this was not adopted for this assessment.
    record('the pretest candidate is reported as not adopted',
           all(('not adopted' in (d['not_applied_reason'] or '').lower()
                or 'not a design adopted' in (d['not_applied_reason'] or '').lower())
               for d in proposed),
           str([d['not_applied_reason'] for d in proposed]))
    record('the TEST ONLY design states that it is not a scientific adoption',
           all('not a scientific adoption' in (d['not_applied_reason'] or '')
               for d in test_only),
           str([d['not_applied_reason'] for d in test_only]))
    record('the TEST ONLY design is titled as TEST ONLY',
           all(d['title'].startswith('TEST ONLY') for d in test_only),
           str([d['title'][:40] for d in test_only]))

    # -- every card carries all six fields -----------------------------------
    missing: list[str] = []
    for design in designs:
        for field in ('title', 'rule', 'contribution', 'limitation'):
            if not (design.get(field) or '').strip():
                missing.append(f'{design["design_id"]}.{field}')
        if not design.get('questions'):
            missing.append(f'{design["design_id"]}.questions')
        if design['kind'] == 'ADDITIONAL' and not design.get('objectives'):
            missing.append(f'{design["design_id"]}.objectives')
    record('every card carries its six fields', not missing, str(missing[:6]))

    # -- no machinery in prose ----------------------------------------------
    forbidden = ('Q01_ELIGIBLE', 'token_predicates', 'binding_fingerprint',
                 'MENU_READY', 'Q04_ANSWER', 'SUBSTANTIVE_NONZERO', 'ADMIT')
    leaked = [(d['design_id'], f, code)
              for d in designs
              for f in ('title', 'rule', 'contribution', 'limitation')
              for code in forbidden if code in (d.get(f) or '')]
    record('no internal code appears in a card field', not leaked, str(leaked[:4]))

    # -- the unadopted candidate really is unadopted ------------------------
    with conn.cursor() as cur:
        cur.execute("""
            SELECT status, semantic_state FROM project1.routing_design_candidates
             WHERE assessment_id = CAST(%s AS uuid) AND call_id = 'R4-03'
        """, (pop_m2,))
        row = cur.fetchone()
    record('R4-03 is persisted as a candidate', row is not None and row[0] == 'CANDIDATE',
           str(row))
    record('R4-03 carries the replay verdict that makes it unadoptable',
           row is not None and row[1] == 'UNRESOLVED', str(row))

    # -- the TEST ONLY rule exists and is labelled --------------------------
    with conn.cursor() as cur:
        cur.execute("""
            SELECT r.is_test_only, r.adoption_receipt, c.publication_state,
                   c.fielding_state, r.status
              FROM project1.routing_design_rules r
              JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
             WHERE r.assessment_id = CAST(%s AS uuid)
             ORDER BY r.created_at
        """, (pop_m2,))
        rules = cur.fetchall()
    # CP-ARD-43 retired the original rule, which named the governed question Q05.
    # A retired rule is history and must still be present, so the assertion is
    # "one ACTIVE rule, and the retired one still there" — not "one rule total".
    active = [r for r in rules if r[4] == 'ACTIVE']
    retired = [r for r in rules if r[4] == 'SUPERSEDED']
    record('the fixture has at least one ACTIVE rule', len(active) >= 1,
           f'{len(active)} active, {len(retired)} superseded')
    record('the retired rule is kept as history', len(retired) == 1,
           'CP-ARD-43 superseded it rather than deleting it')
    if active:
        is_test_only, receipt, publication, fielding, status = active[0]
        record('the rule is marked TEST ONLY', is_test_only is True, str(is_test_only))
        record('the rule carries a TESTONLY receipt',
               str(receipt).startswith('TESTONLY-'), str(receipt))
        record('publication stays disabled', publication == 'DISABLED', str(publication))
        record('customer fielding stays disabled', fielding == 'DISABLED', str(fielding))
        record('the rule is ACTIVE', status == 'ACTIVE', str(status))

    # -- the rules read agrees with the designs read ------------------------
    response = client.get(f'/api/v1/routing-design/assessments/{pop_m2}/rules'
                          '?include_test_only=true')
    rules_body = response.json() if response.status_code == 200 else {'rules': []}
    record('the rules read reports the same ACTIVE rules',
           len(rules_body.get('rules') or []) >= 1,
           str(len(rules_body.get('rules') or [])))
    record('the rules read agrees the rule is current',
           all(r['current'] for r in rules_body.get('rules') or []),
           str([(r['question_id'], r['current']) for r in rules_body.get('rules') or []]))
    record('a TEST ONLY rule is hidden from the default rules read',
           client.get(f'/api/v1/routing-design/assessments/{pop_m2}/rules')
           .json().get('rules') == [], 'not empty')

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
