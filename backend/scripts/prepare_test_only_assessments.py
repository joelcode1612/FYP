"""Create clearly marked TEST ONLY assessments in the running application.

What this prepares, and why each part is needed
-----------------------------------------------
The report requirement is that an owner can open their *normal* application and
see the Adaptive Questionnaire Design cards in both an empty and a populated
state. Neither state exists in the application database today, and neither can
be produced from the UI:

* no assessment has an M2 counterpart (``m2_assessment_links`` is empty), so no
  assessment can carry a routing design at all;
* no business context exists, so even if one did, adoption would be refused as
  ``RD_BINDING_CONTEXT_MISSING``;
* the catalogue holds eight real listings and no test listing, so there is no
  way to create an assessment that is visibly not real.

So this script creates two assessments that are unmistakably fixtures:

``TEST-ONLY-ARD-EMPTY``
    Fixed core only. No routing-design record of any kind, which is the empty
    state of the additional-design section.

``TEST-ONLY-ARD-POP``
    The same fixed core, plus the two kinds of additional design that can
    honestly exist:

    * ``R4-03`` — the real pretest candidate from the cloud round, recorded and
      **left unadopted**. Its recorded semantic state is ``UNRESOLVED``
      (``RD_REDUNDANT_GLOBAL_PREREQUISITE``), so the store itself refuses to
      adopt it; nothing here has to enforce that instruction.
    * one **separately governed TEST ONLY rule**, adopted through
      ``routing_design_store`` with a ``TESTONLY-`` receipt. It exists to prove
      the adoption path writes a rule. It is never applied, because a TEST ONLY
      rule cannot be reported as applied.

What this deliberately does not do
----------------------------------
It does not adopt anything as a scientific decision. No design in this
repository has scientific approval, so a non-test-only adoption would be an
unearned claim. It follows that the populated state shows "Test only" and
"Proposed", and never "In force" — that is the true state, not a defect of the
fixture.

It does not touch ``publication_state`` or ``fielding_state``; both are pinned
to ``DISABLED`` by CHECK constraints on the tables, so customer fielding stays
off by construction.

Idempotence
-----------
Re-running is safe: every object is looked up by its stable identity (property
id, ``(assessment_id, revision)``, ``(call_id, candidate_id)``) and reused. The
business context and confirmation snapshot are append-only by trigger, so they
are never deleted — a second run at the same revision reuses the existing rows.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/prepare_test_only_assessments.py
    backend/.venv/Scripts/python.exe backend/scripts/prepare_test_only_assessments.py \
        --database project1_pg18_migrated_tests --owner-email tabhello1612@gmail.com
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

#: Databases this script may write fixtures into. The authoritative production
#: catalogue is not on the list, and neither is any database whose name does not
#: end in ``_tests``. A fixture written into the wrong database is not something
#: a later reader can distinguish from real data.
ALLOWED_SUFFIX = '_tests'

#: The revision every fixture is created at. The rules are bound to it, so
#: advancing the assessment makes them stale — which is the correct behaviour and
#: is what CP-ARD-32/36 verify.
REVISION = 1

#: Marks every row this script writes. Used as the ``dataset_validation`` value,
#: the ``source_sheet`` and inside ``source_data``, so a reader who finds one of
#: these rows in a query can tell immediately what it is.
MARKER = 'TEST_ONLY_FIXTURE'

TEST_ONLY_PREFIX = 'TEST ONLY — '

#: The pretest candidate retained unadopted. Read from the cloud evidence so the
#: row carries the record the harness actually produced, not a paraphrase of it.
R4_03 = (BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
         / 'cloud_round4c' / 'R4-03.json')

#: Receipts. The TEST ONLY prefix is what ``routing_design_store.adopt`` reads to
#: decide the rule is a fixture; the flag and the receipt must agree in both
#: directions or the store refuses.
REVIEW_RECEIPT = 'REVIEW-ARD-TESTONLY-01'
TEST_ONLY_RECEIPT = 'TESTONLY-ARD-20261129-01'


@dataclass(frozen=True)
class Fixture:
    property_id: str
    title: str
    populated: bool


FIXTURES = (
    Fixture('TEST-ONLY-ARD-EMPTY', TEST_ONLY_PREFIX + 'Adaptive design fixture (empty)', False),
    Fixture('TEST-ONLY-ARD-POP', TEST_ONLY_PREFIX + 'Adaptive design fixture (populated)', True),
)


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------

def _profile_env() -> dict[str, str]:
    """The pg18 profile exactly as the launcher reads it.

    Reading the profile rather than hardcoding credentials means the fixtures are
    created under the same principals the application runs as, so a grant the
    deployment depends on cannot be missed here and fail in the browser instead.
    """
    values: dict[str, str] = {}
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        values[key.strip()] = value.strip()
    return values


def _retarget(values: dict[str, str], database: str) -> dict[str, str]:
    for key in ('DATABASE_URL', 'M2_DATABASE_URL'):
        head, _, _tail = values[key].rpartition('/')
        values[key] = f'{head}/{database}'
    values['M2_EXPECTED_DATABASE'] = database
    return values


def _database_name(url: str) -> str:
    return url.rpartition('/')[2]


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------

def _admin_connect(database: str):
    """A privileged login, for setup only.

    The runtime roles are least-privilege on purpose: ``sitewise_e2e`` cannot
    write ``public.users`` or read ``m2_instrument_versions``. Fixture setup is
    not application behaviour, so it uses the owner login — and the application
    still reads the result as the restricted roles, which is the part that
    matters.
    """
    import psycopg2

    from tests.project1 import _authoritative_db as auth
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT, dbname=database,
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = False
    return conn


# ---------------------------------------------------------------------------
# Identity lookups
# ---------------------------------------------------------------------------

def _owner(cur, email: str) -> str:
    cur.execute('SELECT user_id FROM public.users WHERE lower(email) = lower(%s)',
                (email,))
    row = cur.fetchone()
    if row is None:
        raise SystemExit(f'no application user with email {email!r}; refusing to '
                         'guess which account owns the fixtures')
    return str(row[0])


def _instrument(cur) -> str:
    """The instrument an assessment must reference.

    Chosen by approval state rather than by "the first row": an assessment bound
    to an unauthorised instrument would be a fixture that the application could
    never have produced.
    """
    cur.execute("""
        SELECT id FROM public.m2_instrument_versions
         WHERE approval_state = 'AUTHORIZED'
         ORDER BY created_at DESC LIMIT 1
    """)
    row = cur.fetchone()
    if row is None:
        raise SystemExit('no AUTHORIZED instrument version exists; an assessment '
                         'cannot be created without one')
    return str(row[0])


# ---------------------------------------------------------------------------
# Fixture construction
# ---------------------------------------------------------------------------

def _ensure_property(cur, fixture: Fixture) -> None:
    cur.execute("""
        INSERT INTO sitewise_app.properties
            (id, title, address, city, state, postcode, rental_rm, size_sqft,
             latitude, longitude, property_type, image_url, source_url,
             suitability_score, dataset_validation, source_workbook, source_sheet,
             source_row, source_data)
        VALUES (%s, %s, %s, '', 'FIXTURE', '', 1000, 1000, 0, 0,
                'TEST ONLY (fixture)', NULL, NULL, NULL, %s,
                'NOT_A_CATALOGUE_IMPORT', %s, 0, %s::jsonb)
        ON CONFLICT (id) DO UPDATE
           SET title = EXCLUDED.title,
               dataset_validation = EXCLUDED.dataset_validation,
               source_data = EXCLUDED.source_data
    """, (fixture.property_id, fixture.title,
          'Not a real address. Created by prepare_test_only_assessments.py.',
          MARKER, MARKER,
          json.dumps({'marker': MARKER,
                      'purpose': 'adaptive questionnaire design report verification',
                      'real_listing': False})))


def _ensure_marketplace_assessment(cur, *, owner: str, fixture: Fixture) -> str:
    cur.execute("""
        SELECT assessment_id FROM public.assessment
         WHERE user_id = %s AND property_id = %s
    """, (owner, fixture.property_id))
    row = cur.fetchone()
    if row is not None:
        return str(row[0])

    assessment_id = str(uuid.uuid4())
    # ``status`` stays the ordinary in-progress value: the fixture is marked by
    # its property title, not by a private status the application would have to
    # learn about. A new status value would leak into every reader.
    cur.execute("""
        INSERT INTO public.assessment
            (assessment_id, user_id, property_id, status,
             property_selected_at, created_at, updated_at)
        VALUES (%s, %s, %s, 'in_progress', now(), now(), now())
    """, (assessment_id, owner, fixture.property_id))
    return assessment_id


def _ensure_m2_assessment(cur, *, owner: str, instrument: str,
                          assessment_id: str) -> str:
    """The M2 assessment linked to this marketplace assessment, or a new one.

    Looked up through the link rather than by owner: an owner has several
    assessments and two fixtures, so "the owner's M2 assessment" is ambiguous —
    picking the first one would put one fixture's designs in the other's report.
    """
    cur.execute("""
        SELECT m2_assessment_id FROM public.m2_assessment_links
         WHERE marketplace_assessment_id = %s AND revoked_at IS NULL
    """, (assessment_id,))
    row = cur.fetchone()
    if row is not None:
        return str(row[0])

    m2_id = str(uuid.uuid4())
    cur.execute("""
        INSERT INTO public.m2_assessments
            (id, owner_user_id, instrument_id, revision, confirmed_revision)
        VALUES (%s, %s, %s, %s, %s)
    """, (m2_id, owner, instrument, REVISION, REVISION))
    return m2_id


def _ensure_confirmation(cur, *, owner: str, m2_id: str) -> str:
    cur.execute("""
        SELECT id FROM public.m2_confirmation_snapshots
         WHERE assessment_id = %s AND assessment_revision = %s
    """, (m2_id, REVISION))
    row = cur.fetchone()
    if row is not None:
        return str(row[0])

    confirmation_id = str(uuid.uuid4())
    # The digest is a real sha256 of the snapshot body, not a repeated character:
    # the BCB below is CHECK-constrained to hash to its own packet_hash, and a
    # placeholder digest would make the pair internally inconsistent.
    body = {'fixture': MARKER, 'assessment_id': m2_id,
            'revision': REVISION, 'owner_id': owner}
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    cur.execute("""
        INSERT INTO public.m2_confirmation_snapshots
            (id, assessment_id, assessment_revision, actor_user_id,
             snapshot_json, snapshot_digest, acknowledged_issue_ids)
        VALUES (%s, %s, %s, %s, %s::json, %s, '[]'::json)
    """, (confirmation_id, m2_id, REVISION, owner,
          json.dumps({**body, 'digest': digest}), digest))
    return confirmation_id


def _ensure_context(cur, *, owner: str, m2_id: str, confirmation_id: str,
                    fixture: Fixture) -> str:
    """The business context the adoption binding requires.

    The packet is self-verifying: ``ck_bcb_packet_digest`` requires the canonical
    body to hash to ``packet_hash``, ``ck_bcb_source_binding`` requires every
    denormalised column to agree with the packet, and
    ``ck_bcb_no_downstream_authority`` requires the packet to grant nothing. A
    context that dodged those would let a rule bind to something the application
    could never have built.
    """
    cur.execute("""
        SELECT context_id FROM public.m2_business_contexts
         WHERE assessment_id = %s AND assessment_revision = %s
         ORDER BY created_at DESC LIMIT 1
    """, (m2_id, REVISION))
    row = cur.fetchone()
    if row is not None:
        return str(row[0])

    digest = hashlib.sha256(f'{MARKER}:{fixture.property_id}:{REVISION}'.encode()).hexdigest()
    packet = {
        'identity': {'assessment_id': m2_id, 'owner_id': owner,
                     'tenant_id': f'fixture-{fixture.property_id.lower()}'},
        'confirmation': {'id': confirmation_id, 'revision': REVISION,
                         'digest': digest},
        'schema_version': 'bcb/1',
        'context_version': 'bcb-build/1',
        'concept': {'version': 'fixture-concept-1'},
        'access': {'scope': {'purpose': 'RESEARCH'}},
        'permissions': {'qg_execution': False, 'qj_execution': False,
                        'report_release': False, 'report_admission': False},
    }
    canonical = json.dumps(packet, sort_keys=True, separators=(',', ':'))
    packet_hash = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
    packet['packet_hash'] = packet_hash

    context_id = str(uuid.uuid4())
    cur.execute("""
        INSERT INTO public.m2_business_contexts
            (context_id, assessment_id, owner_user_id, confirmation_id,
             assessment_revision, schema_version, builder_version, purpose,
             tenant_id, concept_version, snapshot_digest, packet_hash,
             canonical_body, packet_json, lifecycle_status, created_at)
        VALUES (%s, %s, %s, %s, %s, 'bcb/1', 'bcb-build/1', 'RESEARCH',
                %s, 'fixture-concept-1', %s, %s, %s, %s::jsonb, 'PERSISTED', now())
    """, (context_id, m2_id, owner, confirmation_id, REVISION,
          packet['identity']['tenant_id'], digest, packet_hash, canonical,
          json.dumps(packet, sort_keys=True)))
    return context_id


def _ensure_link(cur, *, owner: str, m2_id: str, assessment_id: str) -> None:
    cur.execute("""
        SELECT link_id FROM public.m2_assessment_links
         WHERE marketplace_assessment_id = %s AND revoked_at IS NULL
    """, (assessment_id,))
    if cur.fetchone() is not None:
        return
    cur.execute("""
        INSERT INTO public.m2_assessment_links
            (m2_assessment_id, marketplace_assessment_id, user_id, created_by)
        VALUES (%s, %s, %s, %s)
    """, (m2_id, assessment_id, owner, owner))


# ---------------------------------------------------------------------------
# Routing-design records
# ---------------------------------------------------------------------------

def _record_r4_03(*, m2_id: str, context_id: str) -> str | None:
    """Record the real pretest candidate, unadopted.

    The record is read from the cloud evidence rather than reconstructed, so the
    row carries the candidate the harness actually produced. ``semantic_state``
    is not asserted here: ``record_admitted`` derives it from the recorded
    structural validation, and the offline replay of the same record reaches the
    same verdict (``UNRESOLVED``), which is what makes it unadoptable.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from sitewise.project1 import routing_design_store as store

    evidence = json.loads(R4_03.read_text(encoding='utf-8'))
    record = {
        'call_id': evidence['call_id'],
        'configuration_id': evidence['configuration_id'],
        'contract_version': evidence['contract_version'],
        'prompt_version': evidence['prompt_version'],
        'prompt_fingerprint': evidence['prompt_fingerprint'],
        'context_digest': evidence['context_digest'],
        'request_sha256': evidence['request_sha256'],
        # The record really was produced by a provider call; saying otherwise
        # would misreport the evidence. Its *adoption* is what stays absent.
        'answer_origin': evidence.get('answer_origin') or 'CLOUD_PROVIDER',
        'assessment_id': m2_id,
        'assessment_revision': REVISION,
        'business_context_id': context_id,
        'objective_id': (evidence['parsed_response']['proposals'][0]
                         .get('related_objectives') or [None])[0],
        'question_id': evidence['parsed_response']['proposals'][0]['related_questions'][0],
        'question_version': None,
        'parsed_response': evidence['parsed_response'],
        'structural_validation': evidence['structural_validation'],
        'reference_comparison': evidence.get('reference_comparison') or [],
    }

    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            from sqlalchemy import text
            row = session.execute(text("""
                SELECT id FROM project1.routing_design_candidates
                 WHERE call_id = :call AND candidate_id = :cand
            """), {'call': record['call_id'],
                   'cand': evidence['parsed_response']['proposals'][0]['candidate_id']}
            ).first()
            if row is not None:
                return str(row[0])
            written = store.record_admitted(session, record)
            session.commit()
    finally:
        engine.dispose()
    return written[0] if written else None


def _test_only_candidate(*, m2_id: str, context_id: str) -> str:
    """A candidate that exists only so the adoption path can be exercised.

    Its prose says so. It makes no research claim, and its ``answer_origin`` is
    ``TEST_ONLY_FIXTURE`` rather than ``CLOUD_PROVIDER``, because no provider
    produced it — a fixture that claimed a cloud origin would corrupt any later
    count of real dispatches.
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sitewise.project1 import routing_design_semantics as SEM
    from sitewise.project1 import routing_design_store as store

    class _Condition:
        __slots__ = ('fact', 'operator', 'values')

        def __init__(self, fact, operator, values):
            self.fact, self.operator, self.values = fact, operator, tuple(values)

    question_id = 'Q05'
    conditions = [_Condition('Q02_VISIBLE', 'IS_TRUE', ()),
                  _Condition('Q04_ANSWER', 'EQ', ('SUBSTANTIVE_NONZERO',))]
    effect = 'ADMIT'

    # The semantic verdict is computed with the contract's own assessor, not
    # asserted. If it came back non-VALID the store would refuse the adoption,
    # and the script would fail here rather than leave a fixture that cannot be
    # adopted while claiming it was.
    verdict = SEM.assess_relationship(question_id=question_id,
                                      conditions=conditions,
                                      routing_effect=effect)
    if list(verdict.defects):
        raise SystemExit('the TEST ONLY fixture is not semantically valid '
                         f'({list(verdict.defects)}); refusing to adopt it')

    candidate_id = 'TESTONLY-ARD-Q05-ROUTING'
    payload = {
        'candidate_id': candidate_id,
        'contract_version': 'p1-routing-design/1.2',
        'design_title': (TEST_ONLY_PREFIX + 'exercise the engine: admit Q05 only '
                         'when the presence question is shown and existing use is '
                         'substantive'),
        'related_objectives': ['TEST-OBJ-A4'],
        'related_questions': [question_id],
        'research_contribution': ('None. This design exists to exercise the '
                                  'adoption and rule-writing path, and it makes '
                                  'no research claim.'),
        'research_limitation': ('It is a fixture. It is never applied to a '
                                'respondent and must not be read as an adaptive '
                                'design decision.'),
        'cause_conditions': [
            {'fact': 'Q02_VISIBLE', 'operator': 'IS_TRUE', 'values': []},
            {'fact': 'Q04_ANSWER', 'operator': 'EQ',
             'values': ['SUBSTANTIVE_NONZERO']},
        ],
        'logical_operator': 'ALL',
        'routing_effects': [{'question_id': question_id, 'effect': effect}],
        'measurement_implications': ('None. A fixture does not change a '
                                     'denominator.'),
        'scientific_uncertainties': ('Not assessed. A fixture is not a '
                                     'scientific proposal.'),
    }
    record = {
        'call_id': 'TESTONLY-ARD-01',
        'configuration_id': 'TEST-ONLY-FIXTURE',
        'contract_version': 'p1-routing-design/1.2',
        'prompt_version': 'TEST-ONLY-NO-PROMPT',
        'prompt_fingerprint': hashlib.sha256(b'no prompt: fixture').hexdigest(),
        'context_digest': hashlib.sha256(f'fixture:{m2_id}'.encode()).hexdigest(),
        'request_sha256': hashlib.sha256(
            f'fixture:{candidate_id}:{m2_id}'.encode()).hexdigest(),
        'answer_origin': MARKER,
        'assessment_id': m2_id,
        'assessment_revision': REVISION,
        'business_context_id': context_id,
        'objective_id': 'TEST-OBJ-A4',
        'question_id': question_id,
        'question_version': None,
        'parsed_response': {'proposals': [payload]},
        'structural_validation': [{
            'candidate_id': candidate_id, 'decision': 'PROPOSE',
            'outcome': 'ACCEPTED', 'codes': [], 'defects': [],
            'semantics': {'semantic_state': 'VALID',
                          'facts_read': [c.fact for c in conditions],
                          'logical_operator': 'ALL',
                          'effects': [{'question_id': question_id,
                                       'effect': effect}],
                          'note': ('Computed by '
                                   'routing_design_semantics.assess_relationship '
                                   'on the conditions above.')},
        }],
        'reference_comparison': [],
    }

    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            row = session.execute(text("""
                SELECT id FROM project1.routing_design_candidates
                 WHERE call_id = :call AND candidate_id = :cand
            """), {'call': record['call_id'], 'cand': candidate_id}).first()
            if row is not None:
                return str(row[0])
            written = store.record_admitted(session, record)
            session.commit()
    finally:
        engine.dispose()
    if not written:
        raise SystemExit('the TEST ONLY candidate was not persisted')
    return written[0]


def _adopt_test_only(*, owner: str, m2_id: str, candidate_id: str) -> str:
    """Review then adopt, through the store, with a TEST ONLY receipt.

    Deliberately not a direct INSERT into the rules table: the point of the
    fixture is to prove the governed path writes a rule, so it has to go through
    the same transitions the API does. ``begin_review`` is not optional —
    ``adopt`` refuses a ``CANDIDATE``.
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sitewise.db.m2_session import m2_session_for
    from sitewise.project1 import routing_design_binding as binding_resolver
    from sitewise.project1 import routing_design_store as store

    actor = f'user:{owner}'
    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            row = session.execute(text("""
                SELECT status FROM project1.routing_design_candidates
                 WHERE id = CAST(:id AS uuid)
            """), {'id': candidate_id}).scalar_one()

            if row != store.STATUS_ADOPTED:
                if row == store.STATUS_CANDIDATE:
                    store.begin_review(session, candidate_id, actor=actor,
                                       receipt=REVIEW_RECEIPT)
                    session.commit()

                # The binding is resolved from the database, exactly as the route
                # does it: nothing about what the rule applies to is supplied here.
                with m2_session_for(uuid.UUID(owner)) as m2:
                    assessment = binding_resolver.load_assessment(
                        m2, assessment_id=uuid.UUID(m2_id),
                        owner_user_id=uuid.UUID(owner))
                    candidate = store._load(session, candidate_id)
                    binding = binding_resolver.resolve(m2, assessment=assessment,
                                                       candidate=candidate)
                missing = binding_resolver.unresolved(binding)
                if missing:
                    raise SystemExit(f'the fixture binding is unresolved: {missing}')

                store.adopt(session, candidate_id, actor=actor,
                            receipt=TEST_ONLY_RECEIPT, binding=binding,
                            stimulus_versions=binding_resolver.stimulus_versions(
                                candidate),
                            test_only=True)
                session.commit()

            return session.execute(text("""
                SELECT r.id FROM project1.routing_design_rules r
                 WHERE r.candidate_id = CAST(:id AS uuid) AND r.status = 'ACTIVE'
            """), {'id': candidate_id}).scalar_one()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default=None,
                        help='database to write fixtures into (default: the profile)')
    parser.add_argument('--owner-email', default='tabhello1612@gmail.com',
                        help='the account that will sign in and see the fixtures')
    args = parser.parse_args()

    env = _profile_env()
    database = args.database or _database_name(env['DATABASE_URL'])
    if not database.endswith(ALLOWED_SUFFIX):
        raise SystemExit(f'refusing to write fixtures into {database!r}: only '
                         f'databases ending in {ALLOWED_SUFFIX!r} are permitted')
    env = _retarget(env, database)
    for key, value in env.items():
        os.environ[key] = value

    conn = _admin_connect(database)
    summary: list[dict] = []
    try:
        with conn.cursor() as cur:
            owner = _owner(cur, args.owner_email)
            instrument = _instrument(cur)

            for fixture in FIXTURES:
                _ensure_property(cur, fixture)
                assessment_id = _ensure_marketplace_assessment(
                    cur, owner=owner, fixture=fixture)
                m2_id = _ensure_m2_assessment(cur, owner=owner,
                                              instrument=instrument,
                                              assessment_id=assessment_id)
                _ensure_link(cur, owner=owner, m2_id=m2_id,
                             assessment_id=assessment_id)
                confirmation_id = _ensure_confirmation(cur, owner=owner, m2_id=m2_id)
                context_id = _ensure_context(
                    cur, owner=owner, m2_id=m2_id,
                    confirmation_id=confirmation_id, fixture=fixture)
                summary.append({
                    'fixture': fixture, 'assessment_id': assessment_id,
                    'm2_id': m2_id, 'context_id': context_id,
                })
        conn.commit()

        # Routing records are written through the store on a separate connection,
        # under the application role — the same path the harness uses.
        populated = next(s for s in summary if s['fixture'].populated)
        r4_03 = _record_r4_03(m2_id=populated['m2_id'],
                              context_id=populated['context_id'])
        fixture_candidate = _test_only_candidate(m2_id=populated['m2_id'],
                                                 context_id=populated['context_id'])
        rule_id = _adopt_test_only(owner=owner, m2_id=populated['m2_id'],
                                   candidate_id=fixture_candidate)
        populated['r4_03'] = r4_03
        populated['test_only_candidate'] = fixture_candidate
        populated['test_only_rule'] = rule_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f'database   {database}')
    print(f'owner      {args.owner_email}  {owner}')
    print(f'instrument {instrument}')
    print(f'revision   {REVISION}')
    print()
    for row in summary:
        fixture = row['fixture']
        print(f"{fixture.property_id}  {'populated' if fixture.populated else 'empty'}")
        print(f"  property      {fixture.title}")
        print(f"  assessment    {row['assessment_id']}")
        print(f"  m2 assessment {row['m2_id']}")
        print(f"  context       {row['context_id']}")
        if fixture.populated:
            print(f"  R4-03 candidate   {row['r4_03']}  (unadopted)")
            print(f"  TEST ONLY rule    {row['test_only_rule']}")
        print(f"  open at       http://127.0.0.1:8093/?id={fixture.property_id}"
              '&stage=assessment_report')
        print()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
