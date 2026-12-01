"""D2 — name the exact divergent field in the confirmation integrity check.

Mirrors `m2_service.py:138-173` field for field. Read-only: no writes, no bypass.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/diagnose_d2_confirmation.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import psycopg2  # noqa: E402
from tests.project1 import _authoritative_db as auth  # noqa: E402

CONFIRMATION = '078d2ec6-a895-461e-a1b5-6cce77b904d2'
ASSESSMENT = '8244699e-36d1-4274-abde-45a6f89c94bc'
REVISION = 1


def digest_of(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(
        snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()


def main() -> int:
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT,
                            dbname='project1_pg18_migrated_tests',
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    cur = conn.cursor()

    cur.execute("""SELECT assessment_id, assessment_revision, actor_user_id,
                          snapshot_json, snapshot_digest
                     FROM public.m2_confirmation_snapshots WHERE id = %s""",
                (CONFIRMATION,))
    row = cur.fetchone()
    if row is None:
        raise SystemExit('confirmation not found')
    a_id, a_rev, actor, snapshot, stored_digest = row
    print(f'confirmation {CONFIRMATION[:8]}')
    print(f'  assessment_id      {a_id}')
    print(f'  assessment_revision {a_rev}')
    print(f'  actor_user_id      {actor}')
    print(f'  snapshot type      {type(snapshot).__name__}')

    # -- field 1: digest of the stored snapshot --------------------------------
    recomputed = digest_of(snapshot)
    print(f'\n  stored snapshot_digest   {stored_digest}')
    print(f'  recomputed digest        {recomputed}')
    print(f'  DIGEST MATCH             {recomputed == stored_digest}')

    # -- fields 2..6: snapshot self-consistency --------------------------------
    cur.execute("""SELECT instrument_id FROM public.m2_assessments WHERE id = %s""",
                (a_id,))
    instrument_id = cur.fetchone()[0]
    cur.execute("""SELECT id, version_tag, schema_digest FROM public.m2_instrument_versions
                    WHERE id = %s""", (instrument_id,))
    inst = cur.fetchone()
    print(f'\n  instrument row           {inst[0]} v={inst[1]}')
    print(f'  snapshot.instrument_id      {snapshot.get("instrument_id")}  '
          f'match={str(snapshot.get("instrument_id")) == str(inst[0])}')
    print(f'  snapshot.instrument_version {snapshot.get("instrument_version")}  '
          f'match={snapshot.get("instrument_version") == inst[1]}')
    print(f'  snapshot.instrument_digest  {str(snapshot.get("instrument_digest"))[:16]}…  '
          f'match={snapshot.get("instrument_digest") == inst[2]}')
    print(f'  snapshot.assessment_id      {snapshot.get("assessment_id")}  '
          f'match={snapshot.get("assessment_id") == str(a_id)}')
    print(f'  snapshot.assessment_revision {snapshot.get("assessment_revision")}  '
          f'match={snapshot.get("assessment_revision") == REVISION}')

    # -- field 7: answer_revisions --------------------------------------------
    cur.execute("""SELECT table_name FROM information_schema.tables
                    WHERE table_name LIKE 'm2_item%' LIMIT 1""")
    items_table = cur.fetchone()[0]
    cur.execute(f"""SELECT i.item_key, a.id, a.item_version_id, a.answer_state,
                           a.value_json, a.assessment_revision
                      FROM public.m2_answer_revisions a
                      JOIN public.{items_table} i ON i.id = a.item_version_id
                     WHERE a.assessment_id = %s AND a.assessment_revision <= %s
                     ORDER BY a.assessment_revision ASC""", (a_id, REVISION))
    latest: dict[str, dict] = {}
    for key, rid, ivid, state, value, rev in cur.fetchall():
        latest[key] = {'item_key': key, 'answer_revision_id': str(rid),
                       'item_version_id': str(ivid), 'answer_state': state,
                       'value': value, 'revision': rev}
    expected = [{k: v for k, v in latest[key].items() if k != 'revision'}
                for key in sorted(latest)]
    stored_answers = snapshot.get('answer_revisions')

    print(f'\n  current answers at rev<={REVISION}: {len(expected)}')
    print(f'  snapshot.answer_revisions:          '
          f'{len(stored_answers) if isinstance(stored_answers, list) else "MISSING"}')
    print(f'  ANSWER_REVISIONS MATCH             {stored_answers == expected}')

    if isinstance(stored_answers, list) and stored_answers != expected:
        stored_by_key = {a.get('item_key'): a for a in stored_answers
                         if isinstance(a, dict)}
        expected_by_key = {a['item_key']: a for a in expected}
        only_stored = sorted(set(stored_by_key) - set(expected_by_key))
        only_now = sorted(set(expected_by_key) - set(stored_by_key))
        print(f'    items only in snapshot: {only_stored}')
        print(f'    items only in current : {only_now}')
        for key in sorted(set(stored_by_key) & set(expected_by_key)):
            s, e = stored_by_key[key], expected_by_key[key]
            for field in ('answer_revision_id', 'item_version_id',
                          'answer_state', 'value'):
                if s.get(field) != e.get(field):
                    print(f'    DIVERGES {key}.{field}: '
                          f'snapshot={str(s.get(field))[:40]} '
                          f'current={str(e.get(field))[:40]}')

    # -- which fields actually fail the combined condition --------------------
    failures = []
    if recomputed != stored_digest:
        failures.append('snapshot_digest')
    if snapshot.get('assessment_id') != str(a_id):
        failures.append('assessment_id')
    if snapshot.get('assessment_revision') != REVISION:
        failures.append('assessment_revision')
    if snapshot.get('instrument_id') != str(inst[0]):
        failures.append('instrument_id')
    if snapshot.get('instrument_version') != inst[1]:
        failures.append('instrument_version')
    if snapshot.get('instrument_digest') != inst[2]:
        failures.append('instrument_digest')
    if stored_answers != expected:
        failures.append('answer_revisions')

    print(f'\n  FAILING FIELDS: {failures or "none"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
