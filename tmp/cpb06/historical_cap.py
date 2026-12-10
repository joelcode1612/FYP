"""CP-B06A cap evidence, saved as an artifact so the report is reproducible.

Reads only. The question this answers: is the requested `max_tokens` a pure
ceiling, or does it also act as a length target? The answer decides whether
raising the cap simply removes truncation or instead moves it.
"""
import json, os, sys
from collections import defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / 'backend'
sys.path.insert(0, str(BACKEND / 'src'))
os.environ.setdefault('SITEWISE_TEST_ISOLATION', 'off')

from sqlalchemy import create_engine, text
from sitewise.core.config import settings

engine = create_engine(settings.database_url)
rows = []
with engine.connect() as c:
    for r in c.execute(text("""select receipt_json from public.m2_qg_v7_runs order by created_at""")).mappings():
        rec = r['receipt_json'] or {}
        if isinstance(rec, str):
            rec = json.loads(rec)
        rows.append(rec)

by_cap = defaultdict(lambda: {'receipts': 0, 'truncated': 0, 'completions': [], 'durations': []})
for rec in rows:
    ex = rec.get('execution') or {}
    if not isinstance(ex, dict):
        ex = {}
    cap = ex.get('max_tokens')
    if cap is None:
        continue
    b = by_cap[cap]
    b['receipts'] += 1
    if ex.get('finish_reason') == 'length' or rec.get('reason') == 'PROVIDER_INCOMPLETE_RESPONSE':
        b['truncated'] += 1
    u = ex.get('usage') or {}
    if isinstance(u, dict) and isinstance(u.get('completion_tokens'), int):
        b['completions'].append(u['completion_tokens'])
    if isinstance(ex.get('duration_seconds'), (int, float)):
        b['durations'].append(float(ex['duration_seconds']))


def stat(xs):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    def pct(p):
        return s[min(n - 1, int(n * p))]
    return {'n': n, 'min': s[0], 'p50': pct(0.5), 'p90': pct(0.9), 'p95': pct(0.95),
            'max': s[-1], 'mean': round(sum(s) / n, 1)}


out = {}
for cap, b in sorted(by_cap.items(), key=lambda kv: int(kv[0])):
    comp = stat(b['completions'])
    over4k = [x for x in b['completions'] if x > 4000]
    at_cap = [x for x in b['completions'] if x >= int(cap) - 5]
    out[str(cap)] = {
        'receipts': b['receipts'],
        'truncated': b['truncated'],
        'truncation_pct': round(100 * b['truncated'] / b['receipts'], 1),
        'completion': comp,
        'duration': stat(b['durations']),
        'completions_above_4000': len(over4k),
        'completions_above_4000_pct': round(100 * len(over4k) / len(b['completions']), 1)
        if b['completions'] else None,
        'completions_pinned_at_cap': len(at_cap),
    }

Path(__file__).with_name('historical_cap.json').write_text(
    json.dumps(out, indent=1), encoding='utf-8')

print('cap    receipts  trunc  trunc%  compl_p50  compl_p90  compl_max  mean    dur_p50  dur_p95  %compl>4000  pinned_at_cap')
for cap, v in out.items():
    c, d = v['completion'] or {}, v['duration'] or {}
    print(f"{cap:>6} {v['receipts']:>9} {v['truncated']:>6} {v['truncation_pct']:>6.0f}%"
          f" {str(c.get('p50')):>10} {str(c.get('p90')):>10} {str(c.get('max')):>10}"
          f" {str(c.get('mean')):>7} {str(d.get('p50')):>8} {str(d.get('p95')):>8}"
          f" {str(v['completions_above_4000_pct']):>11} {v['completions_pinned_at_cap']:>12}")
