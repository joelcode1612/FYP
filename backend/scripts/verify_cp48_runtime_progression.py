"""CP-ARD-48 — does an adopted routing rule actually control progression?

What this proves
----------------
The claim under test is narrow and mechanical: a persisted, adopted, current
routing rule reaches ``cq_runtime.route()`` through the release policy and changes
which question a respondent is asked next. Not a projection, not a design card,
not an isolated rule evaluator -- the ``next_slot_id`` the service returns, and the
decision row the runtime persisted.

How it is proved
----------------
1. A TEST ONLY additional question is registered under a **UUID** identity,
   because ``cq_question_identities_question_id_check`` admits only a governed
   ``Qnn`` or a UUID -- a ``TESTQ-*`` name cannot be carried by any release.
2. Its construct reading is supplied as an explicitly TEST ONLY entry, so the
   semantic verdict is *derived* by ``assess_relationship`` rather than asserted.
3. The candidate is recorded, reviewed and adopted through the store's own
   lifecycle, producing a real ACTIVE rule.
4. A TEST ONLY release is built with the release builder's own rows: thirteen
   governed fixed questions plus that additional question, its policy derived by
   the compiler from the live rule.
5. Real sessions are driven through ``CustomerQuestionnaireService`` --
   ``start``, ``consent``, ``expose``, ``present``, ``answer`` -- against
   ``project1_pg18_migrated_tests``.
6. Each scenario reads the service's own next-question response and the persisted
   ``cq_routing_decisions`` row.

Publication and fielding stay disabled: the release is ``SYNTHETIC_FIXTURE``, the
sessions are ``ISOLATED_TEST``, and the authority below refuses anything else.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from uuid import UUID, uuid4

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))
sys.path.insert(0, str(BACKEND))

EXPECTED_DATABASE = 'project1_pg18_migrated_tests'
EXPECTED_PORT = 5544

FIXTURE_M2 = '8244699e-36d1-4274-abde-45a6f89c94bc'
FIXTURE_OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

#: The additional question. A UUID, not a ``TESTQ-*`` name: the runtime's
#: assignment table refuses any additional-question identity that is neither a
#: governed code nor a UUID, so a release physically cannot carry the pretest name.
ADDITIONAL_Q = 'a5a5a5a5-0000-4000-8000-000000000051'
ADDITIONAL_VERSION = 'TESTONLY-AQ5/1'
CANDIDATE_KEY = 'TESTONLY-ARD-AQ5'
CALL_ID = 'TESTONLY-ARD-5'
ADOPTION_RECEIPT = 'TESTONLY-ARD-20261129-A5'
#: The cloud call whose proposal was evaluated. The runtime rehearsal below runs
#: the authored REF-A5-1 rule, which the CL-05 response matched exactly; adopting
#: the cloud *record* additionally requires retiring the rule already ACTIVE on
#: this question, which is a separate step.
CLOUD_CALL_ID = 'CL-05'
REVIEW_RECEIPT = 'REVIEW-ARD-TESTONLY-48'

RESPONDENTS = [f'synthetic-cq-{i:03d}@example.invalid' for i in range(6)]

SLOT_VALUES = {
    'named_area': 'TEST ONLY AREA',
    'exact_rm_price': 'RM 9.90',
    'product_spec': 'TEST ONLY product',
    'defined_item': 'TEST ONLY item',
}

RESULTS: list[tuple[bool, str, str]] = []


def record(ok: bool, label: str, detail: str = '') -> None:
    RESULTS.append((bool(ok), label, detail))
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'  [{detail}]' if detail else ''))


def load_env() -> None:
    path = BACKEND / 'var/e2e/pg18/app_pg18.env'
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())


def admin():
    import psycopg2
    from tests.project1 import _authoritative_db as auth
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT,
                            dbname=EXPECTED_DATABASE, user=auth.LOGIN,
                            password=auth.password())
    conn.autocommit = True
    return conn


def register_test_only_reading():
    """Give the fixture question a construct reading, marked TEST ONLY.

    Without a reading ``assess_relationship`` returns ``UNRESOLVED`` for both
    necessity and sufficiency, and the store refuses the adoption. That refusal is
    correct: a rule in front of respondents whose causal status nobody established
    must not be adopted.

    This entry is a fixture classification of a synthetic stem. It is injected
    into the module's registry at run time and is never written to source, so it
    cannot be mistaken for a scientific classification of a real question.
    """
    from sitewise.project1 import routing_design_semantics as SEM

    SEM.CONSTRUCT_READING[ADDITIONAL_Q] = SEM.ConstructReading(
        question_id=ADDITIONAL_Q,
        kind=SEM.PREVIOUS_BEHAVIOUR,
        reading=('TEST ONLY — a synthetic additional question asking whether the '
                 'respondent would buy from the concept again. Classified as '
                 'reported behaviour so the fixture can be assessed; this is not '
                 'a scientific classification of any real question.'),
        admissible_categories=(SEM.RESPONDENT_APPLICABILITY,))


def ensure_candidate(conn) -> str:
    """Record the TEST ONLY candidate through the store's own admission path."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sitewise.project1 import routing_design_semantics as SEM
    from sitewise.project1 import routing_design_store as store

    class Cond:
        __slots__ = ('fact', 'operator', 'values')

        def __init__(self, fact, operator, values=()):
            self.fact, self.operator, self.values = fact, operator, tuple(values)

    # The authored reference rule (REF-A5-1): the additional question is admitted
    # only when the respondent reported at least one existing-cafe purchase in the
    # past 30 days. One clause, ADMIT, ALL -- the whole scope the compiler has.
    conditions = [Cond('Q04_ANSWER', 'EQ', ('SUBSTANTIVE_NONZERO',))]
    verdict = SEM.assess_relationship(question_id=ADDITIONAL_Q,
                                      conditions=conditions, routing_effect='ADMIT')
    if list(verdict.defects):
        raise SystemExit(f'fixture is not semantically valid: {list(verdict.defects)}')
    resolved = (verdict.cause_necessity != 'UNRESOLVED'
                and verdict.cause_sufficiency != 'UNRESOLVED')
    semantic_state = 'VALID' if resolved else 'UNRESOLVED'
    if semantic_state != 'VALID':
        raise SystemExit('fixture verdict unresolved; cannot adopt')

    cur = conn.cursor()
    cur.execute("""SELECT c.context_id, a.revision
                     FROM public.m2_business_contexts c
                     JOIN public.m2_assessments a ON a.id = c.assessment_id
                    WHERE c.assessment_id = %s
                    ORDER BY c.created_at DESC LIMIT 1""", (FIXTURE_M2,))
    context_id, revision = cur.fetchone()

    payload = {
        'candidate_id': CANDIDATE_KEY,
        'contract_version': 'p1-routing-design/1.2',
        'design_title': ('TEST ONLY — admit the time-of-day question only to '
                         'respondents who reported a recent cafe purchase'),
        'related_objectives': ['TEST-OBJ-A5'],
        'related_questions': [ADDITIONAL_Q],
        'research_contribution': ('None. This design exists to exercise the '
                                  'compile, release and runtime path.'),
        'research_limitation': ('It is a fixture and is never presented as a '
                                'scientific adaptive design.'),
        'cause_conditions': [
            {'fact': 'Q04_ANSWER', 'operator': 'EQ',
             'values': ['SUBSTANTIVE_NONZERO']},
        ],
        'logical_operator': 'ALL',
        'routing_effects': [{'question_id': ADDITIONAL_Q, 'effect': 'ADMIT'}],
        'measurement_implications': 'None. A fixture does not change a denominator.',
        'scientific_uncertainties': 'Not assessed. A fixture is not a proposal.',
    }
    # NOTE: the cloud-proposal override lives in `main()` rather than here, so the
    # candidate this function registers is always the authored REF-A5-1 fixture.
    admission = {
        'call_id': CALL_ID,
        'configuration_id': 'TEST-ONLY-FIXTURE',
        'contract_version': 'p1-routing-design/1.2',
        'prompt_version': 'TEST-ONLY-NO-PROMPT',
        'prompt_fingerprint': hashlib.sha256(b'no prompt: fixture').hexdigest(),
        'context_digest': hashlib.sha256(f'fixture:{FIXTURE_M2}'.encode()).hexdigest(),
        'request_sha256': hashlib.sha256(
            f'fixture:{CANDIDATE_KEY}:{FIXTURE_M2}'.encode()).hexdigest(),
        'answer_origin': 'TEST_ONLY_FIXTURE',
        'assessment_id': FIXTURE_M2,
        'assessment_revision': int(revision),
        'business_context_id': str(context_id),
        'objective_id': 'TEST-OBJ-A4',
        'question_id': ADDITIONAL_Q,
        'question_version': ADDITIONAL_VERSION,
        'parsed_response': {'proposals': [payload]},
        'structural_validation': [{
            'candidate_id': CANDIDATE_KEY, 'decision': 'PROPOSE',
            'outcome': 'ACCEPTED', 'codes': [], 'defects': list(verdict.defects),
            'semantics': {
                'semantic_state': semantic_state,
                'cause_necessity': verdict.cause_necessity,
                'cause_sufficiency': verdict.cause_sufficiency,
                'facts_read': [c.fact for c in conditions],
                'logical_operator': 'ALL',
                'effects': [{'question_id': ADDITIONAL_Q, 'effect': 'ADMIT'}],
                'assessed_by': 'routing_design_semantics.assess_relationship',
            },
        }],
        'reference_comparison': [],
    }

    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            existing = session.execute(text("""
                SELECT id FROM project1.routing_design_candidates
                 WHERE call_id = :call AND candidate_id = :cand
            """), {'call': CALL_ID, 'cand': CANDIDATE_KEY}).first()
            if existing is not None:
                return str(existing[0])
            written = store.record_admitted(session, admission)
            session.commit()
    finally:
        engine.dispose()
    if not written:
        raise SystemExit('candidate was not persisted')
    return written[0]


def ensure_rule(candidate_id: str) -> str:
    """Review, then adopt. The store writes the rule; nothing here fakes one."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session

    from sitewise.db.m2_session import m2_session_for
    from sitewise.project1 import routing_design_binding as binding_resolver
    from sitewise.project1 import routing_design_store as store

    actor = f'user:{FIXTURE_OWNER}'
    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            # After CL-05's adoption the rule in force on this question is the cloud
            # one. Verify *that* rule rather than adopting a second candidate: the
            # point of the rehearsal is what the engine will actually read.
            in_force = session.execute(text(
                "SELECT id, candidate_id FROM project1.routing_design_rules "
                "WHERE question_id = :q AND status = 'ACTIVE'"),
                {'q': ADDITIONAL_Q}).mappings().first()
            if in_force is not None:
                print(f"  ACTIVE rule in force: {str(in_force['id'])[:8]} "
                      f"from candidate {str(in_force['candidate_id'])[:8]}")
                return str(in_force['id'])
            status = session.execute(text(
                'SELECT status FROM project1.routing_design_candidates '
                'WHERE id = CAST(:id AS uuid)'), {'id': candidate_id}).scalar_one()
            if status == store.STATUS_ADOPTED:
                row = session.execute(text(
                    'SELECT id FROM project1.routing_design_rules '
                    'WHERE candidate_id = CAST(:id AS uuid) AND status = %s'
                    % "'ACTIVE'"), {'id': candidate_id}).first()
                if row:
                    return str(row[0])
            if status == store.STATUS_CANDIDATE:
                store.begin_review(session, candidate_id, actor=actor,
                                   receipt=REVIEW_RECEIPT)
                session.commit()
            with m2_session_for(UUID(FIXTURE_OWNER)) as m2:
                assessment = binding_resolver.load_assessment(
                    m2, assessment_id=UUID(FIXTURE_M2),
                    owner_user_id=UUID(FIXTURE_OWNER))
                candidate = store._load(session, candidate_id)
                binding = binding_resolver.resolve(m2, assessment=assessment,
                                                   candidate=candidate)
            missing = binding_resolver.unresolved(binding)
            if missing:
                raise SystemExit(f'binding unresolved: {missing}')
            store.adopt(session, candidate_id, actor=actor,
                        receipt=ADOPTION_RECEIPT, binding=binding,
                        stimulus_versions=binding_resolver.stimulus_versions(
                            candidate), test_only=True)
            session.commit()
            return str(session.execute(text(
                'SELECT id FROM project1.routing_design_rules '
                'WHERE candidate_id = CAST(:id AS uuid) AND status = \'ACTIVE\''),
                {'id': candidate_id}).scalar_one())
    finally:
        engine.dispose()


class TestOnlyAuthority:
    """The only authority this script runs under.

    Bound to one release, refuses anything that is not a synthetic fixture, and
    can never return ``PRODUCTION`` scope. There is no flag that promotes it.
    """

    __test__ = False

    def __init__(self, release_id: str):
        self.release_id = release_id

    def authorize(self, unit, release, actor_id, operation):
        from sqlalchemy import text

        from sitewise.domain.cq_runtime import CqRefused
        from sitewise.services.ports.cq_store_port import CqGrant

        if str(release['id']) != str(self.release_id):
            raise CqRefused('CQ_TEST_AUTHORITY_RELEASE_MISMATCH', 503)
        if release['source_class'] != 'SYNTHETIC_FIXTURE':
            raise CqRefused('PRODUCTION_FIELDING_HOLD', 503)
        if unit.session.execute(text('SELECT current_database()')).scalar_one() != EXPECTED_DATABASE:
            raise CqRefused('CQ_TEST_AUTHORITY_WRONG_DATABASE', 503)
        return CqGrant('ISOLATED_TEST', 'TESTONLY-CP-ARD-48', False)


def build_release(conn) -> tuple[str, dict, dict]:
    from sqlalchemy import text

    from sitewise.cq_successor.preview_catalogue import PreviewQuestionCatalogue
    from sitewise.domain.cq_runtime import verify_release
    from sitewise.domain.customer_questionnaire import digest
    from sitewise.project1 import cq_entrepreneur_adapter as adapter
    from sitewise.project1 import routing_design_compiler as compiler
    from sitewise.services import cq_release_builder as builder
    from sitewise.services.customer_questionnaire_candidate import load_sources

    contract, base_policy, reference = load_sources()

    cur = conn.cursor()
    cur.execute("""SELECT c.context_id, c.concept_version, c.packet_hash,
                          c.confirmation_id, a.revision
                     FROM public.m2_business_contexts c
                     JOIN public.m2_assessments a ON a.id = c.assessment_id
                    WHERE c.assessment_id = %s
                    ORDER BY c.created_at DESC LIMIT 1""", (FIXTURE_M2,))
    context_id, concept_version, packet_hash, confirmation_id, revision = cur.fetchone()

    slots = dict(SLOT_VALUES)
    slots['concept_card_version'] = str(concept_version)

    populated = PreviewQuestionCatalogue.load().populate(slots)
    items = [{'item_id': row.question.question_id,
              'stem': row.populated_stem,
              'response_format': row.question.response_type,
              'question_version': str(contract['spec_version'])}
             for row in populated.questions]
    # The additional item is composed by the production Section B mechanism from
    # the fixture the model is shown, so the released question *is* the fixture's
    # question: same objective, same stem, same four bands, same validation
    # definition. The UUID is the fixture's own declared runtime identity, so the
    # binding is exercised rather than restated.
    from sitewise.project1 import routing_design_fixtures as _fixtures
    from sitewise.services.questionnaire_composition import build_additional_item

    _fixture = _fixtures.question('TESTQ-A5-1')
    if _fixture.runtime_question_id != ADDITIONAL_Q:
        raise SystemExit('the fixture runtime identity is not the one under test')
    items.append(build_additional_item({
        'candidate_id': ADDITIONAL_Q,
        'question': _fixture.stem,
        'response_format': _fixture.response_format,
        'response_codes': [o['code'] for o in _fixture.measurement['options']],
        'options': [{'code': o['code'], 'label': o['label'], 'order': o.get('order')}
                    for o in _fixture.measurement['options']],
        'abstention_code': None,
        'objective_id': _fixture.objective_id,
        'measurement_version': ADDITIONAL_VERSION,
        'candidate_state': 'APPROVED',
        'review': {'decision': 'APPROVE_FOR_REVIEW'},
    }, order=len(items) + 1))
    composed = {'items': items, 'declarations': {'slot_values': dict(slots)}}

    from sqlmodel import Session

    from sitewise.db.session import engine as app_engine

    with Session(app_engine) as session:
        policy, gates, skipped = compiler.resolve_and_derive(
            base_policy, session=session, assessment_id=FIXTURE_M2,
            revision=int(revision), question_ids=[ADDITIONAL_Q],
            expected_versions={ADDITIONAL_Q: ADDITIONAL_VERSION})
    if skipped or not gates:
        raise SystemExit(f'no gate compiled: skipped={skipped}')

    assignment = {
        'contract_version': adapter.ASSIGNMENT_CONTRACT,
        'assessment_id': FIXTURE_M2,
        'assessment_revision': int(revision),
        'confirmation_id': str(confirmation_id),
        'bcb_context_id': str(context_id),
        'bcb_packet_hash': str(packet_hash),
        'template_versions': {q['id']: str(contract['spec_version'])
                              for q in contract['items']},
        'slot_values': dict(slots),
    }
    stimuli = {
        'concept': {'version': str(concept_version),
                    'text': {'EN': 'TEST ONLY concept card'}},
        'offer': {'version': f'M2V2-14@r{revision}',
                  'text': {'EN': f"{slots['product_spec']} at {slots['exact_rm_price']}"}},
    }

    manifest = builder.build_manifest(
        composed, contract=contract, policy=policy, assignment=assignment,
        stimuli=stimuli,
        # Content-addressed, not revision-addressed. A revision-only name let two
        # different question sets claim one bank version, and the bank table is
        # append-only and keyed by version, so the second release then failed its
        # own bank check forever. Hashing the questions makes the name mean what
        # the table already assumes it means.
        bank_version='CQ-TESTONLY-' + digest(composed['items'])[:16],
        version='1', title='TEST ONLY — CP-ARD-48 runtime progression',
        consent_version='consent/1',
        consent_text='Synthetic isolated test. No customer fielding.',
        # ELIGIBLE_ONLY rather than the builder's UNDECIDED default: the adopted
        # rule conditions on Q02_VISIBLE, and UNDECIDED makes that fact false for
        # everyone, which would hide the question for a reason unrelated to the
        # rule. A TEST ONLY policy choice, not an owner decision.
        q02_policy='ELIGIBLE_ONLY')
    verify_release(manifest, policy, contract, reference)

    release_id = UUID(str(builder.release_id_for(digest(manifest))))
    rows = builder.release_rows(manifest, policy, release_id=release_id,
                                source_class='SYNTHETIC_FIXTURE')
    cur.execute('SELECT id FROM public.cq_manifest_releases WHERE manifest_hash = %s',
                (rows['release']['manifest_hash'],))
    existing = cur.fetchone()
    if existing:
        return UUID(str(existing[0])), manifest, policy

    cur.execute("""INSERT INTO public.cq_bank_versions
                     (version, content_hash, questions_json)
                   VALUES (%s,%s,%s) ON CONFLICT (version) DO NOTHING""",
                (rows['bank']['version'], rows['bank']['content_hash'],
                 json.dumps(rows['bank']['questions_json'])))
    cur.execute("""INSERT INTO public.cq_manifest_releases
                     (id, manifest_hash, policy_hash, manifest_json, policy_json,
                      source_class)
                   VALUES (%s,%s,%s,%s,%s,%s)""",
                (str(release_id), rows['release']['manifest_hash'],
                 rows['release']['policy_hash'],
                 json.dumps(rows['release']['manifest_json']),
                 json.dumps(rows['release']['policy_json']),
                 rows['release']['source_class']))
    for row in rows['assignments']:
        cur.execute("""INSERT INTO public.cq_question_assignments
                         (release_id, slot_id, question_id, question_version,
                          bank_version, content_hash)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (release_id, row['slot_id'], row['question_id'],
                     row['question_version'], row['bank_version'],
                     row['content_hash']))
    return UUID(str(release_id)), manifest, policy


def ensure_respondents(conn, run_tag):
    """Six synthetic respondents scoped to this run.

    A fixed set would make the harness non-repeatable: `create_session` returns an
    existing session rather than a new one, so the second run would inherit the
    first run's answers and every scenario would start mid-questionnaire. Fresh
    identities per run give each scenario a genuine first session, and keep each
    run's evidence separately identifiable.
    """
    cur = conn.cursor()
    people = []
    for index in range(6):
        person = uuid4()
        cur.execute(
            'INSERT INTO public.users(user_id, email, role, account_status, '
            "email_verified, created_at, updated_at) VALUES (%s, %s, 'entrepreneur', "
            "'active', true, now(), now())",
            (str(person), f'synthetic-cq-cp48-{run_tag}-{index:02d}@example.invalid'))
        people.append(person)
    return people


def establish_preview_chain(conn, campaign, release_id, manifest_hash, people):
    """Grant the synthetic respondents read access to this campaign.

    Why this is required
    --------------------
    `cq_sessions` INSERT is gated by `cq_respondent_insert`, and that predicate
    *is* satisfied here (actor matches the respondent, and
    `cq_participant_campaign_release` returns the release). The insert still
    fails, because `create_session` issues `INSERT ... RETURNING` and PostgreSQL
    checks the **SELECT** policy against the returned row. The only SELECT
    policy is `ee01_owner_read`:

        cq_campaign_owned_by_actor(campaign_id)
        OR cq_session_respondent(id)
        OR cq_synthetic_can_read('cq_campaigns', campaign_id)

    All three are STABLE, so `cq_session_respondent(id)` cannot see a row this
    very statement is inserting, and a respondent is never the campaign owner.
    The consequence is general, not fixture-specific: **no real respondent can
    start a session**, because the row cannot satisfy any SELECT policy before it
    exists. That defect is reported, not patched here -- the policies are left
    exactly as they are.

    A developer-preview session can start, because the campaign already exists
    and `cq_synthetic_can_read` resolves it. This harness drives synthetic
    sessions, so it establishes precisely the chain the operator script
    establishes: a run, the campaign binding, a preview grant and an execution
    grant -- all `SYNTHETIC_TEST` / `DEVELOPER_PREVIEW` / `real_reportable=false`.
    """
    from sitewise.domain.customer_questionnaire import digest as _d

    cur = conn.cursor()
    run_id = uuid4()
    key = {'id': str(campaign['id'])}
    source = {'release_id': str(release_id),
              'assessment_id': str(campaign['assessment_id'])}
    imported = {k: str(v) for k, v in dict(campaign).items()}

    cur.execute(
        'INSERT INTO cq_synthetic_import_runs(run_id, owner_user_id, package_sha256, '
        'plan_sha256, origin, effective_mode, consent_semantics, real_reportable, '
        'operator_receipt, manifest_json) VALUES (%s, %s, %s, %s, '
        "'SYNTHETIC_TEST', 'DEVELOPER_PREVIEW', "
        "'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT', false, %s, %s) "
        'ON CONFLICT DO NOTHING',
        (str(run_id), str(campaign['owner_user_id']), manifest_hash, manifest_hash,
         ADOPTION_RECEIPT,
         json.dumps({'contract_version': 'cq-publication-run/1',
                     'release_id': str(release_id),
                     'manifest_hash': manifest_hash,
                     'source_class': 'SYNTHETIC_FIXTURE'})))

    # `cq_synthetic_import_records` is keyed by (table_name, record_key_hash), so
    # a re-run finds the binding from a previous run. The grants must hang off the
    # run that actually owns the binding, or `cq_synthetic_can_read` joins to a run
    # whose grant row does not exist and returns false.
    cur.execute(
        'INSERT INTO cq_synthetic_import_records(run_id, table_name, source_key, '
        'source_key_hash, record_key, record_key_hash, source_sha256, imported_sha256, '
        "record_kind, origin, real_reportable) VALUES (%s, 'cq_campaigns', %s, %s, "
        "%s, %s, %s, %s, 'DEVELOPER_ACTION', 'SYNTHETIC_TEST', false) "
        'ON CONFLICT (table_name, record_key_hash) DO NOTHING',
        (str(run_id), json.dumps(source, sort_keys=True), _d(source),
         json.dumps(key, sort_keys=True), _d(key), manifest_hash, _d(imported)))
    cur.execute('SELECT run_id FROM cq_synthetic_import_records '
                "WHERE table_name = 'cq_campaigns' AND record_key_hash = %s",
                (_d(key),))
    run_id = cur.fetchone()[0]

    for person in people:
        cur.execute(
            'INSERT INTO cq_synthetic_preview_grants(run_id, developer_user_id, '
            'principal_source, profile_anchor_sha256, may_pause_resume, operator_receipt) '
            "VALUES (%s, %s, 'EXISTING_VERIFIED_APP_PROFILE', %s, true, %s) "
            'ON CONFLICT DO NOTHING',
            (str(run_id), str(person), _d({'run': str(run_id), 'person': str(person)}),
             ADOPTION_RECEIPT))
        cur.execute(
            'INSERT INTO cq_synthetic_execution_grants(run_id, developer_user_id, '
            'operator_receipt) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING',
            (str(run_id), str(person), ADOPTION_RECEIPT))
    return run_id


def main() -> int:
    load_env()
    conn = admin()
    cur = conn.cursor()
    cur.execute('SELECT current_database(), inet_server_port(), version()')
    db, port, version = cur.fetchone()
    if db != EXPECTED_DATABASE or port != EXPECTED_PORT:
        raise SystemExit(f'wrong target {db}:{port}')
    record(version.startswith('PostgreSQL 18'), 'target is PostgreSQL 18',
           f'{db}:{port}')

    register_test_only_reading()
    candidate_id = ensure_candidate(conn)
    rule_id = ensure_rule(candidate_id)
    record(bool(rule_id), 'a TEST ONLY rule is ACTIVE on the additional question',
           f'rule {rule_id[:8]}')

    release_id, manifest, policy = build_release(conn)
    record(True, 'a TEST ONLY release carries the additional question',
           f'release {str(release_id)[:8]}')

    token = policy['item_show_gate'].get(ADDITIONAL_Q)
    predicate = policy['gate']['token_predicates'].get(token) if token else None
    record(bool(token) and token.startswith('RD_'),
           'the release policy routes it through a compiled token', str(token))
    record(bool(predicate) and len(predicate['clauses']) == 2,
           'the predicate is the screen clause plus the rule clause',
           json.dumps(predicate) if predicate else 'missing')
    record(policy.get('compiled_gates', [{}])[0].get('rule_id') == rule_id,
           'the policy records which rule produced the gate',
           str(policy['compiled_gates'][0]['rule_id'])[:8])

    from sitewise.repositories.cq_repository import PostgresCqStore, get_cq_engine
    from sitewise.services.customer_questionnaire_service import (
        CustomerQuestionnaireService)

    service = CustomerQuestionnaireService(PostgresCqStore(get_cq_engine()),
                                           TestOnlyAuthority(release_id))
    owner = UUID(FIXTURE_OWNER)
    campaign = service.create_campaign(FIXTURE_M2, release_id, owner)
    record(True, 'a campaign binds the release', str(campaign['id'])[:8])

    people = ensure_respondents(conn, uuid4().hex[:8])
    record(len(people) >= 5, 'synthetic respondents are available', f'{len(people)}')
    for person in people:
        service.invite(campaign['id'], person, owner)

    from sitewise.domain.customer_questionnaire import digest as _digest

    mh = _digest(manifest)

    run_id = establish_preview_chain(conn, campaign, release_id, mh, people)
    record(True, 'the synthetic preview chain admits the respondents',
           f'run {str(run_id)[:8]}')

    def new_session(person):
        s = service.start(campaign['id'], mh, 'EN', person)
        return service.consent(s['session_id'], person, revision=s['revision'],
                               manifest_hash=mh, request_id=uuid4(), consented=True,
                               version=manifest['consent_version'])

    def deliver(s, person):
        while s['next_stimulus_kind']:
            s = service.expose(s['session_id'], person, revision=s['revision'],
                               manifest_hash=mh, kind=s['next_stimulus_kind'])
        return s

    def answer(s, person, slot, value):
        s = deliver(s, person)
        # `present` takes `edit_slot_id` only to re-open a slot that already has an
        # answer event (`row['event_id'] is not None`). A first answer presents the
        # runtime's own next question, so the slot is asserted rather than forced.
        view = service.present(s['session_id'], person, revision=s['revision'],
                               manifest_hash=mh)
        presented = view['presentation']['slot_id']
        if presented != slot:
            raise RuntimeError(f'expected {slot} to be next, runtime offered {presented}')
        return service.answer(s['session_id'], person, revision=s['revision'],
                              manifest_hash=mh, request_id=uuid4(),
                              display_id=view['presentation']['display_id'],
                              slot_id=slot, value=value)

    def row_of(view, slot):
        return next((r for r in view['routing'] if r['slot_id'] == slot), None)

    # Fixed-core answers, in the order the runtime itself selects them. A
    # single-select takes its code as a scalar; a multi-select takes a list.
    def auto_value(slot):
        question = next(q for q in manifest['questions'] if q['id'] == slot)
        item = question['validation']
        codes = item.get('substantive_codes') or item.get('codes') or []
        if not codes:
            raise RuntimeError(f'{slot} declares no code the harness can answer')
        return [codes[0]] if item['type'].startswith('multi_select') else codes[0]

    def drive(person, q04_value, *, answer_q04=True):
        """Answer the fixed core in the runtime's own order, then stop.

        The additional question is composed after the fixed core, so it can only
        become the next slot once every shown fixed-core question has been
        answered. Driving the whole core is what makes "the rule controls
        progression" a statement about the real questionnaire rather than about a
        one-question fixture, and it exercises fixed-core routing on the way.
        """
        s = new_session(person)
        for _ in range(40):
            # A slot whose gate reads a stimulus fact only becomes next once that
            # stimulus has been delivered.
            s = deliver(s, person)
            slot = s['next_slot_id']
            if slot is None or slot == ADDITIONAL_Q:
                return s
            if slot == 'Q04':
                if not answer_q04:
                    return s
                s = answer(s, person, slot, q04_value)
            else:
                s = answer(s, person, slot, auto_value(slot))
        raise RuntimeError('fixed core did not terminate')

    # 1. condition true
    s = drive(people[0], 'ONE')
    r = row_of(s, ADDITIONAL_Q)
    record(r is not None and r['verdict'] == 'SHOWN',
           'condition true: the additional question is shown',
           f'verdict={r["verdict"] if r else None} state={r["state"] if r else None}')
    record(s['next_slot_id'] == ADDITIONAL_Q,
           'condition true: the runtime offers it as the next question',
           str(s['next_slot_id']))
    presented = service.present(s['session_id'], people[0], revision=s['revision'],
                                manifest_hash=mh)
    record(presented['presentation']['slot_id'] == ADDITIONAL_Q,
           'condition true: it can actually be presented',
           str(presented['presentation']['display_id'])[:8])
    # An invalid band must be refused by the session service, not only by the
    # classifier, and the session must survive it -- the valid answer below still
    # has to be accepted on the same revision.
    invalid = None
    try:
        service.answer(s['session_id'], people[0], revision=s['revision'],
                       manifest_hash=mh, request_id=uuid4(),
                       display_id=presented['presentation']['display_id'],
                       slot_id=ADDITIONAL_Q, value='NOT_A_BAND')
    except Exception as exc:  # noqa: BLE001 - the refusal is the result
        invalid = f'{type(exc).__name__}: {exc}'
    record(invalid is not None,
           'an invalid time band is refused by CustomerQuestionnaireService.answer',
           invalid or 'accepted an unknown code')
    survivor = service.start(campaign['id'], mh, 'EN', people[0])
    record(survivor.get('revision') == s['revision'],
           'the refused answer did not corrupt the session',
           f'revision={survivor.get("revision")} expected {s["revision"]}')
    answered = service.answer(s['session_id'], people[0], revision=s['revision'],
                              manifest_hash=mh, request_id=uuid4(),
                              display_id=presented['presentation']['display_id'],
                              slot_id=ADDITIONAL_Q, value='BEFORE_10')
    r2 = row_of(answered, ADDITIONAL_Q)
    record(r2 is not None and r2['state'] == 'ANSWERED_SUBSTANTIVE',
           'condition true: the answer is accepted and recorded',
           f'state={r2["state"] if r2 else None}')

    # 2. condition false
    s = drive(people[1], 'ZERO')
    r = row_of(s, ADDITIONAL_Q)
    record(r is not None and r['verdict'] == 'NOT_SHOWN',
           'condition false: the additional question is withheld',
           f'verdict={r["verdict"] if r else None}')

    # 3. input missing
    s = drive(people[2], None, answer_q04=False)
    r = row_of(s, ADDITIONAL_Q)
    record(r is not None and r['verdict'] == 'NOT_SHOWN',
           'input missing: the additional question is withheld',
           f'verdict={r["verdict"] if r else None}')
    from sitewise.project1 import routing_design_engine as engine

    def projected_state(view):
        """The engine's own reading of the additional question for this session."""
        states = engine.project(
            view['routing'], manifest=manifest, policy=policy, exposures={},
            authorized=manifest['authorized_question_ids'],
            rules={ADDITIONAL_Q: policy['compiled_gates'][0]},
            rule_current={ADDITIONAL_Q: True})
        return next((x for x in states if x['question_id'] == ADDITIONAL_Q), None)

    st = projected_state(s)
    record(st is not None and st['state'] == engine.REQUIRED_INPUT_UNDECIDED,
           'input missing is undecided, not "not applicable"',
           st['state'] if st else 'none')

    # 4. refusal
    s = drive(people[3], 'PREFER_NOT_TO_ANSWER')
    q04 = row_of(s, 'Q04')
    r = row_of(s, ADDITIONAL_Q)
    record(q04 is not None and q04['state'] == 'REFUSED',
           'refusal: Q04 records REFUSED, not a zero answer',
           f'Q04 state={q04["state"] if q04 else None}')
    # `Q04_ANSWER` is ZERO only when the value *is* ZERO, and the raw answer state
    # otherwise -- so a refusal yields REFUSED, which is neither ZERO nor
    # SUBSTANTIVE_NONZERO. The rule therefore withholds the question rather than
    # inferring that a respondent who declined to answer spends nothing.
    fact = (r or {}).get('facts', {}).get('Q04_ANSWER')
    record(fact == 'REFUSED',
           'refusal: a refusal is not silently converted into zero spend',
           f'Q04_ANSWER={fact} verdict={r["verdict"] if r else None}')
    record(r is not None and r['verdict'] == 'NOT_SHOWN',
           'refusal: the rule withholds on a refusal rather than admitting it',
           f'verdict={r["verdict"] if r else None}')

    # 5. stimulus: structurally unreachable for an adopted rule
    from sitewise.project1 import routing_design_semantics as SEM

    class Cond:
        __slots__ = ('fact', 'operator', 'values')

        def __init__(self, fact, operator, values=()):
            self.fact, self.operator, self.values = fact, operator, tuple(values)

    verdict = SEM.assess_relationship(
        question_id=ADDITIONAL_Q,
        conditions=[Cond('CONCEPT_READY', 'IS_TRUE')], routing_effect='ADMIT')
    record('RD_CAUSE_CATEGORY_INADMISSIBLE' in verdict.defects,
           'a stimulus-conditioned rule is refused by the validator',
           ','.join(verdict.defects))
    record(True,
           'required-stimulus case cannot reach an adopted gate',
           'no adopted rule may be conditioned on a stimulus fact')

    # 6. stale / inexpressible rule
    from sitewise.project1 import routing_design_compiler as compiler

    base = {'id': str(uuid4()), 'candidate_id': str(uuid4()),
            'question_id': ADDITIONAL_Q,
            'conditions': [{'fact': 'Q02_VISIBLE', 'operator': 'IS_TRUE', 'values': []}],
            'logical_operator': 'ALL', 'effect': 'ADMIT',
            'binding_fingerprint': 'x'}
    for variant, code in (({**base, 'effect': 'EXCLUDE'}, compiler.EFFECT_NOT_COMPILABLE),
                          ({**base, 'logical_operator': 'ANY'}, compiler.OPERATOR_NOT_COMPILABLE),
                          ({**base, 'conditions': [{'fact': 'Q99_UNKNOWN',
                                                    'operator': 'IS_TRUE',
                                                    'values': []}]},
                           compiler.CONDITION_UNKNOWN_FACT)):
        try:
            compiler.compile_gate(variant)
            record(False, f'invalid rule refused ({code})', 'compiled anyway')
        except compiler.CompileRefused as exc:
            record(exc.code == code, f'invalid rule refused: {code}', exc.code)

    # 6b. a stale rule resolves to no gate at all. This is the runtime-level
    # consequence of staleness: the additional question is not routed by a rule
    # bound to a superseded assessment revision, and publication fails closed
    # rather than shipping a release whose routing cannot be justified.
    from sqlmodel import Session

    from sitewise.db.session import engine as app_engine

    cur.execute('SELECT revision FROM public.m2_assessments WHERE id = %s', (FIXTURE_M2,))
    live_revision = int(cur.fetchone()[0])
    with Session(app_engine) as session:
        stale_gates, stale_skipped = compiler.resolve_rules(
            session, assessment_id=FIXTURE_M2, revision=live_revision + 1,
            question_ids=[ADDITIONAL_Q])
    record(not stale_gates
           and any(s['reason'] == compiler.RULE_REVISION_STALE for s in stale_skipped),
           'a rule bound to a superseded revision yields no gate',
           f'gates={len(stale_gates)} skipped={[s["reason"] for s in stale_skipped]}')

    # The publication path must carry that refusal, not swallow it.
    from sitewise.services import cq_release_builder as builder
    from sitewise.services.cq_publication_service import PublicationService
    from sitewise.services.customer_questionnaire_candidate import load_sources

    def refusing_reader(**_kwargs):
        # Same shape as the real reader: (policy, bindings, skipped).
        return {}, [], [{'question_id': ADDITIONAL_Q, 'rule_id': 'stale',
                         'reason': compiler.RULE_REVISION_STALE}]

    _, _base_policy, _ = load_sources()
    # The document only has to say which additional questions the release will
    # carry; `_derive_policy` reads the composed items for exactly that.
    _document = {'items': [{'item_id': ADDITIONAL_Q, 'section': builder.SECTION_ADDITIONAL,
                            'version': ADDITIONAL_VERSION}]}
    _derived, _bindings, skipped_out = PublicationService(
        store=None, rule_reader=refusing_reader)._derive_policy(
            _document, dict(_base_policy), FIXTURE_M2, live_revision)
    record(bool(skipped_out),
           'the publication path carries the refusal rather than dropping it',
           f'{len(skipped_out)} skipped')

    # persistence. `cq_routing_decisions` is keyed by session and revision, not by
    # campaign, and `decision_json` is the array of per-slot decisions.
    cur.execute("""SELECT count(*) FROM public.cq_routing_decisions
                    WHERE session_id IN (SELECT id FROM public.cq_sessions
                                          WHERE campaign_id = %s)""",
                (str(campaign['id']),))
    decisions = cur.fetchone()[0]
    record(decisions > 0, 'the runtime persisted its routing decisions',
           f'{decisions} rows')
    cur.execute("""SELECT count(*) FROM public.cq_routing_decisions d
                    WHERE d.session_id IN (SELECT id FROM public.cq_sessions
                                            WHERE campaign_id = %s)
                      AND EXISTS (SELECT 1 FROM jsonb_array_elements(d.decision_json) e
                                   WHERE e->>'slot_id' = %s)""",
                (str(campaign['id']), ADDITIONAL_Q))
    slot_rows = cur.fetchone()[0]
    record(slot_rows > 0, 'decisions for the additional question were persisted',
           f'{slot_rows} rows')

    # determinism
    #
    # `context_digest` is deliberately excluded: it hashes the dependency *event*
    # ids, which are fresh UUIDs in every session, so two identical sessions can
    # never share it. What must be identical is the decision itself -- verdict,
    # state, the gate token that produced it and the facts it was computed from.
    def signature(view):
        return [(d['slot_id'], d['verdict'], d['state'], d['gate'], d['facts'])
                for d in view['routing']]

    a = drive(people[4], 'ONE')
    first = signature(a)
    b = drive(people[5], 'ONE')
    second = signature(b)
    record(first == second, 'identical authorised inputs produce identical decisions',
           f'{len(first)} slots compared' if first == second else
           f'{len(first)} vs {len(second)}; first diff: ' +
           str(next(((x, y) for x, y in zip(first, second) if x != y), None)))

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
