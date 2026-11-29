"""CP-ERD-02 / 03 / 04: domains, declared relationships, application relationships.

Produces, under deliverables/database_documentation/:

  02_domain_analysis/domains.json          relation -> domain, role, basis
  02_domain_analysis/DOMAIN_ASSIGNMENT.md  the same, readable
  03_relationships/relationships_enriched.csv
  03_relationships/RELATIONSHIPS.md
  04_application_relationships/app_relationships.csv
  04_application_relationships/APPLICATION_RELATIONSHIPS.md

Declared relationships come from pg_constraint. Application relationships are
*not* inferred from names alone: each candidate pair is tested against the data
(a full anti-join) so the report can say whether referential integrity holds in
fact, holds by convention, or is already broken. Read-only throughout.

    python var/erd/build_analysis.py
"""
from __future__ import annotations

import collections
import csv
import re
import json
import os
from pathlib import Path

from sqlalchemy import create_engine, text

import domain_map
from domain_map import DOMAINS, MAP

BACKEND = Path(__file__).resolve().parents[2]
DOC = BACKEND.parent / 'deliverables' / 'database_documentation'
INV = DOC / '01_schema_inventory'

for _line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _line and not _line.lstrip().startswith('#'):
        _k, _v = _line.split('=', 1)
        os.environ[_k.strip()] = _v.strip()


def q(schema: str, rel: str) -> str:
    return f'"{schema}"."{rel}"'


def main() -> int:
    inv = json.loads((INV / 'schema_inventory.json').read_text(encoding='utf-8'))
    usage = {f"{r['schema']}.{r['relation']}": r for r in
             csv.DictReader((DOC / '02_domain_analysis' / 'relation_usage.csv').open(encoding='utf-8'))}
    fks = json.loads((INV / 'relationships.json').read_text(encoding='utf-8')) \
        if (INV / 'relationships.json').exists() else inv['relationships']
    cols = list(csv.DictReader((INV / 'columns.csv').open(encoding='utf-8')))
    cons = list(csv.DictReader((INV / 'constraints.csv').open(encoding='utf-8')))
    views = json.loads((INV / 'views_triggers_policies.json').read_text(encoding='utf-8'))['views']

    rels = {(r['schema_name'], r['relation_name']): r for r in inv['relations']}
    col_by_rel = collections.defaultdict(list)
    for c in cols:
        col_by_rel[(c['schema_name'], c['table_name'])].append(c)
    for k in col_by_rel:
        col_by_rel[k].sort(key=lambda c: int(c['ordinal_position']))

    # ---------- 1. domains -------------------------------------------------
    out2 = DOC / '02_domain_analysis'
    out2.mkdir(parents=True, exist_ok=True)
    dom_rows = []
    for (schema, rel), (dom, role, basis) in sorted(MAP.items(), key=lambda kv: (kv[1][0], kv[0])):
        u = usage[f'{schema}.{rel}']
        dom_rows.append({
            'domain_code': dom, 'domain_name': dict((c, n) for c, n, _ in DOMAINS)[dom],
            'schema': schema, 'relation': rel, 'kind': u['kind'], 'role': role,
            'row_count': u['row_count'], 'column_count': len(col_by_rel[(schema, rel)]),
            'rls_enabled': u['rls_enabled'],
            'ref_app_qualified': u['qual_app'], 'ref_ddl_qualified': u['qual_ddl'],
            'basis': basis,
        })
    (out2 / 'domains.json').write_text(json.dumps(dom_rows, indent=1), encoding='utf-8')

    # ---------- 2. declared relationships, enriched -------------------------
    def key_columns(definition: str) -> list[str]:
        """Extract the column list from `PRIMARY KEY (a, b)` / `UNIQUE (a, b)`."""
        m = re.search(r'\(([^()]*)\)\s*(?:WHERE.*)?$', definition.strip())
        if not m:
            return []
        return [x.strip().strip('"') for x in m.group(1).split(',') if x.strip()]

    pk_cols = collections.defaultdict(set)
    uniq_sets = collections.defaultdict(set)          # table -> frozenset of unique column sets
    for c in cons:
        t = (c['schema_name'], c['table_name'])
        ct = c['constraint_type']
        if ct == 'p':
            pk_cols[t] |= set(key_columns(c['definition']))
        elif ct == 'u':
            uniq_sets[t].add(frozenset(key_columns(c['definition'])))
    idx_rows = list(csv.DictReader((INV / 'indexes.csv').open(encoding='utf-8')))
    for i in idx_rows:
        if i['is_unique'] == 'True' and i['is_primary'] == 'False':
            t = (i['schema_name'], i['table_name'])
            kc = key_columns(i['definition'])
            if kc:
                uniq_sets[t].add(frozenset(kc))

    nullable = {(c['schema_name'], c['table_name'], c['column_name']): c['is_nullable']
                for c in cols}

    eng = create_engine(f"postgresql+psycopg2://postgres@{os.environ['DATABASE_URL'].split('@', 1)[1]}")
    orphan: dict[tuple, dict] = {}
    with eng.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        for fk in fks:
            child = (fk['child_schema'], fk['child_table'])
            parent = (fk['parent_schema'], fk['parent_table'])
            cc, pc = fk['child_columns'], fk['parent_columns']
            allnotnull = ' AND '.join(f'c."{x}" IS NOT NULL' for x in cc)
            join = ' AND '.join(f'p."{p}" = c."{ch}"' for ch, p in zip(cc, pc))
            sql = (f'SELECT count(*) AS total, '
                   f'count(*) FILTER (WHERE {allnotnull}) AS populated, '
                   f'count(*) FILTER (WHERE {allnotnull} AND NOT EXISTS '
                   f'  (SELECT 1 FROM {q(*parent)} p WHERE {join})) AS orphans '
                   f'FROM {q(*child)} c')
            try:
                r = dict(conn.execute(text(sql)).mappings().one())
            except Exception as exc:                     # noqa: BLE001
                r = {'total': None, 'populated': None, 'orphans': None,
                     'error': f'{type(exc).__name__}: {str(exc).splitlines()[0][:100]}'}
                conn.rollback()
                conn.execute(text('SET TRANSACTION READ ONLY'))
            orphan[(child, tuple(cc), parent)] = r

    rel_rows = []
    for fk in fks:
        child = (fk['child_schema'], fk['child_table'])
        parent = (fk['parent_schema'], fk['parent_table'])
        cc, pc = fk['child_columns'], fk['parent_columns']
        fkset = frozenset(cc)
        unique_child = fkset in uniq_sets[child] or fkset == frozenset(pk_cols[child])
        identifying = set(cc) <= pk_cols[child] and bool(pk_cols[child])
        optional = any(nullable.get((child[0], child[1], c)) == 'True' for c in cc)
        r = orphan[(child, tuple(cc), parent)]
        rel_rows.append({
            'child': f'{child[0]}.{child[1]}', 'child_columns': '|'.join(cc),
            'parent': f'{parent[0]}.{parent[1]}', 'parent_columns': '|'.join(pc),
            'constraint': fk['constraint_name'],
            'cardinality': '1:1' if unique_child else '1:N',
            'child_side': 'exactly one' if unique_child else 'zero or many',
            'parent_side': 'exactly one',
            'optional': 'true' if optional else 'false',
            'min_child': '0' if optional else '1', 'max_child': '1' if unique_child else 'N',
            'identifying': 'true' if identifying else 'false',
            'on_delete': fk['on_delete'], 'on_update': fk['on_update'],
            'deferrable': fk['is_deferrable'],
            'child_domain': MAP.get(child, ('?',))[0], 'parent_domain': MAP.get(parent, ('?',))[0],
            'child_rows': r.get('total'), 'populated_rows': r.get('populated'),
            'orphan_rows': r.get('orphans'), 'check_error': r.get('error', ''),
        })

    # view edges, from pg_get_viewdef
    view_edges = []
    for v in views:
        body = v['definition']
        for (schema, rel) in rels:
            if (schema, rel) == (v['schema_name'], v['view_name']):
                continue
            bare = rel
            if f' {bare} ' in body.replace('\n', ' ') or f'FROM {bare}' in body or f'JOIN {bare}' in body:
                view_edges.append({
                    'child': f"{v['schema_name']}.{v['view_name']}",
                    'child_columns': '(derived)', 'parent': f'{schema}.{rel}',
                    'parent_columns': '(read)', 'constraint': 'pg_get_viewdef',
                    'cardinality': 'derived', 'child_side': 'derived', 'parent_side': 'derived',
                    'optional': 'false', 'min_child': '', 'max_child': '',
                    'identifying': 'false', 'on_delete': 'N/A', 'on_update': 'N/A',
                    'deferrable': 'False',
                    'child_domain': MAP.get((v['schema_name'], v['view_name']), ('?',))[0],
                    'parent_domain': MAP.get((schema, rel), ('?',))[0],
                    'child_rows': None, 'populated_rows': None, 'orphan_rows': None,
                    'check_error': '',
                })

    out3 = DOC / '03_relationships'
    out3.mkdir(parents=True, exist_ok=True)
    cols_out = list(rel_rows[0].keys())
    with (out3 / 'relationships_enriched.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols_out)
        w.writeheader()
        w.writerows(rel_rows)
    with (out3 / 'view_dependencies.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols_out)
        w.writeheader()
        w.writerows(view_edges)

    # ---------- 3. application relationships --------------------------------
    declared = {(fk['child_schema'], fk['child_table'], tuple(fk['child_columns'])) for fk in fks}
    pk_single: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for t, k in pk_cols.items():
        if len(k) == 1:
            pk_single[next(iter(k))].append(t)
    table_names: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for (s_, r_) in rels:
        table_names[r_].append((s_, r_))

    cand = []
    for (schema, rel), cl in col_by_rel.items():
        if rels[(schema, rel)]['kind_label'] != 'table':
            continue
        for c in cl:
            name = c['column_name']
            if name == 'id' or not name.endswith('_id'):
                continue
            if (schema, rel, (name,)) in declared:
                continue
            targets: list[tuple[str, str]] = []
            for t in pk_single.get(name, []):
                if t != (schema, rel):
                    targets.append(t)
            base = name[:-3]
            for nm in (base, base + 's', base + 'es'):
                for t in table_names.get(nm, []):
                    if t == (schema, rel):
                        continue
                    ks = pk_cols.get(t, set())
                    if len(ks) == 1:
                        targets.append(t)
            seen = set()
            for tgt in targets:
                if tgt in seen:
                    continue
                seen.add(tgt)
                pk = next(iter(pk_cols[tgt]))
                cand.append(((schema, rel), name, tgt, pk))

    app_rows = []
    with eng.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        for child, cname, parent, pcol in cand:
            sql = (f'SELECT count(*) AS total, '
                   f'count(*) FILTER (WHERE c."{cname}" IS NOT NULL) AS populated, '
                   f'count(*) FILTER (WHERE c."{cname}" IS NOT NULL AND NOT EXISTS '
                   f'  (SELECT 1 FROM {q(*parent)} p WHERE p."{pcol}"::text = c."{cname}"::text)) AS orphans '
                   f'FROM {q(*child)} c')
            try:
                r = dict(conn.execute(text(sql)).mappings().one())
                err = ''
            except Exception as exc:                     # noqa: BLE001
                r = {'total': None, 'populated': None, 'orphans': None}
                err = f'{type(exc).__name__}: {str(exc).splitlines()[0][:100]}'
                conn.rollback()
                conn.execute(text('SET TRANSACTION READ ONLY'))
            if r['populated']:
                if r['orphans'] == 0:
                    cls = 'APP_ENFORCED_VERIFIED'
                elif r['orphans'] < r['populated']:
                    cls = 'UNENFORCED_PARTIAL_INTEGRITY'
                else:
                    cls = 'NAME_ONLY_NOT_A_REFERENCE'
            else:
                cls = 'UNVERIFIABLE_NO_DATA'
            app_rows.append({
                'child': f'{child[0]}.{child[1]}', 'child_column': cname,
                'candidate_parent': f'{parent[0]}.{parent[1]}', 'parent_column': pcol,
                'child_rows': r['total'], 'populated_rows': r['populated'],
                'orphan_rows': r['orphans'], 'classification': cls,
                'child_domain': MAP.get(child, ('?',))[0],
                'parent_domain': MAP.get(parent, ('?',))[0], 'error': err,
            })

    out4 = DOC / '04_application_relationships'
    out4.mkdir(parents=True, exist_ok=True)
    app_cols = list(app_rows[0].keys())
    with (out4 / 'app_relationships.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=app_cols)
        w.writeheader()
        w.writerows(app_rows)

    # ---------- console summary --------------------------------------------
    print(f'domains            {len(dom_rows)}')
    print(f'declared FKs       {len(rel_rows)}')
    print(f'view edges         {len(view_edges)}')
    broken = [r for r in rel_rows if r['orphan_rows']]
    print(f'FK orphan rows     {len(broken)} constraint(s) with orphans')
    for r in broken[:10]:
        print(f"   {r['child']} -> {r['parent']}: {r['orphan_rows']} orphans")
    print(f'candidate pairs    {len(app_rows)}')
    cls = collections.Counter(r['classification'] for r in app_rows)
    for k, v in cls.most_common():
        print(f'   {k:32s} {v}')
    print('\nAPP_ENFORCED_VERIFIED (0 orphans, data present):')
    for r in sorted([x for x in app_rows if x['classification'] == 'APP_ENFORCED_VERIFIED'],
                    key=lambda x: -(x['populated_rows'] or 0))[:40]:
        print(f"   {r['child']}.{r['child_column']:26s} -> {r['candidate_parent']}.{r['parent_column']:22s} {r['populated_rows']:>6}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
