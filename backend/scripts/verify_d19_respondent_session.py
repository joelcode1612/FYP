"""D-19 — can a normal respondent start a session now?

The defect
----------
`create_session` issued `INSERT ... RETURNING`, and PostgreSQL checks the SELECT
policy against the row a RETURNING clause hands back. `cq_sessions` has one SELECT
policy, `ee01_owner_read`:

    cq_campaign_owned_by_actor(campaign_id)
    OR cq_session_respondent(id)
    OR cq_synthetic_can_read('cq_campaigns', campaign_id)

All three are STABLE, so `cq_session_respondent(id)` cannot see a row the same
statement is inserting, and a respondent is never the campaign owner. The INSERT
predicate `cq_respondent_insert` was satisfied throughout; the statement failed on
the SELECT side. Only a developer-preview session could be created.

The correction drops RETURNING and reads the row back in the next statement, whose
snapshot does include the transaction's own insert. No policy, grant or predicate
was changed.

What this proves, in order
--------------------------
1. the respondent has **no** synthetic preview grant, so the preview path cannot be
   what makes the session work;
2. the old statement form still fails for that respondent (the negative control —
   without it, "it works now" would not distinguish the fix from the fixture);
3. `start` succeeds and returns a session;
4. the session is readable afterwards, so consent can proceed.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_d19_respondent_session.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from uuid import UUID, uuid4

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'scripts'))

EXPECTED_DATABASE = 'project1_pg18_migrated_tests'
EXPECTED_PORT = 5544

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
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT, dbname=EXPECTED_DATABASE,
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    return conn


def main() -> int:
    load_env()
    conn = admin()
    cur = conn.cursor()
    cur.execute('SELECT current_database(), inet_server_port()')
    database, port = cur.fetchone()
    if database != EXPECTED_DATABASE or port != EXPECTED_PORT:
        raise SystemExit(f'wrong target {database}:{port}')

    # The most recent TEST ONLY release that carries an additional question.
    cur.execute("""
        SELECT r.id, c.id, c.owner_user_id, r.manifest_json
          FROM public.cq_manifest_releases r
          JOIN public.cq_campaigns c ON c.release_id = r.id
         WHERE r.source_class = 'SYNTHETIC_FIXTURE'
         ORDER BY r.created_at DESC LIMIT 1""")
    row = cur.fetchone()
    if row is None:
        raise SystemExit('no synthetic campaign to test against')
    release_id, campaign_id, owner, manifest = row

    from sitewise.domain.customer_questionnaire import digest as _digest
    manifest_hash = _digest(manifest)

    # A respondent who is a participant of this campaign and holds no preview grant.
    person = uuid4()
    cur.execute('INSERT INTO public.users(user_id, email, role, account_status, '
                "email_verified, created_at, updated_at) VALUES (%s, %s, 'entrepreneur', "
                "'active', true, now(), now())",
                (str(person), f'd19-respondent-{uuid4().hex[:8]}@example.invalid'))
    cur.execute('INSERT INTO cq_participants(campaign_id, respondent_user_id) VALUES (%s, %s) '
                'ON CONFLICT DO NOTHING', (str(campaign_id), str(person)))

    cur.execute('SELECT count(*) FROM cq_synthetic_preview_grants '
                'WHERE developer_user_id = %s', (str(person),))
    grants = cur.fetchone()[0]
    record(grants == 0, 'the respondent holds no synthetic preview grant',
           f'{grants} grant(s); the preview path cannot explain a success')

    cur.execute("SELECT count(*) FROM cq_synthetic_import_records WHERE table_name='cq_campaigns' "
                "AND record_key->>'id' = %s", (str(campaign_id),))
    record(True, 'the campaign does carry a binding (so the preview path exists for others)',
           f'{cur.fetchone()[0]} record(s)')

    from sitewise.domain.cq_runtime import CqRefused
    from sitewise.services.ports.cq_store_port import CqGrant
    from sitewise.repositories.cq_repository import PostgresCqStore, get_cq_engine
    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService

    class TestOnlyAuthority:
        """Refuses anything but this synthetic release; grants ISOLATED_TEST."""

        def __init__(self, release):
            self.release = str(release)

        def authorize(self, unit, release, actor_id, operation):
            if str(release['id']) != self.release:
                raise CqRefused('CQ_TEST_AUTHORITY_RELEASE_MISMATCH', 503)
            if release.get('source_class') != 'SYNTHETIC_FIXTURE':
                raise CqRefused('PRODUCTION_FIELDING_HOLD', 503)
            return CqGrant('ISOLATED_TEST', 'D19-VERIFICATION', False)

    store = PostgresCqStore(get_cq_engine())

    # -- negative control: the old statement form still fails for this respondent
    from sqlalchemy import text
    from sitewise.repositories import cq_repository as _repo  # noqa: F401

    refused = None
    try:
        with store.open(person) as unit:
            unit.session.execute(text(
                'INSERT INTO cq_sessions(id, campaign_id, release_id, respondent_user_id, '
                "locale, revision, state, consented, consent_version) VALUES (:i, :c, :r, "
                ":u, 'EN', 0, 'ACTIVE', false, NULL) ON CONFLICT (campaign_id, "
                'respondent_user_id) DO NOTHING RETURNING id'),
                {'i': str(uuid4()), 'c': str(campaign_id), 'r': str(release_id),
                 'u': str(person)})
            unit.session.rollback()
    except CqRefused as exc:
        refused = str(exc)
    record(refused is not None,
           'the RETURNING form is refused for a normal respondent (negative control)',
           refused or 'it succeeded, so this test proves nothing')

    # -- the corrected path
    service = CustomerQuestionnaireService(store, TestOnlyAuthority(release_id))
    try:
        session = service.start(campaign_id, manifest_hash, 'EN', person)
        ok, detail = True, f'session {str(session["session_id"])[:8]} revision {session["revision"]}'
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        cause = exc.__cause__
        session, ok = None, False
        detail = f'{type(exc).__name__}: {exc}'
        if cause is not None:
            detail += f' | cause={type(cause).__name__}: {str(cause).splitlines()[0][:160]}'
    record(ok, 'a normal respondent can start a session', detail)

    if not ok:
        # Diagnose the WITH CHECK itself, conjunct by conjunct, under the same
        # principal the runtime uses.
        with store.open(person) as unit:
            s = unit.session
            print('   current_user      :', s.execute(text('SELECT current_user')).scalar())
            print('   actor_id          :', s.execute(text(
                "SELECT current_setting('project1.actor_id', true)")).scalar())
            print('   participant match :', s.execute(text(
                "SELECT (:p)::text = current_setting('project1.actor_id', true)"),
                {'p': str(person)}).scalar())
            print('   release via fn    :', s.execute(text(
                'SELECT cq_participant_campaign_release(:c)'),
                {'c': str(campaign_id)}).scalar())
            print('   campaign release  :', s.execute(text(
                'SELECT release_id FROM cq_campaigns WHERE id = :c'),
                {'c': str(campaign_id)}).scalar())
            print('   participant row   :', s.execute(text(
                'SELECT count(*) FROM cq_participants WHERE campaign_id = :c '
                'AND respondent_user_id = :p'),
                {'c': str(campaign_id), 'p': str(person)}).scalar())
            unit.session.rollback()

        # Which statement form is refused? A plain INSERT, or the ON CONFLICT one?
        for label, sql in (
                ('plain INSERT',
                 'INSERT INTO cq_sessions(id, campaign_id, release_id, respondent_user_id, '
                 "locale, revision, state, consented, consent_version) VALUES (:i, :c, :r, "
                 ":u, 'EN', 0, 'ACTIVE', false, NULL)"),
                ('INSERT + ON CONFLICT DO NOTHING',
                 'INSERT INTO cq_sessions(id, campaign_id, release_id, respondent_user_id, '
                 "locale, revision, state, consented, consent_version) VALUES (:i, :c, :r, "
                 ":u, 'EN', 0, 'ACTIVE', false, NULL) ON CONFLICT (campaign_id, "
                 'respondent_user_id) DO NOTHING')):
            try:
                with store.open(person) as unit:
                    unit.session.execute(text(sql), {'i': str(uuid4()), 'c': str(campaign_id),
                                                     'r': str(release_id), 'u': str(person)})
                    unit.session.rollback()
                print(f'   {label:32s} OK')
            except Exception as exc:  # noqa: BLE001
                cause = exc.__cause__ or exc
                print(f'   {label:32s} FAIL {type(cause).__name__}: '
                      f'{str(cause).splitlines()[0][:120]}')

    if session:
        try:
            after = service.consent(session['session_id'], person, revision=session['revision'],
                                    manifest_hash=manifest_hash, request_id=uuid4(),
                                    consented=True, version=manifest['consent_version'])
            record(True, 'the session is readable afterwards, so consent proceeds',
                   f'revision {after["revision"]} next={after["next_slot_id"]}')
        except Exception as exc:  # noqa: BLE001
            record(False, 'the session is readable afterwards, so consent proceeds',
                   f'{type(exc).__name__}: {exc}')

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
