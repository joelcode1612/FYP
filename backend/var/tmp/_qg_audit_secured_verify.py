"""Reproduce the secured QG-audit security properties on a disposable proof DB.

Every write happens inside one transaction that is rolled back, so the proof
database is left exactly as it was found. Nothing here touches the governed
database.

Run:  python var/tmp/_qg_audit_secured_verify.py [dbname]
"""
from __future__ import annotations

import sys
import uuid

import psycopg2
from psycopg2 import errors

DB = sys.argv[1] if len(sys.argv) > 1 else 'project1_qg_audit_secured_proof2'
DSN = f'postgresql://postgres@127.0.0.1:5544/{DB}'

A = str(uuid.uuid4())   # owner / actor
B = str(uuid.uuid4())   # a different owner

gates: list[tuple[str, bool, str]] = []


def gate(name: str, ok: bool, detail: str = '') -> None:
    gates.append((name, bool(ok), detail))


def main() -> int:
    con = psycopg2.connect(DSN)
    con.autocommit = False
    cur = con.cursor()
    cur.execute("select current_database(), current_user, "
                "(select rolsuper from pg_roles where rolname=current_user)")
    db, role, su = cur.fetchone()
    print(f'database={db} role={role} super={su}')

    def expect_error(sql, params=None, label='') -> str:
        cur.execute('SAVEPOINT s')
        try:
            cur.execute(sql, params)
            cur.execute('ROLLBACK TO SAVEPOINT s')
            return 'NO_ERROR'
        except Exception as exc:  # noqa: BLE001
            cur.execute('ROLLBACK TO SAVEPOINT s')
            return type(exc).__name__

    # ---- act as the writer role -------------------------------------------
    cur.execute('SET LOCAL ROLE p1ai_engine')
    cur.execute("select current_user, (select rolsuper from pg_roles where rolname=current_user)")
    writer, wsu = cur.fetchone()
    cur.execute("select set_config('project1.actor_id', %s, true)", (A,))

    cols = ('explanation_id, idempotency_key, assessment_id, candidate_id, owner_user_id, '
            'candidate_revision, source_fingerprint, context_hash, candidate_digest, '
            'renderer_version, origin, execution_kind, validation_status, '
            'validation_findings, outcome, refusal_code, authority, admitted, served')
    vals = ('%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, '
            "'NONE', false, %s")

    def row(owner=A, outcome='RENDERED', refusal=None, served=True, origin='DETERMINISTIC_TEMPLATE',
            key=None):
        return ('qg:' + str(uuid.uuid4()), key or (uuid.uuid4().hex + uuid.uuid4().hex)[:64],
                str(uuid.uuid4()), str(uuid.uuid4()), owner, 25,
                'a' * 64, 'b' * 64, 'c' * 64, 'qg-explanation/1', origin,
                'DETERMINISTIC_ONLY', 'valid' if outcome == 'RENDERED' else 'not_validated',
                '[{"rule_id":"QV-01","passed":true}]', outcome, refusal, served)

    insert_sql = f'INSERT INTO project1_ai.qg_explanation_audit ({cols}) VALUES ({vals}) RETURNING audit_id'

    # G1 exact writer payload accepted
    try:
        cur.execute('SAVEPOINT g1')
        cur.execute(insert_sql, row())
        audit_id = cur.fetchone()[0]
        gate('G1 writer payload accepted', True, str(audit_id))
    except Exception as exc:  # noqa: BLE001
        cur.execute('ROLLBACK TO SAVEPOINT g1')
        gate('G1 writer payload accepted', False, f'{type(exc).__name__}: {exc}')
        print('   -> cannot continue without a row')
        con.rollback()
        _report()
        return 1

    # G2 readback with same identity, as the same actor
    cur.execute('select owner_user_id, outcome, served, authority, admitted '
                'from project1_ai.qg_explanation_audit where audit_id=%s', (str(audit_id),))
    got = cur.fetchone()
    gate('G2 readback identity', got is not None and str(got[0]) == A and got[2] is True, str(got))

    # G3 duplicate idempotency key refused
    dup = row(key=(uuid.uuid4().hex + uuid.uuid4().hex)[:64])
    cur.execute('SAVEPOINT g3')
    cur.execute(insert_sql, dup)
    cur.execute('SAVEPOINT g3b')
    try:
        cur.execute(insert_sql, dup)
        gate('G3 duplicate idempotency key refused', False, 'accepted')
    except errors.UniqueViolation as exc:
        cur.execute('ROLLBACK TO SAVEPOINT g3b')
        gate('G3 duplicate idempotency key refused', True, type(exc).__name__)

    # G4/G5 UPDATE and DELETE refused
    # Refusal is what matters; the *mechanism* is recorded. p1ai_engine holds no
    # UPDATE/DELETE grant, so the privilege layer refuses first and the trigger
    # never fires. Both are refusals and both are reported.
    e4 = expect_error(f'UPDATE project1_ai.qg_explanation_audit SET served=false '
                      f"WHERE audit_id='{audit_id}'")
    gate('G4 UPDATE refused', e4 != 'NO_ERROR', e4)
    e5 = expect_error(f"DELETE FROM project1_ai.qg_explanation_audit WHERE audit_id='{audit_id}'")
    gate('G5 DELETE refused', e5 != 'NO_ERROR', e5)

    # G6 event accepted, G7 duplicate event refused
    ev = ("INSERT INTO project1_ai.qg_explanation_audit_events "
          "(audit_id, event_kind, actor_user_id, owner_user_id, detail) "
          "VALUES (%s,'DISPLAYED',%s,%s,'{}'::jsonb) RETURNING event_id")
    try:
        cur.execute('SAVEPOINT g6')
        cur.execute(ev, (str(audit_id), A, A))
        cur.fetchone()
        gate('G6 DISPLAYED event accepted', True)
    except Exception as exc:  # noqa: BLE001
        cur.execute('ROLLBACK TO SAVEPOINT g6')
        gate('G6 DISPLAYED event accepted', False, f'{type(exc).__name__}: {exc}')
    gate('G7 duplicate event refused',
         expect_error(ev, (str(audit_id), A, A)) == 'UniqueViolation')

    # G8 event kind other than DISPLAYED/OWNER_REVIEWED refused
    gate('G8 GENERATED not recordable as an event',
         expect_error(ev.replace("'DISPLAYED'", "'GENERATED'"), (str(audit_id), A, A))
         in ('CheckViolation',))

    # G9 event actor must equal owner
    gate('G9 event actor != owner refused',
         expect_error(ev.replace("'DISPLAYED'", "'OWNER_REVIEWED'"), (str(audit_id), B, A))
         in ('CheckViolation',))

    # G10 event on a foreign audit id refused (composite FK)
    e10 = expect_error(ev.replace("'DISPLAYED'", "'OWNER_REVIEWED'"), (str(uuid.uuid4()), B, B))
    gate('G10 event on unknown parent refused', e10 != 'NO_ERROR', e10)

    # G11 authority/admission may not be asserted
    cur.execute('SAVEPOINT g11')
    try:
        cur.execute(insert_sql.replace("'NONE', false", "'CANDIDATE_UNVERIFIED', false"), row())
        gate('G11 authority assertion refused', False, 'accepted')
    except errors.CheckViolation:
        cur.execute('ROLLBACK TO SAVEPOINT g11')
        gate('G11 authority assertion refused', True, 'CheckViolation')

    # G12 withheld must name a refusal
    cur.execute('SAVEPOINT g12')
    try:
        cur.execute(insert_sql, row(outcome='WITHHELD', refusal=None, served=False))
        gate('G12 withheld without refusal refused', False, 'accepted')
    except errors.CheckViolation:
        cur.execute('ROLLBACK TO SAVEPOINT g12')
        gate('G12 withheld without refusal refused', True, 'CheckViolation')

    # G13 served requires rendered
    cur.execute('SAVEPOINT g13')
    try:
        cur.execute(insert_sql, row(outcome='WITHHELD', refusal='X', served=True))
        gate('G13 served on withheld refused', False, 'accepted')
    except errors.CheckViolation:
        cur.execute('ROLLBACK TO SAVEPOINT g13')
        gate('G13 served on withheld refused', True, 'CheckViolation')

    # G14 writer cannot see another owner's rows
    cur.execute("select set_config('project1.actor_id', %s, true)", (B,))
    cur.execute('select count(*) from project1_ai.qg_explanation_audit')
    seen = cur.fetchone()[0]
    gate('G14 cross-owner read isolated', seen == 0, f'rows visible to other owner = {seen}')

    # G15 writer cannot insert a row for another owner
    gate('G15 cross-owner insert refused',
         expect_error(insert_sql, row(owner=A)) in ('InsufficientPrivilege', 'CheckViolation'))

    # G16 writer cannot read the reviewer view (not granted)
    gate('G16 writer not granted the view',
         expect_error('select count(*) from project1_ai.qg_explanation_view_state')
         in ('InsufficientPrivilege',))

    # ---- act as the audit reader ------------------------------------------
    cur.execute("select set_config('project1.actor_id', '', true)")
    cur.execute('SET LOCAL ROLE p1ai_auditor')
    cur.execute('select count(*) from project1_ai.qg_explanation_audit')
    allrows = cur.fetchone()[0]
    gate('G17 auditor reads across owners', allrows >= 1, f'rows = {allrows}')
    gate('G18 auditor cannot write',
         expect_error(insert_sql, row()) in ('InsufficientPrivilege',))
    cur.execute('select count(*) from project1_ai.qg_explanation_view_state')
    gate('G19 auditor reads the view', cur.fetchone()[0] >= 1)
    gate('G20 auditor cannot mutate',
         expect_error(f"DELETE FROM project1_ai.qg_explanation_audit WHERE audit_id='{audit_id}'")
         in ('InsufficientPrivilege', 'RestrictViolation', 'RaiseException'))

    # G21 view is security_invoker (catalog fact, independent of grants)
    cur.execute('RESET ROLE')
    cur.execute("select option_value from pg_options_to_table("
                "(select reloptions from pg_class c join pg_namespace n on n.oid=c.relnamespace "
                " where n.nspname='project1_ai' and c.relname='qg_explanation_view_state')) "
                "where option_name='security_invoker'")
    inv = cur.fetchone()
    gate('G21 view security_invoker', bool(inv) and inv[0] == 'true', str(inv))

    # G22 TRUNCATE refused
    e22 = expect_error('TRUNCATE project1_ai.qg_explanation_audit')
    gate('G22 TRUNCATE refused', e22 != 'NO_ERROR', e22)

    # G23/G24 the append-only trigger fires on its own, not just because the
    # grant is missing: as the superuser (no privilege or RLS barrier) UPDATE and
    # DELETE must still be refused by the trigger itself.
    cur.execute('RESET ROLE')
    cur.execute("select set_config('project1.actor_id', %s, true)", (A,))
    e23 = expect_error(f"UPDATE project1_ai.qg_explanation_audit SET served=false "
                       f"WHERE audit_id='{audit_id}'")
    gate('G23 trigger refuses UPDATE for superuser', e23 == 'RestrictViolation', e23)
    e24 = expect_error(f"DELETE FROM project1_ai.qg_explanation_audit WHERE audit_id='{audit_id}'")
    gate('G24 trigger refuses DELETE for superuser', e24 == 'RestrictViolation', e24)

    con.rollback()
    _report()
    return 0 if all(ok for _, ok, _ in gates) else 1


def _report() -> None:
    width = max(len(n) for n, _, _ in gates)
    for name, ok, detail in gates:
        print(f'  {name:{width}s} {"PASS" if ok else "FAIL"}  {detail[:70]}')
    passed = sum(1 for _, ok, _ in gates if ok)
    print(f'\n{passed}/{len(gates)} gates passed (transaction rolled back)')


if __name__ == '__main__':
    sys.exit(main())
