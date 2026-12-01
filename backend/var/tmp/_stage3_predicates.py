"""Read-only: T3-01..T3-06 for one assessment, exactly as the app evaluates them.

Mirrors ``assessment_progress._attach_stage3`` (two passes: ``expected={}`` then
the resolved source identity), but prints each predicate and its evidence so the
failing requirement is named rather than summarised. Writes nothing.
"""
import json
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from sitewise.core.config import settings
from sitewise.services import assessment_progress as ap
from sitewise.services import stage3_completion

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
MP = 'ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137'
M2 = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'

engine = create_engine(settings.database_url, hide_parameters=True,
                       pool_pre_ping=True, connect_args={'connect_timeout': 30})


def show(label, verdict):
    print(f'\n=== {label} ===')
    print('complete:', verdict.get('complete'), '| reason:', verdict.get('reason'))
    for code in stage3_completion.PREDICATES:
        pred = (verdict.get('predicates') or {}).get(code) or {}
        ok = pred.get('satisfied', pred.get('status'))
        print(f"  {code}  {stage3_completion.PREDICATE_TITLES[code]:<44} "
              f"{'SATISFIED' if ok is True else 'NOT':<10} {pred.get('reason') or ''}")
        extra = {k: v for k, v in pred.items()
                 if k not in ('satisfied', 'status', 'reason')}
        if extra:
            print('        ', json.dumps(extra, default=str)[:400])
    for b in (verdict.get('blockers') or []):
        print('  blocker:', json.dumps(b, default=str)[:300])


import psycopg2
import psycopg2.extras

psycopg2.extras.register_uuid()
dsn = settings.database_url.replace('postgresql+psycopg2://', 'postgresql://')
conn = psycopg2.connect(dsn)
conn.autocommit = True
cur = conn.cursor()
cur.execute('SET project1.actor_id = %s', (str(ACTOR),))

try:
    def evaluate(expected):
        return stage3_completion.evaluate(
            cur,
            marketplace_assessment_id=MP,
            m2_assessment_id=M2,
            actor_id=ACTOR,
            assessment={'assessment_id': MP, 'user_id': ACTOR},
            link=None,
            ledger_cur=None,
            expected=expected,
        )

    first = evaluate({})
    show('PASS 1 - expected={} (what the app does first)', first)

    t304 = (first.get('predicates') or {}).get('T3-04') or {}
    print('\nT3-04 reason:', t304.get('reason'),
          '| retry reasons:', ap.STAGE3_RETRY_REASONS)

    with Session(engine) as s:
        s.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
        revision = s.execute(
            text('SELECT revision FROM public.m2_assessments WHERE id = :id'),
            {'id': M2}).scalar()
        expected = {}
        fp = ap._current_source_fingerprint(s, M2, ACTOR, revision)
        if fp:
            expected['source_fingerprint'] = fp
        expected.update(ap._current_expected_identity(s, M2))
    print('revision:', revision, '| expected keys:', sorted(expected))

    if expected:
        pass
        show('PASS 2 - with the resolved source identity', evaluate(expected))
finally:
    cur.close()
    conn.close()
    engine.dispose()
