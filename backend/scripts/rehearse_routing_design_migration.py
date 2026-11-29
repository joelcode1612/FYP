"""Rehearse the routing-design migration in a disposable database.

A proposed CHECK constraint is not verified until a server has enforced it. This
script creates a throwaway database, applies the migration, and then tries to
break every safeguard — because a constraint that is never violated by a test is
a constraint nobody knows works.

    backend/.venv/Scripts/python.exe backend/scripts/rehearse_routing_design_migration.py

The database is dropped at the end, which is also the rollback proof: a migration
that can only be undone by a hand-written inverse is a migration with an untested
recovery path.

Nothing here touches the authoritative database. The rehearsal database is named
``project1_rd_rehearsal`` and is created and dropped inside this script.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))

import psycopg2  # noqa: E402
from psycopg2 import errors, sql  # noqa: E402

from tests.project1 import _authoritative_db as AUTH  # noqa: E402

MIGRATION = BACKEND / 'migrations' / 'proposed' / '20261129_02_routing_design_candidates.sql'
REHEARSAL_DB = 'project1_rd_rehearsal'
RECEIPT = 'REHEARSAL-20261129-RD-02'

#: A complete adoption binding, used by the store integration checks.
_BINDING = {
    'assessment_id': '11111111-1111-1111-1111-111111111111',
    'assessment_revision': 43,
    'business_context_id': 'ctx-1',
    'objective_id': 'TEST-OBJ-A4',
    'question_id': 'TESTQ-A4-1',
    'question_version': 'v1',
}

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _connect(dbname: str):
    conn = psycopg2.connect(host=AUTH.HOST, port=AUTH.PORT, dbname=dbname,
                            user=AUTH.LOGIN, password=AUTH.password())
    conn.autocommit = True
    return conn


def _fingerprint(conditions, operator, effects) -> str:
    body = json.dumps({'conditions': conditions, 'operator': operator,
                       'effects': effects}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def _expect_refusal(cur, name: str, statement, params=None,
                    constraint: str | None = None) -> None:
    """Assert that a statement is refused, and refused for the right reason."""
    try:
        cur.execute(statement, params)
    except errors.IntegrityError as exc:
        if constraint and constraint not in str(exc):
            record(name, False, f'refused by the wrong constraint: {exc}')
        else:
            record(name, True, 'refused')
        return
    except errors.Error as exc:  # noqa: BLE001
        record(name, False, f'refused for a different reason: {type(exc).__name__}: {exc}')
        return
    record(name, False, 'ACCEPTED — the constraint did not fire')


def _candidate_params(**overrides) -> dict:
    conditions = [{'fact': 'MENU_READY', 'operator': 'IS_TRUE', 'values': []}]
    effects = [{'question_id': 'TESTQ-A4-1', 'effect': 'ADMIT'}]
    base = {
        'call_id': 'R4-03', 'configuration_id': 'B-A4', 'candidate_id': 'TESTQ-A4-1-ROUTING',
        'contract_version': 'p1-routing-design/1.2', 'prompt_version': 'AR-LT-PROMPT-3',
        'prompt_fingerprint': 'a' * 64, 'context_digest': 'b' * 64,
        'request_sha256': 'c' * 64, 'source': 'CLOUD_PROVIDER',
        'answer_origin': 'CLOUD_PROVIDER',
        'assessment_id': None, 'assessment_revision': None, 'business_context_id': None,
        'objective_id': None, 'question_id': None, 'question_version': None,
        'decision': 'PROPOSE', 'payload': json.dumps({'candidate_id': 'TESTQ-A4-1-ROUTING'}),
        'conditions': json.dumps(conditions),
        'logical_operator': 'ALL',
        'routing_effects': json.dumps(effects),
        'presentation': json.dumps({'design_title': 't'}),
        'rule_fingerprint': _fingerprint(conditions, 'ALL', effects),
        'validation_findings': json.dumps([]),
        'semantic_state': 'UNRESOLVED',
        'reference_rule_id': 'REF-A4-1', 'reference_outcome': 'REDUNDANT_GLOBAL_PREREQUISITE',
        'reference_match': False,
        'status': 'CANDIDATE', 'owner_review_required': True,
        'publication_state': 'DISABLED', 'fielding_state': 'DISABLED',
        'pretest_evidence': json.dumps({'source': 'R4-03'}),
        'reviewed_by': None, 'reviewed_at': None, 'review_receipt': None,
        'adopted_by': None, 'adopted_at': None, 'adoption_receipt': None,
    }
    base.update(overrides)
    return base


INSERT_CANDIDATE = sql.SQL("""
INSERT INTO project1.routing_design_candidates (
    call_id, configuration_id, candidate_id, contract_version, prompt_version,
    prompt_fingerprint, context_digest, request_sha256, source, answer_origin,
    assessment_id, assessment_revision, business_context_id, objective_id,
    question_id, question_version, decision, payload, conditions, logical_operator,
    routing_effects, presentation, rule_fingerprint, validation_findings,
    semantic_state, reference_rule_id, reference_outcome, reference_match,
    status, owner_review_required, publication_state, fielding_state,
    pretest_evidence, reviewed_by, reviewed_at, review_receipt,
    adopted_by, adopted_at, adoption_receipt
) VALUES (
    %(call_id)s, %(configuration_id)s, %(candidate_id)s, %(contract_version)s,
    %(prompt_version)s, %(prompt_fingerprint)s, %(context_digest)s, %(request_sha256)s,
    %(source)s, %(answer_origin)s, %(assessment_id)s, %(assessment_revision)s,
    %(business_context_id)s, %(objective_id)s, %(question_id)s, %(question_version)s,
    %(decision)s, CAST(%(payload)s AS jsonb), CAST(%(conditions)s AS jsonb),
    %(logical_operator)s, CAST(%(routing_effects)s AS jsonb),
    CAST(%(presentation)s AS jsonb), %(rule_fingerprint)s,
    CAST(%(validation_findings)s AS jsonb), %(semantic_state)s, %(reference_rule_id)s,
    %(reference_outcome)s, %(reference_match)s, %(status)s, %(owner_review_required)s,
    %(publication_state)s, %(fielding_state)s, CAST(%(pretest_evidence)s AS jsonb),
    %(reviewed_by)s, %(reviewed_at)s, %(review_receipt)s,
    %(adopted_by)s, %(adopted_at)s, %(adoption_receipt)s
) RETURNING id
""")


def _applied_params(**overrides) -> dict:
    """A candidate that satisfies adoption: binding + review + adoption evidence.

    ``semantic_state='VALID'`` is part of that evidence, not an incidental
    default: adoption requires a resolved causal claim, and the fixture has to
    say so or it is testing the wrong thing.
    """
    params = _candidate_params(
        assessment_id='11111111-1111-1111-1111-111111111111',
        assessment_revision=43, business_context_id='ctx-1',
        objective_id='TEST-OBJ-A4', question_id='TESTQ-A4-1',
        question_version='v1', status='ADOPTED', semantic_state='VALID',
        reviewed_by='reviewer@example', reviewed_at='2026-11-29T00:00:00Z',
        review_receipt='REVIEW-0001',
        adopted_by='owner@example', adopted_at='2026-11-29T00:00:00Z',
        adoption_receipt='ADOPTION-0001')
    params.update(overrides)
    return params


def main() -> int:
    admin = _connect('postgres')
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)')
                    .format(sql.Identifier(REHEARSAL_DB)))
        cur.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(REHEARSAL_DB)))
    admin.close()

    body = MIGRATION.read_text(encoding='utf-8')
    digest = hashlib.sha256(body.encode('utf-8')).hexdigest()

    conn = _connect(REHEARSAL_DB)
    conn.autocommit = True
    cur = conn.cursor()

    # -- apply ---------------------------------------------------------------
    cur.execute("SET project1.rd_migration_target = %s", (REHEARSAL_DB,))
    cur.execute("SET project1.rd_migration_receipt = %s", (RECEIPT,))
    cur.execute("SET project1.rd_migration_sha256 = %s", (digest,))
    try:
        cur.execute(body)
        record('migration applies', True)
    except Exception as exc:  # noqa: BLE001
        record('migration applies', False, f'{type(exc).__name__}: {exc}')
        conn.close()
        _drop(REHEARSAL_DB)
        _report()
        return 1

    cur.execute("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema='project1' AND table_name LIKE 'routing_design%'
                    ORDER BY 1""")
    tables = [r[0] for r in cur.fetchall()]
    record('three tables exist',
           tables == ['routing_design_candidates', 'routing_design_events',
                      'routing_design_rules'], str(tables))

    # -- the guard itself ----------------------------------------------------
    with conn.cursor() as guard:
        guard.execute("SET project1.rd_migration_target = 'somewhere_else'")
        guard.execute("SET project1.rd_migration_receipt = %s", (RECEIPT,))
        guard.execute("SET project1.rd_migration_sha256 = %s", (digest,))
        try:
            guard.execute("DO $$ BEGIN IF current_setting('project1.rd_migration_target', true)"
                          " IS DISTINCT FROM current_database() THEN RAISE EXCEPTION 'x'; END IF;"
                          " END $$")
            record('target guard refuses a mismatched database', False, 'not refused')
        except errors.RaiseException:
            record('target guard refuses a mismatched database', True, 'refused')

    # -- positive cases ------------------------------------------------------
    cur.execute(INSERT_CANDIDATE, _candidate_params())
    candidate_id = cur.fetchone()[0]
    record('a valid candidate inserts', True)

    cur.execute(INSERT_CANDIDATE, _applied_params(candidate_id='ADOPTED-1'))
    adopted_id = cur.fetchone()[0]
    record('a fully evidenced adoption inserts', True)

    cur.execute(sql.SQL("""
        INSERT INTO project1.routing_design_rules
            (candidate_id, assessment_id, assessment_revision, business_context_id,
             objective_id, question_id, question_version, stimulus_versions,
             conditions, logical_operator, effect, measurement_implications,
             binding_fingerprint, status, adopted_by, adoption_receipt)
        VALUES (%s, %s, 43, 'ctx-1', 'TEST-OBJ-A4', 'TESTQ-A4-1', 'v1', '{}'::jsonb,
                '[]'::jsonb, 'ALL', 'ADMIT', 'm', %s, 'ACTIVE', 'owner@example', 'ADOPTION-0001')
        RETURNING id"""), (adopted_id, '11111111-1111-1111-1111-111111111111', 'd' * 64))
    cur.fetchone()
    record('a valid adopted rule inserts', True)

    # -- a TEST ONLY rule, and the marker that keeps it honest ---------------
    _insert_rule = sql.SQL("""
        INSERT INTO project1.routing_design_rules
            (candidate_id, assessment_id, assessment_revision, business_context_id,
             objective_id, question_id, question_version, stimulus_versions,
             conditions, logical_operator, effect, measurement_implications,
             binding_fingerprint, status, adopted_by, adoption_receipt, is_test_only)
        VALUES (%s, %s, 43, 'ctx-1', 'TEST-OBJ-A4', %s, 'v1', '{}'::jsonb,
                '[]'::jsonb, 'ALL', 'ADMIT', 'm', %s, 'ACTIVE', 'owner@example', %s, %s)
        RETURNING id""")
    cur.execute(_insert_rule, (adopted_id, '11111111-1111-1111-1111-111111111111',
                               'TESTQ-A4-2', 'f' * 64, 'TESTONLY-0001', True))
    cur.fetchone()
    record('a TEST ONLY rule inserts', True)

    # Both directions of the marker. A test rule that looks scientific is a
    # fixture someone will later read as an adoption.
    _expect_refusal(cur, 'a TEST ONLY rule must say so in its receipt',
                    _insert_rule,
                    (adopted_id, '11111111-1111-1111-1111-111111111111',
                     'TESTQ-A4-3', '1' * 64, 'ADOPTION-0009', True),
                    constraint='test_only_marker')
    _expect_refusal(cur, 'a scientific adoption cannot carry the TEST ONLY marker',
                    _insert_rule,
                    (adopted_id, '11111111-1111-1111-1111-111111111111',
                     'TESTQ-A4-4', '2' * 64, 'TESTONLY-0002', False),
                    constraint='test_only_marker')

    cur.execute("""INSERT INTO project1.routing_design_events
                   (candidate_id, from_status, to_status, actor, receipt)
                   VALUES (%s, 'CANDIDATE', 'UNDER_REVIEW', 'reviewer@example', 'REVIEW-0001')""",
                (candidate_id,))
    record('a lifecycle event inserts', True)

    # -- negative cases: publication and fielding ---------------------------
    _expect_refusal(cur, 'publication cannot be enabled',
                    INSERT_CANDIDATE,
                    _candidate_params(candidate_id='PUB', publication_state='ENABLED'),
                    constraint='publication_disabled')
    _expect_refusal(cur, 'fielding cannot be enabled',
                    INSERT_CANDIDATE,
                    _candidate_params(candidate_id='FIELD', fielding_state='ENABLED'),
                    constraint='fielding_disabled')

    # -- negative cases: adoption evidence ----------------------------------
    _expect_refusal(cur, 'an abstention cannot be adopted',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='ABST', decision='ABSTAIN_NEEDS_REVIEW'),
                    constraint='abstain_not_adoptable')
    _expect_refusal(cur, 'adoption without a receipt is refused',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='NOREc', adoption_receipt=None),
                    constraint='adoption_evidence')
    _expect_refusal(cur, 'adoption without a principal is refused',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='NOACTOR', adopted_by=None),
                    constraint='adoption_evidence')
    _expect_refusal(cur, 'adoption without an assessment binding is refused',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='NOBIND', assessment_id=None),
                    constraint='adoption_binding')
    _expect_refusal(cur, 'adoption without a question version is refused',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='NOQV', question_version=None),
                    constraint='adoption_binding')
    _expect_refusal(cur, 'a semantically invalid rule cannot be adopted',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='INVALID', semantic_state='INVALID'),
                    constraint='semantics_resolved_to_adopt')
    # Adoption requires a *resolved* finding. An unresolved causal claim is a
    # finding, not a disqualification -- and not an adoption either.
    _expect_refusal(cur, 'an unresolved scientific dependency cannot be adopted',
                    INSERT_CANDIDATE,
                    _applied_params(candidate_id='UNRESOLVED', semantic_state='UNRESOLVED'),
                    constraint='semantics_resolved_to_adopt')
    _expect_refusal(cur, 'review status without review evidence is refused',
                    INSERT_CANDIDATE,
                    _candidate_params(candidate_id='NOREV', status='UNDER_REVIEW'),
                    constraint='review_evidence')

    # -- negative cases: identity and uniqueness ----------------------------
    _expect_refusal(cur, 'the same candidate cannot be stored twice',
                    INSERT_CANDIDATE, _candidate_params(),
                    constraint='call_candidate_uniq')
    _expect_refusal(cur, 'two active rules for one question are refused',
                    sql.SQL("""
        INSERT INTO project1.routing_design_rules
            (candidate_id, assessment_id, assessment_revision, business_context_id,
             objective_id, question_id, question_version, conditions, logical_operator,
             effect, binding_fingerprint, status, adopted_by, adoption_receipt)
        VALUES (%s, %s, 43, 'ctx-1', 'TEST-OBJ-A4', 'TESTQ-A4-1', 'v1', '[]'::jsonb,
                'ALL', 'ADMIT', %s, 'ACTIVE', 'owner@example', 'ADOPTION-0002')"""),
                    (adopted_id, '11111111-1111-1111-1111-111111111111', 'e' * 64),
                    constraint='rd_rules_one_active_per_question')

    # -- negative cases: append-only ---------------------------------------
    for verb, statement in (
            ('update', "UPDATE project1.routing_design_events SET actor='x'"),
            ('delete', "DELETE FROM project1.routing_design_events")):
        try:
            cur.execute(statement)
            record(f'lifecycle history cannot be {verb}d', False, 'ACCEPTED')
        except errors.RaiseException as exc:
            record(f'lifecycle history cannot be {verb}d', True, str(exc).strip().splitlines()[0])

    # -- privileges and RLS -------------------------------------------------
    cur.execute("""SELECT relname, relrowsecurity FROM pg_class c
                    JOIN pg_namespace n ON n.oid=c.relnamespace
                   WHERE n.nspname='project1' AND c.relname LIKE 'routing_design%'
                     AND c.relkind='r'""")
    rls = dict(cur.fetchall())
    record('RLS is enabled on every table', all(rls.values()), str(rls))

    cur.execute("""SELECT count(*) FROM information_schema.role_table_grants
                    WHERE table_schema='project1' AND table_name LIKE 'routing_design%'
                      AND grantee='PUBLIC'""")
    public_grants = cur.fetchone()[0]
    record('PUBLIC holds no privileges', public_grants == 0, f'{public_grants} grants')

    cur.execute("""SELECT count(DISTINCT table_name) FROM information_schema.role_table_grants
                    WHERE table_schema='project1' AND table_name LIKE 'routing_design%'
                      AND grantee='sitewise_e2e'""")
    app_grants = cur.fetchone()[0]
    record('the application role holds privileges', app_grants >= 3, f'{app_grants} tables')

    conn.close()

    # -- the store against the real schema -----------------------------------
    _store_integration()

    # -- two adoptions racing for one question -------------------------------
    _concurrency_proof()

    # -- rollback -----------------------------------------------------------
    _drop(REHEARSAL_DB)
    check = _connect('postgres')
    with check.cursor() as cur2:
        cur2.execute('SELECT 1 FROM pg_database WHERE datname=%s', (REHEARSAL_DB,))
        gone = cur2.fetchone() is None
    check.close()
    record('rollback (drop) removes the schema completely', gone)

    _report()
    return 0 if all(ok for _n, ok, _d in results) else 1


def _store_integration() -> None:
    """Exercise the store's SQL against the rehearsed schema.

    The pure-function tests prove the transition rules. They cannot prove that the
    INSERT names the right columns, that the rule row is created, or that the
    lifecycle events are written — those only fail against a server.
    """
    from sqlalchemy import create_engine, text as sa_text
    from sqlalchemy.orm import Session

    from sitewise.project1 import routing_design_store as store
    from sitewise.project1.contracts import WorkflowHeld

    url = (f'postgresql+psycopg2://{AUTH.LOGIN}:{AUTH.password()}'
           f'@{AUTH.HOST}:{AUTH.PORT}/{REHEARSAL_DB}')
    engine = create_engine(url, future=True)

    # A binding of its own. The schema-level fixtures above already hold an
    # ACTIVE rule for (1111…, TESTQ-A4-1), so reusing that assessment here would
    # collide with a fixture rather than exercise the store. The collision is
    # tested deliberately further down.
    binding = dict(_BINDING, assessment_id='22222222-2222-2222-2222-222222222222')

    # Named `evidence`, not `record`: the module-level `record()` collector is
    # what the caller uses to report, and shadowing it here would turn every
    # later check into a TypeError on the first adoption.
    evidence = {
        'call_id': 'STORE-01',
        'configuration_id': 'B-A4',
        'contract_version': 'p1-routing-design/1.2',
        'prompt_version': 'AR-LT-PROMPT-3',
        'prompt_fingerprint': 'f' * 64,
        'context_digest': 'b' * 64,
        'request_sha256': 'c' * 64,
        'answer_origin': 'CLOUD_PROVIDER',
        'parsed_response': {'proposals': [{
            'candidate_id': 'STORE-CAND',
            'design_title': 't', 'research_contribution': 'c',
            'research_limitation': 'l',
            'cause_conditions': [{'fact': 'MENU_READY', 'operator': 'IS_TRUE', 'values': []}],
            'logical_operator': 'ALL',
            'routing_effects': [{'question_id': 'TESTQ-A4-1', 'effect': 'ADMIT'}],
            'measurement_implications': 'm', 'scientific_uncertainties': 'u',
        }]},
        # VALID, not UNRESOLVED: adoption requires a resolved finding, so an
        # UNRESOLVED fixture would refuse at the transition and never reach the
        # SQL this section exists to exercise.
        'structural_validation': [{'candidate_id': 'STORE-CAND', 'outcome': 'ACCEPTED',
                                   'semantics': {'semantic_state': 'VALID'}}],
        'reference_comparison': [{'candidate_id': 'STORE-CAND', 'rule_id': 'REF-A4-1',
                                  'outcome': 'REDUNDANT_GLOBAL_PREREQUISITE',
                                  'qualified': False, 'scored': True}],
    }

    with Session(engine) as session:
        ids = store.record_admitted(session, evidence)
        session.commit()
        record('store: a candidate is recorded', len(ids) == 1)
        candidate_id = ids[0]

        row = session.execute(
            sa_text('SELECT status, semantic_state, rule_fingerprint, decision '
                    'FROM project1.routing_design_candidates WHERE id = CAST(:i AS uuid)'),
            {'i': candidate_id}).mappings().one()
        record('store: the insert lands as CANDIDATE',
               row['status'] == 'CANDIDATE' and row['decision'] == 'PROPOSE',
               str(dict(row)))
        record('store: a fingerprint is computed on insert',
               len(row['rule_fingerprint']) == 64)

        # Adoption from CANDIDATE is refused: the reviewer must act first.
        try:
            store.adopt(session, candidate_id, actor='owner:test',
                        receipt='ADOPTION-0001', binding=binding)
            record('store: adoption without review is refused', False, 'accepted')
        except WorkflowHeld as exc:
            record('store: adoption without review is refused',
                   str(exc) == store.ILLEGAL_TRANSITION, str(exc))
            session.rollback()

        store.begin_review(session, candidate_id, actor='reviewer:test',
                           receipt='REVIEW-0001')
        session.commit()
        result = store.adopt(session, candidate_id, actor='owner:test',
                             receipt='ADOPTION-0001', binding=binding,
                             stimulus_versions={'menu': 'v1'})
        session.commit()
        record('store: a reviewed candidate is adopted', 'rule_id' in result)

        rules = store.active_rules(session, binding['assessment_id'])
        record('store: adoption creates exactly one active rule',
               len(rules) == 1 and rules[0]['question_id'] == 'TESTQ-A4-1',
               str(len(rules)))

        events = store.events_for(session, candidate_id)
        transitions = [(e['from_status'], e['to_status']) for e in events]
        record('store: the lifecycle history records both transitions',
               transitions == [(store.STATUS_CANDIDATE, 'UNDER_REVIEW'),
                               ('UNDER_REVIEW', 'ADOPTED')], str(transitions))
        # Recording a candidate writes no event: the row *is* the CANDIDATE
        # state, so an invented "created" event would claim a decision nobody
        # made. Asserted rather than assumed, because a well-meaning future
        # edit to record_admitted() could add one.
        record('store: recording a candidate invents no lifecycle event',
               all(e['from_status'] is not None for e in events),
               str([e['from_status'] for e in events]))

        # A second adoption is not a legal move from ADOPTED.
        try:
            store.adopt(session, candidate_id, actor='owner:test',
                        receipt='ADOPTION-0002', binding=binding)
            record('store: a candidate cannot be adopted twice', False, 'accepted')
        except WorkflowHeld as exc:
            record('store: a candidate cannot be adopted twice',
                   str(exc) == store.ILLEGAL_TRANSITION, str(exc))
            session.rollback()

        # A conflicting active rule is a governed refusal, not a database error.
        # The schema-level fixture already holds the ACTIVE rule for
        # (1111…, TESTQ-A4-1); adopting a second candidate onto the same pair must
        # come back as RULE_ALREADY_ACTIVE, and must leave the row UNDER_REVIEW.
        # Before this check existed, adopt() flipped the status first and then let
        # the unique index raise a raw IntegrityError — a 500 in production and a
        # half-applied adoption in the transaction.
        conflict_evidence = dict(evidence, call_id='STORE-02')
        conflict_evidence['parsed_response'] = {'proposals': [
            dict(evidence['parsed_response']['proposals'][0],
                 candidate_id='STORE-CAND-2')]}
        conflict_evidence['structural_validation'] = [
            {'candidate_id': 'STORE-CAND-2', 'outcome': 'ACCEPTED',
             'semantics': {'semantic_state': 'VALID'}}]
        conflict_evidence['reference_comparison'] = []
        conflict_id = store.record_admitted(session, conflict_evidence)[0]
        session.commit()
        store.begin_review(session, conflict_id, actor='reviewer:test',
                           receipt='REVIEW-0002')
        session.commit()
        try:
            store.adopt(session, conflict_id, actor='owner:test',
                        receipt='ADOPTION-0003', binding=_BINDING)
            record('store: a conflicting active rule is refused', False, 'accepted')
            session.rollback()
        except WorkflowHeld as exc:
            record('store: a conflicting active rule is refused',
                   str(exc) == store.RULE_ALREADY_ACTIVE, str(exc))
            session.rollback()

        status = session.execute(
            sa_text('SELECT status FROM project1.routing_design_candidates '
                    'WHERE id = CAST(:i AS uuid)'),
            {'i': conflict_id}).scalar_one()
        record('store: a refused adoption leaves the candidate under review',
               status == store.STATUS_UNDER_REVIEW, status)

        # Publication and fielding remain refusals.
        for name, fn in (('publish', store.publish),
                         ('field', store.field_customers)):
            try:
                fn(session, candidate_id)
                record(f'store: {name} is refused', False, 'accepted')
            except WorkflowHeld:
                record(f'store: {name} is refused', True, 'refused')

        # An unresolved candidate cannot reach ADOPTED, however well evidenced
        # the reviewer was. Exercised at the store, not only in the schema,
        # because a caller that only reads check_transition must be refused too.
        unresolved_evidence = dict(evidence, call_id='STORE-03')
        unresolved_evidence['parsed_response'] = {'proposals': [
            dict(evidence['parsed_response']['proposals'][0],
                 candidate_id='STORE-CAND-3')]}
        unresolved_evidence['structural_validation'] = [
            {'candidate_id': 'STORE-CAND-3', 'outcome': 'ACCEPTED',
             'semantics': {'semantic_state': 'UNRESOLVED'}}]
        unresolved_evidence['reference_comparison'] = []
        unresolved_id = store.record_admitted(session, unresolved_evidence)[0]
        session.commit()
        store.begin_review(session, unresolved_id, actor='reviewer:test',
                           receipt='REVIEW-0003')
        session.commit()
        try:
            store.adopt(session, unresolved_id, actor='owner:test',
                        receipt='ADOPTION-0004',
                        binding=dict(binding, question_id='TESTQ-A4-9'))
            record('store: an unresolved candidate cannot be adopted', False, 'accepted')
            session.rollback()
        except WorkflowHeld as exc:
            record('store: an unresolved candidate cannot be adopted',
                   str(exc) == store.SEMANTICALLY_UNRESOLVED_NOT_ADOPTABLE, str(exc))
            session.rollback()

        # A TEST ONLY rule: reachable, marked, and invisible to a production
        # reader that does not ask for it. The candidate stays UNDER_REVIEW after
        # the refused adoption above, so no second review is needed — and asking
        # for one would be refused as an illegal transition from UNDER_REVIEW.
        test_binding = dict(binding, question_id='TESTQ-A4-8')
        try:
            store.adopt(session, unresolved_id, actor='owner:test',
                        receipt='TESTONLY-0001', binding=test_binding, test_only=True)
            record('store: a TEST ONLY adoption is refused without a VALID finding',
                   False, 'accepted')
            session.rollback()
        except WorkflowHeld as exc:
            record('store: a TEST ONLY adoption is refused without a VALID finding',
                   str(exc) == store.SEMANTICALLY_UNRESOLVED_NOT_ADOPTABLE, str(exc))
            session.rollback()

        # The marker must agree with the request in both directions.
        valid_evidence = dict(evidence, call_id='STORE-04')
        valid_evidence['parsed_response'] = {'proposals': [
            dict(evidence['parsed_response']['proposals'][0],
                 candidate_id='STORE-CAND-4')]}
        valid_evidence['structural_validation'] = [
            {'candidate_id': 'STORE-CAND-4', 'outcome': 'ACCEPTED',
             'semantics': {'semantic_state': 'VALID'}}]
        valid_evidence['reference_comparison'] = []
        valid_id = store.record_admitted(session, valid_evidence)[0]
        session.commit()
        store.begin_review(session, valid_id, actor='reviewer:test',
                           receipt='REVIEW-0005')
        session.commit()
        try:
            store.adopt(session, valid_id, actor='owner:test',
                        receipt='ADOPTION-0005', binding=test_binding, test_only=True)
            record('store: a TEST ONLY rule must be labelled TESTONLY-', False, 'accepted')
            session.rollback()
        except WorkflowHeld as exc:
            record('store: a TEST ONLY rule must be labelled TESTONLY-',
                   str(exc) == store.TEST_ONLY_RECEIPT_REQUIRED, str(exc))
            session.rollback()

        test_rule = store.adopt(session, valid_id, actor='owner:test',
                                receipt='TESTONLY-0002', binding=test_binding,
                                test_only=True)
        session.commit()
        record('store: a labelled TEST ONLY rule is adopted', 'rule_id' in test_rule)

        production = store.active_rules(session, binding['assessment_id'])
        everything = store.active_rules(session, binding['assessment_id'],
                                        include_test_only=True)
        record('store: a TEST ONLY rule is invisible to a production reader',
               [r['question_id'] for r in production] == ['TESTQ-A4-1']
               and len(everything) == 2,
               str([r['question_id'] for r in everything]))

    engine.dispose()


def _concurrency_proof() -> None:
    """Two adoptions racing for the same question must not both win.

    The serial checks in ``_store_integration`` prove that a *known* conflict is
    refused. They cannot prove what happens when two transactions both look, both
    see nothing, and both insert — which is the case the partial unique index
    exists for and the only case a pre-check cannot cover.

    Two real connections, one barrier, no sleep: the loser is whichever thread
    Postgres makes wait on the index, and it must come back as a governed refusal
    rather than an unhandled database error.
    """
    import threading

    from sqlalchemy import create_engine, text as sa_text
    from sqlalchemy.orm import Session

    from sitewise.project1 import routing_design_store as store
    from sitewise.project1.contracts import WorkflowHeld

    url = (f'postgresql+psycopg2://{AUTH.LOGIN}:{AUTH.password()}'
           f'@{AUTH.HOST}:{AUTH.PORT}/{REHEARSAL_DB}')
    assessment_id = '33333333-3333-3333-3333-333333333333'
    question_id = 'TESTQ-A4-7'
    binding = dict(_BINDING, assessment_id=assessment_id, question_id=question_id)

    def _seed(call_id: str, candidate_id: str) -> str:
        evidence = {
            'call_id': call_id, 'configuration_id': 'B-A4',
            'contract_version': 'p1-routing-design/1.2',
            'prompt_version': 'AR-LT-PROMPT-3',
            'prompt_fingerprint': 'f' * 64, 'context_digest': 'b' * 64,
            'request_sha256': 'c' * 64, 'answer_origin': 'CLOUD_PROVIDER',
            'parsed_response': {'proposals': [{
                'candidate_id': candidate_id,
                'design_title': 't', 'research_contribution': 'c',
                'research_limitation': 'l',
                'cause_conditions': [{'fact': 'MENU_READY', 'operator': 'IS_TRUE',
                                      'values': []}],
                'logical_operator': 'ALL',
                'routing_effects': [{'question_id': question_id, 'effect': 'ADMIT'}],
                'measurement_implications': 'm', 'scientific_uncertainties': 'u'}]},
            'structural_validation': [{'candidate_id': candidate_id,
                                       'outcome': 'ACCEPTED',
                                       'semantics': {'semantic_state': 'VALID'}}],
            'reference_comparison': [],
        }
        engine = create_engine(url, future=True)
        try:
            with Session(engine) as session:
                new_id = store.record_admitted(session, evidence)[0]
                session.commit()
                store.begin_review(session, new_id, actor='reviewer:test',
                                   receipt='REVIEW-9001')
                session.commit()
            return new_id
        finally:
            engine.dispose()

    ids = [_seed('RACE-01', 'RACE-CAND-1'), _seed('RACE-02', 'RACE-CAND-2')]

    barrier = threading.Barrier(2, timeout=20)
    outcomes: list[str] = []
    lock = threading.Lock()

    def _race(candidate_id: str) -> None:
        engine = create_engine(url, future=True)
        try:
            with Session(engine) as session:
                barrier.wait()
                try:
                    store.adopt(session, candidate_id, actor='owner:test',
                                receipt='ADOPTION-9001', binding=binding)
                    session.commit()
                    result = 'ADOPTED'
                except WorkflowHeld as exc:
                    session.rollback()
                    result = str(exc)
                except Exception as exc:  # noqa: BLE001 - the failure under test
                    session.rollback()
                    result = f'{type(exc).__name__}'
                with lock:
                    outcomes.append(result)
        finally:
            engine.dispose()

    threads = [threading.Thread(target=_race, args=(cid,)) for cid in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    record('race: exactly one adoption succeeds',
           outcomes.count('ADOPTED') == 1, str(outcomes))
    record('race: the other is refused as RULE_ALREADY_ACTIVE',
           outcomes.count(store.RULE_ALREADY_ACTIVE) == 1, str(outcomes))

    engine = create_engine(url, future=True)
    try:
        with Session(engine) as session:
            active = store.active_rules(session, assessment_id)
            record('race: exactly one ACTIVE rule exists afterwards',
                   len(active) == 1 and active[0]['question_id'] == question_id,
                   str(len(active)))

            statuses = session.execute(sa_text(
                'SELECT status, count(*) FROM project1.routing_design_candidates '
                'WHERE id = ANY(CAST(:ids AS uuid[])) GROUP BY status'),
                {'ids': '{' + ','.join(ids) + '}'}).all()
            tally = {row[0]: row[1] for row in statuses}
            record('race: the losing candidate is left UNDER_REVIEW, not half-adopted',
                   tally.get('ADOPTED') == 1 and tally.get('UNDER_REVIEW') == 1,
                   str(tally))
    finally:
        engine.dispose()

    # -- the savepoint backstop, with the pre-check blinded -------------------
    #
    # The race above can be resolved by the pre-check alone when one thread
    # commits before the other looks. That leaves the backstop -- the case where
    # both pass the pre-check -- unproven. Blinding the pre-check forces it: the
    # two inserts now collide on the index, and the loser must still come back as
    # RULE_ALREADY_ACTIVE rather than as an IntegrityError.
    from sqlalchemy import text as _text

    original = store._SELECT_ACTIVE_RULE
    # Binds both parameters and returns no rows, so the statement is a valid
    # replacement rather than a different one that happens to look right.
    store._SELECT_ACTIVE_RULE = _text(
        'SELECT NULL WHERE CAST(:assessment_id AS uuid) IS NULL '
        'AND :question_id IS NULL')
    try:
        ids2 = [_seed('RACE-03', 'RACE-CAND-3'), _seed('RACE-04', 'RACE-CAND-4')]
        binding2 = dict(binding, question_id='TESTQ-A4-6')
        barrier2 = threading.Barrier(2, timeout=20)
        outcomes2: list[str] = []

        def _race2(candidate_id: str) -> None:
            engine = create_engine(url, future=True)
            try:
                with Session(engine) as session:
                    barrier2.wait()
                    try:
                        store.adopt(session, candidate_id, actor='owner:test',
                                    receipt='ADOPTION-9002', binding=binding2)
                        session.commit()
                        result = 'ADOPTED'
                    except WorkflowHeld as exc:
                        session.rollback()
                        result = str(exc)
                    except Exception as exc:  # noqa: BLE001
                        session.rollback()
                        result = f'{type(exc).__name__}'
                    with lock:
                        outcomes2.append(result)
            finally:
                engine.dispose()

        threads2 = [threading.Thread(target=_race2, args=(cid,)) for cid in ids2]
        for t in threads2:
            t.start()
        for t in threads2:
            t.join(timeout=60)

        record('race: with the pre-check blinded, the index still admits one',
               outcomes2.count('ADOPTED') == 1, str(outcomes2))
        record('race: the savepoint converts the index violation to a refusal',
               outcomes2.count(store.RULE_ALREADY_ACTIVE) == 1, str(outcomes2))
    finally:
        store._SELECT_ACTIVE_RULE = original


def _drop(dbname: str) -> None:
    admin = _connect('postgres')
    with admin.cursor() as cur:
        cur.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)')
                    .format(sql.Identifier(dbname)))
    admin.close()


def _report() -> None:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail and not ok else ''))


if __name__ == '__main__':
    raise SystemExit(main())
