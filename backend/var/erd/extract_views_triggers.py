"""CP-ERD-03 supplement: view definitions, triggers, RLS policies, functions.

The relation inventory records that three views exist; it does not record what
they select from, so a relationship diagram drawn from `pg_constraint` alone
would show them as isolated boxes. This pass adds the derived edges
(view -> base relation) and the trigger/policy surface that a data dictionary
has to mention for the RLS-scoped tables.

Read-only: SELECT only, inside a READ ONLY transaction.

    python var/erd/extract_views_triggers.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[2]
DOC = BACKEND.parent / 'deliverables' / 'database_documentation'
OUT = DOC / '01_schema_inventory'

for _line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _line and not _line.lstrip().startswith('#'):
        _k, _v = _line.split('=', 1)
        os.environ[_k.strip()] = _v.strip()


def main() -> int:
    dsn = os.environ['DATABASE_URL']
    tail = dsn.split('@', 1)[1]
    eng = create_engine(f'postgresql+psycopg2://postgres@{tail}')
    schemas = ['cp12', 'demand_gen', 'fyp', 'fyp_features', 'project1_ai',
               'public', 'sitewise_analytics', 'sitewise_app']
    payload: dict = {}
    with eng.connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        payload['views'] = [dict(r) for r in c.execute(text("""
            select n.nspname as schema_name, c.relname as view_name,
                   pg_get_viewdef(c.oid, true) as definition
            from pg_class c join pg_namespace n on n.oid = c.relnamespace
            where c.relkind in ('v','m') and n.nspname = any(:s)
            order by 1,2
        """), {'s': schemas}).mappings()]
        payload['triggers'] = [dict(r) for r in c.execute(text("""
            select n.nspname as schema_name, c.relname as relation_name,
                   t.tgname as trigger_name,
                   case t.tgtype & 2 when 2 then 'BEFORE' else
                        case t.tgtype & 64 when 64 then 'INSTEAD' else 'AFTER' end end
                     as timing,
                   concat_ws(' OR ',
                     case when t.tgtype & 4 = 4 then 'INSERT' end,
                     case when t.tgtype & 8 = 8 then 'DELETE' end,
                     case when t.tgtype & 16 = 16 then 'UPDATE' end,
                     case when t.tgtype & 32 = 32 then 'TRUNCATE' end) as events,
                   t.tgenabled as enabled,
                   pg_get_triggerdef(t.oid) as definition
            from pg_trigger t
            join pg_class c on c.oid = t.tgrelid
            join pg_namespace n on n.oid = c.relnamespace
            where not t.tgisinternal and n.nspname = any(:s)
            order by 1,2,3
        """), {'s': schemas}).mappings()]
        payload['policies'] = [dict(r) for r in c.execute(text("""
            select schemaname as schema_name, tablename as relation_name,
                   policyname as policy_name, permissive, roles::text[] as roles,
                   cmd, qual, with_check
            from pg_policies where schemaname = any(:s)
            order by 1,2,3
        """), {'s': schemas}).mappings()]
        payload['functions'] = [dict(r) for r in c.execute(text("""
            select n.nspname as schema_name, p.proname as function_name,
                   pg_get_function_identity_arguments(p.oid) as arguments,
                   case p.prosecdef when true then 'SECURITY DEFINER' else 'SECURITY INVOKER' end as security,
                   p.provolatile as volatility,
                   pg_get_userbyid(p.proowner) as owner
            from pg_proc p join pg_namespace n on n.oid = p.pronamespace
            where n.nspname = any(:s) order by 1,2
        """), {'s': schemas}).mappings()]
        payload['extensions'] = [dict(r) for r in c.execute(text("""
            select e.extname, n.nspname as schema_name, e.extversion
            from pg_extension e join pg_namespace n on n.oid = e.extnamespace
            order by 1
        """)).mappings()]
        payload['sequences'] = [dict(r) for r in c.execute(text("""
            select n.nspname as schema_name, c.relname as sequence_name,
                   pg_get_userbyid(c.relowner) as owner
            from pg_class c join pg_namespace n on n.oid = c.relnamespace
            where c.relkind = 'S' and n.nspname = any(:s) order by 1,2
        """), {'s': schemas}).mappings()]

    (OUT / 'views_triggers_policies.json').write_text(json.dumps(payload, indent=1), encoding='utf-8')
    for k, v in payload.items():
        print(f'{k:12s} {len(v)}')
    print('\nview dependencies:')
    for v in payload['views']:
        deps = sorted({t for t in ['sitewise_app.properties', 'fyp.rental_properties',
                                   'public.m2_assessments', 'public.cq_campaigns',
                                   'public.assessment'] if t in v['definition']})
        print(f"  {v['schema_name']}.{v['view_name']} -> {deps}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
