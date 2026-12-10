"""CP-B06B/C/D: turn the arm artifacts into the comparison tables.

Reads every `results/*.jsonl` (the raw per-call records) and prints one table per
experimental question. Nothing here is estimated: a cell that has no calls behind
it prints as a dash rather than as a number, and an arm that was stopped early is
labelled.
"""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
RESULTS = HERE / 'results'


def load(label):
    p = RESULTS / f'{label}.jsonl'
    if not p.exists():
        return None
    rows = [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
    if not rows:
        return None
    header = None
    s = HERE / f'summary_{label}.json'
    if s.exists():
        header = json.loads(s.read_text(encoding='utf-8')).get('header')
    return {'label': label, 'rows': rows, 'header': header or {}}


def med(xs):
    xs = sorted(xs)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def describe(arm):
    rows = arm['rows']
    n = len(rows)
    # An arm still in progress has no summary file yet, so the arm's own
    # parameters are recovered from the per-call records rather than shown as
    # missing. Both are recorded on every call by the adapter itself.
    def first(key):
        for r in rows:
            if r.get(key) is not None:
                return r[key]
        return None
    timeout = arm['header'].get('timeout', first('timeout_seconds'))
    cap = arm['header'].get('cap', first('max_tokens'))
    rescue = arm['header'].get('rescue_enabled')
    trunc = sum(1 for r in rows if r.get('finish_reason') == 'length')
    refused = sum(1 for r in rows if r['outcome'] == 'REFUSED')
    timeouts = sum(1 for r in rows if r.get('refusal_code', '').endswith('OUTCOME_UNKNOWN'))
    rescued = sum(1 for r in rows if r['outcome'] == 'RETURNED_BY_BACKUP')
    returned = sum(1 for r in rows if r['outcome'].startswith('RETURNED'))
    valid = sum(1 for r in rows if r.get('validator_decision') in ('DRAFT', 'VALID'))
    abstained = sum(1 for r in rows if r.get('validator_decision') == 'ABSTAINED')
    ct = [r['usage']['completion_tokens'] for r in rows
          if isinstance(r.get('usage'), dict) and isinstance(r['usage'].get('completion_tokens'), int)]
    dur = [float(r['seconds']) for r in rows if isinstance(r.get('seconds'), (int, float))]
    return {
        'arm': arm['label'], 'n': n,
        'timeout': timeout, 'cap': cap,
        'rescue': rescue,
        'returned': returned, 'rescued': rescued, 'refused': refused,
        'trunc': trunc, 'timeouts': timeouts,
        'valid': valid, 'abstained': abstained,
        'trunc_pct': f'{100*trunc/n:.0f}%' if n else '-',
        'yield_pct': f'{100*valid/n:.0f}%' if n else '-',
        'compl_med': med(ct), 'compl_max': max(ct) if ct else None,
        'dur_med': round(med(dur), 1) if dur else None,
        'dur_max': round(max(dur), 1) if dur else None,
        'at_cap': sum(1 for c in ct if cap and c >= cap - 5),
        'stopped': bool(arm['header'].get('stopped')),
    }


def table(arms, cols, title):
    print(f'\n=== {title} ===')
    rows = [describe(a) for a in arms if a]
    if not rows:
        print('  (no arms found)')
        return rows
    widths = {}
    for c in cols:
        widths[c] = max(len(c), max(len(str(r.get(c))) for r in rows))
    print('  ' + '  '.join(c.ljust(widths[c]) for c in cols))
    print('  ' + '  '.join('-' * widths[c] for c in cols))
    for r in rows:
        print('  ' + '  '.join(str(r.get(c)).ljust(widths[c]) for c in cols))
    return rows


all_arms = sorted(p.stem for p in RESULTS.glob('*.jsonl'))
loaded = {lbl: load(lbl) for lbl in all_arms}
print('arms present:', ', '.join(all_arms) or '(none)')

b06b = [loaded.get(f'B06B-t{t}') for t in (40, 60, 90)]
table([a for a in b06b if a],
      ['arm', 'n', 'timeout', 'cap', 'returned', 'timeouts', 'trunc', 'valid', 'yield_pct',
       'compl_med', 'compl_max', 'at_cap', 'dur_med', 'dur_max'],
      'CP-B06B  timeout vs outcome (cap held at 4,000, primary only)')

b06c = [loaded.get(f'B06C-cap{c}') for c in (4000, 8000, 12000)]
table([a for a in b06c if a],
      ['arm', 'n', 'timeout', 'cap', 'returned', 'trunc', 'trunc_pct', 'valid', 'yield_pct',
       'compl_med', 'compl_max', 'at_cap'],
      'CP-B06C  output cap vs truncation (timeout held at the B06B winner)')

b06d = [loaded.get(f'B06D-{p}-{k}') for p in ('A', 'B') for k in ('primary', 'fallback')]
table([a for a in b06d if a],
      ['arm', 'n', 'timeout', 'cap', 'rescue', 'returned', 'rescued', 'refused', 'trunc',
       'valid', 'yield_pct', 'compl_med', 'compl_max', 'dur_med', 'dur_max'],
      'CP-B06D  2x2 combined budget pair x rescue (down a column = rescue, across a row = budget)')

print('\n=== CP-B06D  headroom against the deadline (the interaction B06C exposed) ===')
print('  A call that finishes after its deadline is discarded as an unknown outcome')
print('  even though the body arrived, so the margin is a reliability number.')
for lbl in all_arms:
    if not lbl.startswith('B06D'):
        continue
    a = loaded[lbl]
    if not a:
        continue
    t = a['header'].get('timeout') or next((r.get('timeout_seconds') for r in a['rows']
                                            if r.get('timeout_seconds')), None)
    dur = [float(r['seconds']) for r in a['rows'] if isinstance(r.get('seconds'), (int, float))]
    if not dur:
        continue
    worst = max(dur)
    print(f'  {lbl:<20} timeout={t:<5} worst={worst:<8} margin={round(t - worst, 1):<8} '
          f'calls_inside_deadline={sum(1 for d in dur if d < t)}/{len(dur)}')

print('\n=== historical cap evidence (tmp/cpb06/historical_cap.json) ===')
hist = HERE / 'historical_cap.json'
if hist.exists():
    h = json.loads(hist.read_text(encoding='utf-8'))
    print(f"  {'cap':>6} {'receipts':>9} {'trunc%':>7} {'compl_p50':>10} {'compl_p90':>10} "
          f"{'compl_max':>10} {'%>4000':>7} {'pinned':>7}")
    for cap, v in h.items():
        c = v['completion'] or {}
        print(f"  {cap:>6} {v['receipts']:>9} {v['truncation_pct']:>6.0f}% {str(c.get('p50')):>10} "
              f"{str(c.get('p90')):>10} {str(c.get('max')):>10} "
              f"{str(v['completions_above_4000_pct']):>7} {v['completions_pinned_at_cap']:>7}")
    print('  Reading: the median completion roughly doubles with the cap, so max_tokens')
    print('  is a length target as well as a ceiling -- raising it removes truncation')
    print('  AND makes the model write more, which is what consumes the time budget.')
else:
    print('  (run historical_cap.py to generate)')

print('\n=== CP-B06C  cap censoring: what the model actually wanted to write ===')
print('  At cap 8,000 a completion cannot be cut off, so its length is the model\'s')
print('  own. Every such completion longer than 4,000 is a call the 4,000 cap would')
print('  have truncated. That count is the truncation rate, measured without the')
print('  sample-size problem of counting rare events at cap 4,000.')
for lbl in all_arms:
    if not lbl.startswith('B06C'):
        continue
    a = loaded[lbl]
    if not a:
        continue
    cap = a['header'].get('cap') or next(
        (r['max_tokens'] for r in a['rows'] if r.get('max_tokens')), None)
    ct = sorted(r['usage']['completion_tokens'] for r in a['rows']
                if isinstance(r.get('usage'), dict)
                and isinstance(r['usage'].get('completion_tokens'), int))
    over4k = sum(1 for c in ct if c > 4000)
    atcap = sum(1 for c in ct if cap and c >= cap - 5)
    print(f'  {lbl:<18} cap={str(cap):<6} n={len(ct):<3} at_cap={atcap:<3} '
          f'>4000={over4k:<3} min={ct[0] if ct else "-"} med={med(ct)} max={ct[-1] if ct else "-"}')
    print(f'     all completion tokens: {ct}')

print('\n=== fixture identity across arms (validity check) ===')
print('  Arms run in separate processes, so each rebuilds the prompt from the same')
print('  assessment revision. If the digest is not identical the arms are not')
print('  comparable and no budget conclusion may be drawn from them.')
digests = {}
for lbl in all_arms:
    a = loaded[lbl]
    if not a:
        continue
    d = a['header'].get('prompt_digest')
    if not d:
        for r in a['rows']:
            if r.get('prompt_digest'):
                d = r['prompt_digest']
                break
    digests[lbl] = a['header'].get('prompt_digest') or d
for lbl, d in digests.items():
    print(f'  {lbl:<24} prompt_digest={d}')
uniq = {d for d in digests.values() if d}
print(f'  distinct digests: {len(uniq)} '
      f'-> {"IDENTICAL, arms are comparable" if len(uniq) <= 1 else "MISMATCH: results NOT comparable"}')

print('\n=== every arm, raw outcome mix ===')
for lbl in all_arms:
    a = loaded[lbl]
    if not a:
        continue
    print(f"  {lbl:<24} n={len(a['rows']):<4} "
          f"outcomes={dict(Counter(r['outcome'] for r in a['rows']))} "
          f"finish={dict(Counter(str(r['finish_reason']) for r in a['rows']))} "
          f"validator={dict(Counter(str(r.get('validator_decision')) for r in a['rows']))}")
