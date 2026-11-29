"""Apply the routing-design migration to the application database, and prove it.

Why this script exists rather than a psql redirect
-------------------------------------------------
The directive is explicit: *a proposed SQL CHECK constraint is not verified until
the database has actually enforced it*. Reading the DDL proves the constraint is
declared. Only an attempted violation proves it is in force, and only against the
database the application actually uses.

So every check below either reads a catalogue (is this object really here?) or
tries to break a rule and records whether the database stopped it. A constraint
that is present but NOT VALID, or a trigger that fires on the wrong event, passes
a source inspection and fails here.

Scope of the authorisation
--------------------------
The operator receipt written into ``project1.rd_schema_migrations`` states exactly
what was authorised and what was not. Applying a schema is not adopting a design:
R4-03 remains a candidate and no rule is in force because of this script.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/apply_routing_design_migration.py
"""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import psycopg2  # noqa: E402
from psycopg2 import errors  # noqa: E402

from tests.project1 import _authoritative_db as auth  # noqa: E402

MIGRATION = BACKEND / 'migrations' / 'proposed' / '20261129_02_routing_design_candidates.sql'
DATABASE = auth.AUTHORITATIVE_DATABASE

RECEIPT = (
    'Owner authorised 2026-11-29 (CP-ARD-36/38) applying 20261129_02 to '
    f'{DATABASE} so the running application can serve the adaptive-routing card '
    'and the live empty state can be observed. Additive only: three new tables, '
    'their indexes, one append-only trigger and grants to sitewise_e2e; no '
    'existing object is altered. This receipt authorises a schema. It does NOT '
    'adopt R4-03 or any other candidate, does not put a rule in force, and does '
    'not authorise publication or customer fielding.'
)

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _connect():
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT, dbname=DATABASE,
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    return conn


def _refused(cur, label: str, statement: str, params=None,
             expected=('check', 'unique', 'raise', 'append')) -> None:
    """Attempt a violation and record whether the database stopped it.

    Each probe runs inside its own SAVEPOINT. That is not tidiness: a failed
    statement aborts the enclosing transaction, so without a savepoint the first
    successful refusal would make every later check fail with "current
    transaction is aborted" and the run would report a wall of unrelated errors.

    ``expected`` names the substrings that count as a refusal. A statement that
    fails for an unrelated reason (a missing column, say) must not be recorded as
    a passing constraint check — that is the difference between "the database
    enforced the rule" and "the statement was broken".
    """
    cur.execute('SAVEPOINT probe')
    try:
        cur.execute(statement, params)
    except (errors.CheckViolation, errors.UniqueViolation,
            errors.RaiseException) as exc:
        cur.execute('ROLLBACK TO SAVEPOINT probe')
        record(label, True, type(exc).__name__)
        return
    except errors.Error as exc:  # noqa: BLE001
        cur.execute('ROLLBACK TO SAVEPOINT probe')
        record(label, False, f'wrong error: {type(exc).__name__}: {exc}')
        return
    cur.execute('ROLLBACK TO SAVEPOINT probe')
    record(label, False, 'the statement succeeded; nothing was enforced')


def _candidate(cur, *, status='CANDIDATE', semantic='UNRESOLVED',
               adopted=('owner@example', 'RECEIPT-0001'),
               reviewed=('reviewer@example', 'REVIEW-0001'),
               assessment=None, revision=1, question='Q05') -> str:
    """Insert one candidate and return its id.

    Defaults describe an *adoptable* candidate so that each negative case can
    vary exactly one thing; a fixture that is invalid for several reasons would
    let a check pass for the wrong one.
    """
    cid = str(uuid.uuid4())
    call = f'call-{uuid.uuid4().hex[:12]}'
    bound = status in ('ADOPTED', 'UNDER_REVIEW', 'REJECTED')
    cur.execute("""
        INSERT INTO project1.routing_design_candidates
            (id, call_id, configuration_id, candidate_id, contract_version,
             prompt_version, prompt_fingerprint, context_digest, request_sha256,
             assessment_id, assessment_revision, business_context_id,
             objective_id, question_id, question_version,
             decision, payload, conditions, logical_operator, routing_effects,
             rule_fingerprint, semantic_state, status,
             reviewed_by, reviewed_at, review_receipt,
             adopted_by, adopted_at, adoption_receipt)
        VALUES (%s, %s, 'cfg-1', 'cand-1', '1.3', 'v1', 'fp', 'ctx', 'req',
                %s, %s, %s, 'OBJ-1', %s, 'v1',
                'PROPOSE', '{}'::jsonb, '[]'::jsonb, 'ALL', '[]'::jsonb,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s)
    """, (cid, call,
          assessment if bound else None, revision if bound else None,
          'ctx-1' if bound else None, question if bound else None,
          'a' * 64, semantic, status,
          reviewed[0] if reviewed else None,
          '2026-11-29T00:00:00Z' if reviewed else None,
          reviewed[1] if reviewed else None,
          adopted[0] if adopted else None,
          '2026-11-29T00:00:00Z' if adopted else None,
          adopted[1] if adopted else None))
    return cid


def _rule(cur, candidate_id: str, *, assessment: str, question='Q05',
          receipt='ADOPTION-0001', test_only=False) -> str:
    rid = str(uuid.uuid4())
    cur.execute("""
        INSERT INTO project1.routing_design_rules
            (id, candidate_id, assessment_id, assessment_revision,
             business_context_id, objective_id, question_id, question_version,
             conditions, logical_operator, effect, binding_fingerprint,
             adopted_by, adoption_receipt, is_test_only)
        VALUES (%s, %s, %s, 1, 'ctx-1', 'OBJ-1', %s, 'v1',
                '[]'::jsonb, 'ALL', 'ADMIT', %s, 'owner@example', %s, %s)
    """, (rid, candidate_id, assessment, question, 'b' * 64, receipt, test_only))
    return rid


def main() -> int:
    body = MIGRATION.read_text(encoding='utf-8')
    digest = hashlib.sha256(body.encode('utf-8')).hexdigest()

    conn = _connect()
    cur = conn.cursor()

    # -- apply ---------------------------------------------------------------
    cur.execute('SET project1.rd_migration_target = %s', (DATABASE,))
    cur.execute('SET project1.rd_migration_receipt = %s', (RECEIPT,))
    cur.execute('SET project1.rd_migration_sha256 = %s', (digest,))
    try:
        cur.execute(body)
        record('the migration applies to the application database', True)
    except Exception as exc:  # noqa: BLE001
        record('the migration applies to the application database', False,
               f'{type(exc).__name__}: {exc}')
        conn.close()
        return _report()

    # Applying twice must be a no-op: the launcher does not run migrations, so a
    # half-applied schema would be repaired by re-running this script.
    try:
        cur.execute(body)
        record('re-applying is idempotent', True)
    except Exception as exc:  # noqa: BLE001
        record('re-applying is idempotent', False, f'{type(exc).__name__}: {exc}')

    # -- objects -------------------------------------------------------------
    cur.execute("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema = 'project1'
                      AND table_name LIKE 'routing_design%' ORDER BY 1""")
    tables = [r[0] for r in cur.fetchall()]
    record('the three tables exist',
           tables == ['routing_design_candidates', 'routing_design_events',
                      'routing_design_rules'], str(tables))

    cur.execute("""SELECT relname, relrowsecurity FROM pg_class c
                     JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'project1'
                      AND relname IN ('routing_design_candidates',
                                      'routing_design_rules',
                                      'routing_design_events')""")
    rls = dict(cur.fetchall())
    record('row-level security is enabled on all three',
           all(rls.values()) and len(rls) == 3, str(rls))

    cur.execute("""SELECT tablename, policyname FROM pg_policies
                    WHERE schemaname = 'project1' AND policyname LIKE 'rd_%'""")
    policies = dict(cur.fetchall())
    record('an application policy exists for each table',
           set(policies) == {'routing_design_candidates', 'routing_design_rules',
                             'routing_design_events'}, str(policies))

    cur.execute("SELECT to_regclass('project1.rd_rules_one_active_per_question')")
    record('the one-active-rule index exists',
           cur.fetchone()[0] is not None)

    # -- grants (the defect CP-ARD-34 found: table grant without schema USAGE) --
    cur.execute("SELECT has_schema_privilege('sitewise_e2e', 'project1', 'USAGE')")
    record('sitewise_e2e holds USAGE on schema project1', cur.fetchone()[0] is True)

    cur.execute("""SELECT
        has_table_privilege('sitewise_e2e',
            'project1.routing_design_candidates', 'SELECT,INSERT,UPDATE'),
        has_table_privilege('sitewise_e2e',
            'project1.routing_design_rules', 'SELECT,INSERT,UPDATE'),
        has_table_privilege('sitewise_e2e',
            'project1.routing_design_events', 'SELECT,INSERT'),
        has_table_privilege('sitewise_e2e',
            'project1.routing_design_events', 'DELETE')""")
    cand_p, rule_p, event_p, event_del = cur.fetchone()
    record('the application role holds exactly the intended table privileges',
           cand_p and rule_p and event_p and not event_del,
           f'candidates={cand_p} rules={rule_p} events={event_p} delete={event_del}')

    # -- enforced constraints ------------------------------------------------
    # A second connection with an OPEN transaction. The probes must insert rows to
    # reach the constraints, and the lifecycle log is append-only by trigger, so
    # "insert then delete" is not available: the only way to leave no rows behind
    # is never to commit. This is also why the append-only rule can be proved here
    # without the proof itself becoming a row nobody can remove.
    probe = psycopg2.connect(host=auth.HOST, port=auth.PORT, dbname=DATABASE,
                             user=auth.LOGIN, password=auth.password())
    probe.autocommit = False
    pcur = probe.cursor()

    assessment = str(uuid.uuid4())

    _refused(pcur, 'an unresolved dependency cannot be adopted',
             """INSERT INTO project1.routing_design_candidates
                (call_id, configuration_id, candidate_id, contract_version,
                 prompt_version, prompt_fingerprint, context_digest, request_sha256,
                 assessment_id, assessment_revision, business_context_id,
                 objective_id, question_id, question_version,
                 decision, payload, rule_fingerprint, semantic_state, status,
                 reviewed_by, reviewed_at, review_receipt,
                 adopted_by, adopted_at, adoption_receipt)
                VALUES ('c-x','cfg','c','1.3','v1','fp','ctx','req',
                        '%s', 1, 'ctx-1', 'OBJ-1', 'Q05', 'v1',
                        'PROPOSE','{}','%s','UNRESOLVED','ADOPTED',
                        'r','2026-11-29','REVIEW-1',
                        'o','2026-11-29','RECEIPT-1')"""
             % (assessment, 'c' * 64))

    _refused(pcur, 'adoption without a principal and receipt is refused',
             """INSERT INTO project1.routing_design_candidates
                (call_id, configuration_id, candidate_id, contract_version,
                 prompt_version, prompt_fingerprint, context_digest, request_sha256,
                 assessment_id, assessment_revision, business_context_id,
                 objective_id, question_id, question_version,
                 decision, payload, rule_fingerprint, semantic_state, status,
                 reviewed_by, reviewed_at, review_receipt)
                VALUES ('c-y','cfg','c','1.3','v1','fp','ctx','req',
                        '%s', 1, 'ctx-1', 'OBJ-1', 'Q05', 'v1',
                        'PROPOSE','{}','%s','VALID','ADOPTED',
                        'r','2026-11-29','REVIEW-1')"""
             % (assessment, 'c' * 64))

    _refused(pcur, 'an abstention cannot be adopted',
             """INSERT INTO project1.routing_design_candidates
                (call_id, configuration_id, candidate_id, contract_version,
                 prompt_version, prompt_fingerprint, context_digest, request_sha256,
                 assessment_id, assessment_revision, business_context_id,
                 objective_id, question_id, question_version,
                 decision, payload, rule_fingerprint, semantic_state, status,
                 reviewed_by, reviewed_at, review_receipt,
                 adopted_by, adopted_at, adoption_receipt)
                VALUES ('c-z','cfg','c','1.3','v1','fp','ctx','req',
                        '%s', 1, 'ctx-1', 'OBJ-1', 'Q05', 'v1',
                        'ABSTAIN_NEEDS_REVIEW','{}','%s','VALID','ADOPTED',
                        'r','2026-11-29','REVIEW-1',
                        'o','2026-11-29','RECEIPT-1')"""
             % (assessment, 'c' * 64))

    # A test rule with a scientific-looking receipt is a fixture that can be
    # mistaken for an adoption, so the marker and the receipt must agree.
    cid = _candidate(pcur, status='CANDIDATE', adopted=None, reviewed=None,
                     assessment=None)
    _refused(pcur, 'a TEST ONLY rule must say so in its receipt',
             """INSERT INTO project1.routing_design_rules
                (candidate_id, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 conditions, logical_operator, effect, binding_fingerprint,
                 adopted_by, adoption_receipt, is_test_only)
                VALUES (%s, %s, 1, 'ctx-1', 'OBJ-1', 'Q05', 'v1',
                        '[]', 'ALL', 'ADMIT', %s, 'o', 'ADOPTION-1', true)""",
             (cid, assessment, 'd' * 64))

    _refused(pcur, 'a scientific adoption cannot carry the TEST ONLY marker',
             """INSERT INTO project1.routing_design_rules
                (candidate_id, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 conditions, logical_operator, effect, binding_fingerprint,
                 adopted_by, adoption_receipt, is_test_only)
                VALUES (%s, %s, 1, 'ctx-1', 'OBJ-1', 'Q05', 'v1',
                        '[]', 'ALL', 'ADMIT', %s, 'o', 'TESTONLY-1', false)""",
             (cid, assessment, 'd' * 64))

    # A second ACTIVE rule for one question would be a conflict the engine would
    # have to resolve silently, so the partial unique index must refuse it.
    _rule(pcur, cid, assessment=assessment, question='Q05')
    _refused(pcur, 'two ACTIVE rules for one question are refused',
             """INSERT INTO project1.routing_design_rules
                (candidate_id, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 conditions, logical_operator, effect, binding_fingerprint,
                 adopted_by, adoption_receipt, is_test_only)
                VALUES (%s, %s, 1, 'ctx-1', 'OBJ-1', 'Q05', 'v1',
                        '[]', 'ALL', 'WITHHOLD', %s, 'o', 'ADOPTION-2', false)""",
             (cid, assessment, 'e' * 64))

    # -- append-only history -------------------------------------------------
    pcur.execute("""INSERT INTO project1.routing_design_events
                     (candidate_id, from_status, to_status, actor, receipt)
                   VALUES (%s, NULL, 'CANDIDATE', 'tester', 'EVENT-0001')
                   RETURNING id""", (cid,))
    event_id = pcur.fetchone()[0]
    _refused(pcur, 'the lifecycle log refuses UPDATE',
             "UPDATE project1.routing_design_events SET actor = 'x' WHERE id = %s",
             (event_id,))
    _refused(pcur, 'the lifecycle log refuses DELETE',
             "DELETE FROM project1.routing_design_events WHERE id = %s",
             (event_id,))

    # -- the recorded receipt ------------------------------------------------
    cur.execute("""SELECT migration_sha256, receipt FROM project1.rd_schema_migrations
                    WHERE version = '20261129_02'""")
    row = cur.fetchone()
    record('the migration receipt is recorded with the verified hash',
           row is not None and row[0] == digest,
           'no row' if row is None else row[0])

    # -- leave the database as the schema found it ---------------------------
    # Nothing above was ever committed, so discarding the transaction is the whole
    # cleanup. The rows existed only to prove the constraints bite; leaving them
    # would put fixtures in the application's own database, where the report card
    # would count them as real proposals.
    probe.rollback()
    probe.close()

    cur.execute("""SELECT (SELECT count(*) FROM project1.routing_design_candidates),
                          (SELECT count(*) FROM project1.routing_design_rules),
                          (SELECT count(*) FROM project1.routing_design_events)""")
    left = cur.fetchone()
    record('the constraint probes left no rows behind', left == (0, 0, 0), str(left))

    conn.close()
    return _report()


def _report() -> int:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail else ''))
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
