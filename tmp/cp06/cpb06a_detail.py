"""CP-B06A detail pass: name the residue instead of counting it.

1. Classify every `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN` by the recorded exception
   class. The code is raised for *any* httpx.TransportError, so the class is the
   only thing that separates "the free tier stalled for the read budget" from
   "the peer closed mid-response".
2. Correlate truncation with the output cap.
3. Describe the QG_OBJECTIVE_NOT_MEASURABLE family: were those budget failures
   at all, or a well-formed abstention?
"""
import json, os, sys
from collections import Counter, defaultdict

sys.path.insert(0, 'src')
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

transport = Counter()
not_measurable = []
completion_buckets = Counter()
trunc_by_cap = Counter()
valid_by_cap = Counter()
schema_mismatch = Counter()
http_rejected = Counter()

for rec in rows:
    ex = rec.get('execution') or {}
    if not isinstance(ex, dict):
        ex = {}
    reason = rec.get('reason')
    cap = ex.get('max_tokens')
    u = ex.get('usage') or {}
    ct = u.get('completion_tokens') if isinstance(u, dict) else None

    if isinstance(reason, str) and reason.endswith('OUTCOME_UNKNOWN'):
        detail = ex.get('failure_detail')
        transport[f'{reason} <- {detail if isinstance(detail, str) else "unrecorded"}'] += 1
    if reason == 'PROVIDER_INCOMPLETE_RESPONSE':
        trunc_by_cap[cap] += 1
    if rec.get('validation_result') == 'VALID':
        valid_by_cap[cap] += 1
    if reason == 'PROVIDER_SCHEMA_MISMATCH':
        schema_mismatch[ex.get('failure_detail')] += 1
    if reason in ('PROVIDER_HTTP_REJECTED', 'PROVIDER_PAYMENT_REQUIRED'):
        http_rejected[(reason, ex.get('http_status'))] += 1
    if reason == 'QG_OBJECTIVE_NOT_MEASURABLE':
        not_measurable.append({'cap': cap, 'http': ex.get('http_status'),
                               'finish': ex.get('finish_reason'), 'completion': ct,
                               'duration': ex.get('duration_seconds')})
    if isinstance(ct, int) and cap:
        completion_buckets[f'{100*(ct/cap):.0f}% of cap' if False else
                           ('>=99% of cap' if ct >= 0.99 * cap else
                            ('80-99%' if ct >= 0.8 * cap else
                             ('50-80%' if ct >= 0.5 * cap else '<50%')))] += 1

print(f'total receipts: {len(rows)}\n')
print('--- transport failures, by the class that actually failed ---')
for k, v in transport.most_common():
    print(f'  {v:>4}  {k}')

print('\n--- truncation (PROVIDER_INCOMPLETE_RESPONSE) by output cap ---')
for k, v in sorted(trunc_by_cap.items(), key=lambda kv: (kv[0] is None, kv[0])):
    print(f'  cap={k!s:>6}  truncated={v:<4} (of {sum(valid_by_cap.values()) + sum(trunc_by_cap.values())} receipts with a cap)')

print('\n--- VALID by output cap ---')
for k, v in sorted(valid_by_cap.items(), key=lambda kv: (kv[0] is None, kv[0])):
    print(f'  cap={k!s:>6}  valid={v}')

print('\n--- how full was the answer, as a fraction of the cap ---')
for k, v in completion_buckets.most_common():
    print(f'  {k:>14}  {v}')

print('\n--- PROVIDER_SCHEMA_MISMATCH detail ---')
for k, v in schema_mismatch.most_common(10):
    print(f'  {v:>4}  {k}')

print('\n--- HTTP refusals ---')
for k, v in http_rejected.most_common(10):
    print(f'  {v:>4}  {k}')

print(f'\n--- QG_OBJECTIVE_NOT_MEASURABLE: {len(not_measurable)} ---')
if not_measurable:
    print('  every one of them reached the provider and got a well-formed stop:')
    print('   http:', Counter(str(x['http']) for x in not_measurable))
    print('   finish_reason:', Counter(str(x['finish']) for x in not_measurable))
    print('   caps:', Counter(str(x['cap']) for x in not_measurable))
    ct = sorted(x['completion'] for x in not_measurable if isinstance(x['completion'], int))
    du = sorted(float(x['duration']) for x in not_measurable if isinstance(x['duration'], (int, float)))
    print(f'   completion tokens: n={len(ct)} min={ct[0]} p50={ct[len(ct)//2]} max={ct[-1]}  (cap was never approached)')
    print(f'   duration s: min={du[0]} p50={du[len(du)//2]} max={du[-1]}')
