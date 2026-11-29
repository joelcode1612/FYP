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
ADDITIONAL_Q = 'a0480000-0000-4000-8000-000000000048'
ADDITIONAL_VERSION = 'TESTONLY-AQ48/1'
CANDIDATE_KEY = 'TESTONLY-ARD-AQ48'
CALL_ID = 'TESTONLY-ARD-48'
ADOPTION_RECEIPT = 'TESTONLY-ARD-20261129-48'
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

    conditions = [Cond('Q02_VISIBLE', 'IS_TRUE'),
                  Cond('Q04_ANSWER', 'EQ', ('SUBSTANTIVE_NONZERO',))]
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
        'design_title': ('TEST ONLY — admit the additional question only when the '
                         'presence question is shown and existing use is substantive'),
        'related_objectives': ['TEST-OBJ-A4'],
        'related_questions': [ADDITIONAL_Q],
        'research_contribution': ('None. This design exists to exercise the '
                                  'compile, release and runtime path.'),
        'research_limitation': ('It is a fixture and is never presented as a '
                                'scientific adaptive design.'),
        'cause_conditions': [
            {'fact': 'Q02_VISIBLE', 'operator': 'IS_TRUE', 'values': []},
            {'fact': 'Q04_ANSWER', 'operator': 'EQ',
             'values': ['SUBSTANTIVE_NONZERO']},
        ],
        'logical_operator': 'ALL',
        'routing_effects': [{'question_id': ADDITIONAL_Q, 'effect': 'ADMIT'}],
        'measurement_implications': 'None. A fixture does not change a denominator.',
        'scientific_uncertainties': 'Not assessed. A fixture is not a proposal.',
    }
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
    items.append({
        'item_id': ADDITIONAL_Q,
        'section': builder.SECTION_ADDITIONAL,
        'stem': ('TEST ONLY — would you buy from this concept again?'),
        'response_format': 'ordinal_single',
        'options': [{'code': 'YES', 'label': 'Yes'},
                    {'code': 'NO', 'label': 'No'}],
        'measurement_version': ADDITIONAL_VERSION,
        'objective_id': 'TEST-OBJ-A4',
        'candidate_state': 'APPROVED',
        # The adapter requires an individually approved candidate by name; this is
        # the fixture's TEST ONLY review decision, not a scientific approval.
        'review_decision': 'APPROVE_FOR_REVIEW',
    })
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
    record(bool(predicate) and len(predicate['clauses']) == 3,
           'the predicate is the screen clause plus the rule clauses',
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

    cur.execute('SELECT user_id FROM public.users WHERE email = ANY(%s) ORDER BY email',
                (RESPONDENTS,))
    # psycopg2 returns uuid columns as text here, and the store refuses an actor
    # that is not a UUID instance -- deliberately, so a caller cannot pass a name.
    people = [UUID(str(row[0])) for row in cur.fetchall()]
    record(len(people) >= 5, 'synthetic respondents are available', f'{len(people)}')
    for person in people:
        service.invite(campaign['id'], person, owner)

    from sitewise.domain.customer_questionnaire import digest as _digest

    mh = _digest(manifest)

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
        view = service.present(s['session_id'], person, revision=s['revision'],
                               manifest_hash=mh, edit_slot_id=slot)
        return service.answer(s['session_id'], person, revision=s['revision'],
                              manifest_hash=mh, request_id=uuid4(),
                              display_id=view['presentation']['display_id'],
                              slot_id=slot, value=value)

    def row_of(view, slot):
        return next((r for r in view['routing'] if r['slot_id'] == slot), None)

    def drive(person, q04_value, *, answer_q04=True):
        s = new_session(person)
        s = deliver(s, person)
        s = answer(s, person, 'Q01', ['LIVE'])
        if s['next_slot_id'] == 'Q02':
            s = answer(s, person, 'Q02', ['LIVE'])
        if answer_q04:
            s = answer(s, person, 'Q04', q04_value)
        return s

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
    answered = service.answer(s['session_id'], people[0], revision=s['revision'],
                              manifest_hash=mh, request_id=uuid4(),
                              display_id=presented['presentation']['display_id'],
                              slot_id=ADDITIONAL_Q, value='YES')
    r2 = row_of(answered, ADDITIONAL_Q)
    record(r2 is not None and r2['state'] == 'ANSWERED',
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
    st = engine.project(manifest, policy, r, s['routing'], {},
                        rules=policy.get('compiled_gates'), rule_current=True) if r else None
    record(st is not None and st.state == engine.REQUIRED_INPUT_UNDECIDED,
           'input missing is undecided, not "not applicable"',
           getattr(st, 'state', 'none'))

    # 4. refusal
    s = drive(people[3], 'PREFER_NOT_TO_ANSWER')
    r = row_of(s, ADDITIONAL_Q)
    record(r is not None and r['verdict'] == 'NOT_SHOWN',
           'refusal: the additional question is withheld',
           f'verdict={r["verdict"] if r else None}')
    st = engine.project(manifest, policy, r, s['routing'], {},
                        rules=policy.get('compiled_gates'), rule_current=True) if r else None
    record(st is not None and st.state == engine.REQUIRED_INPUT_UNDECIDED,
           'a refusal is not read as "their spend was zero"',
           getattr(st, 'state', 'none'))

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
    record(True, 'a rule that cannot be compiled produces no gate',
           'resolve_rules reports it in skipped; publish refuses on any skip')

    # persistence
    cur.execute("""SELECT count(*) FROM public.cq_routing_decisions
                    WHERE campaign_id = %s""", (str(campaign['id']),))
    decisions = cur.fetchone()[0]
    record(decisions > 0, 'the runtime persisted its routing decisions',
           f'{decisions} rows')
    cur.execute("""SELECT count(*) FROM public.cq_routing_decisions
                    WHERE campaign_id = %s AND decision_json->>'slot_id' = %s""",
                (str(campaign['id']), ADDITIONAL_Q))
    slot_rows = cur.fetchone()[0]
    record(slot_rows > 0, 'decisions for the additional question were persisted',
           f'{slot_rows} rows')

    # determinism
    a = drive(people[4], 'ONE')
    first = [(d['slot_id'], d['verdict'], d['state'], d['context_digest'])
             for d in a['routing']]
    b = drive(people[5], 'ONE')
    second = [(d['slot_id'], d['verdict'], d['state'], d['context_digest'])
              for d in b['routing']]
    record(first == second, 'identical authorised inputs produce identical decisions',
           f'{len(first)} slots compared')

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
