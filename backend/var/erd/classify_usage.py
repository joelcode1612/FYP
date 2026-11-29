"""CP-ERD-02: establish, from evidence, which relations are actually used.

Two independent evidence sources, neither of which modifies anything:

  1. Exact row counts read from the live database in a READ ONLY transaction.
  2. Identifier frequency of each relation name across the source tree, split
     by scope (application / tests / DDL / frontend / tooling), so a table that
     exists only in a migration is distinguishable from one the running service
     queries.

Name frequency is *evidence of reference*, not proof of ownership: `users` or
`property` occur in prose too. The classifier therefore records the raw counts
and lets the report state the basis for each verdict rather than asserting one.

    python var/erd/classify_usage.py
"""
from __future__ import annotations

import collections
import csv
import json
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND / 'src'))
for _line in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _line and not _line.lstrip().startswith('#'):
        _k, _v = _line.split('=', 1)
        os.environ[_k.strip()] = _v.strip()

from sqlalchemy import text, create_engine  # noqa: E402

OUT = ROOT / 'deliverables' / 'database_documentation' / '02_domain_analysis'
INV = ROOT / 'deliverables' / 'database_documentation' / '01_schema_inventory'

SCOPES = {
    'app':      [BACKEND / 'src'],
    'tests':    [BACKEND / 'tests'],
    'ddl':      [BACKEND / 'migrations', BACKEND / 'sql', BACKEND / 'supabase' / 'migrations',
                 BACKEND / 'database_standardization' / 'migrations', BACKEND / 'alembic'],
    'tooling':  [BACKEND / 'tools', BACKEND / 'scripts'],
    'frontend': [ROOT / 'fyp_jaspr_web' / 'lib'],
}
TEXT_SUFFIX = {'.py', '.sql', '.dart', '.json', '.yaml', '.yml', '.md', '.txt', '.toml'}
IDENT = re.compile(r'[a-z_][a-z0-9_]{2,}')
SKIP_PARTS = {'node_modules', '__pycache__', '.venv', '.git', 'build'}
MAX_BYTES = 4_000_000


def load_scope(roots: list[Path]) -> list[str]:
    """Return lower-cased file bodies, each read exactly once."""
    texts: list[str] = []
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob('*'):
            if not p.is_file() or p.suffix.lower() not in TEXT_SUFFIX:
                continue
            if SKIP_PARTS & set(p.parts):
                continue
            try:
                if p.stat().st_size > MAX_BYTES:
                    continue
                texts.append(p.read_text(encoding='utf-8', errors='ignore').lower())
            except OSError:
                continue
    return texts


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    inv = json.loads((INV / 'schema_inventory.json').read_text(encoding='utf-8'))
    rels = [(r['schema_name'], r['relation_name'], r['kind_label'], r['comment'])
            for r in inv['relations']]
    schemas = sorted({r[0] for r in rels})

    print('loading source tree ...')
    texts = {name: load_scope(roots) for name, roots in SCOPES.items()}
    for name, ts in texts.items():
        print(f'  {name:9s} {len(ts):>5} files  {sum(map(len, ts)):>11,} chars')

    print('building identifier + qualified-reference indexes ...')
    ident = {name: collections.Counter() for name in SCOPES}
    qual: dict[str, collections.Counter] = {s: collections.Counter() for s in schemas}
    qual_scope = {s: {name: collections.Counter() for name in SCOPES} for s in schemas}
    for scope, bodies in texts.items():
        bag = ident[scope]
        pats = {s: re.compile(re.escape(s) + r'\.([a-z_][a-z0-9_]*)') for s in schemas}
        for body in bodies:
            bag.update(IDENT.findall(body))
            for s, pat in pats.items():
                for hit in pat.findall(body):
                    qual_scope[s][scope][hit] += 1
                    qual[s][hit] += 1

    print('exact row counts (read only) ...')
    eng = create_engine(os.environ['PROJECT1_RUNTIME_DATABASE_URL'])
    counts: dict[str, int | None] = {}
    errors: dict[str, str] = {}
    with eng.connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        for schema, rel, _kind, _ in rels:
            key = f'{schema}.{rel}'
            try:
                counts[key] = int(c.execute(
                    text(f'SELECT count(*) FROM "{schema}"."{rel}"')).scalar_one())
            except Exception as exc:                       # noqa: BLE001
                counts[key] = None
                errors[key] = f'{type(exc).__name__}: {str(exc)[:120]}'
                c.rollback()
                c.execute(text('SET TRANSACTION READ ONLY'))

    out_rows = []
    for schema, rel, kind, comment in rels:
        key = f'{schema}.{rel}'
        out_rows.append({
            'schema': schema, 'relation': rel, 'kind': kind,
            'row_count': counts.get(key), 'count_error': errors.get(key, ''),
            'ref_app': ident['app'][rel], 'ref_tests': ident['tests'][rel],
            'ref_ddl': ident['ddl'][rel], 'ref_tooling': ident['tooling'][rel],
            'ref_frontend': ident['frontend'][rel],
            'qual_app': qual_scope[schema]['app'][rel],
            'qual_tests': qual_scope[schema]['tests'][rel],
            'qual_ddl': qual_scope[schema]['ddl'][rel],
            'qual_tooling': qual_scope[schema]['tooling'][rel],
            'qual_frontend': qual_scope[schema]['frontend'][rel],
            'qual_total': qual[schema][rel],
            'comment': (comment or '').replace('\n', ' ')[:200],
        })

    cols = list(out_rows[0].keys())
    with (OUT / 'relation_usage.csv').open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    (OUT / 'relation_usage.json').write_text(json.dumps(out_rows, indent=1), encoding='utf-8')

    hdr = f'{"relation":50s} {"rows":>7s} {"app":>5s} {"qApp":>5s} {"tst":>5s} {"ddl":>5s} {"qDDL":>5s}'
    print('\n' + hdr)
    print('-' * len(hdr))
    for r in sorted(out_rows, key=lambda x: (x['schema'], x['relation'])):
        rows = '-' if r['row_count'] is None else r['row_count']
        print(f"{r['schema']+'.'+r['relation']:50s} {rows:>7} {r['ref_app']:>5} "
              f"{r['qual_app']:>5} {r['ref_tests']:>5} {r['ref_ddl']:>5} {r['qual_ddl']:>5}")
    print(f'\nwritten: {OUT}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
