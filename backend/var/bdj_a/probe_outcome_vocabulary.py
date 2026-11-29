"""Verify the M9 / M12 vocabulary claims against the live ledger.

M9: persisted ``execution_outcome`` is ``'unknown_outcome'`` while
``classify_primary`` and ``read_current_bdj`` compare against ``'unknown'``.
M12: a held result carries ``review_outcome = NULL`` rather than ``'held'``.

Read-only.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import create_engine, text

ENV = os.path.join(os.path.dirname(__file__), '..', 'e2e', 'pg18', 'app_pg18.env')


def read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    with open(ENV, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, _, v = line.partition('=')
                out[k.strip()] = v.strip()
    return out


def main() -> int:
    engine = create_engine(read_env()['PROJECT1_RUNTIME_DATABASE_URL'])
    with engine.connect() as c:
        print('--- CHECK constraints naming outcome columns ---')
        for row in c.execute(text("""
            select con.conname, pg_get_constraintdef(con.oid)
            from pg_constraint con
            join pg_class t on t.oid = con.conrelid
            join pg_namespace n on n.oid = t.relnamespace
            where n.nspname = 'project1_ai' and t.relname = 'bdj_results'
              and con.contype = 'c'
              and (pg_get_constraintdef(con.oid) ilike '%outcome%'
                   or pg_get_constraintdef(con.oid) ilike '%abstain%')
        """)).all():
            print('   ', row[0])
            print('      ', row[1])

        print('\n--- columns on bdj_results matching outcome/status ---')
        for row in c.execute(text("""
            select column_name, data_type, is_nullable
            from information_schema.columns
            where table_schema = 'project1_ai' and table_name = 'bdj_results'
              and (column_name ilike '%outcome%' or column_name ilike '%status%'
                   or column_name in ('execution_mode','provider_dispatched'))
            order by ordinal_position
        """)).all():
            print('   ', row)

        print('\n--- observed values in bdj_results ---')
        for col in ('review_outcome', 'execution_outcome', 'validation_status',
                    'execution_mode', 'provider_dispatched'):
            try:
                rows = c.execute(text(
                    f'select {col}, count(*) from project1_ai.bdj_results '
                    f'group by 1 order by 2 desc')).all()
                print(f'   {col}: {rows}')
            except Exception as exc:  # column may not exist
                print(f'   {col}: UNAVAILABLE ({type(exc).__name__})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
