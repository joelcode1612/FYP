"""Prove one confirmed M2 revision can carry 6 -> 7 -> 8 -> 9 active objectives.

What this exercises, and what it does not
-----------------------------------------
Real: PostgreSQL 18 (``project1_pg18_migrated_tests`` on 127.0.0.1:5544), the
real FastAPI application and its real routes, real JWT verification (a locally
generated ES256 keypair is served through the JWKS client's existing fetch hook,
so signature, algorithm allow-list, ``kid``, issuer, audience and expiry all run),
real row-level security with the actor bound, the real M2V2 instrument, a real
confirmation, a real business-context build, the real objective route, the real
attempt ledger, the real cardinality rules and the real decision/admission path.

Stubbed: the cloud model only. ``TokenHarbor`` is replaced by a deterministic
adapter that proposes from the *same* packet the route projects, so validation,
source references and every governance check still run against real data. The
route has no simulator fallback and the provider endpoint is not
settings-selectable, so substitution at the adapter is the only deterministic
option.

Why a new assessment rather than the owner's existing one
---------------------------------------------------------
Approving an objective is a governance decision on real content. Driving the
progression on the owner's live revision 38 would write two synthetic approvals
into their real scope, so this harness creates a **test-only** assessment under
the existing e2e identity (``gatebc-e2e-…@example.invalid``) and leaves every
owner row untouched. The owner's revision 38 is read, not written: it is the
reported defect (3 passes spent, 1 approved, 2 slots unreachable) and this script
prints what it sees there as context.

Usage
-----
    backend/.venv/Scripts/python.exe tools/e2e_objective_progression.py
    backend/.venv/Scripts/python.exe tools/e2e_objective_progression.py --keep

``--keep`` leaves the created assessment in place for inspection. Without it the
assessment is still kept (it is evidence); the flag only suppresses the summary.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
ENV_FILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
EVIDENCE_DIR = ROOT / 'deliverables' / 'objective_cardinality_9_20261129'
EVIDENCE = EVIDENCE_DIR / 'E2E_PROGRESSION.json'

#: The existing e2e entrepreneur on this cluster. A test identity, not the owner.
TEST_OWNER = 'fb33e0e7-00d0-4744-b871-474e4d3d8750'
TEST_EMAIL = 'gatebc-e2e-b9e62014@example.invalid'

#: The owner's reported case, read-only. Reported, never written.
OWNER_ASSESSMENT = '43ae0db5-8b2a-4693-9d31-684c86c18611'
OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

INSTRUMENT_VERSION_TAG = 'M2V2-20261122-1'
CONTEXT_VERSION = 'BCB-V1-1.2.0'

TEST_KID = 'e2e-progression-es256'
TEST_AUDIENCE = 'authenticated'


# ---------------------------------------------------------------------------
# Environment must be in place before sitewise.core.config is imported: settings
# are constructed at import time and a later os.environ write is ignored.
# ---------------------------------------------------------------------------
def load_profile() -> dict:
    """Load the profile verbatim.

    The key pattern must accept lower case: the objective prompt adoption pins
    are written as ``project1_objective_prompt_version`` and friends, and an
    upper-case-only pattern silently drops them -- which makes a fully adopted
    environment look unadopted and refuses every pass with
    ``BDJ_OBJECTIVE_ADOPTION_REQUIRED``.
    """
    values: dict[str, str] = {}
    for line in ENV_FILE.read_text(encoding='utf-8').splitlines():
        match = re.match(r'^([A-Za-z0-9_]+)=(.*)$', line)
        if match:
            values[match.group(1)] = match.group(2)
    os.environ.update(values)
    os.environ.setdefault('PYTHONPATH', str(BACKEND / 'src'))
    return values


PROFILE = load_profile()
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND))

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from sitewise.core.security import JWKSClient  # noqa: E402
from sitewise.main import app  # noqa: E402

CHECKS: list[dict] = []


def check(name: str, ok: bool, evidence) -> bool:
    CHECKS.append({'check': name, 'ok': bool(ok), 'evidence': evidence})
    print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"      {json.dumps(evidence, default=str)[:600]}")
    return bool(ok)


# ---------------------------------------------------------------------------
# Authentication: a real ES256 token, verified by the real verifier.
# ---------------------------------------------------------------------------
def install_test_jwks() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwk = jwt.algorithms.ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    jwk.update({'kid': TEST_KID, 'alg': 'ES256', 'use': 'sig'})

    def _fetch(self):
        self._keys = {TEST_KID: dict(jwk)}
        self._fetched_at = time.monotonic()
        return self._keys

    JWKSClient._fetch = _fetch
    import sitewise.dependencies as deps
    deps._verifier = None
    return private_key


def mint(private_key, *, subject: str, email: str) -> str:
    from sitewise.core.config import settings
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            'sub': subject, 'email': email, 'email_verified': True,
            'aud': TEST_AUDIENCE, 'iss': settings.supabase_issuer,
            'iat': now, 'exp': now + timedelta(hours=1),
            'session_id': str(uuid.uuid4()), 'role': 'authenticated',
            'user_metadata': {'full_name': 'E2E Progression'},
        },
        private_key, algorithm='ES256', headers={'kid': TEST_KID})


def client_for(token: str) -> TestClient:
    """An authenticated client with the identity service kept hermetic.

    ``FakeSupabaseAdmin`` is the project's own double (``tests.fakes``); it is
    used here for the same reason the test suite uses it: the identity
    reconciliation call would otherwise reach Supabase, and ``public.users`` is
    authoritative for role and account status anyway.
    """
    from sitewise.core.supabase_admin import get_admin_service
    from tests.fakes import FakeSupabaseAdmin

    app.dependency_overrides[get_admin_service] = lambda: FakeSupabaseAdmin()
    client = TestClient(app)
    client.headers.update({'Authorization': f'Bearer {token}'})
    return client


# ---------------------------------------------------------------------------
# The M2 fixture: instrument -> assessment -> 19 answers -> confirm -> BCB.
# ---------------------------------------------------------------------------
ANSWERS = [
    ('M2V2-01', 'ANSWERED', 'UNDECIDED'),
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
                             'title': 'E2E Slow Bar',
                             'details': 'Progression fixture.'}),
    ('M2V2-13', 'ANSWERED', {'categories': ['COFFEE'],
                             'products': [{'name': 'Latte',
                                           'description': '12oz'}]}),
    ('M2V2-14', 'ANSWERED', {'decision': 'PRICE_NOT_DECIDED'}),
    ('M2V2-15', 'ANSWERED', ['DINE_IN', 'TAKEAWAY']),
    ('M2V2-16', 'ANSWERED', {'features': ['QUIET_WORK_SPACE']}),
    ('M2V2-17', 'ANSWERED', {'segments': [{'group': 'STUDENTS',
                                           'description': 'near campus'}]}),
    ('M2V2-18', 'ANSWERED', {'hypothesis_status': 'NOT_ESTABLISHED'}),
    ('M2V2-19', 'ANSWERED', {'stage': 'PLANNING'}),
]


def build_fixture(client: TestClient, ai_processing: dict | None = None) -> dict:
    """Build instrument -> assessment -> answers -> review -> confirm -> BCB.

    ``ai_processing`` is the *echo* of the disclosure the interface showed. It is
    omitted by the substitute-provider scenarios, which never reach the network,
    and supplied by the real-provider runner, whose passes are refused without a
    granted permission (``BDJ_OBJECTIVE_AI_CONSENT_REQUIRED``). Passing it here
    exercises the same confirm route the application exposes; it does not widen
    the grant, because the server re-derives every term.
    """
    response = client.get('/api/v1/m2/instruments')
    items = (response.json() or {}).get('items') or []
    instrument = next((i for i in items
                       if i.get('version_tag') == INSTRUMENT_VERSION_TAG), None)
    if instrument is None:
        raise SystemExit(
            f'instrument {INSTRUMENT_VERSION_TAG} is not registered on this '
            f'cluster: {[i.get("version_tag") for i in items]}')

    response = client.post('/api/v1/m2/assessments',
                           json={'instrument_version_id': instrument['id']})
    if response.status_code != 201:
        raise SystemExit(f'assessment create failed: {response.status_code} {response.text}')
    body = response.json()
    assessment_id = body.get('id') or (body.get('assessment') or {}).get('id')
    revision = int(body.get('revision', 0))

    for key, state, value in ANSWERS:
        saved = client.put(f'/api/v1/m2/assessments/{assessment_id}/answers/{key}',
                           json={'expected_revision': revision,
                                 'answer_state': state, 'value': value})
        if saved.status_code not in (200, 201):
            raise SystemExit(f'saving {key} failed: {saved.status_code} {saved.text}')
        revision = int(saved.json().get('revision', revision + 1))

    reopened = client.get(f'/api/v1/m2/assessments/{assessment_id}')
    revision = int((reopened.json().get('assessment') or {}).get('revision', revision))

    reviewed = client.post(f'/api/v1/m2/assessments/{assessment_id}/review',
                           json={'expected_revision': revision})
    if reviewed.status_code not in (200, 201):
        raise SystemExit(f'review failed: {reviewed.status_code} {reviewed.text}')
    revision = int(reviewed.json().get('revision', revision))

    confirmed = client.post(f'/api/v1/m2/assessments/{assessment_id}/confirm',
                            json={'expected_revision': revision,
                                  'acknowledged_issue_ids': [],
                                  **({'ai_processing': ai_processing}
                                     if ai_processing is not None else {})})
    if confirmed.status_code not in (200, 201):
        raise SystemExit(f'confirm failed: {confirmed.status_code} {confirmed.text}')
    confirm_body = confirmed.json()
    confirmation_id = confirm_body.get('id') or confirm_body.get('confirmation_id')

    built = client.post(
        f'/api/v1/m2/assessments/{assessment_id}/business-context',
        json={'confirmation_id': confirmation_id, 'expected_revision': revision,
              'context_version': CONTEXT_VERSION})
    if built.status_code not in (200, 201):
        raise SystemExit(f'context build failed: {built.status_code} {built.text}')
    context = built.json()
    packet = context.get('packet') or {}

    return {
        'assessment_id': str(assessment_id),
        'confirmation_id': str(confirmation_id),
        'context_id': str(context.get('context_id')),
        'revision': revision,
        'packet_hash': packet.get('packet_hash'),
        'sections': sorted((packet.get('sections') or {}).keys()),
    }


# ---------------------------------------------------------------------------
# The deterministic provider.
# ---------------------------------------------------------------------------
def install_provider(holder: dict) -> None:
    """Replace the cloud adapter with one that proposes from the real packet.

    ``simulate_objective_proposal`` derives every source reference from the
    packet, so the output passes the same validation a cloud answer must pass.
    Only the objective sentence is varied, because three identical objectives
    would be deduplicated by the route and never reach three approvals.

    ``holder['mode']`` selects what the pass finds:

    ``varying``
        one genuine gap, with a distinct sentence per pass.
    ``empty``
        no genuine gap. This is a *complete* answer, not a failure, and it is
        the case that spends an attempt slot without producing an approval --
        the behaviour that made three slots unreachable for three approvals.
    """
    from sitewise.project1 import provider as provider_module
    from sitewise.project1.objective_simulation import simulate_objective_proposal

    class StubProvider:
        mode = 'json_schema'
        calls = 0
        #: Signatures this stub has already returned. A real model sees
        #: ``existing_objectives`` and avoids repeating it; this stands in for that
        #: memory so the substitute cannot accidentally re-propose its own output.
        proposed = []

        def __init__(self, key, *, model=None, **kwargs):
            from sitewise.project1.provider import MODEL
            self.key = key
            self.model = model or MODEL
            self.last_identity = None
            self.last_execution = None

        def prepare_payload(self, messages, output_type):
            return {'model': self.model, 'messages': messages,
                    'response_format': {'type': self.mode}}

        def _next_gap(self):
            """Propose the first gap this packet supports that is not already on record.

            ``simulate_objective_proposal`` caps its output at
            ``objective_request.propose`` (1), so calling it unchanged makes every
            pass propose the same lowest-``item_key`` gap. This harness used to
            disguise that by appending ``(generation pass N)`` -- which is exactly
            the suffix ``objective_duplicates`` now strips (DD-196), so the disguise
            no longer works and the repeat is correctly withheld as a duplicate.

            Raising the ceiling enumerates every gap the *same* packet supports and
            selects one no earlier pass has used. Each candidate is still derived
            mechanically from a confirmed uncertainty literal carrying its real
            ``source_refs``: nothing is invented, and when the gaps are exhausted
            the answer is the honest zero-proposal rather than a padded one.
            """
            from sitewise.project1.objective_duplicates import signature
            packet = holder['packet']
            wide = dict(packet)
            wide['objective_request'] = dict(packet.get('objective_request') or {},
                                             propose=99)
            candidates = simulate_objective_proposal(wide)['recommendations']
            recorded = {signature(r.get('research_objective'))
                        for r in (packet.get('existing_objectives') or [])}
            recorded |= set(type(self).proposed)
            for candidate in candidates:
                sig = signature(candidate['research_objective'])
                if sig and sig not in recorded:
                    type(self).proposed.append(sig)
                    return [candidate]

            # The offline simulator reads only flat literals (``_values``), so it
            # cannot see the third shape the adopted validator *does* accept: a
            # declared research topic (M2V2-09) whose value is a list of topic codes
            # (``DECLARED_TOPIC_ITEMS``). Derive that gap here so this substitute is
            # no narrower than the validator it stands in for -- otherwise the test
            # source looks capped at two objectives for a reason that is an artefact
            # of the substitute rather than a property of the source.
            from sitewise.project1.objective_proposal import (
                DECLARED_TOPIC_ITEMS, PROBLEM_TYPE_FOR_STATUS)
            declarations = [d for d in packet.get('declarations', [])
                            if isinstance(d, dict)]
            for row in sorted(declarations, key=lambda r: str(r.get('item_key'))):
                if row.get('answer_state') != 'ANSWERED':
                    continue
                if str(row.get('item_key')) not in DECLARED_TOPIC_ITEMS:
                    continue
                topics = row.get('value')
                if not isinstance(topics, list) or not topics:
                    continue
                topic = str(topics[0])
                text = ('To investigate how customers respond to the declared '
                        f'{topic} research topic for the proposed concept.')
                sig = signature(text)
                if not sig or sig in recorded:
                    continue
                type(self).proposed.append(sig)
                return [{
                    'recommendation_status': 'MOST_SUGGESTED',
                    'problem_type': PROBLEM_TYPE_FOR_STATUS['MOST_SUGGESTED'],
                    'problem': (f'The confirmed answer to M2V2-09 declares the {topic} '
                                'research topic, so the evidence it names is still to '
                                'be gathered.'),
                    'research_objective': text,
                    'source_refs': [{
                        'item_key': 'M2V2-09',
                        'answer_revision_id': str(row['answer_revision_id']),
                        'item_version_id': str(row['item_version_id']),
                    }],
                    'reason': ('The cited declaration names a research topic the '
                               'entrepreneur wants evidence on; no further evidence '
                               'is inferred from it.'),
                    'authority': 'CANDIDATE_ONLY',
                }]
            return []

        def complete(self, messages, output_type):
            type(self).calls += 1
            if holder.get('mode') == 'empty':
                output = {'contract_version': 'bdj-objective-proposal/1',
                          'recommendations': []}
            else:
                output = {'contract_version': 'bdj-objective-proposal/1',
                          'recommendations': self._next_gap()}
            output_type.model_validate(output)
            self.last_identity = {'requested_model': self.model,
                                  'returned_model': self.model,
                                  'classification': 'EXACT_MATCH',
                                  'identity_verified': True}
            self.last_execution = {'model_requested': self.model,
                                   'model_returned': self.model,
                                   'identity_verified': True, 'http_status': 200,
                                   'usage': None, 'schema_validation': 'VALID',
                                   'dispatched': True, 'dispatch_attempted': True}
            return output

    provider_module.TokenHarbor = StubProvider


def read_packet(assessment_id: str, revision: int, owner: str) -> dict:
    """Project the same packet the route will project, for the stub to propose from."""
    from types import SimpleNamespace
    from sitewise.api.v1.project1_workflow import source
    from sitewise.db.m2_session import m2_session_for

    user = SimpleNamespace(user_id=uuid.UUID(owner))
    with m2_session_for(uuid.UUID(owner)) as session:
        return source(session, user, uuid.UUID(assessment_id), revision)


# ---------------------------------------------------------------------------
# Direct reads, with the actor bound (an unbound session sees zero rows).
# ---------------------------------------------------------------------------
def db_snapshot(actor: str, assessment_id: str) -> dict:
    from sqlalchemy import create_engine, text
    engine = create_engine(PROFILE['PROJECT1_RUNTIME_DATABASE_URL'])
    with engine.connect() as conn:
        conn.execute(text("SET project1.actor_id = :a"), {'a': actor})
        runs = conn.execute(text("""
            SELECT r.id, r.assessment_revision, r.work_identity, r.created_at
              FROM project1_ai.runs r
             WHERE r.owner_user_id = :a AND r.assessment_id = :s
             ORDER BY r.created_at"""), {'a': actor, 's': assessment_id}).mappings().all()
        attempts = conn.execute(text("""
            SELECT a.run_id, a.attempt_no, a.attempt_slot, a.stage, a.reserved_at
              FROM project1_ai.attempts a
              JOIN project1_ai.runs r ON r.id = a.run_id
             WHERE a.owner_user_id = :a AND r.assessment_id = :s
             ORDER BY a.reserved_at"""), {'a': actor, 's': assessment_id}).mappings().all()
        receipts = conn.execute(text("""
            SELECT rec.run_id, rec.attempt_no, rec.outcome
              FROM project1_ai.attempt_receipts rec
              JOIN project1_ai.runs r ON r.id = rec.run_id
             WHERE rec.owner_user_id = :a AND r.assessment_id = :s
             ORDER BY rec.created_at"""), {'a': actor, 's': assessment_id}).mappings().all()
        conn.rollback()
    return {
        'runs': [dict(r) for r in runs],
        'attempts': [dict(a) for a in attempts],
        'receipts': [dict(r) for r in receipts],
    }


def proposal_snapshot(actor: str, assessment_id: str) -> list[dict]:
    from sqlalchemy import create_engine, text
    engine = create_engine(PROFILE['M2_DATABASE_URL'])
    with engine.connect() as conn:
        conn.execute(text("SET project1.actor_id = :a"), {'a': actor})
        rows = conn.execute(text("""
            SELECT proposal_id, confirmation_revision, review_state, created_at,
                   prompt_version, execution_mode
              FROM public.m2_bdj_objective_proposals
             WHERE owner_user_id = :a AND assessment_id = :s
             ORDER BY created_at"""), {'a': actor, 's': assessment_id}).mappings().all()
        conn.rollback()
    return [dict(r) for r in rows]


def owner_context() -> dict:
    """The reported defect, read-only: revision 38 has 1 approval and 3 passes."""
    from sqlalchemy import create_engine, text
    engine = create_engine(PROFILE['PROJECT1_RUNTIME_DATABASE_URL'])
    with engine.connect() as conn:
        conn.execute(text("SET project1.actor_id = :a"), {'a': OWNER})
        row = conn.execute(text("""
            SELECT count(*) AS passes,
                   count(DISTINCT a.run_id) AS runs
              FROM project1_ai.attempts a
              JOIN project1_ai.runs r ON r.id = a.run_id
             WHERE a.owner_user_id = :a AND r.assessment_id = :s
               AND r.assessment_revision = 38
               AND a.stage = 'BDJ'
               AND a.prompt_version LIKE 'BDJ-OBJECTIVE-%'"""),
            {'a': OWNER, 's': OWNER_ASSESSMENT}).mappings().one()
        conn.rollback()
    return {'passes': int(row['passes']), 'runs': int(row['runs'])}


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------
class Scenario:
    """One confirmed assessment, driven through its own passes."""

    def __init__(self, client: TestClient, holder: dict,
                 ai_processing: dict | None = None):
        self.client = client
        self.holder = holder
        self.fixture = build_fixture(client, ai_processing=ai_processing)
        self.endpoint = ('/api/v1/project1-workflow/assessments/'
                         f"{self.fixture['assessment_id']}/objective-proposals")
        self.query = {'expected_revision': self.fixture['revision'],
                      'context_id': self.fixture['context_id']}
        holder['packet'] = read_packet(self.fixture['assessment_id'],
                                       self.fixture['revision'], TEST_OWNER)

    def listing(self) -> dict:
        return self.client.get(self.endpoint, params=self.query).json()

    def capacity(self) -> dict:
        return self.listing()['capacity']

    def active(self) -> int:
        capacity = self.capacity()
        return capacity['fixed'] + capacity['approved']

    def pass_(self, mode: str = 'varying'):
        self.holder['mode'] = mode
        return self.client.post(self.endpoint + '/evaluate', json=self.query)

    def approve(self, response) -> tuple[int, dict]:
        body = response.json()
        fresh = [p for p in body['proposals'] if p.get('created')]
        if len(fresh) != 1:
            raise SystemExit(f'expected one new proposal, got {body["proposals"]}')
        decided = self.client.post(
            self.endpoint + f"/{fresh[0]['proposal_id']}/decision",
            json={**self.query, 'decision': 'APPROVED'})
        return decided.status_code, {'proposal': fresh[0], 'decision': decided.json()}

    def ledger(self) -> dict:
        return db_snapshot(TEST_OWNER, self.fixture['assessment_id'])


def scenario_a(client) -> dict:
    """6 -> 7 -> 8 -> 9 on one confirmed revision, then refused by capacity."""
    print('\n— A. three approvals on one confirmed revision —')
    holder = {}
    install_provider(holder)
    world = Scenario(client, holder)

    baseline = world.capacity()
    check('A1 baseline is 6 fixed + 0 approved = 6 active, cap 9',
          (baseline['fixed'], baseline['approved'], baseline['active_cap'],
           baseline['remaining']) == (6, 0, 9, 3), baseline)

    before = world.ledger()
    before_proposals = {p['proposal_id'] for p in
                        proposal_snapshot(TEST_OWNER, world.fixture['assessment_id'])}
    check('A2 the ledger is empty for this assessment', not before['attempts'],
          {'attempts': len(before['attempts']), 'runs': len(before['runs'])})

    steps = []
    for step in (1, 2, 3):
        created = world.pass_()
        if created.status_code != 200:
            check(f'A3.{step} pass dispatched', False,
                  {'status': created.status_code, 'body': created.json()})
            break
        status, decided = world.approve(created)
        if status != 200:
            check(f'A3.{step} approval accepted', False, decided['decision'])
            break
        listing = world.listing()
        steps.append({
            'pass': step,
            'proposal_id': decided['proposal']['proposal_id'],
            'objective': decided['proposal']['research_objective'],
            'active': listing['capacity']['fixed'] + listing['capacity']['approved'],
            'capacity': listing['capacity'],
            'generation': {k: listing['generation'][k] for k in
                           ('eligible', 'reason', 'approved', 'pending',
                            'remaining', 'attempts', 'pass_allowance',
                            'passes_since_approval')},
            'execution_mode': created.json()['execution'].get('execution_mode'),
            'attempt_no': created.json()['execution'].get('attempt_no'),
        })
        check(f"A3.{step} active objectives are {6 + step}",
              steps[-1]['active'] == 6 + step, steps[-1])
        # The owner's complaint was a disabled control at 7 of 9. Capacity and
        # eligibility are separate answers and must not be conflated: while a
        # slot remains the control is offered, whatever the attempt history says.
        if step < 3:
            check(f"A3.{step} the generation control stays offered at "
                  f"{6 + step} of 9",
                  steps[-1]['generation']['eligible'] is True
                  and steps[-1]['generation']['reason'] == 'AVAILABLE',
                  steps[-1]['generation'])

    final = world.capacity()
    check('A4 the ceiling is 9 active = 6 fixed + 3 approved',
          (final['fixed'], final['approved'], final['active_cap'],
           final['remaining']) == (6, 3, 9, 0), final)

    reprojected = read_packet(world.fixture['assessment_id'],
                              world.fixture['revision'], TEST_OWNER)
    check('A5 the confirmed source is byte-identical after three approvals',
          reprojected['source_fingerprint'] == holder['packet']['source_fingerprint']
          and reprojected['assessment_revision'] == world.fixture['revision']
          and reprojected['confirmed'] is True,
          {'before': holder['packet']['source_fingerprint'],
           'after': reprojected['source_fingerprint']})

    refused = world.pass_()
    check('A6 a fourth pass is refused by CAPACITY, not by an attempt count',
          refused.status_code == 409
          and refused.json()['detail']['code'] == 'BDJ_OBJECTIVE_CAPACITY_EXHAUSTED',
          {'status': refused.status_code,
           'code': refused.json()['detail'].get('code')})

    eligibility = world.listing()['generation']
    check('A7 the control is withheld for capacity, and says so',
          eligibility['eligible'] is False
          and eligibility['reason'] == 'CAPACITY_EXHAUSTED'
          and eligibility['remaining'] == 0, eligibility)

    after = world.ledger()
    check('A8 exactly three passes and three receipts were recorded',
          len(after['attempts']) == 3 and len(after['receipts']) == 3,
          {'attempts': len(after['attempts']), 'receipts': len(after['receipts'])})
    check('A9 the three passes used slots 1..3 of one execution binding',
          [(a['attempt_slot'], a['attempt_no']) for a in after['attempts']]
          == [(1, 1), (2, 2), (3, 3)],
          [(a['attempt_slot'], a['attempt_no']) for a in after['attempts']])

    proposals = proposal_snapshot(TEST_OWNER, world.fixture['assessment_id'])
    check('A10 three proposals were written, all at the confirmed revision',
          len(proposals) == 3
          and {p['confirmation_revision'] for p in proposals}
          == {world.fixture['revision']},
          [{'revision': p['confirmation_revision'], 'state': p['review_state'],
            'mode': p['execution_mode']} for p in proposals])
    check('A11 nothing that existed before disappeared',
          before_proposals <= {p['proposal_id'] for p in proposals},
          {'before': len(before_proposals), 'after': len(proposals)})

    return {'fixture': world.fixture, 'baseline': baseline, 'steps': steps,
            'final': final, 'ledger': _ledger_view(after)}


def scenario_b(client) -> dict:
    """The reported defect: passes that find no gap must not end the revision.

    Three passes spend the three slots of one execution binding without
    producing a single approval -- exactly revision 38. The fourth pass must
    open a further binding over the *same* confirmed source rather than tell the
    owner to confirm a new revision.
    """
    print('\n— B. three unproductive passes, then a fourth pass —')
    holder = {}
    install_provider(holder)
    world = Scenario(client, holder)

    for step in (1, 2, 3):
        empty = world.pass_('empty')
        check(f'B1.{step} a pass that finds no gap is a complete answer',
              empty.status_code == 200 and empty.json()['proposal_count'] == 0,
              {'status': empty.status_code,
               'count': empty.json().get('proposal_count')})

    spent = world.ledger()
    check('B2 three slots of one binding are spent, with no approval',
          len(spent['attempts']) == 3 and len(spent['runs']) == 1
          and world.active() == 6,
          {'attempts': len(spent['attempts']), 'runs': len(spent['runs']),
           'active': world.active()})

    fourth = world.pass_()
    check('B3 the fourth pass is accepted on the same revision',
          fourth.status_code == 200,
          {'status': fourth.status_code,
           'body': fourth.json() if fourth.status_code != 200 else None})

    reopened = world.ledger()
    bindings = len(reopened['runs'])
    check('B4 the fourth pass opened a second execution binding',
          bindings == 2, {'bindings': bindings,
                          'slots': [(a['attempt_slot'], str(a['run_id'])[:8])
                                    for a in reopened['attempts']]})
    rows = [(a['attempt_slot'], a['attempt_no']) for a in reopened['attempts']]
    first_run = reopened['attempts'][0]['run_id']
    check('B5 the fourth pass reused slot 1 of a new binding, not a spent slot',
          rows == [(1, 1), (2, 2), (3, 3), (1, 1)]
          and reopened['attempts'][3]['run_id'] != first_run,
          {'slots': rows,
           'fourth_run_differs': reopened['attempts'][3]['run_id'] != first_run})
    check('B6 every attempt belongs to the same confirmed revision',
          {a['run_id'] for a in reopened['attempts']} ==
          {r['id'] for r in reopened['runs']}
          and {r['assessment_revision'] for r in reopened['runs']}
          == {world.fixture['revision']},
          {'revisions': [r['assessment_revision'] for r in reopened['runs']]})

    status, decided = world.approve(fourth)
    check('B7 the fourth pass produces an approvable objective',
          status == 200 and world.active() == 7,
          {'status': status, 'active': world.active()})

    # Continue to the ceiling so the run also proves the epoch path can reach it.
    for _ in (8, 9):
        created = world.pass_()
        if created.status_code != 200:
            check('B8 a further pass dispatched', False, created.json())
            break
        world.approve(created)
    check('B8 two further passes reach 9 active across two bindings',
          world.active() == 9, {'active': world.active()})

    final = world.ledger()
    check('B9 six passes, two execution bindings, all append-only',
          len(final['attempts']) == 6 and len(final['runs']) == 2,
          {'attempts': len(final['attempts']), 'runs': len(final['runs'])})

    return {'fixture': world.fixture, 'ledger': _ledger_view(final),
            'active': world.active()}


def scenario_c(client) -> dict:
    """The operational budget: off by default, binding only when adopted."""
    print('\n— C. the operational pass budget —')
    from sitewise.core.config import settings

    holder = {}
    install_provider(holder)
    world = Scenario(client, holder)

    default_allowance = world.listing()['generation']['pass_allowance']
    check('C1 no budget is adopted by default', default_allowance == 0,
          {'pass_allowance': default_allowance})

    settings.project1_objective_pass_budget = 2
    try:
        first = world.pass_()
        check('C2 the first pass under a budget of 2 is accepted',
              first.status_code == 200, first.json())
        status, _ = world.approve(first)
        check('C3 an approval resets the counter to zero',
              status == 200
              and world.listing()['generation']['passes_since_approval'] == 0,
              world.listing()['generation'])

        for step in (2, 3):
            empty = world.pass_('empty')
            check(f'C4.{step} a pass that finds no gap spends budget',
                  empty.status_code == 200,
                  {'status': empty.status_code})

        spent = world.ledger()
        refused = world.pass_('empty')
        check('C5 the third pass since the approval is refused by the budget',
              refused.status_code == 409
              and refused.json()['detail']['code']
              == 'BDJ_OBJECTIVE_ATTEMPT_SLOTS_EXHAUSTED',
              {'status': refused.status_code,
               'code': refused.json()['detail'].get('code'),
               'budget': refused.json()['detail'].get('budget')})
        check('C6 the refusal wrote nothing to the ledger',
              len(world.ledger()['attempts']) == len(spent['attempts']),
              {'before': len(spent['attempts']),
               'after': len(world.ledger()['attempts'])})

        # An operator decision, not a declaration edit: removing the budget
        # restores the pass on the same confirmed source.
        settings.project1_objective_pass_budget = 0
        restored = world.pass_()
        check('C7 withdrawing the budget restores the pass, source unchanged',
              restored.status_code == 200,
              {'status': restored.status_code,
               'body': restored.json() if restored.status_code != 200 else None})
    finally:
        settings.project1_objective_pass_budget = 0

    return {'fixture': world.fixture, 'ledger': _ledger_view(world.ledger())}


def _ledger_view(snapshot: dict) -> dict:
    return {
        'attempts': len(snapshot['attempts']),
        'receipts': len(snapshot['receipts']),
        'runs': len(snapshot['runs']),
        'slots': [(a['attempt_slot'], a['attempt_no']) for a in snapshot['attempts']],
        'bindings': [{'run': str(r['id']), 'revision': r['assessment_revision']}
                     for r in snapshot['runs']],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--keep', action='store_true',
                        help='keep the printed summary (evidence is always written)')
    parser.parse_args()

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    key = install_test_jwks()
    client = client_for(mint(key, subject=TEST_OWNER, email=TEST_EMAIL))

    health = client.get('/health')
    check('the application answers on the pg18 profile', health.status_code == 200,
          {'status': health.status_code,
           'database': PROFILE['M2_DATABASE_URL'].rsplit('/', 1)[-1]})

    owner = owner_context()
    print(f"owner revision 38 (read-only): {owner['passes']} passes across "
          f"{owner['runs']} execution binding(s)")

    scenarios = {'A': scenario_a(client), 'B': scenario_b(client),
                 'C': scenario_c(client)}

    report = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'database': PROFILE['M2_DATABASE_URL'].rsplit('/', 1)[-1],
        'owner_identity': TEST_OWNER,
        'stubbed': ['TokenHarbor (cloud model)', 'Supabase admin identity'],
        'real': ['PostgreSQL 18', 'RLS with actor bound', 'ES256 JWT verification',
                 'M2V2 instrument', 'confirmation', 'business context',
                 'objective route', 'attempt ledger', 'cardinality rules',
                 'decision and admission path'],
        'scenarios': scenarios,
        'owner_revision_38_read_only': owner,
        'checks': CHECKS,
        'passed': all(c['ok'] for c in CHECKS),
    }
    EVIDENCE.write_text(json.dumps(report, indent=2, default=str), encoding='utf-8')

    print()
    print(f"evidence: {EVIDENCE}")
    print(f"checks  : {sum(1 for c in CHECKS if c['ok'])}/{len(CHECKS)} passed")
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
