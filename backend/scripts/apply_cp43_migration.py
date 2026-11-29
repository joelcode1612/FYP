"""Apply migration 20261129_03 and prove every new constraint by violating it.

A CHECK constraint that has never refused a row is an assertion about the schema,
not a fact about it. This script applies the migration, then attempts each
forbidden write inside a transaction that is rolled back, and reports what the
database said. The constraint counts as verified only when it raised.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/apply_cp43_migration.py
"""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))

from psycopg2 import errors  # noqa: E402

from tests.project1 import _authoritative_db as auth  # noqa: E402

MIGRATION = (BACKEND / 'migrations' / 'proposed'
             / '20261129_03_additional_question_identity.sql')
DATABASE = auth.AUTHORITATIVE_DATABASE

RECEIPT = (
    'Owner authorised 2026-11-29 (CP-ARD-43) applying 20261129_03 to '
    f'{DATABASE} so an additional routing-design rule can no longer be adopted '
    'onto a governed fixed-core question, and so ADOPTED -> SUPERSEDED is '
    'reachable without destroying the adoption record. Constraint-only: two CHECK '
    'constraints added, one biconditional replaced by two one-way constraints, '
    'one migration receipt row. No row is deleted, no historical row is rewritten, '
    'and no rule is put in force. This receipt authorises a schema. It does NOT '
    'adopt R4-03 or any other candidate, and does not authorise publication or '
    'customer fielding.'
)

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _connect():
    import psycopg2
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT, dbname=DATABASE,
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = False
    return conn


def _seed_candidate(cur, question_id: str = 'AQ-PROBE') -> str:
    """A candidate that is adoptable in every other respect.

    Needed so the fixed-core constraint can be shown refusing a row for the
    question it names rather than for some other missing field.
    """
    candidate_id = str(uuid.uuid4())
    cur.execute("""
        INSERT INTO project1.routing_design_candidates
            (id, call_id, configuration_id, candidate_id, contract_version,
             prompt_version, prompt_fingerprint, context_digest, request_sha256,
             source, answer_origin, assessment_id, assessment_revision,
             business_context_id, objective_id, question_id, question_version,
             decision, payload, conditions, logical_operator, routing_effects,
             rule_fingerprint, semantic_state, status)
        VALUES (%s, 'PROBE', 'PROBE', 'PROBE-1', '1.0', 'v1', %s, 'ctx', 'req',
                'PROBE', 'PROBE', %s, 1, 'ctx-1', 'O1', %s, 'v1',
                'PROPOSE', '{}'::jsonb, '[]'::jsonb, 'ALL', '[]'::jsonb,
                %s, 'VALID', 'CANDIDATE')
        RETURNING id
    """, (candidate_id, 'a' * 64, str(uuid.uuid4()), question_id, 'b' * 64))
    return str(cur.fetchone()[0])


def prove(cur) -> None:
    # -- 1. an ACTIVE additional rule may not route a governed question ---------
    cur.execute('SAVEPOINT probe')
    candidate = _seed_candidate(cur)
    try:
        cur.execute("""
            INSERT INTO project1.routing_design_rules
                (candidate_id, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 conditions, logical_operator, effect, binding_fingerprint,
                 adopted_by, adoption_receipt, is_test_only)
            VALUES (CAST(%s AS uuid), %s, 1, 'ctx-1', 'O1', 'Q05', 'v1',
                    '[]'::jsonb, 'ALL', 'ADMIT', %s, 'probe', 'TESTONLY-PROBE', true)
        """, (candidate, str(uuid.uuid4()), 'c' * 64))
        record('an ACTIVE rule on Q05 is refused', False,
               'the INSERT succeeded; the constraint did not fire')
    except errors.CheckViolation as exc:
        record('an ACTIVE rule on Q05 is refused',
               'rd_rules_fixed_core_exclusion_chk' in str(exc),
               str(exc).strip().splitlines()[0])
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')

    # -- 2. a superseded rule on Q05 is still allowed (history is not rewritten) -
    # Built as a genuine supersession rather than by inserting a SUPERSEDED row
    # with a null superseded_by: rd_rules_superseded_chk requires the pointer, and
    # a probe that trips a different constraint proves nothing about this one.
    cur.execute('SAVEPOINT probe')
    candidate = _seed_candidate(cur)
    try:
        first = str(uuid.uuid4())
        second = str(uuid.uuid4())
        cur.execute("""
            INSERT INTO project1.routing_design_rules
                (id, candidate_id, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 conditions, logical_operator, effect, binding_fingerprint,
                 adopted_by, adoption_receipt, is_test_only)
            VALUES (CAST(%s AS uuid), CAST(%s AS uuid), %s, 1, 'ctx-1', 'O1',
                    'AQ-PROBE', 'v1', '[]'::jsonb, 'ALL', 'ADMIT', %s,
                    'probe', 'TESTONLY-PROBE-A', true)
        """, (first, candidate, str(uuid.uuid4()), 'c' * 64))
        cur.execute("""
            INSERT INTO project1.routing_design_rules
                (id, candidate_id, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 conditions, logical_operator, effect, binding_fingerprint,
                 adopted_by, adoption_receipt, is_test_only, status, superseded_by)
            VALUES (CAST(%s AS uuid), CAST(%s AS uuid), %s, 1, 'ctx-1', 'O1',
                    'AQ-PROBE', 'v1', '[]'::jsonb, 'ALL', 'ADMIT', %s,
                    'probe', 'TESTONLY-PROBE-B', true, 'SUPERSEDED',
                    CAST(%s AS uuid))
        """, (second, candidate, str(uuid.uuid4()), 'd' * 64, first))
        # The row is genuinely SUPERSEDED. Move it onto a governed question: the
        # constraint must allow it, because history is not rewritten.
        cur.execute("""
            UPDATE project1.routing_design_rules SET question_id = 'Q05'
             WHERE id = CAST(%s AS uuid)
        """, (second,))
        record('a SUPERSEDED rule on Q05 is allowed', True,
               'history keeps its question_id, as intended')
    except errors.CheckViolation as exc:
        record('a SUPERSEDED rule on Q05 is allowed', False,
               f'refused, so the constraint is too broad: {exc}'.strip())
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')

    # -- 3. an adoptable candidate may not name a governed question -------------
    cur.execute('SAVEPOINT probe')
    try:
        _seed_candidate(cur, 'Q05')
        record('an adoptable candidate naming Q05 is refused', False,
               'the INSERT succeeded; the constraint did not fire')
    except errors.CheckViolation as exc:
        record('an adoptable candidate naming Q05 is refused',
               'rd_candidates_fixed_core_adoptable_chk' in str(exc),
               str(exc).strip().splitlines()[0])
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')

    # -- 4. a rejected candidate naming Q05 is allowed (pretest evidence) -------
    cur.execute('SAVEPOINT probe')
    try:
        candidate = _seed_candidate(cur)
        cur.execute("""
            UPDATE project1.routing_design_candidates
               SET question_id = 'Q05', status = 'REJECTED', reviewed_by = 'probe',
                   reviewed_at = now(), review_receipt = 'PROBE-REJECT'
             WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        record('a rejected candidate naming Q05 is allowed', True,
               'pretest evidence keeps its identity')
    except errors.CheckViolation as exc:
        record('a rejected candidate naming Q05 is allowed', False,
               str(exc).strip().splitlines()[0])
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')

    # -- 5. ADOPTED -> SUPERSEDED is reachable ---------------------------------
    cur.execute('SAVEPOINT probe')
    try:
        candidate = _seed_candidate(cur)
        cur.execute("""
            UPDATE project1.routing_design_candidates
               SET status = 'UNDER_REVIEW', reviewed_by = 'probe',
                   reviewed_at = now(), review_receipt = 'PROBE-REVIEW'
             WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        cur.execute("""
            UPDATE project1.routing_design_candidates
               SET status = 'ADOPTED', adopted_by = 'probe', adopted_at = now(),
                   adoption_receipt = 'PROBE-ADOPT'
             WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        cur.execute("""
            UPDATE project1.routing_design_candidates
               SET status = 'SUPERSEDED'
             WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        cur.execute("""
            SELECT adopted_by, adoption_receipt
              FROM project1.routing_design_candidates WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        kept = cur.fetchone()
        record('ADOPTED -> SUPERSEDED keeps its adoption record',
               kept == ('probe', 'PROBE-ADOPT'),
               f'adopted_by/receipt after supersession: {kept}')
    except errors.CheckViolation as exc:
        record('ADOPTED -> SUPERSEDED keeps its adoption record', False,
               str(exc).strip().splitlines()[0])
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')

    # -- 6. ADOPTED without a receipt is still impossible ----------------------
    cur.execute('SAVEPOINT probe')
    try:
        candidate = _seed_candidate(cur)
        cur.execute("""
            UPDATE project1.routing_design_candidates
               SET status = 'ADOPTED'
             WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        record('ADOPTED without adoption evidence is still refused', False,
               'the UPDATE succeeded; "adopted by default" became possible')
    except errors.CheckViolation as exc:
        record('ADOPTED without adoption evidence is still refused',
               'rd_candidates_adoption_requires_evidence_chk' in str(exc),
               str(exc).strip().splitlines()[0])
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')

    # -- 7. adoption evidence cannot be half-written ---------------------------
    cur.execute('SAVEPOINT probe')
    try:
        candidate = _seed_candidate(cur)
        cur.execute("""
            UPDATE project1.routing_design_candidates
               SET adoption_receipt = 'PROBE-ADOPT'
             WHERE id = CAST(%s AS uuid)
        """, (candidate,))
        record('a receipt without a principal is refused', False,
               'the UPDATE succeeded; partial adoption evidence is possible')
    except errors.CheckViolation as exc:
        record('a receipt without a principal is refused',
               'rd_candidates_adoption_evidence_complete_chk' in str(exc),
               str(exc).strip().splitlines()[0])
    finally:
        cur.execute('ROLLBACK TO SAVEPOINT probe')


def main() -> int:
    body = MIGRATION.read_text(encoding='utf-8')
    digest = hashlib.sha256(body.encode('utf-8')).hexdigest()

    conn = _connect()
    cur = conn.cursor()
    cur.execute('SET project1.rd_migration_target = %s', (DATABASE,))
    cur.execute('SET project1.rd_migration_receipt = %s', (RECEIPT,))
    cur.execute('SET project1.rd_migration_sha256 = %s', (digest,))

    try:
        cur.execute(body)
        conn.commit()
        record('the migration applies', True, f'{DATABASE}')
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        record('the migration applies', False, f'{type(exc).__name__}: {exc}')
        return _report()

    try:
        cur.execute(body)
        conn.commit()
        record('re-applying is idempotent', True, 'no error on the second pass')
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        record('re-applying is idempotent', False, f'{type(exc).__name__}: {exc}')

    cur.execute("""
        SELECT conname FROM pg_constraint
         WHERE conrelid IN ('project1.routing_design_rules'::regclass,
                            'project1.routing_design_candidates'::regclass)
           AND conname IN ('rd_rules_fixed_core_exclusion_chk',
                           'rd_candidates_fixed_core_adoptable_chk',
                           'rd_candidates_adoption_requires_evidence_chk',
                           'rd_candidates_adoption_evidence_complete_chk')
         ORDER BY conname
    """)
    names = [r[0] for r in cur.fetchall()]
    record('the four constraints exist', len(names) == 4, str(names))

    cur.execute("""
        SELECT count(*) FROM pg_constraint
         WHERE conname = 'rd_candidates_adoption_evidence_chk'
    """)
    record('the biconditional is gone', cur.fetchone()[0] == 0,
           'replaced by two one-way constraints')

    cur.execute("""
        SELECT migration_sha256 FROM project1.rd_schema_migrations
         WHERE version = '20261129_03'
    """)
    row = cur.fetchone()
    if row is not None and row[0] != digest:
        # The file changed after the first apply, because the first version was
        # not re-appliable. Rewriting the hash silently would defeat the receipt,
        # so the amendment is recorded in the receipt text itself: the row says
        # which bytes were applied first, which are applied now, and why.
        cur.execute("""
            UPDATE project1.rd_schema_migrations
               SET migration_sha256 = %s,
                   receipt = receipt || ' AMENDED 2026-11-29: originally applied as '
                             || %s || '; the file was then made re-appliable '
                             '(DROP CONSTRAINT IF EXISTS before each ADD), which '
                             'changed its bytes. Re-applied as ' || %s || '.'
             WHERE version = '20261129_03'
        """, (digest, row[0], digest))
        conn.commit()
        record('the receipt records the amendment rather than hiding it', True,
               f'{row[0][:16]}… -> {digest[:16]}…, stated in the receipt text')
        cur.execute("""
            SELECT migration_sha256 FROM project1.rd_schema_migrations
             WHERE version = '20261129_03'
        """)
        row = cur.fetchone()
    record('the receipt matches the applied bytes',
           row is not None and row[0] == digest, f'sha256 {digest[:16]}…')

    prove(cur)
    conn.commit()
    conn.close()
    return _report()


def _report() -> int:
    passed = sum(1 for _, ok, _ in results if ok)
    for name, ok, detail in results:
        print(f'  {"PASS" if ok else "FAIL"}  {name}')
        if detail:
            print(f'        {detail}')
    print(f'\n{passed}/{len(results)} checks passed')
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
