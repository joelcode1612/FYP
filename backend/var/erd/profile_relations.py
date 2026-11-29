"""CP-ERD-02c: authoritative per-relation profile, taken read-only.

Earlier passes produced two misleading figures and both are discarded here:

  * `count(*)` as `p1ai_engine` returned 0 for the RLS-scoped ledger tables.
    Zero rows visible is not an empty table.
  * `pg_stat_user_tables.n_live_tup` returned 0 for almost everything because
    the statistics collector for this cluster was reset when the database was
    restored; the counters describe the statistics lifetime, not the data.

The profile below therefore counts as the `postgres` superuser (local trust
authentication, same database, `SET TRANSACTION READ ONLY`), which bypasses
RLS and sees every row. It also records, from the catalogue alone, which
runtime roles hold SELECT on each relation -- that is the privilege boundary
the application actually runs inside, and it is evidence for which tables the
service is entitled to use, independent of whether it does.

    python var/erd/profile_relations.py
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
DOC = ROOT / 'deliverables' / 'database_documentation'
OUT = DOC / '02_domain_analysis'

for _line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _line and not _line.lstrip().startswith('#'):
        _k, _v = _line.split('=', 1)
        os.environ[_k.strip()] = _v.strip()

RUNTIME_ROLES = ['p1ai_engine', 'p1_m2_runtime', 'sitewise_e2e', 'p1_ee01_runtime', 'p1_cq_publisher']


def main() -> int:
    inv = json.loads((DOC / '01_schema_inventory' / 'schema_inventory.json').read_text(encoding='utf-8'))
    rels = [(r['schema_name'], r['relation_name']) for r in inv['relations']]
    usage = {f"{r['schema']}.{r['relation']}": r for r in
             csv.DictReader((OUT / 'relation_usage.csv').open(encoding='utf-8'))}

    dsn = os.environ['DATABASE_URL']
    head, _tail = dsn.rsplit('@', 1)
    hostpart = head.split('://', 1)[1].rsplit(':', 1)[0]          # user:pw
    host = hostpart.split('@')[-1] if '@' in hostpart else '127.0.0.1'
    admin = f'postgresql+psycopg2://postgres@{_tail}'

    eng = create_engine(admin)
    meta: dict[str, dict] = {}
    with eng.connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        ident = c.execute(text("""
            select current_user as role, current_setting('server_version') as version,
                   current_setting('transaction_read_only') as read_only,
                   (select rolsuper from pg_roles where rolname = current_user) as is_super
        """)).mappings().one()
        print('count role:', dict(ident))

        priv_sql = ', '.join(
            f"has_table_privilege(:r{i}, c.oid, 'SELECT') as sel_{r.replace('-', '_')}"
            for i, r in enumerate(RUNTIME_ROLES))
        params = {f'r{i}': r for i, r in enumerate(RUNTIME_ROLES)}
        params['schemas'] = sorted({s for s, _ in rels})
        rows = c.execute(text(f"""
            select n.nspname as schema_name, c.relname as relation_name,
                   c.relrowsecurity as rls_enabled,
                   c.relforcerowsecurity as rls_forced,
                   pg_get_userbyid(c.relowner) as owner,
                   c.reltuples::bigint as reltuples,
                   {priv_sql}
            from pg_class c
            join pg_namespace n on n.oid = c.relnamespace
            where c.relkind in ('r','p','v','m') and n.nspname = any(:schemas)
        """), params).mappings()
        for r in rows:
            meta[f"{r['schema_name']}.{r['relation_name']}"] = dict(r)

        exact: dict[str, object] = {}
        exact_err: dict[str, str] = {}
        for key in meta:
            schema, rel = key.split('.', 1)
            try:
                exact[key] = int(c.execute(
                    text(f'SELECT count(*) FROM "{schema}"."{rel}"')).scalar_one())
            except Exception as exc:                              # noqa: BLE001
                exact[key] = None
                exact_err[key] = f'{type(exc).__name__}: {str(exc).splitlines()[0][:120]}'
                c.rollback()
                c.execute(text('SET TRANSACTION READ ONLY'))

    for key, row in usage.items():
        m = meta.get(key, {})
        row['owner'] = m.get('owner', '')
        row['rls_enabled'] = 'true' if m.get('rls_enabled') else 'false'
        row['rls_forced'] = 'true' if m.get('rls_forced') else 'false'
        row['reltuples'] = m.get('reltuples', '')
        for role in RUNTIME_ROLES:
            row[f'select_{role}'] = 'true' if m.get(f'sel_{role.replace("-", "_")}') else 'false'
        if exact.get(key) is not None:
            row['row_count'] = exact[key]
            row['row_count_basis'] = 'EXACT_COUNT_SUPERUSER'
        else:
            row['row_count'] = ''
            row['row_count_basis'] = 'COUNT_FAILED'
        row['count_error'] = exact_err.get(key, '')

    cols = list(next(iter(usage.values())).keys())
    with (OUT / 'relation_usage.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(usage.values())
    (OUT / 'relation_usage.json').write_text(json.dumps(list(usage.values()), indent=1), encoding='utf-8')

    populated = sorted(((int(r['row_count'] or 0), k) for k, r in usage.items()), reverse=True)
    print(f'\nrelations with rows (top 40 of {sum(1 for n, _ in populated if n)} non-empty):')
    for n, k in populated[:40]:
        if n:
            print(f'  {k:48s} {n:>9,}')
    empty = [k for n, k in populated if not n]
    print(f'\nempty relations: {len(empty)}')
    rls = sum(1 for r in usage.values() if r['rls_enabled'] == 'true')
    print(f'rls-enabled relations: {rls}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
