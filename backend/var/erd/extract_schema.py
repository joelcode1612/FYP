"""CP-ERD-01: read-only extraction of the actual PROJECT1 PostgreSQL schema.

Reads pg_catalog, not information_schema, because information_schema filters by
privilege and would silently omit tables the connecting role cannot read. The
catalogue is authoritative for what physically exists; source code is only
supporting evidence for meaning.

Read-only: the session opens a READ ONLY transaction and issues only SELECTs.
No credentials are written to any output.

    python var/erd/extract_schema.py
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / 'src'))
for _line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _line and not _line.lstrip().startswith('#'):
        _k, _v = _line.split('=', 1)
        os.environ[_k.strip()] = _v.strip()

from sqlalchemy import text, create_engine  # noqa: E402

OUT = BACKEND.parent / 'deliverables' / 'database_documentation' / '01_schema_inventory'
INTERNAL = ('pg_catalog', 'information_schema')


def rows(conn, sql, **params):
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    eng = create_engine(os.environ['PROJECT1_RUNTIME_DATABASE_URL'])
    inv: dict = {}

    with eng.connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))

        inv['identity'] = rows(c, """
            select current_database() as database, current_user as connected_role,
                   current_setting('server_version') as server_version,
                   inet_server_addr()::text as host, inet_server_port() as port,
                   current_setting('transaction_read_only') as transaction_read_only,
                   (select rolsuper from pg_roles where rolname = current_user) as is_superuser
        """)[0]

        # ---- schemas -------------------------------------------------------
        inv['schemas'] = rows(c, """
            select n.nspname as schema_name,
                   pg_get_userbyid(n.nspowner) as owner,
                   obj_description(n.oid, 'pg_namespace') as comment
            from pg_namespace n
            where n.nspname not in ('pg_catalog','information_schema')
              and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp%'
            order by n.nspname
        """)

        # ---- relations (tables, partitioned, views, matviews) --------------
        inv['relations'] = rows(c, """
            select n.nspname as schema_name, cl.relname as relation_name,
                   cl.relkind as kind,
                   case cl.relkind when 'r' then 'table' when 'p' then 'partitioned_table'
                                   when 'v' then 'view' when 'm' then 'materialized_view'
                                   when 'f' then 'foreign_table' else cl.relkind::text end as kind_label,
                   cl.relpersistence as persistence,
                   pg_get_userbyid(cl.relowner) as owner,
                   cl.reltuples::bigint as estimated_rows,
                   cl.relispartition as is_partition,
                   obj_description(cl.oid, 'pg_class') as comment
            from pg_class cl
            join pg_namespace n on n.oid = cl.relnamespace
            where n.nspname not in ('pg_catalog','information_schema')
              and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp%'
              and cl.relkind in ('r','p','v','m','f')
            order by n.nspname, cl.relname
        """)

        # ---- columns -------------------------------------------------------
        inv['columns'] = rows(c, """
            select n.nspname as schema_name, cl.relname as table_name,
                   a.attname as column_name, a.attnum as ordinal_position,
                   format_type(a.atttypid, a.atttypmod) as data_type,
                   t.typname as udt_name, t.typtype as type_category,
                   case when a.atttypmod > 0 and t.typname in ('varchar','bpchar')
                        then a.atttypmod - 4 else null end as character_maximum_length,
                   case when t.typname = 'numeric' and a.atttypmod > 0
                        then ((a.atttypmod - 4) >> 16) & 65535 else null end as numeric_precision,
                   case when t.typname = 'numeric' and a.atttypmod > 0
                        then (a.atttypmod - 4) & 65535 else null end as numeric_scale,
                   not a.attnotnull as is_nullable,
                   pg_get_expr(d.adbin, d.adrelid) as column_default,
                   a.attidentity as identity_generation,
                   a.attgenerated as generated_kind,
                   col_description(cl.oid, a.attnum) as comment
            from pg_attribute a
            join pg_class cl on cl.oid = a.attrelid
            join pg_namespace n on n.oid = cl.relnamespace
            join pg_type t on t.oid = a.atttypid
            left join pg_attrdef d on d.adrelid = a.attrelid and d.adnum = a.attnum
            where n.nspname not in ('pg_catalog','information_schema')
              and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp%'
              and cl.relkind in ('r','p','v','m','f')
              and a.attnum > 0 and not a.attisdropped
            order by n.nspname, cl.relname, a.attnum
        """)

        # ---- constraints ---------------------------------------------------
        inv['constraints'] = rows(c, """
            select n.nspname as schema_name, cl.relname as table_name,
                   con.conname as constraint_name, con.contype as constraint_type,
                   case con.contype when 'p' then 'PRIMARY KEY' when 'f' then 'FOREIGN KEY'
                                    when 'u' then 'UNIQUE' when 'c' then 'CHECK'
                                    when 'x' then 'EXCLUDE' else con.contype::text end as constraint_label,
                   pg_get_constraintdef(con.oid) as definition,
                   con.condeferrable as is_deferrable,
                   con.convalidated as is_validated
            from pg_constraint con
            join pg_class cl on cl.oid = con.conrelid
            join pg_namespace n on n.oid = cl.relnamespace
            where n.nspname not in ('pg_catalog','information_schema')
              and n.nspname not like 'pg_toast%'
            order by n.nspname, cl.relname, con.contype, con.conname
        """)

        # ---- foreign keys with column pairs and actions --------------------
        inv['relationships'] = rows(c, """
            select n.nspname as child_schema, cl.relname as child_table,
                   con.conname as constraint_name,
                   pn.nspname as parent_schema, pcl.relname as parent_table,
                   con.confdeltype as delete_action_code,
                   con.confupdtype as update_action_code,
                   case con.confdeltype when 'a' then 'NO ACTION' when 'r' then 'RESTRICT'
                        when 'c' then 'CASCADE' when 'n' then 'SET NULL'
                        when 'd' then 'SET DEFAULT' else con.confdeltype::text end as on_delete,
                   case con.confupdtype when 'a' then 'NO ACTION' when 'r' then 'RESTRICT'
                        when 'c' then 'CASCADE' when 'n' then 'SET NULL'
                        when 'd' then 'SET DEFAULT' else con.confupdtype::text end as on_update,
                   (select array_agg(a.attname order by u.ord)
                      from unnest(con.conkey) with ordinality as u(attnum, ord)
                      join pg_attribute a on a.attrelid = con.conrelid and a.attnum = u.attnum
                   ) as child_columns,
                   (select array_agg(a.attname order by u.ord)
                      from unnest(con.confkey) with ordinality as u(attnum, ord)
                      join pg_attribute a on a.attrelid = con.confrelid and a.attnum = u.attnum
                   ) as parent_columns,
                   con.convalidated as is_validated,
                   con.condeferrable as is_deferrable
            from pg_constraint con
            join pg_class cl on cl.oid = con.conrelid
            join pg_namespace n on n.oid = cl.relnamespace
            join pg_class pcl on pcl.oid = con.confrelid
            join pg_namespace pn on pn.oid = pcl.relnamespace
            where con.contype = 'f'
              and n.nspname not in ('pg_catalog','information_schema')
              and n.nspname not like 'pg_toast%'
            order by n.nspname, cl.relname, con.conname
        """)

        # ---- indexes -------------------------------------------------------
        inv['indexes'] = rows(c, """
            select n.nspname as schema_name, cl.relname as table_name,
                   ic.relname as index_name, i.indisunique as is_unique,
                   i.indisprimary as is_primary, i.indisvalid as is_valid,
                   pg_get_indexdef(i.indexrelid) as definition
            from pg_index i
            join pg_class ic on ic.oid = i.indexrelid
            join pg_class cl on cl.oid = i.indrelid
            join pg_namespace n on n.oid = cl.relnamespace
            where n.nspname not in ('pg_catalog','information_schema')
              and n.nspname not like 'pg_toast%'
            order by n.nspname, cl.relname, ic.relname
        """)

        # ---- enum types ----------------------------------------------------
        inv['enums'] = rows(c, """
            select n.nspname as schema_name, t.typname as type_name,
                   array_agg(e.enumlabel order by e.enumsortorder) as labels
            from pg_type t
            join pg_namespace n on n.oid = t.typnamespace
            left join pg_enum e on e.enumtypid = t.oid
            where t.typtype = 'e' and n.nspname not in ('pg_catalog','information_schema')
            group by n.nspname, t.typname order by n.nspname, t.typname
        """)

        # ---- table comments already captured; capture column comments count -
        inv['extracted_at'] = __import__('datetime').datetime.now().astimezone().isoformat()

    eng.dispose()

    (OUT / 'schema_inventory.json').write_text(
        json.dumps(inv, indent=2, default=str), encoding='utf-8')

    def dump_csv(name, records, fields):
        with (OUT / name).open('w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
            w.writeheader()
            for r in records:
                w.writerow({k: ('|'.join(v) if isinstance(v, list) else v) for k, v in r.items()})

    dump_csv('tables.csv', inv['relations'],
             ['schema_name', 'relation_name', 'kind', 'kind_label', 'persistence',
              'estimated_rows', 'is_partition', 'owner', 'comment'])
    dump_csv('columns.csv', inv['columns'],
             ['schema_name', 'table_name', 'ordinal_position', 'column_name', 'data_type',
              'udt_name', 'is_nullable', 'character_maximum_length', 'numeric_precision',
              'numeric_scale', 'column_default', 'identity_generation', 'generated_kind', 'comment'])
    dump_csv('constraints.csv', inv['constraints'],
             ['schema_name', 'table_name', 'constraint_name', 'constraint_type',
              'constraint_label', 'definition', 'is_deferrable', 'is_validated'])
    dump_csv('relationships.csv', inv['relationships'],
             ['child_schema', 'child_table', 'constraint_name', 'parent_schema', 'parent_table',
              'child_columns', 'parent_columns', 'on_delete', 'on_update', 'is_validated'])
    dump_csv('indexes.csv', inv['indexes'],
             ['schema_name', 'table_name', 'index_name', 'is_unique', 'is_primary',
              'is_valid', 'definition'])

    print(f"database      : {inv['identity']['database']} @ {inv['identity']['host']}:{inv['identity']['port']}")
    print(f"server_version: {inv['identity']['server_version']}  role={inv['identity']['connected_role']}  read_only={inv['identity']['transaction_read_only']}")
    print(f"schemas       : {len(inv['schemas'])} -> {[s['schema_name'] for s in inv['schemas']]}")
    from collections import Counter
    kinds = Counter(r['kind_label'] for r in inv['relations'])
    print(f"relations     : {len(inv['relations'])} {dict(kinds)}")
    print(f"columns       : {len(inv['columns'])}")
    print(f"constraints   : {len(inv['constraints'])}")
    print(f"foreign keys  : {len(inv['relationships'])}")
    print(f"indexes       : {len(inv['indexes'])}")
    print(f"enum types    : {len(inv['enums'])}")
    print(f"-> {OUT}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
