"""Exercise the routing-design API against a real database, over HTTP.

Why a script and not a unit test
--------------------------------
Every claim in CP-ARD-34 is a claim about a *request*: that an unauthorised caller
cannot see a candidate, that a stale revision is refused, that the binding comes
from the server and not the body. A test that called the handler function directly
would prove the function and skip the thing being claimed — the wiring, the
dependency, the request model and the status code.

What it needs
-------------
A disposable clone with the routing-design migration applied, named on the command
line. It seeds two owners, two assessments, a business context and a handful of
candidates, drives the app through ``TestClient``, and drops nothing: the caller
created the clone and the caller drops it.

    backend/.venv/Scripts/python.exe backend/scripts/verify_routing_design_api.py \
        project1_pg18_test_rdapi
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

CLONE = sys.argv[1] if len(sys.argv) > 1 else 'project1_pg18_test_rdapi'
PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'


def _profile_env() -> dict[str, str]:
    """The pg18 profile's environment, retargeted at the clone.

    Reading the profile rather than hardcoding credentials is deliberate: the
    script then proves the API works with the same principals the application
    runs under, instead of with a privileged superuser that could bypass a grant
    the real deployment depends on.
    """
    values: dict[str, str] = {}
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        values[key.strip()] = value.strip()

    for key in ('DATABASE_URL', 'M2_DATABASE_URL'):
        raw = values[key]
        head, _, _tail = raw.rpartition('/')
        values[key] = f'{head}/{CLONE}'
    values['M2_EXPECTED_DATABASE'] = CLONE
    return values


ENV = _profile_env()
for _key, _value in ENV.items():
    os.environ[_key] = _value

import psycopg2  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _dsn() -> str:
    return ENV['DATABASE_URL']


def _admin_connect():
    """Seed and mutate with a privileged login, never with the runtime role.

    The runtime roles are least-privilege on purpose: ``sitewise_e2e`` cannot
    read ``m2_instrument_versions`` and should not. Test setup is not application
    behaviour, so it uses the owner login — and the API under test still runs as
    the profile's restricted roles, which is the part that matters.
    """
    from tests.project1 import _authoritative_db as auth
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT, dbname=CLONE,
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    return conn


def _connect():
    url = ENV['DATABASE_URL']
    # postgresql+psycopg2://user:pass@host:port/db
    rest = url.split('://', 1)[1]
    credentials, _, hostpart = rest.rpartition('@')
    user, _, password = credentials.partition(':')
    hostport, _, dbname = hostpart.partition('/')
    host, _, port = hostport.partition(':')
    conn = psycopg2.connect(host=host, port=int(port or 5432), dbname=dbname,
                            user=user, password=password)
    conn.autocommit = True
    return conn


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------

OWNER_A = str(uuid.uuid4())
OWNER_B = str(uuid.uuid4())
ASSESSMENT_A = str(uuid.uuid4())
ASSESSMENT_B = str(uuid.uuid4())
CONTEXT_A = str(uuid.uuid4())
INSTRUMENT = None


def seed() -> dict:
    conn = _admin_connect()
    with conn.cursor() as cur:
        # Start from empty. A previous partial run leaves candidates behind, and
        # the uniqueness constraint on (call_id, candidate_id) would then report a
        # duplicate rather than the behaviour under test. Truncation is safe
        # because the clone is created for this script and dropped afterwards.
        cur.execute('TRUNCATE project1.routing_design_events, '
                    'project1.routing_design_rules, '
                    'project1.routing_design_candidates CASCADE')
        cur.execute('SELECT id FROM public.m2_instrument_versions ORDER BY id LIMIT 1')
        instrument = cur.fetchone()[0]

        for owner, email in ((OWNER_A, 'rd-owner-a@example.invalid'),
                             (OWNER_B, 'rd-owner-b@example.invalid')):
            cur.execute("""
                INSERT INTO public.users
                    (user_id, email, role, account_status, email_verified,
                     created_at, updated_at)
                VALUES (%s, %s, 'entrepreneur', 'active', true, now(), now())
            """, (owner, email))

        for assessment, owner in ((ASSESSMENT_A, OWNER_A), (ASSESSMENT_B, OWNER_B)):
            cur.execute("""
                INSERT INTO public.m2_assessments
                    (id, owner_user_id, instrument_id, revision, confirmed_revision)
                VALUES (%s, %s, %s, 7, 7)
            """, (assessment, owner, instrument))

        confirmation = str(uuid.uuid4())
        snapshot = 'a' * 64

        # The BCB points at a confirmation snapshot, which in turn must point at
        # the assessment and its owner. Both rows are seeded because the BCB's own
        # foreign key requires it: a context with no confirmed revision behind it
        # is not a context the application can produce.
        cur.execute("""
            INSERT INTO public.m2_confirmation_snapshots
                (id, assessment_id, assessment_revision, actor_user_id,
                 snapshot_json, snapshot_digest, acknowledged_issue_ids)
            VALUES (%s, %s, 7, %s, '{}'::json, %s, '[]'::json)
        """, (confirmation, ASSESSMENT_A, OWNER_A, snapshot))

        # The BCB packet is self-verifying: the row's CHECK constraints require the
        # canonical body to hash to packet_hash, the packet to agree with every
        # denormalised column, and permissions to grant nothing downstream. A
        # fixture that dodged those constraints would prove the API works against
        # a context the application could never actually produce.
        packet = {
            'identity': {'assessment_id': ASSESSMENT_A, 'owner_id': OWNER_A,
                         'tenant_id': 'tenant-1'},
            'confirmation': {'id': confirmation, 'revision': 7,
                             'digest': snapshot},
            'schema_version': 'bcb/1',
            'context_version': 'bcb-build/1',
            'concept': {'version': 'concept-1'},
            'access': {'scope': {'purpose': 'RESEARCH'}},
            'permissions': {'qg_execution': False, 'qj_execution': False,
                            'report_release': False, 'report_admission': False},
        }
        canonical = json.dumps(packet, sort_keys=True, separators=(',', ':'))
        packet_hash = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
        packet['packet_hash'] = packet_hash

        cur.execute("""
            INSERT INTO public.m2_business_contexts
                (context_id, assessment_id, owner_user_id, confirmation_id,
                 assessment_revision, schema_version, builder_version, purpose,
                 tenant_id, concept_version, snapshot_digest, packet_hash,
                 canonical_body, packet_json, lifecycle_status, created_at)
            VALUES (%s, %s, %s, %s, 7, 'bcb/1', 'bcb-build/1', 'RESEARCH',
                    'tenant-1', 'concept-1', %s, %s, %s, %s::jsonb,
                    'PERSISTED', now())
        """, (CONTEXT_A, ASSESSMENT_A, OWNER_A, confirmation, snapshot,
              packet_hash, canonical, json.dumps(packet, sort_keys=True)))
    conn.close()
    return {'instrument': instrument}


#: The seeded designs route additional questions, not governed ones. CP-ARD-43
#: made an additional rule on a governed fixed-core question impossible, so a
#: fixture that routed Q05 would now be refused — correctly. These six identities
#: are the round-4 pretest questions, which have construct readings in
#: routing_design_semantics, so a semantic verdict is still meaningful.
SEEDED_QUESTIONS = ('TESTQ-A1-1', 'TESTQ-A1-2', 'TESTQ-A2-1',
                    'TESTQ-A3-1', 'TESTQ-A3-2', 'TESTQ-A4-1')
SEEDED_VERSION = 'TESTONLY-SEED/1'


def _evidence(call_id: str, candidate_id: str, question: str, *, assessment: str,
              owner_revision: int = 7, semantic: str = 'VALID',
              effects_question: str | None = None) -> dict:
    effects_question = effects_question or question
    return {
        'call_id': call_id,
        'configuration_id': 'B-A4',
        'contract_version': 'p1-routing-design/1.2',
        'prompt_version': 'AR-LT-PROMPT-3',
        'prompt_fingerprint': 'f' * 64,
        'context_digest': 'b' * 64,
        'request_sha256': 'c' * 64,
        'answer_origin': 'CLOUD_PROVIDER',
        'assessment_id': assessment,
        'assessment_revision': owner_revision,
        'business_context_id': None,
        'objective_id': 'OBJ-1',
        'question_id': question,
        # An additional question has no governed catalogue version, so the
        # candidate records its own. Without it the binding is unresolved and
        # adoption is refused before it reaches the rule.
        'question_version': SEEDED_VERSION,
        'parsed_response': {'proposals': [{
            'candidate_id': candidate_id,
            'design_title': f'Ask {question} only of respondents who visited',
            'research_contribution': 'c', 'research_limitation': 'l',
            'cause_conditions': [{'fact': 'Q02_VISIBLE', 'operator': 'IS_TRUE',
                                  'values': []}],
            'logical_operator': 'ALL',
            'routing_effects': [{'question_id': effects_question,
                                 'effect': 'ADMIT'}],
            'measurement_implications': 'm', 'scientific_uncertainties': 'u',
        }]},
        'structural_validation': [{'candidate_id': candidate_id,
                                   'outcome': 'ACCEPTED',
                                   'semantics': {'semantic_state': semantic}}],
        'reference_comparison': [],
    }


def seed_candidates() -> dict[str, str]:
    """Candidates for assessment A, plus one for assessment B.

    Written through the store, so the rows the API reads are the rows the harness
    writes — not hand-inserted rows shaped to whatever the route happens to want.
    """
    from sitewise.project1 import routing_design_store as store

    engine = create_engine(_dsn(), future=True)
    ids: dict[str, str] = {}
    try:
        with Session(engine) as session:
            for key, (call, cand, question) in {
                'main': ('RDAPI-01', 'RDAPI-CAND-A11', SEEDED_QUESTIONS[0]),
                'second': ('RDAPI-02', 'RDAPI-CAND-A12', SEEDED_QUESTIONS[1]),
                'reject': ('RDAPI-03', 'RDAPI-CAND-A21', SEEDED_QUESTIONS[2]),
                'unresolved': ('RDAPI-04', 'RDAPI-CAND-A31', SEEDED_QUESTIONS[3]),
                'testonly': ('RDAPI-05', 'RDAPI-CAND-A32', SEEDED_QUESTIONS[4]),
                'other': ('RDAPI-06', 'RDAPI-CAND-A41', SEEDED_QUESTIONS[5]),
            }.items():
                assessment = ASSESSMENT_B if key == 'other' else ASSESSMENT_A
                semantic = 'UNRESOLVED' if key == 'unresolved' else 'VALID'
                ids[key] = store.record_admitted(
                    session,
                    _evidence(call, cand, question, assessment=assessment,
                              semantic=semantic),
                )[0]
            session.commit()
    finally:
        engine.dispose()
    return ids


# ---------------------------------------------------------------------------
# The app under test
# ---------------------------------------------------------------------------

def _user(owner: str):
    from sitewise.dependencies import AuthenticatedUser
    return AuthenticatedUser(
        token=SimpleNamespace(claims={'aal': 'aal1', 'sub': owner}),
        profile=SimpleNamespace(user_id=uuid.UUID(owner), role='entrepreneur',
                                account_status='active',
                                email=f'{owner[:8]}@example.invalid'),
    )


def build_client(owner: str):
    from fastapi.testclient import TestClient

    from sitewise.db.session import get_db
    from sitewise.dependencies import require_entrepreneur
    from sitewise.main import app

    engine = create_engine(_dsn(), future=True)

    def _session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[require_entrepreneur] = lambda: _user(owner)
    app.dependency_overrides[get_db] = _session
    return TestClient(app), engine, app


def run() -> None:
    seed()
    ids = seed_candidates()

    # -- unauthenticated -----------------------------------------------------
    from fastapi.testclient import TestClient
    from sitewise.main import app as raw_app

    anonymous = TestClient(raw_app)
    response = anonymous.get(f'/api/v1/routing-design/assessments/{ASSESSMENT_A}/candidates')
    record('an unauthenticated request is refused',
           response.status_code in (401, 403), str(response.status_code))

    client, engine, app = build_client(OWNER_A)
    base = f'/api/v1/routing-design/assessments/{ASSESSMENT_A}'

    # -- reads ---------------------------------------------------------------
    response = client.get(f'{base}/candidates')
    body = response.json()
    record('the owner can list their own candidates',
           response.status_code == 200 and len(body['candidates']) == 5,
           f"{response.status_code} {len(body.get('candidates') or [])}")
    record('the list reports adoption is not automatic',
           body.get('adoption_is_automatic') is False)

    response = client.get(f'{base}/candidates/{ids["main"]}')
    detail = response.json()
    record('candidate detail is readable',
           response.status_code == 200 and detail['status'] == 'CANDIDATE',
           str(response.status_code))
    record('detail does not reproduce the raw provider response',
           'parsed_response' not in detail and 'payload' not in detail)

    # -- isolation -----------------------------------------------------------
    response = client.get(f'/api/v1/routing-design/assessments/{ASSESSMENT_B}/candidates')
    record("another owner's assessment is not found",
           response.status_code == 404, str(response.status_code))

    response = client.get(f'{base}/candidates/{ids["other"]}')
    record('a candidate belonging to another assessment is not found',
           response.status_code == 404, str(response.status_code))

    response = client.get(f'{base}/candidates/{uuid.uuid4()}')
    record('an unknown candidate is not found',
           response.status_code == 404, str(response.status_code))

    # -- refusals before review ---------------------------------------------
    response = client.post(f'{base}/candidates/{ids["main"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0001'})
    record('adoption before review is refused',
           response.status_code == 409
           and response.json()['detail']['code'] == 'RD_CANDIDATE_ILLEGAL_TRANSITION',
           str(response.json()))

    response = client.post(f'{base}/candidates/{ids["main"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0001',
                                 'status': 'ADOPTED'})
    record('a body that names a status is rejected',
           response.status_code == 422, str(response.status_code))

    # -- review --------------------------------------------------------------
    response = client.post(f'{base}/candidates/{ids["main"]}/review',
                           json={'receipt': 'REVIEW-0001'})
    record('a candidate is reviewed',
           response.status_code == 200
           and response.json()['status'] == 'UNDER_REVIEW',
           str(response.json()))

    # -- stale revision ------------------------------------------------------
    response = client.post(f'{base}/candidates/{ids["main"]}/adopt',
                           json={'expected_revision': 6, 'receipt': 'ADOPTION-0002'})
    record('a stale expected revision is refused',
           response.status_code == 409
           and response.json()['detail']['code'] == 'RD_REVISION_STALE',
           str(response.json()))

    # -- adoption ------------------------------------------------------------
    response = client.post(f'{base}/candidates/{ids["main"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0003'})
    adopted = response.json()
    record('a reviewed candidate is adopted',
           response.status_code == 200 and 'rule_id' in adopted,
           str(response.json()))
    binding = adopted.get('binding') or {}
    record('the binding is derived: context from the database',
           binding.get('business_context_id') == CONTEXT_A,
           str(binding.get('business_context_id')))
    record('the binding is derived: revision from the assessment',
           binding.get('assessment_revision') == 7, str(binding.get('assessment_revision')))
    # The seeded design routes an additional question, so the version comes from
    # the candidate rather than the catalogue. That is the resolver's documented
    # second source, and this asserts the fallback rather than the primary path.
    record('the binding is derived: question version from the candidate record',
           binding.get('question_version') == SEEDED_VERSION,
           str(binding.get('question_version')))
    record('the binding is derived: question from the routing effect',
           binding.get('question_id') == SEEDED_QUESTIONS[0],
           str(binding.get('question_id')))

    response = client.post(f'{base}/candidates/{ids["main"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0004'})
    record('a duplicate adoption is refused',
           response.status_code == 409, str(response.status_code))

    # -- rules and currentness ----------------------------------------------
    response = client.get(f'{base}/rules')
    rules = response.json()
    record('the adopted rule is listed as current',
           response.status_code == 200 and len(rules['rules']) == 1
           and rules['rules'][0]['current'] is True,
           str(rules.get('rules')))
    record('the rule is not marked test-only',
           rules['rules'][0]['is_test_only'] is False)
    record('has_adopted_rule is true once a real rule exists',
           rules['has_adopted_rule'] is True)

    # -- semantic refusal ----------------------------------------------------
    response = client.post(f'{base}/candidates/{ids["unresolved"]}/review',
                           json={'receipt': 'REVIEW-0002'})
    response = client.post(f'{base}/candidates/{ids["unresolved"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0005'})
    record('an unresolved candidate cannot be adopted through the API',
           response.status_code == 409
           and response.json()['detail']['code'] == 'RD_SEMANTICS_UNRESOLVED_NOT_ADOPTABLE',
           str(response.json()))

    # -- reject --------------------------------------------------------------
    response = client.post(f'{base}/candidates/{ids["reject"]}/reject',
                           json={'receipt': 'REJECT-0001'})
    record('a candidate is rejected',
           response.status_code == 200 and response.json()['status'] == 'REJECTED',
           str(response.json()))
    response = client.post(f'{base}/candidates/{ids["reject"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0006'})
    record('a rejected candidate cannot be adopted',
           response.status_code == 409, str(response.status_code))

    # -- TEST ONLY -----------------------------------------------------------
    response = client.post(f'{base}/candidates/{ids["testonly"]}/review',
                           json={'receipt': 'REVIEW-0003'})
    response = client.post(f'{base}/candidates/{ids["testonly"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'ADOPTION-0007',
                                 'test_only': True})
    record('a TEST ONLY adoption without the marker is refused',
           response.status_code == 409
           and response.json()['detail']['code'] == 'RD_TEST_ONLY_RECEIPT_REQUIRED',
           str(response.json()))

    response = client.post(f'{base}/candidates/{ids["testonly"]}/adopt',
                           json={'expected_revision': 7, 'receipt': 'TESTONLY-0001',
                                 'test_only': True})
    record('a labelled TEST ONLY rule is adopted',
           response.status_code == 200, str(response.json()))

    response = client.get(f'{base}/rules')
    production = response.json()
    record('a TEST ONLY rule is invisible to the default rules read',
           [r['question_id'] for r in production['rules']] == [SEEDED_QUESTIONS[0]],
           str([r['question_id'] for r in production['rules']]))

    response = client.get(f'{base}/rules?include_test_only=true')
    everything = response.json()
    record('a TEST ONLY rule is labelled when it is requested',
           len(everything['rules']) == 2
           and any(r['is_test_only'] for r in everything['rules']),
           str([(r['question_id'], r['is_test_only']) for r in everything['rules']]))

    # Move the assessment forward; the rule must stop being current.
    conn = _admin_connect()
    with conn.cursor() as cur:
        cur.execute('UPDATE public.m2_assessments SET revision = 8, confirmed_revision = 8 '
                    'WHERE id = %s', (ASSESSMENT_A,))
    conn.close()

    response = client.get(f'{base}/rules')
    record('a rule goes stale when the assessment revision moves',
           response.json()['rules'][0]['current'] is False,
           str(response.json()['rules'][0]['current']))

    engine.dispose()
    app.dependency_overrides.clear()

    # -- reporting -----------------------------------------------------------
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail and not ok else ''))
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(run())
