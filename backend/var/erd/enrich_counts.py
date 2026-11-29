"""CP-ERD-02b: row-count evidence that survives RLS.

The engine role (`p1ai_engine`) can read 14 of 134 relations, so a count taken
as that role describes the privilege boundary, not the data. Two facts have to
be separated before any row count is quoted:

  * **Physical presence** -- how many tuples exist. `pg_stat_user_tables`
    reports this without table privileges and is not filtered by row-level
    security.
  * **Exact count** -- only meaningful when the counting role is not subject to
    RLS on that relation. For an RLS-enabled table read by a non-owner, a
    `count(*)` of 0 is indistinguishable from an empty table, so the exact
    figure is recorded as *not observable* rather than as zero.

Read-only: every session issues `SET TRANSACTION READ ONLY` and SELECTs only.

    python var/erd/enrich_counts.py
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


def main() -> int:
    inv = json.loads((DOC / '01_schema_inventory' / 'schema_inventory.json').read_text(encoding='utf-8'))
    rels = [(r['schema_name'], r['relation_name']) for r in inv['relations']]
    usage = {f"{r['schema']}.{r['relation']}": r for r in
             csv.DictReader((OUT / 'relation_usage.csv').open(encoding='utf-8'))}

    eng = create_engine(os.environ['DATABASE_URL'])          # role: sitewise_e2e
    meta: dict[str, dict] = {}
    with eng.connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        role = c.execute(text('select current_user')).scalar_one()
        rows = c.execute(text("""
            select n.nspname as schema_name, c.relname as relation_name,
                   c.relrowsecurity as rls_enabled, c.relforcerowsecurity as rls_forced,
                   pg_get_userbyid(c.relowner) as owner,
                   pg_has_role(current_user, c.relowner, 'USAGE') as role_inherits_owner,
                   coalesce(s.n_live_tup, 0) as n_live_tup,
                   coalesce(s.n_tup_ins, 0) as n_tup_ins,
                   s.last_analyze, s.last_autoanalyze
            from pg_class c
            join pg_namespace n on n.oid = c.relnamespace
            left join pg_stat_user_tables s on s.relid = c.oid
            where c.relkind in ('r', 'p', 'v', 'm')
              and n.nspname = any(:schemas)
        """), {'schemas': sorted({s for s, _ in rels})}).mappings()
        for r in rows:
            meta[f"{r['schema_name']}.{r['relation_name']}"] = dict(r)

    exact: dict[str, object] = {}
    exact_err: dict[str, str] = {}
    with eng.connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        for key in meta:
            schema, rel = key.split('.', 1)
            try:
                exact[key] = int(c.execute(
                    text(f'SELECT count(*) FROM "{schema}"."{rel}"')).scalar_one())
            except Exception as exc:                          # noqa: BLE001
                exact[key] = None
                exact_err[key] = f'{type(exc).__name__}: {str(exc).splitlines()[0][:120]}'
                c.rollback()
                c.execute(text('SET TRANSACTION READ ONLY'))

    for key, row in usage.items():
        m = meta.get(key, {})
        rls = bool(m.get('rls_enabled'))
        owner_like = bool(m.get('role_inherits_owner'))
        # RLS applies to everyone except the owner (unless FORCE) and BYPASSRLS.
        rls_applies = rls and not owner_like
        row['owner'] = m.get('owner', '')
        row['rls_enabled'] = 'true' if rls else 'false'
        row['rls_forced'] = 'true' if m.get('rls_forced') else 'false'
        row['rls_applies_to_probe_role'] = 'true' if rls_applies else 'false'
        row['n_live_tup'] = m.get('n_live_tup', '')
        row['n_tup_ins'] = m.get('n_tup_ins', '')
        row['last_analyze'] = str(m.get('last_analyze') or m.get('last_autoanalyze') or '')
        row['count_exact'] = '' if exact.get(key) is None else exact[key]
        row['count_exact_note'] = exact_err.get(key, '')
        if rls_applies:
            row['row_count'] = ''                            # not observable, not zero
            row['row_count_basis'] = 'RLS_NOT_OBSERVABLE'
        elif exact.get(key) is not None:
            row['row_count'] = exact[key]
            row['row_count_basis'] = 'EXACT_COUNT'
        else:
            row['row_count'] = ''
            row['row_count_basis'] = 'PRIVILEGE_DENIED'
        row['row_count_estimate'] = m.get('n_live_tup', '')

    cols = list(next(iter(usage.values())).keys())
    with (OUT / 'relation_usage.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(usage.values())
    (OUT / 'relation_usage.json').write_text(
        json.dumps(list(usage.values()), indent=1), encoding='utf-8')

    basis: dict[str, int] = {}
    for r in usage.values():
        basis[r['row_count_basis']] = basis.get(r['row_count_basis'], 0) + 1
    print(f'probe role: {role}')
    print('row-count basis:', basis)
    populated = sorted(((int(r['row_count_estimate'] or 0), k) for k, r in usage.items()),
                       reverse=True)[:30]
    print('\ntop relations by live tuples (physical, RLS-independent):')
    for n, k in populated:
        if n:
            print(f'  {k:48s} {n:>8,}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
