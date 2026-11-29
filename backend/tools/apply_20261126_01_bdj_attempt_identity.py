"""Apply proposed migration 20261126_01 (BDJ proposal attempt identity).

Owner approval: the owner asked for the Stage-3 progress bar to be fixed
(2026-11-29 03:04, "why the progress bar still on the stage 3 could you inspect
and fix it to me"). F-ICT-6's documented remedy is exactly this migration, which
was written and rehearsed on an isolated database (see
tools/rehearse_bdj_attempt_identity_20261126.py) and left unapplied pending
explicit owner approval. This script applies it to the live database with the
convention's target and receipt, verifies the result, and reports.

Rollback: migrations/proposed/20261126_01_bdj_proposal_attempt_identity_rollback.sql
"""
from pathlib import Path

from sqlalchemy import create_engine, text

DB = 'postgresql+psycopg2://postgres@127.0.0.1:5544/project1_pg18_migrated_tests'
TARGET = 'project1_pg18_migrated_tests'
RECEIPT = 'owner-approved-20261129-stage3-progress-fix-f-ict-6'
SQL = Path('migrations/proposed/20261126_01_bdj_proposal_attempt_identity.sql')

engine = create_engine(DB, isolation_level='AUTOCOMMIT')
sql = SQL.read_text(encoding='utf-8')

with engine.connect() as c:
    c.execute(text("SET project1.migration_target = :t"), {'t': TARGET})
    c.execute(text("SET project1.migration_receipt = :r"), {'r': RECEIPT})
    c.execute(text(sql))
print('migration applied')

with engine.connect() as c:
    cols = c.execute(text("""
        SELECT column_name, data_type, is_generated
          FROM information_schema.columns
         WHERE table_schema='public'
           AND table_name='m2_bdj_objective_proposals'
           AND column_name IN ('run_id', 'attempt_no', 'attempt_stage')
         ORDER BY ordinal_position""")).all()
    for r in cols:
        print('column:', tuple(r))
    fks = c.execute(text("""
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'public.m2_bdj_objective_proposals'::regclass
           AND contype = 'f'""")).all()
    print('foreign keys:', [r[0] for r in fks])
    trg = c.execute(text("""
        SELECT tgname FROM pg_trigger
         WHERE tgrelid = 'public.m2_bdj_objective_proposals'::regclass
           AND NOT tgisinternal""")).all()
    print('triggers:', [r[0] for r in trg])
    n = c.execute(text("""
        SELECT count(*) FROM public.m2_bdj_objective_proposals
         WHERE run_id IS NOT NULL""")).scalar_one()
    total = c.execute(text(
        'SELECT count(*) FROM public.m2_bdj_objective_proposals')).scalar_one()
    print(f'rows with identity: {n} / {total} (no backfill by design)')
