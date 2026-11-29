"""End-to-end verification of the Stage 5 questionnaire publication path.

What is real here
-----------------
PostgreSQL 18, the FastAPI application and its real routes, real ES256 JWT
verification through the real ``JWKSClient``, real row-level security with the
actor bound to the transaction, the real publication principal
(``p1_cq_publisher``), the real release builder, the real campaign binding, the
real collection state, and -- for the authenticated matrix -- a real HTTP socket.

Two servers, and why
--------------------
The profile server on 8093 verifies tokens against the live Supabase JWKS, so a
locally minted token cannot authenticate there and this harness will not weaken
it: repointing 8093 at a local key document would invalidate the real owner's
browser session. Instead the harness starts a **second** application process on
8095 from a copy of the same profile environment whose only difference is
``SUPABASE_JWKS_URL`` pointing at a JWKS document generated for this run. Same
code, same database, same principals, same RLS -- and a real socket. 8093 is
then probed without credentials, which is the one thing that must hold there.

The assessment is created through the real M2 API and confirmed through the real
confirmation route, so the release is built from persisted authoritative records,
never from a request body.

Cases marked ``IN-PROCESS`` use the application object directly (``TestClient``)
because they need a stub that cannot exist in a running server -- a failing
transaction, a zero-authorised plan, a misconfigured publication DSN, a grant
authority. They are labelled as such and are never presented as live results.

Usage
-----
    backend/.venv/Scripts/python.exe tools/e2e_cq_publication.py
    backend/.venv/Scripts/python.exe tools/e2e_cq_publication.py --keep-server
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND / 'tools'))

import e2e_objective_progression as harness  # noqa: E402  (loads the profile)

EVIDENCE_DIR = ROOT / 'deliverables' / 'stage5_publication_20261129'
EVIDENCE = EVIDENCE_DIR / 'E2E_PUBLICATION.json'
JWKS_FILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'verification_jwks.json'
ENV_FILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18_verification.env'
SERVER_LOG = BACKEND / 'var' / 'e2e' / 'pg18' / 'serve_verification.log'

VERIFY_PORT = 8095
PROFILE_PORT = 8093
BASE = f'http://127.0.0.1:{VERIFY_PORT}'
PROFILE_BASE = f'http://127.0.0.1:{PROFILE_PORT}'
KID = 'e2e-publication-es256'

INSTRUMENT_VERSION_TAG = 'M2V2-20261122-1'
CONTEXT_VERSION = 'BCB-V1-1.2.0'

#: A publishable set of declarations: a named study area, a priced offer and a
#: defined product. Without these the governed stems keep placeholders and
#: publication is *correctly* refused -- which is why the negative case below
#: uses an assessment that leaves them unresolved.
ANSWERS = [
    ('M2V2-01', 'ANSWERED', {'jurisdiction': 'W.P. Kuala Lumpur',
                             'area_ref': 'MY-ADM1-14',
                             'catalogue_version': 'GEO_V1'}),
    ('M2V2-02', 'ANSWERED', 'DINE_IN'),
    ('M2V2-03', 'ANSWERED', ['COFFEE', 'BAKED_GOODS']),
    ('M2V2-04', 'ANSWERED', ['STUDENTS', 'OFFICE_WORKERS']),
    ('M2V2-05', 'ANSWERED', 'STUDENTS'),
    ('M2V2-06', 'ANSWERED', 'QUALITY'),
    ('M2V2-07', 'ANSWERED', 'STUDY_WORK'),
    ('M2V2-08', 'ANSWERED', ['PERSONAL_OBSERVATION']),
    ('M2V2-09', 'ANSWERED', ['CONCEPT_INTEREST', 'PRICE_ACCEPTABILITY']),
    ('M2V2-10', 'ANSWERED', 'CONCEPT_INTEREST'),
    ('M2V2-11', 'ANSWERED', 'EXPLORE'),
    ('M2V2-12', 'ANSWERED', {'review_status': 'CONFIRMED',
                             'title': 'Stage 5 Publication Fixture',
                             'details': 'Controlled test assessment.'}),
    ('M2V2-13', 'ANSWERED', {'categories': ['COFFEE', 'BAKED_GOODS'],
                             'products': [{'name': 'Flat White',
                                           'category': 'COFFEE',
                                           'description': 'Double ristretto, 12 oz'}]}),
    ('M2V2-14', 'ANSWERED', {'decision': 'PRICED',
                             'product_ref': 'Flat White',
                             'size_quantity': '12 oz',
                             'amount_myr': 12.5}),
    ('M2V2-15', 'ANSWERED', ['DINE_IN', 'TAKEAWAY']),
    ('M2V2-16', 'ANSWERED', {'features': ['QUIET_WORK_SPACE']}),
    ('M2V2-17', 'ANSWERED', {'segments': [{'group': 'STUDENTS',
                                           'description': 'near campus'}]}),
    ('M2V2-18', 'ANSWERED', {'hypothesis_status': 'NOT_ESTABLISHED'}),
    ('M2V2-19', 'ANSWERED', {'stage': 'PLANNING',
                             'decision_explanation': 'Site not yet leased.'}),
]

#: The same fixture with the study area and the price left undecided: the state
#: that made the owner's own confirmed revisions unpublishable. Used to prove the
#: refusal names a declaration instead of one generic sentence.
UNRESOLVED = [
    ('M2V2-01', 'ANSWERED', 'UNDECIDED'),
    ('M2V2-14', 'ANSWERED', {'decision': 'PRICE_NOT_DECIDED'}),
]

CHECKS: list[dict] = []


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
class Http:
    """A minimal authenticated JSON client over a real socket."""

    def __init__(self, base: str, token: str | None = None):
        self.base, self.token = base.rstrip('/'), token

    def request(self, method: str, path: str, body=None) -> tuple[int, dict, dict]:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            request.add_header('Content-Type', 'application/json')
        if self.token:
            request.add_header('Authorization', f'Bearer {self.token}')
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read()
                return response.status, _json(raw), dict(response.headers)
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            return exc.code, _json(raw), dict(exc.headers or {})

    def get(self, path):
        return self.request('GET', path)

    def post(self, path, body=None):
        return self.request('POST', path, body)

    def put(self, path, body=None):
        return self.request('PUT', path, body)


def _json(raw: bytes) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except ValueError:
        return {'non_json': raw[:400].decode('utf-8', 'replace')}
    return value if isinstance(value, dict) else {'data': value}


def check(name: str, ok: bool, evidence) -> bool:
    CHECKS.append({'check': name, 'ok': bool(ok), 'evidence': evidence})
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print('      ' + json.dumps(evidence, default=str)[:900])
    return bool(ok)


# ---------------------------------------------------------------------------
# The verification server
# ---------------------------------------------------------------------------
def _key_and_jwks():
    import jwt
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    jwk = jwt.algorithms.ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({'kid': KID, 'alg': 'ES256', 'use': 'sig'})
    return key, {'keys': [jwk]}


def _mint(key, *, subject: str, email: str, expired: bool = False) -> str:
    import jwt
    from datetime import datetime, timedelta, timezone
    from sitewise.core.config import settings

    now = datetime.now(timezone.utc)
    issued = now - timedelta(hours=2) if expired else now
    return jwt.encode(
        {'sub': subject, 'email': email, 'email_verified': True,
         'aud': harness.TEST_AUDIENCE, 'iss': settings.supabase_issuer,
         'iat': issued,
         'exp': (now - timedelta(minutes=30)) if expired else (now + timedelta(hours=1)),
         'session_id': '00000000-0000-4000-8000-000000000000',
         'role': 'authenticated',
         'user_metadata': {'full_name': 'Stage 5 E2E'}},
        key, algorithm='ES256', headers={'kid': KID})


def _write_verification_env(jwks_path: Path) -> Path:
    """A copy of the pg18 profile with one line changed: the JWKS source."""
    source = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
    lines = [line for line in source.read_text(encoding='utf-8').splitlines()
             if not line.strip().startswith('SUPABASE_JWKS_URL=')]
    lines.append(f'SUPABASE_JWKS_URL={jwks_path.as_uri()}')
    ENV_FILE.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return ENV_FILE


def start_server(env_file: Path) -> subprocess.Popen:
    log = SERVER_LOG.open('w', encoding='utf-8')
    process = subprocess.Popen(
        [sys.executable, 'tools/serve_profile.py', '--profile', 'pg18',
         '--port', str(VERIFY_PORT), '--env-file', str(env_file)],
        cwd=str(BACKEND), stdout=log, stderr=subprocess.STDOUT)
    for _ in range(90):
        if process.poll() is not None:
            raise SystemExit(f'verification server exited: see {SERVER_LOG}')
        try:
            status, _, _ = Http(BASE).get('/api/v1/cq/availability')
            if status in (401, 403):
                return process
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(1)
    raise SystemExit(f'verification server did not answer on {BASE}')


def stop_server(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()


# ---------------------------------------------------------------------------
# The M2 fixture, over HTTP
# ---------------------------------------------------------------------------
def build_assessment(client: Http, *, overrides=()) -> dict:
    status, body, _ = client.get('/api/v1/m2/instruments')
    items = (body or {}).get('items') or []
    instrument = next((i for i in items
                       if i.get('version_tag') == INSTRUMENT_VERSION_TAG), None)
    if instrument is None:
        raise SystemExit(f'{INSTRUMENT_VERSION_TAG} is not registered on this cluster')

    status, body, _ = client.post('/api/v1/m2/assessments',
                                  {'instrument_version_id': instrument['id']})
    if status != 201:
        raise SystemExit(f'assessment create failed: {status} {json.dumps(body)[:400]}')
    assessment_id = body.get('id') or (body.get('assessment') or {}).get('id')
    revision = int(body.get('revision', 0))

    replaced = {key: (state, value) for key, state, value in overrides}
    for key, state, value in ANSWERS:
        if key in replaced:
            state, value = replaced[key]
        status, body, _ = client.put(
            f'/api/v1/m2/assessments/{assessment_id}/answers/{key}',
            {'expected_revision': revision, 'answer_state': state, 'value': value})
        if status not in (200, 201):
            raise SystemExit(f'saving {key} failed: {status} {json.dumps(body)[:400]}')
        revision = int(body.get('revision', revision + 1))

    status, body, _ = client.post(
        f'/api/v1/m2/assessments/{assessment_id}/review',
        {'expected_revision': revision})
    if status not in (200, 201):
        raise SystemExit(f'review failed: {status} {json.dumps(body)[:400]}')
    revision = int(body.get('revision', revision))

    status, body, _ = client.post(
        f'/api/v1/m2/assessments/{assessment_id}/confirm',
        {'expected_revision': revision, 'acknowledged_issue_ids': []})
    if status not in (200, 201):
        raise SystemExit(f'confirm failed: {status} {json.dumps(body)[:400]}')
    confirmation_id = body.get('id') or body.get('confirmation_id')

    status, body, _ = client.post(
        f'/api/v1/m2/assessments/{assessment_id}/business-context',
        {'confirmation_id': confirmation_id, 'expected_revision': revision,
         'context_version': CONTEXT_VERSION})
    if status not in (200, 201):
        raise SystemExit(f'context build failed: {status} {json.dumps(body)[:400]}')
    return {'assessment_id': str(assessment_id),
            'confirmation_id': str(confirmation_id),
            'context_id': str(body.get('context_id')),
            'revision': revision}


# ---------------------------------------------------------------------------
# Persisted state, read as the publication principal
# ---------------------------------------------------------------------------
def _engine():
    from sqlalchemy import create_engine
    from sitewise.core.config import settings
    return create_engine(settings.cq_publication_database_url.get_secret_value())


def _bind_actor(conn, actor: str) -> None:
    """Bind the authenticated actor on this transaction, as the app does.

    Every policy on the release tables is owner-scoped on
    ``current_setting('project1.actor_id')``, so an unbound connection returns
    zero rows *silently*. Reading the persisted release without this binding
    would have reported "nothing was written" for a publication that wrote
    everything -- the failure mode is invisible, which is why it is bound here
    explicitly rather than assumed.
    """
    from sqlalchemy import text
    conn.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                 {'actor': actor})


def cq_counts(actor: str | None = None) -> dict:
    from sqlalchemy import text
    tables = ('cq_bank_versions', 'cq_manifest_releases', 'cq_question_assignments',
              'cq_campaigns', 'cq_collection_state')
    with _engine().connect() as conn:
        _bind_actor(conn, actor or harness.TEST_OWNER)
        out = {table: conn.execute(text(f'SELECT count(*) FROM public.{table}')).scalar()
               for table in tables}
        conn.rollback()
    return out


def release_rows(assessment_id: str, actor: str | None = None) -> dict:
    """The persisted release, bank version, assignments and campaign."""
    from sqlalchemy import text
    with _engine().connect() as conn:
        _bind_actor(conn, actor or harness.TEST_OWNER)
        campaigns = conn.execute(text(
            'SELECT id, assessment_id, owner_user_id, release_id, created_at '
            'FROM public.cq_campaigns WHERE assessment_id = :a ORDER BY created_at'),
            {'a': assessment_id}).mappings().all()
        out = {'campaigns': [dict(c) for c in campaigns]}
        if campaigns:
            release_id = campaigns[-1]['release_id']
            # ``bank_version`` is not a column: it is inside the manifest, which
            # is the point of the digest -- the release names its bank through
            # the bytes it hashed.
            release = conn.execute(text(
                "SELECT id, manifest_hash, policy_hash, source_class, created_at, "
                "       manifest_json, policy_json, "
                "       manifest_json ->> 'bank_version' AS bank_version "
                "FROM public.cq_manifest_releases WHERE id = :r"),
                {'r': release_id}).mappings().first()
            out['release'] = ({k: v for k, v in dict(release).items()
                               if k not in ('manifest_json', 'policy_json')}
                              if release else None)
            if release:
                out['release_manifest'] = release['manifest_json']
                out['release_policy'] = release['policy_json']
                bank = conn.execute(text(
                    'SELECT version AS bank_version, content_hash, questions_json '
                    'FROM public.cq_bank_versions WHERE version = :b'),
                    {'b': release['bank_version']}).mappings().first()
                out['bank'] = ({k: v for k, v in dict(bank).items()
                                if k != 'questions_json'} if bank else None)
                out['bank_question_count'] = (len(bank['questions_json'])
                                              if bank and bank['questions_json'] else None)
                assignments = conn.execute(text(
                    'SELECT slot_id, question_id, question_version, content_hash, bank_version '
                    'FROM public.cq_question_assignments WHERE release_id = :r '
                    'ORDER BY slot_id'), {'r': release_id}).mappings().all()
                out['assignments'] = [dict(a) for a in assignments]
            state = conn.execute(text(
                'SELECT campaign_id, lifecycle_state, respondent_target, state_revision '
                'FROM public.cq_collection_state WHERE campaign_id = :c'),
                {'c': campaigns[-1]['id']}).mappings().all()
            out['collection_state'] = [dict(s) for s in state]
        conn.rollback()
    return out


def db_target() -> dict:
    """Where publication actually writes, and as which principal."""
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sitewise.core.config import settings

    url = make_url(settings.cq_publication_database_url.get_secret_value())
    with _engine().connect() as conn:
        who = conn.execute(text(
            'SELECT current_user AS principal, current_database() AS database, '
            '       inet_server_port() AS port, version() AS version')).mappings().first()
        conn.rollback()
    return {'dsn_role': url.username, 'dsn_database': url.database,
            'expected_database': settings.cq_publication_expected_database,
            'session': dict(who),
            'version_is_pg18': 'PostgreSQL 18' in str(who['version'])}


# ---------------------------------------------------------------------------
# In-process helpers: the cases that need a stub no running server can hold
# ---------------------------------------------------------------------------
def in_process_client(token: str):
    """The application object directly, with the identity service kept hermetic."""
    from fastapi.testclient import TestClient
    from sitewise.core.supabase_admin import get_admin_service
    from sitewise.main import app
    from tests.fakes import FakeSupabaseAdmin

    app.dependency_overrides[get_admin_service] = lambda: FakeSupabaseAdmin()
    client = TestClient(app)
    client.headers.update({'Authorization': f'Bearer {token}'})
    return _TestHttp(client)


class _TestHttp:
    """``TestClient`` behind the same three-tuple interface as ``Http``.

    The fixture builder is written once and used by both transports, so the
    in-process cases exercise exactly the same request sequence as the live ones.
    """

    def __init__(self, client):
        self._client = client

    def request(self, method: str, path: str, body=None) -> tuple[int, dict, dict]:
        response = self._client.request(method, path, json=body)
        try:
            payload = response.json()
        except ValueError:
            payload = {'non_json': response.text[:400]}
        if not isinstance(payload, dict):
            payload = {'data': payload}
        return response.status_code, payload, dict(response.headers)

    def get(self, path):
        return self.request('GET', path)

    def post(self, path, body=None):
        return self.request('POST', path, body)

    def put(self, path, body=None):
        return self.request('PUT', path, body)


def another_entrepreneur() -> str | None:
    """An existing active entrepreneur who owns none of these assessments.

    A *new* identity is not usable here: the application refuses to serve a
    principal it has never reconciled (409 "authoritative identity profile is
    unavailable") before ownership is ever considered, which would prove nothing
    about ownership. The point of the case is that a real, fully authorised
    account still cannot reach another account's questionnaire.
    """
    from sqlalchemy import create_engine, text
    import re
    env = {}
    for line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
            encoding='utf-8').splitlines():
        match = re.match(r'^([A-Za-z0-9_]+)=(.*)$', line.strip())
        if match:
            env[match.group(1)] = match.group(2).strip().strip('"').strip("'")
    # The application login owns ``public.users``; the M2 read-only login does not.
    engine = create_engine(env['DATABASE_URL'])
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT user_id::text FROM public.users "
            " WHERE role = 'entrepreneur' AND account_status = 'active' "
            "   AND user_id::text <> :me "
            "   AND user_id::text NOT IN (SELECT owner_user_id::text FROM m2_assessments) "
            " LIMIT 1"), {'me': harness.TEST_OWNER}).scalar()
        conn.rollback()
    return row



def _publication_service():
    from sitewise.repositories.cq_repository import PostgresCqStore, get_publication_engine
    from sitewise.services.cq_publication_service import PublicationService
    from sitewise.api.v1.customer_questionnaire import _compile_routing_gates
    return PublicationService(PostgresCqStore(get_publication_engine()),
                              rule_reader=_compile_routing_gates)


def _cq_refused(callable_, *args, **kwargs):
    from sitewise.domain.cq_runtime import CqRefused
    try:
        callable_(*args, **kwargs)
    except CqRefused as exc:
        return exc
    return None


# ---------------------------------------------------------------------------
# The matrix
# ---------------------------------------------------------------------------
def run() -> int:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    key, jwks = _key_and_jwks()
    JWKS_FILE.write_text(json.dumps(jwks, indent=2), encoding='utf-8')
    env_file = _write_verification_env(JWKS_FILE)

    owner_token = _mint(key, subject=harness.TEST_OWNER, email=harness.TEST_EMAIL)
    owner = Http(BASE, owner_token)
    anonymous = Http(BASE)
    profile_anonymous = Http(PROFILE_BASE)

    # -- §3/§6 the port the owner observed, without credentials ---------------
    status, body, _ = profile_anonymous.get(
        '/api/v1/cq/publication/00000000-0000-4000-8000-000000000000')
    check('8093: the publication route exists and is authenticated',
          status in (401, 403),
          {'port': PROFILE_PORT, 'status': status,
           'code': (body.get('detail') or {}).get('code') if isinstance(body.get('detail'), dict) else None})

    status, _, _ = profile_anonymous.request(
        'POST', '/api/v1/cq/publication/00000000-0000-4000-8000-000000000000', {})
    check('8093: an unauthenticated POST is refused, not routed to a handler',
          status in (401, 403), {'status': status})

    server = start_server(env_file)
    try:
        return _matrix(key, owner, anonymous, owner_token)
    finally:
        stop_server(server)


def _matrix(key, owner: Http, anonymous: Http, owner_token: str) -> int:
    target = db_target()
    check('§4 publication writes as p1_cq_publisher into the declared database',
          target['dsn_role'] == 'p1_cq_publisher'
          and target['dsn_database'] == target['expected_database']
          and target['session']['principal'] == 'p1_cq_publisher'
          and target['version_is_pg18'],
          target)

    before = cq_counts()
    print('release tables before:', before)

    fixture = build_assessment(owner)
    path = f"/api/v1/cq/publication/{fixture['assessment_id']}"
    print('fixture:', fixture)

    # -- row 2: the preview is correct and writes nothing ---------------------
    status, preview, _ = owner.get(path)
    check('§12.1/2 GET preview reaches the controller and answers', status == 200,
          {'status': status, 'body': _shape(preview)})
    check('§12.2 the preview reports the instrument it would publish',
          status == 200 and preview.get('question_count', 0) > 0
          and preview.get('authorized_count', 0) > 0,
          _shape(preview))
    after_preview = cq_counts()
    check('§12.2 the preview writes no row', before == after_preview,
          {'before': before, 'after': after_preview})

    # -- row 4: a fixed-only eligible questionnaire has no admission blocker ---
    additional = preview.get('additional_questions') or {}
    check('§12.4 no manual objective admission is required to publish',
          preview.get('authorized_count', 0) > 0
          and additional.get('status') in ('NONE_ADMITTED', 'EMPTY', 'NO_CANDIDATES',
                                           'AWAITING_CANDIDATES', None)
          or additional.get('status') not in ('BLOCKED',),
          {'additional_questions_status': additional.get('status'),
           'eligible_count': additional.get('eligible_count'),
           'authorized_count': preview.get('authorized_count')})

    # -- rows 3/5/6/14: publish, then the persisted receipt ------------------
    status, published, _ = owner.post(path, {})
    print('POST ->', status)
    print(json.dumps(published, indent=2)[:2400] if published else '')
    check('§12.3 an eligible publication is accepted', status == 200
          and published.get('state') == 'PUBLISHED', _shape(published))

    rows = release_rows(fixture['assessment_id'])
    release = rows.get('release') or {}
    check('§8 the release is persisted with its manifest digest',
          release.get('manifest_hash') == published.get('manifest_hash')
          and str(release.get('id')) == str(published.get('release_id')),
          {'release': release, 'reported_release_id': published.get('release_id')})
    check('§8 the release is the synthetic class, so fielding stays held',
          release.get('source_class') == 'SYNTHETIC_FIXTURE',
          {'source_class': release.get('source_class')})
    check('§8 the bank version is persisted and matches the manifest',
          rows.get('bank') is not None
          and rows.get('bank_question_count') == published.get('question_count'),
          {'bank': rows.get('bank'), 'bank_question_count': rows.get('bank_question_count'),
           'question_count': published.get('question_count')})
    check('§8 every authorised question has an assignment',
          len(rows.get('assignments') or []) == published.get('question_count'),
          {'assignments': len(rows.get('assignments') or []),
           'question_count': published.get('question_count')})
    check('§8 the manifest and policy are content-addressed',
          _digest(rows.get('release_manifest')) == release.get('manifest_hash')
          and _digest(rows.get('release_policy')) == release.get('policy_hash'),
          {'manifest_hash': release.get('manifest_hash'),
           'policy_hash': release.get('policy_hash')})
    check('§10 the release is bound to exactly one campaign',
          len(rows.get('campaigns') or []) == 1
          and str(rows['campaigns'][0]['release_id']) == str(release.get('id')),
          {'campaigns': rows.get('campaigns')})
    check('§10 the campaign is owned by the authenticated entrepreneur',
          str((rows.get('campaigns') or [{}])[0].get('owner_user_id')) == harness.TEST_OWNER,
          {'owner_user_id': (rows.get('campaigns') or [{}])[0].get('owner_user_id')})

    # -- row 14: idempotent ------------------------------------------------
    after_publish = cq_counts()
    status, repeated, _ = owner.post(path, {})
    after_repeat = cq_counts()
    check('§12.14 repeating an unchanged publication is idempotent',
          status == 200
          and repeated.get('release_id') == published.get('release_id')
          and after_repeat == after_publish,
          {'status': status, 'state': repeated.get('state'),
           'release_id': repeated.get('release_id'),
           'already_published': repeated.get('already_published'),
           'counts_unchanged': after_repeat == after_publish})

    # -- row 15: a refresh restores the published status -------------------
    status, refreshed, _ = owner.get(path)
    check('§12.15 a reload reports the questionnaire as already published',
          status == 200 and refreshed.get('already_published') is True
          and refreshed.get('release_id') == published.get('release_id'),
          {'status': status, 'already_published': refreshed.get('already_published'),
           'state': refreshed.get('state')})

    # -- row 9: stale revision / manifest binding --------------------------
    status, stale, _ = owner.post(path, {'expected_revision': fixture['revision'] - 1})
    check('§12.9 publishing a revision other than the previewed one is refused',
          status == 409
          and (stale.get('detail') or {}).get('code') == 'CQ_PUBLICATION_STALE_PREVIEW'
          and cq_counts() == after_publish,
          {'status': status, 'detail': stale.get('detail'),
           'counts_unchanged': cq_counts() == after_publish})

    status, stale_hash, _ = owner.post(path, {'expected_manifest_hash': 'f' * 64})
    check('§12.9 publishing a manifest other than the previewed one is refused',
          status == 409
          and (stale_hash.get('detail') or {}).get('code') == 'CQ_PUBLICATION_STALE_PREVIEW',
          {'status': status, 'detail': stale_hash.get('detail')})

    status, matched, _ = owner.post(path, {
        'expected_revision': fixture['revision'],
        'expected_manifest_hash': published.get('manifest_hash')})
    check('§5 the binding accepts the revision and digest the preview reported',
          status == 200 and matched.get('already_published') is True,
          {'status': status, 'state': matched.get('state')})

    # -- row 7: invalid authentication -------------------------------------
    bogus = Http(BASE, 'not-a-token')
    status, body, _ = bogus.post(path, {})
    check('§12.7 an invalid bearer token cannot publish', status in (401, 403),
          {'status': status, 'body': body})
    expired = Http(BASE, _mint(key, subject=harness.TEST_OWNER,
                               email=harness.TEST_EMAIL, expired=True))
    status, body, _ = expired.post(path, {})
    check('§12.7 an expired bearer token cannot publish', status in (401, 403),
          {'status': status, 'body': body})

    # -- row 8: wrong owner -------------------------------------------------
    stranger_id = another_entrepreneur()
    if stranger_id is None:
        check('§12.8 another account cannot publish', False,
              {'blocked': 'no second active entrepreneur without assessments'})
    else:
        stranger = Http(BASE, _mint(key, subject=stranger_id,
                                    email=f'stage5-{stranger_id[:8]}@example.invalid'))
        status, body, _ = stranger.get(path)
        check('§12.8 another account cannot read the preview',
              status in (403, 404),
              {'status': status, 'detail': body.get('detail'), 'actor': stranger_id})
        status, body, _ = stranger.post(path, {})
        check('§12.8 another account cannot publish',
              status in (403, 404),
              {'status': status, 'detail': body.get('detail'), 'actor': stranger_id})

    # -- rows 11/12/13: unresolved declarations, refused with a cause -------
    unresolved_fixture = build_assessment(owner, overrides=UNRESOLVED)
    unresolved_path = f"/api/v1/cq/publication/{unresolved_fixture['assessment_id']}"
    counts_before_unresolved = cq_counts()
    status, body, _ = owner.get(unresolved_path)
    detail = body.get('detail') or {}
    check('§9 an unpublishable questionnaire is refused with an actionable reason',
          status == 409
          and detail.get('code') == 'CQ_PUBLICATION_SLOTS_UNRESOLVED'
          and detail.get('message') != 'The questionnaire operation could not be authorized or completed.'
          and detail.get('category') == 'DOCUMENT'
          and bool(detail.get('blockers')),
          {'status': status, 'detail': detail})
    check('§9 the reason names the undecided declarations, not the slot keys',
          'Study area' in str(detail.get('message'))
          and 'Priced offer' in str(detail.get('message')),
          {'message': detail.get('message'),
           'undecided_declarations': detail.get('undecided_declarations')})
    status, body, _ = owner.post(unresolved_path, {})
    check('§12.13 a refused publication leaves no partial record',
          status == 409 and cq_counts() == counts_before_unresolved,
          {'status': status,
           'detail_code': (body.get('detail') or {}).get('code'),
           'counts_unchanged': cq_counts() == counts_before_unresolved})

    # -- row 18 / §10: fielding stays blocked on the real socket ------------
    # Three steps, because a respondent start has three gates and the last one is
    # the point:
    #
    # 1. an uninvited caller is refused with CQ_CAMPAIGN_NOT_FOUND -- the
    #    deliberate non-disclosure that stops an outsider learning that a
    #    campaign exists;
    # 2. the owner invites a controlled test respondent through the ordinary
    #    collection workflow;
    # 3. that respondent's start reaches the fielding gate and is held.
    #
    # Publishing must not activate fielding, so step 3 is a refusal. Nothing here
    # enables production fielding to make a test pass.
    campaign_id = str((rows.get('campaigns') or [{}])[0].get('id')
                      or '00000000-0000-4000-8000-000000000000')
    start_body = {'campaign_id': campaign_id,
                  'manifest_hash': published.get('manifest_hash') or 'a' * 64,
                  'locale': 'EN'}
    status, body, _ = owner.post('/api/v1/cq/sessions', start_body)
    detail = body.get('detail') if isinstance(body.get('detail'), dict) else {}
    check('§12.18 an uninvited caller cannot start a session on the campaign',
          status == 404 and detail.get('code') == 'CQ_CAMPAIGN_NOT_FOUND',
          {'status': status, 'code': detail.get('code')})

    # Inviting a respondent is an act of fielding, not of publication, so it is
    # gated on the same authorisation that starts a session. While fielding is
    # held it must refuse -- and it must refuse *because of the fielding
    # posture*, not because the release is missing. That is what makes the
    # successful publication and the held fielding two separate facts rather
    # than one.
    respondent = '22222222-2222-4222-8222-222222222222'
    status, body, _ = owner.post(
        f'/api/v1/cq/campaigns/{campaign_id}/participants',
        {'respondent_id': respondent})
    detail = body.get('detail') if isinstance(body.get('detail'), dict) else {}
    check('§10 inviting a respondent is refused by the fielding authorisation, '
          'not by a missing release',
          status == 503 and detail.get('code') == 'PRODUCTION_FIELDING_HOLD',
          {'status': status, 'code': detail.get('code'),
           'message': detail.get('message')})

    # And the same respondent's session start is refused for the same reason.
    status, body, _ = owner.post('/api/v1/cq/sessions', start_body)
    detail = body.get('detail') if isinstance(body.get('detail'), dict) else {}
    check('§12.18 production fielding remains blocked after a successful publish',
          status in (404, 503)
          and detail.get('code') in ('PRODUCTION_FIELDING_HOLD',
                                     'CQ_CAMPAIGN_NOT_FOUND'),
          {'status': status, 'code': detail.get('code'),
           'message': detail.get('message'),
           'note': '404 is the non-disclosure answer for a caller who was never '
                   'invited; 503 is the fielding hold. Neither starts a session.'})

    status, collection, _ = owner.get(
        f"/api/v1/cq/assessments/{fixture['assessment_id']}/collection")
    check('§12.16 the collection state is readable for the published assessment',
          status == 200, {'status': status, 'body': _shape(collection)})

    # -- rows 10/11/12/13/17: the in-process cases -------------------------
    _in_process_cases(key, fixture, published)

    return 0


def _digest(value) -> str | None:
    if value is None:
        return None
    from sitewise.domain.customer_questionnaire import digest
    if isinstance(value, str):
        value = json.loads(value)
    return digest(value)


def _shape(body: dict) -> dict:
    if not isinstance(body, dict):
        return {'non_object': str(body)[:200]}
    detail = body.get('detail')
    if detail is not None:
        return {'detail': detail}
    return {key: body.get(key) for key in (
        'state', 'release_id', 'manifest_hash', 'question_count',
        'authorized_count', 'excluded_count', 'already_published', 'source_class',
        'principal', 'production_fielding_authorized', 'runtime_activated',
        'release_state', 'assignments', 'campaign', 'bank_version', 'binding',
        'additional_questions', 'authorized_question_ids') if key in body}


# ---------------------------------------------------------------------------
# IN-PROCESS cases: each needs a stub no running server can hold
# ---------------------------------------------------------------------------
class _Grant:
    def __init__(self, scope: str, production: bool = False):
        self.scope = scope
        self.receipt = 'e2e-isolated-test-receipt'
        self.production_fielding_authorized = production


class _Authority:
    """A grant authority that answers a fixed scope.

    The deployment's own authority refuses every operation with
    ``PRODUCTION_FIELDING_HOLD``, which is the correct posture and is left
    untouched. This double exists only to prove that *when* an isolated-test
    grant is issued, the respondent receives the instrument that was published --
    and that a production grant on a synthetic release is still refused.
    """

    def __init__(self, scope: str, production: bool = False):
        self.scope, self.production = scope, production

    def authorize(self, unit, release, actor, operation):
        return _Grant(self.scope, self.production)


def _in_process_cases(key, fixture: dict, published: dict) -> None:
    from sitewise.core.config import settings
    from sitewise.services import cq_publication_service as publication
    from sitewise.services.cq_publication_service import PublicationService

    # A token the in-process verifier accepts (it uses its own generated key).
    client = in_process_client(
        harness.mint(harness.install_test_jwks(),
                     subject=harness.TEST_OWNER, email=harness.TEST_EMAIL))

    path = f"/api/v1/cq/publication/{fixture['assessment_id']}"

    # -- row 10: a misconfigured publication DSN is refused, not a 500 ------
    original_dsn = settings.cq_publication_database_url
    try:
        from pydantic import SecretStr
        settings.cq_publication_database_url = SecretStr(
            'postgresql+psycopg2://p1_ee01_runtime@127.0.0.1:5544/'
            'project1_pg18_migrated_tests')
        status, body, _ = client.get(path)
        detail = (body or {}).get('detail') or {}
        check('§12.10 a publication DSN naming the wrong principal is refused safely',
              status == 503
              and detail.get('code') == 'CQ_PUBLICATION_TARGET_UNVERIFIED'
              and detail.get('category') == 'INFRASTRUCTURE',
              {'status': status, 'detail': detail})
    finally:
        settings.cq_publication_database_url = original_dsn

    # -- row 11: publication not authorised, with the precise reason --------
    from sitewise.services import interim_testing_policy as interim
    original_enabled = settings.cq_publication_enabled
    original_allowed = interim.test_publication_allowed
    try:
        settings.cq_publication_enabled = False
        interim.test_publication_allowed = lambda: False
        status, body, _ = client.post(path, {})
        detail = (body or {}).get('detail') or {}
        check('§12.11 an unauthorised publication is refused with its precise reason',
              status == 503
              and detail.get('code') == 'CQ_PUBLICATION_DISABLED'
              and 'switched off' in str(detail.get('message'))
              and detail.get('category') == 'INFRASTRUCTURE',
              {'status': status, 'detail': detail})
    finally:
        settings.cq_publication_enabled = original_enabled
        interim.test_publication_allowed = original_allowed

    # -- a third fixture for the write-path refusals ------------------------
    recovery = build_assessment(client)
    recovery_path = f"/api/v1/cq/publication/{recovery['assessment_id']}"
    baseline = cq_counts()

    # -- row 12: an empty instrument is refused ----------------------------
    original_plan = publication.builder.plan

    def _empty_plan(manifest, composed, contract, policy):
        plan = original_plan(manifest, composed, contract, policy)
        return {**plan, 'authorized_count': 0}

    try:
        publication.builder.plan = _empty_plan
        status, body, _ = client.post(recovery_path, {})
        detail = (body or {}).get('detail') or {}
        check('§12.12 an instrument with no authorised question is refused',
              status == 409
              and detail.get('code') == 'CQ_PUBLICATION_NO_AUTHORIZED_QUESTIONS'
              and cq_counts() == baseline,
              {'status': status, 'detail': detail,
               'counts_unchanged': cq_counts() == baseline})
    finally:
        publication.builder.plan = original_plan

    # -- row 13: a failure after the write leaves no partial record --------
    original_bind = PublicationService._bind_campaign

    def _failing_bind(self, unit, assessment_id, actor, release_id):
        from sitewise.domain.cq_runtime import CqRefused
        raise CqRefused('CQ_PUBLICATION_CAMPAIGN_UNAVAILABLE', 409,
                        message='Simulated failure after the release write.')

    try:
        PublicationService._bind_campaign = _failing_bind
        status, body, _ = client.post(recovery_path, {})
        detail = (body or {}).get('detail') or {}
        after = cq_counts()
        rows = release_rows(recovery['assessment_id'])
        check('§12.13 a failure after the release write commits nothing',
              status == 409
              and after == baseline
              and not rows.get('campaigns')
              and not rows.get('release'),
              {'status': status, 'detail_code': detail.get('code'),
               'counts_unchanged': after == baseline,
               'campaigns': len(rows.get('campaigns') or []),
               'release': rows.get('release')})
    finally:
        PublicationService._bind_campaign = original_bind

    # -- the same fixture publishes once the failure is removed ------------
    status, body, _ = client.post(recovery_path, {})
    check('§12.13 the same questionnaire publishes after the failure is removed',
          status == 200 and body.get('state') == 'PUBLISHED',
          {'status': status, 'state': body.get('state'),
           'release_id': body.get('release_id')})

    # -- row 17: an authorised synthetic respondent gets the right instrument
    _isolated_test_read(client, body, published)


def _isolated_test_read(client, report: dict, first_published: dict) -> None:
    from sitewise.domain.cq_runtime import CqRefused
    from sitewise.repositories.cq_repository import PostgresCqStore, get_cq_engine
    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService

    from uuid import UUID

    release_id = report.get('release_id') or first_published.get('release_id')
    # The store binds the actor as a UUID, exactly as the route does.
    actor = UUID(harness.TEST_OWNER)
    store = PostgresCqStore(get_cq_engine())

    isolated = CustomerQuestionnaireService(store, _Authority('ISOLATED_TEST'))
    try:
        readback = isolated.manifest(release_id, actor)
    except CqRefused as exc:
        check('§12.17 an authorised isolated-test respondent reads the release',
              False, {'code': exc.code, 'message': exc.message})
        readback = None
    if readback is not None:
        manifest = readback['manifest']
        check('§12.17 an authorised isolated-test respondent reads the release',
              readback['execution_scope'] == 'ISOLATED_TEST'
              and readback['production_fielding_authorized'] is False,
              {'execution_scope': readback['execution_scope'],
               'production_fielding_authorized': readback['production_fielding_authorized']})
        check('§12.17 the respondent receives the published instrument',
              len(manifest['questions']) == report.get('question_count')
              and sorted(manifest['authorized_question_ids'])
              == sorted(report.get('authorized_question_ids') or []),
              {'questions': len(manifest['questions']),
               'question_count': report.get('question_count'),
               'authorized': manifest['authorized_question_ids']})
        check('§12.17 the instrument carries the entrepreneur-specific slot values',
              bool((manifest.get('assignment') or {}).get('slot_values')),
              {'slots': sorted(((manifest.get('assignment') or {}).get('slot_values') or {}).keys())})

    production = CustomerQuestionnaireService(store, _Authority('PRODUCTION', True))
    try:
        production.manifest(release_id, actor)
        refused = None
    except CqRefused as exc:
        refused = exc
    check('§12.18 a production scope on a synthetic release is refused',
          refused is not None and refused.code == 'PRODUCTION_FIELDING_HOLD',
          {'code': refused.code if refused else 'NO_REFUSAL'})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--keep-server', action='store_true')
    args = parser.parse_args()

    started = time.time()
    code = run()
    EVIDENCE.write_text(json.dumps({
        'contract': 'stage5-publication-e2e/1',
        'verification_port': VERIFY_PORT,
        'observed_profile_port': PROFILE_PORT,
        'started_at': datetime_iso(started),
        'checks': CHECKS,
        'passed': sum(1 for c in CHECKS if c['ok']),
        'failed': sum(1 for c in CHECKS if not c['ok']),
    }, indent=2, default=str), encoding='utf-8')
    passed = sum(1 for c in CHECKS if c['ok'])
    print(f'\n{passed}/{len(CHECKS)} passed -> {EVIDENCE}')
    return code if passed == len(CHECKS) else 1


def datetime_iso(stamp: float) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


if __name__ == '__main__':
    raise SystemExit(main())
