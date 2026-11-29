"""CP-ERD-05/06/07: physical ERD, functional-domain ERDs, simplified system ERD.

Every diagram is generated from the extracted inventory, never drawn by hand, so
a table cannot appear in a diagram unless it exists in the database. Each one is
emitted four ways:

  .svg    primary vector export
  .pdf    vector, same display list as the SVG
  .png    raster preview rendered by headless Chrome from the SVG
  .mmd/.dot/.drawio   editable sources for Mermaid, Graphviz and draw.io

    python var/erd/build_diagrams.py
"""
from __future__ import annotations

import csv
import json
import math
import os
import re
import subprocess
from pathlib import Path

import diagram_lib as D
from domain_map import DOMAINS, MAP

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
DOC = ROOT / 'deliverables' / 'database_documentation'
INV = DOC / '01_schema_inventory'
ERD = DOC / '05_erd'
CHROME = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')

TYPE_MAP = [
    (r'character varying', 'varchar'), (r'character\(', 'char('),
    (r'timestamp with time zone', 'timestamptz'), (r'timestamp without time zone', 'timestamp'),
    (r'time with time zone', 'timetz'), (r'time without time zone', 'time'),
    (r'double precision', 'float8'), (r'real', 'float4'), (r'boolean', 'bool'),
    (r'integer', 'int4'), (r'bigint', 'int8'), (r'smallint', 'int2'),
    (r'jsonb', 'jsonb'), (r'ARRAY', '[]'),
]


def short_type(c: dict) -> str:
    t = c['data_type']
    for pat, rep in TYPE_MAP:
        if t.startswith(pat) or pat in t:
            t = t.replace(pat, rep)
    t = t.replace('character varying', 'varchar')
    if c['character_maximum_length']:
        t = f"varchar({c['character_maximum_length']})"
    if c['numeric_precision'] and t.startswith('numeric'):
        scale = c['numeric_scale'] or 0
        t = f"numeric({c['numeric_precision']},{scale})"
    return t


def load():
    inv = json.loads((INV / 'schema_inventory.json').read_text(encoding='utf-8'))
    usage = {f"{r['schema']}.{r['relation']}": r for r in
             csv.DictReader((DOC / '02_domain_analysis' / 'relation_usage.csv').open(encoding='utf-8'))}
    cols = list(csv.DictReader((INV / 'columns.csv').open(encoding='utf-8')))
    cons = list(csv.DictReader((INV / 'constraints.csv').open(encoding='utf-8')))
    fks = inv['relationships']
    app = list(csv.DictReader((DOC / '04_application_relationships' / 'app_relationships.csv').open(encoding='utf-8')))

    pk = {}
    for c in cons:
        if c['constraint_type'] != 'p':
            continue
        m = re.search(r'\(([^()]*)\)\s*$', c['definition'].strip())
        if m:
            pk[(c['schema_name'], c['table_name'])] = {
                x.strip().strip('"') for x in m.group(1).split(',') if x.strip()}
    fk_cols = {}
    for f in fks:
        k = (f['child_schema'], f['child_table'])
        fk_cols.setdefault(k, set()).update(f['child_columns'])

    by_rel: dict[tuple, list[dict]] = {}
    for c in cols:
        by_rel.setdefault((c['schema_name'], c['table_name']), []).append(c)

    tables: dict[str, D.Table] = {}
    for r in inv['relations']:
        key = (r['schema_name'], r['relation_name'])
        k = f'{key[0]}.{key[1]}'
        dom = MAP.get(key, ('?', '', ''))[0]
        role = MAP.get(key, ('', ''))[1]
        tcols = []
        for c in sorted(by_rel.get(key, []), key=lambda c: int(c['ordinal_position'])):
            tcols.append(D.Column(
                name=c['column_name'], type=short_type(c),
                pk=c['column_name'] in pk.get(key, set()),
                fk=c['column_name'] in fk_cols.get(key, set()),
                nullable=c['is_nullable'] == 'True'))
        rc = usage[k]['row_count']
        tables[k] = D.Table(
            key=k, title=k, domain=dom, columns=tcols,
            rows=int(rc) if rc not in ('', None) else None,
            kind=r['kind_label'], role=role)

    rels: list[D.Rel] = []
    for f in fks:
        p = f"{f['parent_schema']}.{f['parent_table']}"
        c = f"{f['child_schema']}.{f['child_table']}"
        optional = any(
            (x['schema_name'], x['table_name'], x['column_name']) and
            x['is_nullable'] == 'True'
            for x in by_rel[(f['child_schema'], f['child_table'])]
            if x['column_name'] in f['child_columns'])
        one = len(f['child_columns']) == 1 and False
        rels.append(D.Rel(p, f['parent_columns'], c, f['child_columns'], 'fk', optional, one))
    declared = {(f['child_table'], tuple(f['child_columns']), f['parent_table']) for f in fks}
    for a in app:
        if a['verdict'] not in ('KEY_JOIN', 'KEY_JOIN_ONE_TO_ONE'):
            continue
        pt, ct = a['parent_table'], a['child_table']
        if (ct.split('.', 1)[1], (a['child_column'],), pt.split('.', 1)[1]) in declared:
            continue
        rels.append(D.Rel(pt, [a['parent_column']], ct, [a['child_column']], 'app',
                          True, a['verdict'] == 'KEY_JOIN_ONE_TO_ONE'))
    return tables, rels, usage


def system_diagram(tables: dict[str, D.Table], rels: list[D.Rel]) -> tuple[list[D.Table], list[D.Rel]]:
    dom_tables = []
    counts = {}
    for code, name, purpose in DOMAINS:
        members = [t for t in tables.values() if t.domain == code]
        counts[code] = len(members)
        cols = [D.Column(name=m.key, type='', pk=False, fk=False, nullable=False)
                for m in sorted(members, key=lambda t: t.key)][:14]
        if len(members) > 14:
            cols.append(D.Column(name=f'+ {len(members)-14} more relations', type=''))
        dom_tables.append(D.Table(key=code, title=f'{code}  {name}', domain=code,
                                  columns=cols, rows=len(members), kind='domain'))
    agg: dict[tuple, int] = {}
    for r in rels:
        a = tables[r.parent].domain
        b = tables[r.child].domain
        if a != b:
            agg[(a, b)] = agg.get((a, b), 0) + 1
    dom_rels = [D.Rel(a, ['x'], b, [f'{n} relationship(s)'], 'fk', True, False)
                for (a, b), n in sorted(agg.items())]
    return dom_tables, dom_rels


def render_png(svg: Path, png: Path, width: float, height: float, scale: float) -> bool:
    w = max(320, int(math.ceil(width * scale)))
    h = max(200, int(math.ceil(height * scale)))
    html = svg.with_suffix('.render.html')
    html.write_text(
        '<!doctype html><meta charset="utf-8"><style>html,body{margin:0;padding:0;'
        'background:#fff;overflow:hidden}img{display:block;width:%dpx;height:%dpx}'
        '</style><img src="%s"></head>' % (w, h, svg.name), encoding='utf-8')
    cmd = [str(CHROME), '--headless=new', '--disable-gpu', '--hide-scrollbars',
           '--no-sandbox', '--force-device-scale-factor=1',
           f'--window-size={w},{h}', f'--screenshot={png}', html.resolve().as_uri()]
    try:
        subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    except Exception:                                        # noqa: BLE001
        return False
    ok = png.exists() and png.stat().st_size > 2000
    html.unlink(missing_ok=True)
    return ok


def emit(name: str, tables: list[D.Table], rels: list[D.Rel], title: str,
         subtitle: str, footer: str, legend, *, scale=1.0) -> dict:
    dl = D.layout(tables, rels, title, subtitle, footer, legend)
    (ERD / 'svg').mkdir(parents=True, exist_ok=True)
    (ERD / 'pdf').mkdir(parents=True, exist_ok=True)
    (ERD / 'png').mkdir(parents=True, exist_ok=True)
    (ERD / 'sources').mkdir(parents=True, exist_ok=True)
    svg_path = ERD / 'svg' / f'{name}.svg'
    svg_path.write_text(D.render_svg(dl), encoding='utf-8')
    (ERD / 'pdf' / f'{name}.pdf').write_bytes(D.render_pdf(dl))
    png_ok = render_png(svg_path, ERD / 'png' / f'{name}.png', dl.width, dl.height, scale)
    (ERD / 'sources' / f'{name}.mmd').write_text(D.render_mermaid(tables, rels), encoding='utf-8')
    (ERD / 'sources' / f'{name}.dot').write_text(D.render_dot(tables, rels, title), encoding='utf-8')
    pos = {n.table.key: (n.x, n.y, n.w, n.h) for n in dl.nodes}
    (ERD / 'sources' / f'{name}.drawio').write_text(
        D.render_drawio(tables, rels, name, pos), encoding='utf-8')
    return {'diagram': name, 'relations': len(tables), 'relationships': len(rels),
            'canvas_w': round(dl.width), 'canvas_h': round(dl.height),
            'svg': svg_path.stat().st_size, 'pdf': (ERD / 'pdf' / f'{name}.pdf').stat().st_size,
            'png': (ERD / 'png' / f'{name}.png').stat().st_size if png_ok else 0,
            'png_scale': scale}


def main() -> int:
    tables, rels, usage = load()
    stamp = json.loads((INV / 'schema_inventory.json').read_text(encoding='utf-8'))['extracted_at']
    ident = json.loads((INV / 'schema_inventory.json').read_text(encoding='utf-8'))['identity']
    footer = (f"Source: {ident['database']} @ {ident['host']}:{ident['port']}  |  "
              f"PostgreSQL {ident['server_version']}  |  extracted {stamp[:19]}  |  "
              f"read-only extraction of pg_catalog")
    legend_fk = [('declared FK (pg_constraint)', '#1d4ed8'),
                 ('application-enforced (code + data)', '#b45309')]
    manifest = []

    dom_tables, dom_rels = system_diagram(tables, rels)
    manifest.append(emit('ERD_SYS', dom_tables, dom_rels,
                         'PROJECT1 — Simplified system-wide ERD',
                         'Nine functional domains. Each box lists its relations; edges are '
                         'aggregated relationship counts between domains.',
                         footer, [('relationships between domains', '#1d4ed8')], scale=1.0))

    all_tables = sorted(tables.values(), key=lambda t: (t.domain, t.key))
    manifest.append(emit('ERD_00', all_tables, rels,
                         'PROJECT1 — Complete physical ERD',
                         'All 134 relations and every column, with 139 declared foreign keys and '
                         'the application-enforced joins recovered from source. Read the domain '
                         'ERDs for legible detail.',
                         footer, legend_fk, scale=0.4))

    for code, name, purpose in DOMAINS:
        members = [t for t in tables.values() if t.domain == code]
        if not members:
            continue
        keys = {t.key for t in members}
        inner = [r for r in rels if r.parent in keys and r.child in keys]
        stubs: dict[str, D.Table] = {}
        for r in rels:
            for a, b in ((r.parent, r.child), (r.child, r.parent)):
                if a in keys and b not in keys and b not in stubs:
                    src = tables[b]
                    stubs[b] = D.Table(key=b, title=b, domain=src.domain,
                                       columns=[], rows=src.rows, kind=src.kind, stub=True)
        cross = [r for r in rels if (r.parent in keys) != (r.child in keys)]
        diag_tables = sorted(members, key=lambda t: t.key) + sorted(stubs.values(), key=lambda t: t.key)
        diag_rels = inner + cross
        slug = code.replace('-', '_')
        manifest.append(emit(f'{slug}', diag_tables, diag_rels,
                             f'PROJECT1 — {code}: {name}',
                             f'{len(members)} relations, {len(inner)} internal relationships, '
                             f'{len(cross)} crossing into another domain (grey boxes are '
                             f'neighbouring relations, not expanded). {purpose}',
                             footer, legend_fk, scale=1.0))

    (ERD / 'ERD_MANIFEST.json').write_text(json.dumps(manifest, indent=1), encoding='utf-8')
    for m in manifest:
        print(f"{m['diagram']:10s} relations={m['relations']:>4} rels={m['relationships']:>4} "
              f"canvas={m['canvas_w']}x{m['canvas_h']} svg={m['svg']/1024:.0f}KB "
              f"pdf={m['pdf']/1024:.0f}KB png={'ok' if m['png'] else 'FAIL'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
