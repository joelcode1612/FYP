"""Capture the real routing-design payloads the report card consumes.

Why this exists
---------------
CP-ARD-36 requires the six figures on the adaptive-routing card to be *sourced
from the persisted backend via API*. Inspecting the Dart source proves the card
has code; it does not prove that the figures it derives agree with what the
server actually sends. The gap between those two is exactly where a card can
show "1 rule in force" while the server said `current: false`.

So this script drives the real API over HTTP (through ``TestClient``, with the
same dependency overrides the CP-ARD-34 verification uses), records the exact
JSON bodies, and writes them where the Dart test can read them. The Dart test
then asserts the mapping against *recorded server output*, not against a
hand-written fixture that could encode the same misunderstanding as the card.

Three states are captured, because they are the three the card must tell apart:

    populated   a rule is in force and one is TEST ONLY
    stale       the assessment moved on; nothing is in force any more
    empty       an assessment with no design recorded at all

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/capture_routing_design_payloads.py \
        project1_pg18_test_rdapi
"""
from __future__ import annotations

import importlib.util
import json
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

#: Where the Dart test reads the recorded bodies from.
OUT = BACKEND.parent / 'fyp_jaspr_web' / 'test' / 'fixtures' / 'routing_design'

CLONE = sys.argv[1] if len(sys.argv) > 1 else 'project1_pg18_test_rdapi'
# The verification module reads the clone from argv[1] at import time, so argv
# must already name the clone before it is loaded.
sys.argv = [sys.argv[0], CLONE]


def _load_verification():
    """Import the CP-ARD-34 script as a module rather than copying its setup.

    Copying the seeding would let the two drift: a fixture built by a second,
    slightly different seeder would not be the data the API was verified
    against, and the capture would then prove nothing about that verification.
    """
    path = BACKEND / 'scripts' / 'verify_routing_design_api.py'
    spec = importlib.util.spec_from_file_location('verify_routing_design_api', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    v = _load_verification()

    # Re-run the CP-ARD-34 checks first. If they no longer pass, the payloads
    # below would be describing a broken API and must not be captured as
    # evidence of a working one.
    if v.run() != 0:
        print('CP-ARD-34 verification failed; refusing to capture payloads')
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    client, engine, app = v.build_client(v.OWNER_A)
    base = f'/api/v1/routing-design/assessments/{v.ASSESSMENT_A}'

    def capture(label: str) -> dict:
        candidates = client.get(f'{base}/candidates')
        rules = client.get(f'{base}/rules', params={'include_test_only': 'true'})
        rules_default = client.get(f'{base}/rules')
        designs = client.get(f'{base}/designs')
        for name, response in (('candidates', candidates), ('rules', rules),
                               ('rules_default', rules_default),
                               ('designs', designs)):
            if response.status_code != 200:
                raise SystemExit(f'{label}: {name} returned {response.status_code} '
                                 f'{response.text[:200]}')
        return {
            'label': label,
            'candidates': candidates.json(),
            'rules': rules.json(),
            'rules_default': rules_default.json(),
            'designs': designs.json(),
        }

    conn = v._admin_connect()

    # -- populated: revision 7, where the rules were adopted -------------------
    with conn.cursor() as cur:
        cur.execute('UPDATE public.m2_assessments SET revision = 7, '
                    'confirmed_revision = 7 WHERE id = %s', (v.ASSESSMENT_A,))
    populated = capture('populated')
    in_force = [r for r in populated['rules']['rules']
                if not r['is_test_only'] and r['current']]
    test_only = [r for r in populated['rules']['rules'] if r['is_test_only']]
    if not in_force or not test_only:
        raise SystemExit('populated capture did not produce both a current rule '
                         f'and a TEST ONLY rule: {populated["rules"]["rules"]}')

    # -- stale: the assessment moved to revision 8 ----------------------------
    with conn.cursor() as cur:
        cur.execute('UPDATE public.m2_assessments SET revision = 8, '
                    'confirmed_revision = 8 WHERE id = %s', (v.ASSESSMENT_A,))
    stale = capture('stale')
    if any(r['current'] for r in stale['rules']['rules']):
        raise SystemExit('stale capture still reports a current rule')

    # -- empty: an assessment of the same owner with no design recorded -------
    #
    # ASSESSMENT_B belongs to the *other* owner, so reading it here is refused
    # with RD_ASSESSMENT_NOT_FOUND. That refusal is the correct behaviour and is
    # already asserted in CP-ARD-34; it is not an empty state. An empty state
    # needs an assessment the caller may actually read, so this one is created
    # for the purpose.
    empty_assessment = str(uuid.uuid4())
    with conn.cursor() as cur:
        cur.execute('SELECT id FROM public.m2_instrument_versions '
                    'ORDER BY id LIMIT 1')
        instrument = cur.fetchone()[0]
        cur.execute("""
            INSERT INTO public.m2_assessments
                (id, owner_user_id, instrument_id, revision, confirmed_revision)
            VALUES (%s, %s, %s, 1, 1)
        """, (empty_assessment, v.OWNER_A, instrument))
    empty_base = f'/api/v1/routing-design/assessments/{empty_assessment}'
    empty = {
        'label': 'empty',
        'candidates': client.get(f'{empty_base}/candidates').json(),
        'rules': client.get(f'{empty_base}/rules',
                            params={'include_test_only': 'true'}).json(),
        'rules_default': client.get(f'{empty_base}/rules').json(),
        'designs': client.get(f'{empty_base}/designs').json(),
    }
    if 'rules' not in empty['rules'] or 'candidates' not in empty['candidates']:
        raise SystemExit(f'empty capture was refused, not empty: {empty}')
    if empty['rules']['rules'] or empty['candidates'].get('candidates'):
        raise SystemExit('empty capture is not empty')

    conn.close()
    engine.dispose()
    app.dependency_overrides.clear()

    for payload in (populated, stale, empty):
        path = OUT / f'{payload["label"]}.json'
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n',
                        encoding='utf-8')
        counts = payload['candidates'].get('counts', {})
        current = sum(1 for r in payload['rules']['rules'] if r['current'])
        print(f'{payload["label"]:<10} candidates={counts} '
              f'rules={len(payload["rules"]["rules"])} current={current} '
              f'default_rules={len(payload["rules_default"]["rules"])}')

    print(f'\nwrote {len(list(OUT.glob("*.json")))} payload files to {OUT}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
