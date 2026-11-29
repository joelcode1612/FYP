"""Independent verification of two P0/P1 claims against the LIVE database.

Claim A (H-10): public.m2_clarification_events has RLS enabled with an
owner_scope policy on 127.0.0.1:5544. A prior review said it was unprotected.

Claim B (TEST-03 / F1): the CHECK constraint
``bdj_result_sources_locator_pointer_check`` admits ``M2V2-*`` source locators.
If it does not, deterministic persistence fails with a swallowed error.

Read-only. No writes, no DDL.
"""
from __future__ import annotations

import os
import re
import sys

from sqlalchemy import create_engine, text

ENV = os.path.join(os.path.dirname(__file__), '..', 'e2e', 'pg18', 'app_pg18.env')


def read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    with open(ENV, encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            k, _, v = line.partition('=')
            out[k.strip()] = v.strip()
    return out


def show(label: str, rows) -> None:
    print(f'\n--- {label} ---')
    for row in rows:
        print('   ', row)


def main() -> int:
    env = read_env()
    url = env['PROJECT1_RUNTIME_DATABASE_URL']
    engine = create_engine(url)

    with engine.connect() as c:
        print('principal:', c.execute(text(
            'select current_user, current_database(), inet_server_port()')).one())

        # ---- Claim A: RLS on m2_clarification_events ----
        show('A1 relrowsecurity / relforcerowsecurity', c.execute(text("""
            select n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity,
                   c.relacl::text
            from pg_class c join pg_namespace n on n.oid = c.relnamespace
            where c.relname = 'm2_clarification_events'
            order by n.nspname
        """)).all())

        show('A2 policies on m2_clarification_events', c.execute(text("""
            select schemaname, tablename, policyname, cmd, roles::text,
                   qual, with_check
            from pg_policies
            where tablename = 'm2_clarification_events'
        """)).all())

        show('A3 sibling comparison', c.execute(text("""
            select n.nspname, c.relname, c.relrowsecurity,
                   (select count(*) from pg_policies p
                     where p.schemaname = n.nspname and p.tablename = c.relname) as policies
            from pg_class c join pg_namespace n on n.oid = c.relnamespace
            where c.relname in ('m2_assessments', 'm2_clarification_events',
                                'm2_bdj_findings', 'm2_research_clarifications')
              and c.relkind = 'r'
            order by 1, 2
        """)).all())

        # ---- Claim B: the locator CHECK constraint ----
        show('B1 bdj_result_sources constraints', c.execute(text("""
            select n.nspname, con.conname, pg_get_constraintdef(con.oid) as def
            from pg_constraint con
            join pg_class c on c.oid = con.conrelid
            join pg_namespace n on n.oid = c.relnamespace
            where c.relname = 'bdj_result_sources'
              and con.contype = 'c'
        """)).all())

        # ---- Does the live DB already carry the DD-184 repair? ----
        show('B2 constraint mentions M2V2?', c.execute(text("""
            select n.nspname, con.conname,
                   (pg_get_constraintdef(con.oid) like '%M2V2%') as admits_m2v2
            from pg_constraint con
            join pg_class c on c.oid = con.conrelid
            join pg_namespace n on n.oid = c.relnamespace
            where c.relname = 'bdj_result_sources' and con.contype = 'c'
        """)).all())

        # ---- Live row reality for clarification events ----
        show('A4 live clarification event count (RLS applies)', c.execute(text(
            'select count(*) from public.m2_clarification_events')).one())

    return 0


if __name__ == '__main__':
    sys.exit(main())
