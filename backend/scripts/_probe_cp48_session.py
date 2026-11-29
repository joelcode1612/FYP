"""Throwaway probe: why does the ORM session INSERT fail RLS when a raw one does not?

Not part of the verification surface. Prints the emitted statement and the exact
server error, then tries three insert forms under the same bound principal.
"""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path
from uuid import UUID, uuid4

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))
sys.path.insert(0, str(BACKEND))

EXPECTED_DATABASE = 'project1_pg18_migrated_tests'
FIXTURE_M2 = '8244699e-36d1-4274-abde-45a6f89c94bc'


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

    cur.execute("SELECT id, release_id, owner_user_id FROM cq_campaigns "
                "WHERE assessment_id = %s ORDER BY created_at DESC LIMIT 3", (FIXTURE_M2,))
    campaigns = cur.fetchall()
    print('campaigns:', campaigns)
    if not campaigns:
        print('no campaign — run the harness first')
        return 1
    campaign_id, release_id, owner = campaigns[0]

    cur.execute('SELECT respondent_user_id FROM cq_participants WHERE campaign_id = %s '
                'ORDER BY respondent_user_id', (campaign_id,))
    people = [r[0] for r in cur.fetchall()]
    print('participants:', len(people))
    if not people:
        return 1
    person = UUID(str(people[0]))
    print('campaign', campaign_id, 'release', release_id, 'person', person)

    from sqlalchemy import insert, text
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.repositories import cq_repository as db
    from sitewise.repositories.cq_repository import PostgresCqStore, get_cq_engine

    store = PostgresCqStore(get_cq_engine())
    campaign_row = {'id': campaign_id, 'release_id': release_id,
                    'owner_user_id': owner, 'assessment_id': FIXTURE_M2}

    print('\n=== A: unit.create_session (the real path) ===')
    try:
        with store.open(person) as unit:
            row = unit.create_session(campaign_row, person, 'EN')
            print('OK ->', row.get('id'))
    except Exception:
        traceback.print_exc()

    print('\n=== B: same session, diagnostics inside the transaction ===')
    try:
        with store.open(person) as unit:
            s = unit.session
            print('current_user:', s.execute(text('SELECT current_user')).scalar())
            print('actor_id   :', s.execute(text(
                "SELECT current_setting('project1.actor_id', true)")).scalar())
            print('release fn :', s.execute(text(
                'SELECT public.cq_participant_campaign_release(:c)'),
                {'c': str(campaign_id)}).scalar())
            print('policy expr:', s.execute(text(
                "SELECT with_check FROM pg_policies WHERE tablename='cq_sessions' "
                "AND cmd='INSERT'")).scalar())
            stmt = insert(db.sessions).values(
                id=uuid4(), campaign_id=campaign_id, release_id=release_id,
                respondent_user_id=person, locale='EN', revision=0,
                state='ACTIVE', consented=False, consent_version=None
            ).on_conflict_do_nothing(
                index_elements=[db.sessions.c.campaign_id,
                                db.sessions.c.respondent_user_id]).returning(db.sessions)
            print('--- compiled ---')
            print(str(stmt.compile(compile_kwargs={'literal_binds': False})))
            try:
                got = s.execute(stmt).mappings().first()
                print('ORM insert ->', dict(got) if got else None)
            except Exception as exc:
                print('ORM insert FAILED:', type(exc).__name__, exc)
                orig = getattr(exc, 'orig', None)
                print('  orig:', getattr(orig, 'pgerror', orig))
                print('  diag:', getattr(getattr(orig, 'diag', None), 'message_detail', None))
            s.rollback()
    except Exception:
        traceback.print_exc()

    print('\n=== C: plain insert, no ON CONFLICT, same unit ===')
    try:
        with store.open(person) as unit:
            s = unit.session
            try:
                s.execute(insert(db.sessions).values(
                    id=uuid4(), campaign_id=campaign_id, release_id=release_id,
                    respondent_user_id=person, locale='EN', revision=0,
                    state='ACTIVE', consented=False, consent_version=None))
                print('plain ORM insert OK')
            except Exception as exc:
                print('plain ORM insert FAILED:', type(exc).__name__, exc)
            s.rollback()
    except Exception:
        traceback.print_exc()

    print('\n=== D: ON CONFLICT with no index target ===')
    try:
        with store.open(person) as unit:
            s = unit.session
            try:
                s.execute(insert(db.sessions).values(
                    id=uuid4(), campaign_id=campaign_id, release_id=release_id,
                    respondent_user_id=person, locale='EN', revision=0,
                    state='ACTIVE', consented=False, consent_version=None
                ).on_conflict_do_nothing())
                print('bare ON CONFLICT insert OK')
            except Exception as exc:
                print('bare ON CONFLICT insert FAILED:', type(exc).__name__, exc)
            s.rollback()
    except Exception:
        traceback.print_exc()

    print('\n=== E: unique indexes on cq_sessions ===')
    cur.execute("SELECT indexname, indexdef FROM pg_indexes "
                "WHERE tablename = 'cq_sessions'")
    for name, definition in cur.fetchall():
        print(' ', name, '->', definition)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
