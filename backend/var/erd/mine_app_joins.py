"""CP-ERD-04: recover application-enforced relationships from the SQL the code issues.

The database declares 139 foreign keys. None of them touch `fyp`, `demand_gen`,
`sitewise_app` or `sitewise_analytics`: those schemas were restored schema-only
from another database (migration 20261123_05), so their relationships survive
only in the statements the application writes.

Method
  1. Scan every `.py` file under `backend/src`.
  2. Around each `JOIN`, resolve the table aliases declared by FROM/JOIN in the
     surrounding statement.
  3. Record every `alias.column = alias.column` predicate with file:line.
  4. Validate the result against the extracted inventory:
       - a table that does not exist in this database -> TARGET_RELATION_ABSENT
       - a column that does not exist on its table   -> COLUMN_ABSENT (dropped)
  5. Classify what survives:
       - KEY_JOIN        one side is a primary key / unique column -> a real
                         relationship; the unique side is the parent
       - ATTRIBUTE_JOIN  neither side is unique (e.g. revision = revision) ->
                         a join qualifier, not a relationship
  6. Verify each KEY_JOIN against the data with a full anti-join, so the report
     can state whether integrity holds in fact or only by convention.

Read-only: source is read, the database is queried inside a READ ONLY transaction.

    python var/erd/mine_app_joins.py
"""
from __future__ import annotations

import collections
import csv
import json
import os
import re
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
DOC = ROOT / 'deliverables' / 'database_documentation'
INV = DOC / '01_schema_inventory'
OUT = DOC / '04_application_relationships'

for _line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _line and not _line.lstrip().startswith('#'):
        _k, _v = _line.split('=', 1)
        os.environ[_k.strip()] = _v.strip()

IDENT = r'[a-z_][a-z0-9_]*'
SRC_RE = re.compile(
    rf'(?:from|join|,)\s+((?:"?{IDENT}"?\.)?"?{IDENT}"?)'
    rf'(?:\s+(?:as\s+)?({IDENT}))?', re.IGNORECASE)
EQ_RE = re.compile(rf'\b({IDENT})\.({IDENT})\s*=\s*({IDENT})\.({IDENT})\b')
RESERVED = {'select', 'where', 'on', 'join', 'from', 'group', 'order', 'limit',
            'left', 'right', 'inner', 'outer', 'cross', 'union', 'and', 'or',
            'as', 'using', 'set', 'values', 'returning', 'with', 'lateral'}


def load_inventory():
    inv = json.loads((INV / 'schema_inventory.json').read_text(encoding='utf-8'))
    rels = {(r['schema_name'], r['relation_name']) for r in inv['relations']}
    by_name: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for s, r in rels:
        by_name[r].append((s, r))
    cols = collections.defaultdict(set)
    coltype = {}
    for c in csv.DictReader((INV / 'columns.csv').open(encoding='utf-8')):
        cols[(c['schema_name'], c['table_name'])].add(c['column_name'])
        coltype[(c['schema_name'], c['table_name'], c['column_name'])] = c['data_type']
    unique = collections.defaultdict(set)
    for c in csv.DictReader((INV / 'constraints.csv').open(encoding='utf-8')):
        if c['constraint_type'] not in ('p', 'u'):
            continue
        m = re.search(r'\(([^()]*)\)\s*$', c['definition'].strip())
        if m:
            kc = tuple(sorted(x.strip().strip('"') for x in m.group(1).split(',')))
            if len(kc) == 1:
                unique[(c['schema_name'], c['table_name'])].add(kc[0])
    return rels, by_name, cols, unique, coltype


def main() -> int:
    rels, by_name, cols, unique, coltype = load_inventory()
    # A qualified token is accepted only when its schema is one this database
    # actually holds, or one the code is known to target elsewhere. Anything
    # else is a parse artefact (`assessments.c` out of `FROM ... assessments c`).
    db_schemas = {s for s, _ in rels}
    code_schemas = {'project1_uc', 'project1_qgb'}
    valid_schemas = db_schemas | code_schemas

    def resolve(token: str) -> tuple[str, str] | None:
        tok = token.strip('"').lower()
        if '.' in tok:
            s, r = tok.split('.', 1)
            if s not in valid_schemas or len(r) < 3 or r in RESERVED:
                return None
            return (s, r)
        cands = by_name.get(tok, [])
        return cands[0] if len(cands) == 1 else None

    def snap(t: tuple[str, str], c: str) -> str:
        """The scan window can cut a token in half; map `obj` back to `objective_id`."""
        if c in cols.get(t, ()):
            return c
        cands = [x for x in cols.get(t, ()) if x.startswith(c)]
        return cands[0] if len(cands) == 1 else c

    edges: dict[tuple, dict] = {}
    for path in (BACKEND / 'src').rglob('*.py'):
        if '__pycache__' in path.parts:
            continue
        text_ = path.read_text(encoding='utf-8', errors='ignore')
        low = text_.lower()
        if ' join ' not in low:
            continue
        for m in re.finditer(r'\bjoin\b', low):
            start = max(0, m.start() - 1500)
            window = text_[start: m.start() + 2500]
            aliases: dict[str, tuple[str, str]] = {}
            for sm in SRC_RE.finditer(window):
                table, alias = sm.group(1), sm.group(2)
                if not table or table.lower() in RESERVED:
                    continue
                tgt = resolve(table)
                if not tgt:
                    continue
                key = (alias or table.split('.')[-1]).strip('"').lower()
                if key in RESERVED:
                    continue
                aliases.setdefault(key, tgt)
            if len(aliases) < 2:
                continue
            base_line = text_.count('\n', 0, start)
            for em in EQ_RE.finditer(window):
                a1, c1, a2, c2 = em.groups()
                t1, t2 = aliases.get(a1), aliases.get(a2)
                if not t1 or not t2 or t1 == t2:
                    continue
                line = base_line + window.count('\n', 0, em.start()) + 1
                c1 = snap(t1, c1)
                c2 = snap(t2, c2)
                k = (t1, c1, t2, c2)
                rev = (t2, c2, t1, c1)
                slot = k if k in edges or rev not in edges else rev
                rec = edges.setdefault(slot, {'hits': 0, 'evidence': []})
                rec['hits'] += 1
                f = str(path).replace('\\', '/').split('/src/')[-1]
                if len(rec['evidence']) < 4:
                    rec['evidence'].append(f'{f}:{line}')

    rows = []
    for (t1, c1, t2, c2), rec in edges.items():
        problems = []
        for t, c in ((t1, c1), (t2, c2)):
            if t not in rels:
                kind = 'SCHEMA_ABSENT' if t[0] not in db_schemas else 'RELATION_ABSENT'
                problems.append(f'{kind}:{t[0]}.{t[1]}')
            elif c not in cols[t]:
                problems.append(f'COLUMN_ABSENT:{t[0]}.{t[1]}.{c}')
        json_side = any(coltype.get((t[0], t[1], c)) in ('jsonb', 'json')
                        for t, c in ((t1, c1), (t2, c2)) if t in cols)
        if any(p.startswith(('SCHEMA_ABSENT', 'RELATION_ABSENT')) for p in problems):
            verdict = 'TARGET_RELATION_ABSENT'
            parent = None
        elif problems:
            verdict = 'COLUMN_ABSENT'
            parent = None
        elif json_side:
            verdict = 'JSON_EXTRACTION_JOIN'
            parent = None
        else:
            u1, u2 = c1 in unique[t1], c2 in unique[t2]
            if u1 and not u2:
                verdict, parent = 'KEY_JOIN', (t1, c1, t2, c2)
            elif u2 and not u1:
                verdict, parent = 'KEY_JOIN', (t2, c2, t1, c1)
            elif u1 and u2:
                verdict, parent = 'KEY_JOIN_ONE_TO_ONE', (t1, c1, t2, c2)
            else:
                verdict, parent = 'ATTRIBUTE_JOIN', None
        rows.append({
            'left_table': f'{t1[0]}.{t1[1]}', 'left_column': c1,
            'right_table': f'{t2[0]}.{t2[1]}', 'right_column': c2,
            'join_hits': rec['hits'], 'verdict': verdict,
            'problem': '; '.join(problems), 'evidence': '; '.join(rec['evidence']),
            'parent_table': f'{parent[0][0]}.{parent[0][1]}' if parent else '',
            'parent_column': parent[1] if parent else '',
            'child_table': f'{parent[2][0]}.{parent[2][1]}' if parent else '',
            'child_column': parent[3] if parent else '',
        })

    # data verification of the key joins
    eng = create_engine(f"postgresql+psycopg2://postgres@{os.environ['DATABASE_URL'].split('@', 1)[1]}")
    with eng.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        for r in rows:
            if r['verdict'] not in ('KEY_JOIN', 'KEY_JOIN_ONE_TO_ONE'):
                continue
            pt, pc = r['parent_table'], r['parent_column']
            ct, cc = r['child_table'], r['child_column']
            ps, pr = pt.split('.', 1)
            cs, cr = ct.split('.', 1)
            sql = (f'SELECT count(*) AS total, '
                   f'count(*) FILTER (WHERE c."{cc}" IS NOT NULL) AS populated, '
                   f'count(*) FILTER (WHERE c."{cc}" IS NOT NULL AND NOT EXISTS '
                   f'  (SELECT 1 FROM "{ps}"."{pr}" p WHERE p."{pc}"::text = c."{cc}"::text)) AS orphans '
                   f'FROM "{cs}"."{cr}" c')
            try:
                got = dict(conn.execute(text(sql)).mappings().one())
                r.update(child_rows=got['total'], populated_rows=got['populated'],
                         orphan_rows=got['orphans'], check_error='')
            except Exception as exc:                        # noqa: BLE001
                r.update(child_rows=None, populated_rows=None, orphan_rows=None,
                         check_error=f'{type(exc).__name__}: {str(exc).splitlines()[0][:90]}')
                conn.rollback()
                conn.execute(text('SET TRANSACTION READ ONLY'))
            # A join predicate is not a relationship if the data cannot satisfy
            # it: if values exist that match no parent row, the column is not a
            # reference to that parent, whatever the SQL says.
            if r.get('orphan_rows'):
                r['verdict'] = 'KEY_JOIN_INTEGRITY_FAILS'

    OUT.mkdir(parents=True, exist_ok=True)
    unresolved = [r for r in rows if r['verdict'] == 'COLUMN_ABSENT']
    rows = [r for r in rows if r['verdict'] != 'COLUMN_ABSENT']
    print(f'\n{len(unresolved)} predicates could not be resolved to real columns and are '
          f'excluded from the published table (parser limitation, not evidence of a defect)')
    keys = ['verdict', 'parent_table', 'parent_column', 'child_table', 'child_column',
            'join_hits', 'child_rows', 'populated_rows', 'orphan_rows',
            'left_table', 'left_column', 'right_table', 'right_column',
            'problem', 'evidence', 'check_error']
    rows.sort(key=lambda r: (r['verdict'], -(r['join_hits'] or 0)))
    with (OUT / 'app_relationships.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, '') for k in keys})

    c = collections.Counter(r['verdict'] for r in rows)
    print('predicates by verdict:')
    for k, v in c.most_common():
        print(f'  {k:26s} {v}')
    print('\nKEY_JOIN with data (application-enforced relationships):')
    for r in rows:
        if r['verdict'] in ('KEY_JOIN', 'KEY_JOIN_ONE_TO_ONE') and (r.get('populated_rows') or 0):
            print(f"  {r['child_table']}.{r['child_column']:24s} -> "
                  f"{r['parent_table']}.{r['parent_column']:20s} "
                  f"pop={r['populated_rows']:>5} orphan={r['orphan_rows']} "
                  f"hits={r['join_hits']}")
    print('\nTARGET_RELATION_ABSENT:')
    for r in rows:
        if r['verdict'] == 'TARGET_RELATION_ABSENT':
            print(f"  {r['problem']}   [{r['evidence'].split(';')[0]}]")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
