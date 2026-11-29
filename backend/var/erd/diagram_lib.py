"""A small ERD renderer: layout, SVG, PDF, and the editable source formats.

No graphviz, no mermaid CLI and no drawio binary exist on this machine, so the
layout is computed here and emitted directly. One display list feeds three
backends, which is why the SVG and the PDF cannot disagree about geometry.

Crow's-foot notation, as drawn:
    parent end   |--   exactly one            |o--  zero or one
    child end    --<   zero or many           --|<  one or many
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Iterable

# ---------------------------------------------------------------- typography
FONT = 'Helvetica, Arial, "Segoe UI", sans-serif'
NARROW = set("iljtfr .,:;'!|()[]{}`")
WIDE = set('mwMW@')
# Approximate Helvetica advance widths (fraction of point size). Only used for
# truncation and centring, so 2% error is irrelevant.
def text_width(s: str, size: float) -> float:
    total = 0.0
    for ch in s:
        if ch in NARROW:
            total += 0.30
        elif ch in WIDE:
            total += 0.86
        elif ch.isdigit():
            total += 0.556
        elif ch.isupper():
            total += 0.68
        else:
            total += 0.545
    return total * size


def truncate(s: str, size: float, limit: float) -> str:
    if text_width(s, size) <= limit:
        return s
    out = s
    while out and text_width(out + '...', size) > limit:
        out = out[:-1]
    return out + '...'


# ---------------------------------------------------------------- model
@dataclass
class Column:
    name: str
    type: str
    pk: bool = False
    fk: bool = False
    nullable: bool = True


@dataclass
class Table:
    key: str                     # schema.name
    title: str                   # displayed name
    domain: str
    columns: list[Column] = field(default_factory=list)
    rows: int | None = None
    kind: str = 'table'
    role: str = ''
    stub: bool = False           # drawn as a neighbour reference, not expanded


@dataclass
class Rel:
    parent: str
    parent_cols: list[str]
    child: str
    child_cols: list[str]
    kind: str = 'fk'             # fk | app | view
    optional: bool = True
    one_to_one: bool = False


@dataclass
class Node:
    table: Table
    x: float
    y: float
    w: float
    h: float
    col_y: dict[str, float] = field(default_factory=dict)


@dataclass
class DisplayList:
    width: float
    height: float
    title: str
    subtitle: str
    footer: str
    nodes: list[Node] = field(default_factory=list)
    rels: list[tuple[Rel, Node, Node]] = field(default_factory=list)
    legend: list[tuple[str, str]] = field(default_factory=list)


# ---------------------------------------------------------------- layout
HDR = 22.0
ROW = 13.0
PAD = 6.0
BOX_W = 250.0
GAP_X = 110.0
GAP_Y = 26.0


def box_size(t: Table) -> tuple[float, float]:
    if t.stub:
        return BOX_W * 0.8, HDR + ROW
    h = HDR + len(t.columns) * ROW + PAD
    w = BOX_W
    longest = max([text_width(f'{c.name}: {c.type}', 9.0) for c in t.columns] + [0])
    w = max(BOX_W, longest + 46)
    return w, h


def layout(tables: list[Table], rels: list[Rel], title: str, subtitle: str,
           footer: str, legend: list[tuple[str, str]], *,
           max_layer_h: float = 3000.0, gap_x: float = GAP_X,
           gap_y: float = GAP_Y) -> DisplayList:
    by_key = {t.key: t for t in tables}
    in_scope = set(by_key)
    adj: dict[str, set[str]] = {k: set() for k in in_scope}
    for r in rels:
        if r.parent in in_scope and r.child in in_scope and r.parent != r.child:
            adj[r.parent].add(r.child)
            adj[r.child].add(r.parent)

    # BFS layering, restarting on the largest remaining component so that
    # isolated tables do not all pile into layer 0.
    layer: dict[str, int] = {}
    order: list[str] = sorted(in_scope, key=lambda k: (-len(adj[k]), k))
    current_layer = 0
    for seed in order:
        if seed in layer:
            continue
        frontier = [seed]
        layer[seed] = current_layer
        depth = current_layer
        while frontier:
            depth += 1
            nxt: list[str] = []
            for u in frontier:
                for v in sorted(adj[u]):
                    if v not in layer:
                        layer[v] = depth
                        nxt.append(v)
            frontier = nxt
        current_layer = depth + 1

    # Wrap very tall layers into sub-columns so the canvas stays page-shaped.
    heights: dict[int, list[str]] = {}
    for k, l in layer.items():
        heights.setdefault(l, []).append(k)
    columns: list[list[str]] = []
    for l in sorted(heights):
        members = sorted(heights[l])
        stack: list[str] = []
        h = 0.0
        for k in members:
            _, bh = box_size(by_key[k])
            if stack and h + bh > max_layer_h:
                columns.append(stack)
                stack, h = [], 0.0
            stack.append(k)
            h += bh + gap_y
        if stack:
            columns.append(stack)

    col_widths = []
    for col in columns:
        col_widths.append(max(box_size(by_key[k])[0] for k in col))

    nodes: dict[str, Node] = {}
    x = 0.0
    for ci, col in enumerate(columns):
        total_h = sum(box_size(by_key[k])[1] + gap_y for k in col) - gap_y
        y = 0.0
        for k in col:
            w, h = box_size(by_key[k])
            node = Node(by_key[k], x, y, w, h)
            if not by_key[k].stub:
                yy = y + HDR + ROW * 0.78
                for c in by_key[k].columns:
                    node.col_y[c.name] = yy
                    yy += ROW
            nodes[k] = node
            y += h + gap_y
        x += col_widths[ci] + gap_x

    width = x - gap_x
    height = max((n.y + n.h for n in nodes.values()), default=0)
    dl = DisplayList(width + 80, height + 170, title, subtitle, footer,
                     list(nodes.values()), [], legend)
    for r in rels:
        if r.parent in nodes and r.child in nodes and r.parent != r.child:
            dl.rels.append((r, nodes[r.parent], nodes[r.child]))
    # shift everything right/down to leave room for the header block
    for n in dl.nodes:
        n.x += 40
        n.y += 120
    for c in dl.nodes:
        for k in c.col_y:
            c.col_y[k] += 120
    dl.width = max(dl.width, 700)
    dl.height += 40
    return dl


# ---------------------------------------------------------------- geometry
def edge_points(r: Rel, p: Node, c: Node) -> list[tuple[float, float]]:
    py = p.col_y.get(r.parent_cols[0], p.y + HDR / 2) if p.col_y else p.y + HDR / 2
    cy = c.col_y.get(r.child_cols[0], c.y + HDR / 2) if c.col_y else c.y + HDR / 2
    if c.x > p.x:
        sx, ex = p.x + p.w, c.x
        mid = (sx + ex) / 2
        return [(sx, py), (mid, py), (mid, cy), (ex, cy)]
    # child sits to the left: exit right, route below both boxes
    sx, ex = p.x + p.w, c.x + c.w
    drop = max(p.y + p.h, c.y + c.h) + 18
    mid = (sx + ex) / 2
    return [(sx, py), (mid, py), (mid, drop), (c.x + c.w / 2, drop),
            (c.x + c.w / 2, cy), (c.x + c.w, cy)]


def crow(px: float, py: float, dx: float) -> list[tuple[float, float, float, float]]:
    """Three short strokes forming the 'many' foot at (px,py), opening along dx."""
    return [(px, py, px + dx * 11, py - 5.5),
            (px, py, px + dx * 11, py),
            (px, py, px + dx * 11, py + 5.5)]


def tick(px: float, py: float, dx: float) -> tuple[float, float, float, float]:
    return (px + dx * 9, py - 6, px + dx * 9, py + 6)


# ---------------------------------------------------------------- SVG
def render_svg(dl: DisplayList, *, background: str = '#ffffff') -> str:
    ink = '#111827'
    muted = '#6b7280'
    line = '#9ca3af'
    hdr_fill = '#1f3a5f'
    hdr_text = '#ffffff'
    body_fill = '#fbfcfe'
    accent = {'fk': '#1d4ed8', 'app': '#b45309', 'view': '#047857'}
    out: list[str] = []
    a = out.append
    a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{dl.width:.0f}" '
      f'height="{dl.height:.0f}" viewBox="0 0 {dl.width:.0f} {dl.height:.0f}" '
      f'font-family=\'{FONT}\'>')
    a(f'<rect width="100%" height="100%" fill="{background}"/>')
    a(f'<text x="40" y="46" font-size="26" font-weight="700" fill="{ink}">'
      f'{_esc(dl.title)}</text>')
    a(f'<text x="40" y="70" font-size="12.5" fill="{muted}">{_esc(dl.subtitle)}</text>')
    # legend
    lx = 40.0
    for label, colour in dl.legend:
        a(f'<line x1="{lx}" y1="92" x2="{lx+26}" y2="92" stroke="{colour}" stroke-width="2"/>')
        a(f'<text x="{lx+32}" y="96" font-size="11" fill="{muted}">{_esc(label)}</text>')
        lx += 40 + text_width(label, 11)
    # edges first, so boxes sit on top
    for r, p, c in dl.rels:
        colour = accent.get(r.kind, line)
        pts = edge_points(r, p, c)
        d = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
        dash = ' stroke-dasharray="6 4"' if r.kind == 'app' else ''
        op = ' stroke-opacity="0.85"' if r.kind != 'fk' else ' stroke-opacity="0.55"'
        a(f'<polyline points="{d}" fill="none" stroke="{colour}" stroke-width="1.2"{dash}{op}/>')
        sx, sy = pts[0]
        ex, ey = pts[-1]
        dxs = 1 if pts[1][0] > sx else -1
        dxe = 1 if ex > pts[-2][0] else -1
        if r.one_to_one:
            t = tick(ex, ey, dxe)
            a(f'<line x1="{t[0]:.1f}" y1="{t[1]:.1f}" x2="{t[2]:.1f}" y2="{t[3]:.1f}" '
              f'stroke="{colour}" stroke-width="1.2"/>')
        else:
            for x1, y1, x2, y2 in crow(ex, ey, dxe):
                a(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                  f'stroke="{colour}" stroke-width="1.2"/>')
        t = tick(sx, sy, dxs)
        a(f'<line x1="{t[0]:.1f}" y1="{t[1]:.1f}" x2="{t[2]:.1f}" y2="{t[3]:.1f}" '
          f'stroke="{colour}" stroke-width="1.2"/>')
        if r.optional:
            a(f'<circle cx="{sx + dxs*15:.1f}" cy="{sy:.1f}" r="3" fill="none" '
              f'stroke="{colour}" stroke-width="1.1"/>')
    # boxes
    for n in dl.nodes:
        t = n.table
        a(f'<rect x="{n.x:.1f}" y="{n.y:.1f}" width="{n.w:.1f}" height="{n.h:.1f}" '
          f'rx="3" fill="{body_fill}" stroke="{hdr_fill}" stroke-width="1"/>')
        a(f'<path d="M{n.x:.1f} {n.y+6:.1f} a3 3 0 0 1 3 -3 h{n.w-6:.1f} a3 3 0 0 1 3 3 '
          f'v{HDR-6:.1f} h{-n.w:.1f} z" fill="{hdr_fill}"/>')
        label = t.title if not t.rows else f'{t.title}  ({t.rows:,})'
        a(f'<text x="{n.x+7:.1f}" y="{n.y+15.5:.1f}" font-size="11.5" font-weight="700" '
          f'fill="{hdr_text}">{_esc(truncate(label, 11.5, n.w-14))}</text>')
        if t.stub:
            a(f'<text x="{n.x+7:.1f}" y="{n.y+HDR+10:.1f}" font-size="9" fill="{muted}">'
              f'{_esc(t.domain)}</text>')
            continue
        y = n.y + HDR + ROW * 0.78
        for c in t.columns:
            mark = ('PK' if c.pk else '') + ('FK' if c.fk else '')
            if mark:
                a(f'<text x="{n.x+7:.1f}" y="{y:.1f}" font-size="8" font-weight="700" '
                  f'fill="{"#b45309" if "FK" in mark else "#1d4ed8"}">{mark}</text>')
            weight = ' font-weight="700"' if c.pk else ''
            txt = truncate(f'{c.name}', 9.5, n.w - 60)
            a(f'<text x="{n.x+26:.1f}" y="{y:.1f}" font-size="9.5" fill="{ink}"{weight}>'
              f'{_esc(txt)}</text>')
            tname = truncate(c.type + ('' if not c.nullable else '?'), 8.5, n.w - 150)
            a(f'<text x="{n.x+n.w-7:.1f}" y="{y:.1f}" font-size="8.5" fill="{muted}" '
              f'text-anchor="end">{_esc(tname)}</text>')
            y += ROW
    a(f'<text x="40" y="{dl.height-14:.0f}" font-size="10" fill="{muted}">'
      f'{_esc(dl.footer)}</text>')
    a('</svg>')
    return '\n'.join(out)


def _esc(s: str) -> str:
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
             .replace('"', '&quot;'))


# ---------------------------------------------------------------- PDF
def _pdf_text(s: str) -> str:
    return s.replace('\\', r'\\').replace('(', r'\(').replace(')', r'\)')


def render_pdf(dl: DisplayList) -> bytes:
    """A single-page vector PDF built from the same display list as the SVG."""
    ink = (0.067, 0.094, 0.153)
    muted = (0.42, 0.447, 0.502)
    hdr = (0.122, 0.227, 0.373)
    body = (0.984, 0.988, 0.996)
    accent = {'fk': (0.114, 0.306, 0.847), 'app': (0.706, 0.325, 0.035),
              'view': (0.016, 0.471, 0.341)}
    ops: list[str] = []

    def col(rgb):
        return f'{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f}'

    def rect(x, y, w, h, fill=None, stroke=None, lw=0.8):
        if fill:
            ops.append(f'{col(fill)} rg {x:.2f} {dl.height-y-h:.2f} {w:.2f} {h:.2f} re f')
        if stroke:
            ops.append(f'{col(stroke)} RG {lw:.2f} w {x:.2f} {dl.height-y-h:.2f} '
                       f'{w:.2f} {h:.2f} re S')

    def line(x1, y1, x2, y2, stroke, lw=1.0):
        ops.append(f'{col(stroke)} RG {lw:.2f} w {x1:.2f} {dl.height-y1:.2f} m '
                   f'{x2:.2f} {dl.height-y2:.2f} l S')

    def text(x, y, s, size, fill=ink, bold=False):
        f = 'F2' if bold else 'F1'
        ops.append(f'BT /{f} {size:.2f} Tf {col(fill)} rg {x:.2f} '
                   f'{dl.height-y:.2f} Td ({_pdf_text(s)}) Tj ET')

    text(40, 46, dl.title, 26, ink, True)
    text(40, 70, dl.subtitle, 12.5, muted)
    lx = 40.0
    for label, colour in dl.legend:
        line(lx, 92, lx + 26, 92, (0.5, 0.5, 0.5), 1.6)
        text(lx + 32, 96, label, 11, muted)
        lx += 40 + text_width(label, 11)
    for r, p, c in dl.rels:
        colour = accent.get(r.kind, (0.61, 0.64, 0.69))
        pts = edge_points(r, p, c)
        for i in range(len(pts) - 1):
            line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], colour, 1.0)
        sx, sy = pts[0]
        ex, ey = pts[-1]
        dxs = 1 if pts[1][0] > sx else -1
        dxe = 1 if ex > pts[-2][0] else -1
        if r.one_to_one:
            t = tick(ex, ey, dxe)
            line(*t, colour, 1.0)
        else:
            for x1, y1, x2, y2 in crow(ex, ey, dxe):
                line(x1, y1, x2, y2, colour, 1.0)
        t = tick(sx, sy, dxs)
        line(*t, colour, 1.0)
    for n in dl.nodes:
        t = n.table
        rect(n.x, n.y, n.w, n.h, body, hdr)
        rect(n.x, n.y, n.w, HDR, hdr, hdr)
        label = t.title if not t.rows else f'{t.title}  ({t.rows:,})'
        text(n.x + 7, n.y + 15.5, truncate(label, 11.5, n.w - 14), 11.5,
             (1, 1, 1), True)
        if t.stub:
            text(n.x + 7, n.y + HDR + 10, t.domain, 9, muted)
            continue
        y = n.y + HDR + ROW * 0.78
        for c in t.columns:
            mark = ('PK' if c.pk else '') + ('FK' if c.fk else '')
            if mark:
                text(n.x + 7, y, mark, 8, (0.706, 0.325, 0.035) if 'FK' in mark else (0.114, 0.306, 0.847), True)
            text(n.x + 26, y, truncate(c.name, 9.5, n.w - 60), 9.5, ink, c.pk)
            tn = c.type + ('' if not c.nullable else '?')
            w = text_width(truncate(tn, 8.5, n.w - 150), 8.5)
            text(n.x + n.w - 7 - w, y, truncate(tn, 8.5, n.w - 150), 8.5, muted)
            y += ROW
    text(40, dl.height - 14, dl.footer, 10, muted)

    content = '\n'.join(ops).encode('latin-1', 'replace')
    comp = zlib.compress(content, 9)
    objs: list[bytes] = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        (f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {dl.width:.0f} {dl.height:.0f}] '
         f'/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 4 0 R >>').encode(),
        b'<< /Length ' + str(len(comp)).encode() + b' /Filter /FlateDecode >>\nstream\n'
        + comp + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
    ]
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f'{i} 0 obj\n'.encode() + body + b'\nendobj\n'
    xref = len(out)
    out += f'xref\n0 {len(objs)+1}\n'.encode()
    out += b'0000000000 65535 f \n'
    for off in offsets:
        out += f'{off:010d} 00000 n \n'.encode()
    out += (f'trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n'
            f'{xref}\n%%EOF\n').encode()
    return bytes(out)


# ---------------------------------------------------------------- sources
def render_mermaid(tables: Iterable[Table], rels: Iterable[Rel]) -> str:
    lines = ['erDiagram']
    for t in tables:
        lines.append(f'  %% {t.key} ({t.domain})')
        lines.append(f'  {_mmd_name(t.key)} {{')
        for c in t.columns:
            tag = ' PK' if c.pk else (' FK' if c.fk else '')
            typ = c.type.replace(' ', '_').replace('(', '').replace(')', '').replace(',', '')
            lines.append(f'    {typ} {c.name}{tag}')
        lines.append('  }')
    for r in rels:
        left = '||' if not r.optional else '|o'
        right = '||' if r.one_to_one else 'o{'
        lines.append(f'  {_mmd_name(r.parent)} {left}--{right} {_mmd_name(r.child)} : '
                     f'"{",".join(r.parent_cols)}={",".join(r.child_cols)}"')
    return '\n'.join(lines) + '\n'


def _mmd_name(key: str) -> str:
    return key.replace('.', '_')


def render_dot(tables: Iterable[Table], rels: Iterable[Rel], title: str) -> str:
    out = ['digraph ERD {', '  graph [rankdir=LR, fontname="Helvetica", '
           f'label="{title}", labelloc=t, fontsize=22, splines=ortho];',
           '  node [shape=plaintext, fontname="Helvetica", fontsize=9];',
           '  edge [color="#1d4ed8", arrowsize=0.7];']
    for t in tables:
        rows = ''.join(
            f'<TR><TD ALIGN="LEFT">{c.name}</TD><TD ALIGN="LEFT">{_dot_esc(c.type)}</TD>'
            f'<TD>{"PK" if c.pk else ("FK" if c.fk else "")}</TD></TR>'
            for c in t.columns)
        out.append(f'  "{t.key}" [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0">'
                   f'<TR><TD BGCOLOR="#1f3a5f"><FONT COLOR="white"><B>{t.key}</B></FONT></TD></TR>'
                   f'{rows}</TABLE>>];')
    for r in rels:
        style = ' style=dashed, color="#b45309"' if r.kind == 'app' else ''
        arrow = 'arrowhead=none, arrowtail=crow' if not r.one_to_one else 'arrowhead=none, arrowtail=teeodot'
        out.append(f'  "{r.parent}" -> "{r.child}" [dir=both, {arrow}{style}, '
                   f'label="{",".join(r.child_cols)}"];')
    out.append('}')
    return '\n'.join(out) + '\n'


def _dot_esc(s: str) -> str:
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def render_drawio(tables: Iterable[Table], rels: Iterable[Rel], name: str,
                  positions: dict[str, tuple[float, float, float, float]]) -> str:
    cells: list[str] = []
    ids: dict[str, str] = {}
    for i, t in enumerate(tables):
        vid = f't{i}'
        ids[t.key] = vid
        x, y, w, h = positions.get(t.key, (0, 0, BOX_W, HDR + ROW))
        cells.append(
            f'<mxCell id="{vid}" value="{_xml(t.key)}" style="shape=table;startSize=22;'
            f'container=1;collapsible=0;childLayout=tableLayout;fillColor=#FBFCFE;'
            f'strokeColor=#1F3A5F;fontStyle=1" vertex="1" parent="1">'
            f'<mxGeometry x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" as="geometry"/>'
            f'</mxCell>')
        for j, c in enumerate(t.columns):
            cells.append(
                f'<mxCell id="{vid}_r{j}" value="{_xml(c.name)} : {_xml(c.type)}" '
                f'style="shape=tableRow;horizontal=0;startSize=0;swimlaneHead=0;'
                f'fontSize=9;align=left" vertex="1" parent="{vid}">'
                f'<mxGeometry y="{22 + j*13}" width="{w:.0f}" height="13" as="geometry"/>'
                f'</mxCell>')
    for i, r in enumerate(rels):
        style = ('edgeStyle=orthogonalEdgeStyle;rounded=0;endArrow=ERmany;startArrow=ERone;'
                 'endFill=0;startFill=0;')
        if r.kind == 'app':
            style += 'dashed=1;strokeColor=#B45309;'
        else:
            style += 'strokeColor=#1D4ED8;'
        if r.one_to_one:
            style = style.replace('endArrow=ERmany', 'endArrow=ERone')
        cells.append(f'<mxCell id="e{i}" value="{_xml(",".join(r.child_cols))}" '
                     f'style="{style}" edge="1" parent="1" '
                     f'source="{ids.get(r.parent,"")}" target="{ids.get(r.child,"")}">'
                     f'<mxGeometry relative="1" as="geometry"/></mxCell>')
    return ('<mxfile host="project1" type="device">'
            f'<diagram id="{_xml(name)}" name="{_xml(name)}">'
            '<mxGraphModel dx="2400" dy="1600" grid="1" gridSize="10" page="1" '
            'pageWidth="2400" pageHeight="1600" math="0" shadow="0">'
            f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(cells)}</root>'
            '</mxGraphModel></diagram></mxfile>')


def _xml(s: str) -> str:
    return (s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
             .replace('"', '&quot;'))
