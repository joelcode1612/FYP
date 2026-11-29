"""Prove the QG explanation audit schema against a live database.

Why this exists
---------------
The Owner has now approved the audit design for implementation. Two different
claims need separating, and this script keeps them separate:

* **The design is sound.** Proven here, on whichever database is passed in, by
  attempting the things the constraints exist to forbid and requiring each one
  to be refused. A constraint nobody has tried to violate is a constraint nobody
  has verified.
* **The design is deployed.** That is a different claim, made by
  ``--expect-deployed`` and answered from the catalogs, not from this script's
  ability to run.

Usage
-----
    python tools/verify_qg_audit_migration.py --dsn-key PROJECT1_AUDIT_DATABASE_URL
    python tools/verify_qg_audit_migration.py --database project1_pg18_audit_proof

Every write happens inside a transaction that is rolled back, so running this
against a database with history leaves that history untouched. That is the only
reason it is safe to point at a governed database at all.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path

import psycopg2
from psycopg2 import errors

BACKEND = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

AUDIT = 'project1_ai.qg_explanation_audit'
EVENTS = 'project1_ai.qg_explanation_audit_events'
VIEW = 'project1_ai.qg_explanation_view_state'


def dsn_from_env(key: str, database: str | None) -> str:
    text = ENV_FILE.read_text(encoding='utf-8')
    match = re.search(rf'^{key}=(.*)$', text, re.M)
    if not match:
        raise SystemExit(f'{key} not found in {ENV_FILE}')
    value = match.group(1).strip().strip("'").replace(
        'postgresql+psycopg2://', 'postgresql://')
    if database:
        head, _ = value.rsplit('/', 1)
        return f'{head}/{database}'
    return value


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def row(**overrides) -> dict:
    """A row the schema should accept, before the caller breaks one thing."""
    base = {
        'explanation_id': 'qge-' + uuid.uuid4().hex[:12],
        'idempotency_key': sha(uuid.uuid4().hex),
        'assessment_id': str(uuid.uuid4()),
        'candidate_id': str(uuid.uuid4()),
        'owner_user_id': str(uuid.uuid4()),
        'candidate_revision': 37,
        'source_fingerprint': sha('source'),
        'renderer_version': 'qg-explanation-renderer/1',
        'origin': 'DETERMINISTIC_TEMPLATE',
        'execution_kind': 'DETERMINISTIC_ONLY',
        'validation_status': 'valid',
        'outcome': 'RENDERED',
        'authority': 'NONE',
        'admitted': False,
        'served': True,
    }
    base.update(overrides)
    return base


COLUMNS = ('explanation_id, idempotency_key, assessment_id, candidate_id, '
           'owner_user_id, candidate_revision, source_fingerprint, '
           'renderer_version, origin, execution_kind, validation_status, '
           'outcome, authority, admitted, served')


def insert(cur, data: dict):
    cur.execute(
        f'INSERT INTO {AUDIT} ({COLUMNS}) VALUES '
        '(%(explanation_id)s, %(idempotency_key)s, %(assessment_id)s, '
        '%(candidate_id)s, %(owner_user_id)s, %(candidate_revision)s, '
        '%(source_fingerprint)s, %(renderer_version)s, %(origin)s, '
        '%(execution_kind)s, %(validation_status)s, %(outcome)s, '
        '%(authority)s, %(admitted)s, %(served)s) RETURNING audit_id',
        data,
    )
    return cur.fetchone()[0]


def refused(cur, sql, params=None) -> str:
    """Run a statement that must fail; return the error class name.

    SAVEPOINT because a failed statement poisons the transaction, and the point
    of this script is to run many refusals in one transaction.
    """
    cur.execute('SAVEPOINT probe')
    try:
        cur.execute(sql, params)
    except (errors.IntegrityError, errors.RaiseException, errors.SyntaxError) as exc:
        cur.execute('ROLLBACK TO SAVEPOINT probe')
        return type(exc).__name__
    cur.execute('ROLLBACK TO SAVEPOINT probe')
    return 'ACCEPTED'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--dsn-key', default='PROJECT1_AUDIT_DATABASE_URL')
    parser.add_argument('--database', default=None,
                        help='override the database name in the DSN')
    parser.add_argument('--expect-deployed', action='store_true',
                        help='fail if the objects are absent (deployment claim)')
    args = parser.parse_args()

    con = psycopg2.connect(dsn_from_env(args.dsn_key, args.database),
                           connect_timeout=8)
    con.autocommit = False
    cur = con.cursor()
    cur.execute('select current_database(), current_user, '
                "current_setting('server_version')")
    db, role, version = cur.fetchone()
    print(f'database={db} role={role} server={version}')

    gates: list[tuple[str, bool, str]] = []

    # -- G1 presence ------------------------------------------------------
    cur.execute(
        "select c.relname, c.relkind from pg_class c join pg_namespace n "
        "on n.oid = c.relnamespace where n.nspname = 'project1_ai' "
        "and c.relname like 'qg_explanation%' order by 1")
    present = cur.fetchall()
    names = {name for name, _ in present}
    ok = {AUDIT.split('.')[1], EVENTS.split('.')[1]} <= names
    gates.append(('G01 both tables exist', ok, ','.join(sorted(names)) or 'none'))

    if not ok:
        for gate, _, detail in gates:
            print(f'  {gate:44s} FAIL {detail}')
        print('\nThe schema is not present in this database. Nothing further can '
              'be proven here; deploy it first.')
        con.rollback()
        return 1 if args.expect_deployed else 0

    # -- G2 append-only triggers -----------------------------------------
    cur.execute(
        "select t.tgname from pg_trigger t join pg_class c on c.oid = t.tgrelid "
        "join pg_namespace n on n.oid = c.relnamespace "
        "where n.nspname = 'project1_ai' and not t.tgisinternal "
        "and c.relname like 'qg_explanation%' order by 1")
    triggers = [r[0] for r in cur.fetchall()]
    gates.append(('G02 append-only triggers present',
                  len(triggers) >= 2, ','.join(triggers)))

    # -- G3 the view ------------------------------------------------------
    # Looked up through the catalogs rather than `::regclass`: regclass needs
    # USAGE on the schema, and a role that may read the view is not necessarily
    # a role that may resolve its name.
    cur.execute(
        "select c.relkind from pg_class c join pg_namespace n "
        "on n.oid = c.relnamespace where n.nspname = 'project1_ai' "
        "and c.relname = %s", (VIEW.split('.')[1],))
    found = cur.fetchone()
    gates.append(('G03 view state present', bool(found) and found[0] == 'v', VIEW))

    # -- G4 a valid deterministic row is accepted -------------------------
    audit_id = insert(cur, row())
    gates.append(('G04 valid deterministic row accepted', bool(audit_id),
                  str(audit_id)))

    # -- G5 idempotency key is unique -------------------------------------
    first = row()
    insert(cur, first)
    err = refused(cur, f'INSERT INTO {AUDIT} ({COLUMNS}) VALUES '
                       '(%(explanation_id)s, %(idempotency_key)s, %(assessment_id)s, '
                       '%(candidate_id)s, %(owner_user_id)s, %(candidate_revision)s, '
                       '%(source_fingerprint)s, %(renderer_version)s, %(origin)s, '
                       '%(execution_kind)s, %(validation_status)s, %(outcome)s, '
                       '%(authority)s, %(admitted)s, %(served)s)',
                 row(idempotency_key=first['idempotency_key']))
    gates.append(('G05 duplicate idempotency key refused',
                  err == 'UniqueViolation', err))

    # -- G6 UPDATE is refused ---------------------------------------------
    err = refused(cur, f"UPDATE {AUDIT} SET served = false WHERE audit_id = %s",
                  (str(audit_id),))
    gates.append(('G06 UPDATE refused', err == 'RaiseException', err))

    # -- G7 DELETE is refused ---------------------------------------------
    err = refused(cur, f'DELETE FROM {AUDIT} WHERE audit_id = %s',
                  (str(audit_id),))
    gates.append(('G07 DELETE refused', err == 'RaiseException', err))

    # -- G8 a withheld row must name a refusal ----------------------------
    err = refused(cur, f'INSERT INTO {AUDIT} ({COLUMNS}) VALUES '
                       '(%(explanation_id)s, %(idempotency_key)s, %(assessment_id)s, '
                       '%(candidate_id)s, %(owner_user_id)s, %(candidate_revision)s, '
                       '%(source_fingerprint)s, %(renderer_version)s, %(origin)s, '
                       '%(execution_kind)s, %(validation_status)s, %(outcome)s, '
                       '%(authority)s, %(admitted)s, %(served)s)',
                 row(outcome='WITHHELD', served=False))
    gates.append(('G08 withheld without refusal code refused',
                  err == 'CheckViolation', err))

    # -- G9 a model origin must name a model ------------------------------
    err = refused(cur, f'INSERT INTO {AUDIT} ({COLUMNS}) VALUES '
                       '(%(explanation_id)s, %(idempotency_key)s, %(assessment_id)s, '
                       '%(candidate_id)s, %(owner_user_id)s, %(candidate_revision)s, '
                       '%(source_fingerprint)s, %(renderer_version)s, %(origin)s, '
                       '%(execution_kind)s, %(validation_status)s, %(outcome)s, '
                       '%(authority)s, %(admitted)s, %(served)s)',
                 row(origin='AI_MODEL', execution_kind='AI_ATTEMPTED',
                     model_returned=None))
    gates.append(('G09 AI origin without model refused',
                  err == 'CheckViolation', err))

    # -- G10 the table may never claim authority --------------------------
    err = refused(cur, f'INSERT INTO {AUDIT} ({COLUMNS}) VALUES '
                       '(%(explanation_id)s, %(idempotency_key)s, %(assessment_id)s, '
                       '%(candidate_id)s, %(owner_user_id)s, %(candidate_revision)s, '
                       '%(source_fingerprint)s, %(renderer_version)s, %(origin)s, '
                       '%(execution_kind)s, %(validation_status)s, %(outcome)s, '
                       '%(authority)s, %(admitted)s, %(served)s)',
                 row(authority='CANDIDATE_UNVERIFIED'))
    gates.append(('G10 authority/admission refused',
                  err == 'CheckViolation', err))

    # -- G11 events admit only DISPLAYED and OWNER_REVIEWED ---------------
    err = refused(cur,
                  f"INSERT INTO {EVENTS} (audit_id, event_kind, actor_user_id) "
                  'VALUES (%s, %s, %s)',
                  (str(audit_id), 'GENERATED', str(uuid.uuid4())))
    gates.append(('G11 GENERATED refused as an event',
                  err == 'CheckViolation', err))

    # -- G12 the view reports generated-but-unviewed honestly -------------
    cur.execute(f'SELECT view_state FROM {VIEW} WHERE audit_id = %s',
                (str(audit_id),))
    state = cur.fetchone()[0]
    gates.append(('G12 served-but-unviewed reads SERVED_NOT_VIEWED',
                  state == 'SERVED_NOT_VIEWED', state))

    # -- G13 a DISPLAYED event moves the view to VIEWED -------------------
    cur.execute(
        f'INSERT INTO {EVENTS} (audit_id, event_kind, actor_user_id) '
        'VALUES (%s, %s, %s)', (str(audit_id), 'DISPLAYED', str(uuid.uuid4())))
    cur.execute(f'SELECT view_state FROM {VIEW} WHERE audit_id = %s',
                (str(audit_id),))
    state = cur.fetchone()[0]
    gates.append(('G13 displayed event yields VIEWED', state == 'VIEWED', state))

    con.rollback()  # nothing above survives; the point was the refusal

    width = max(len(g) for g, _, _ in gates)
    passed = 0
    for gate, ok, detail in gates:
        print(f'  {gate:{width}s} {"PASS" if ok else "FAIL"}  {detail[:60]}')
        passed += 1 if ok else 0
    print(f'\n{passed}/{len(gates)} gates passed on {db} (transaction rolled back)')
    return 0 if passed == len(gates) else 1


if __name__ == '__main__':
    sys.exit(main())
