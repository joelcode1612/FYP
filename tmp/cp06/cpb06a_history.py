"""CP-B06A: what every persisted QG receipt actually did.

Read-only. Reconstructs, from `m2_qg_v7_runs.receipt_json` joined to the
execution consent that governed the call:

  * the effective timeout in force (from the disclosed manifest)
  * the output cap (`max_tokens`) the provider was given
  * prompt / completion / reasoning tokens, wall duration, HTTP status
  * finish reason and truncation shape
  * validation outcome and the refusal code that ended the slot
  * model requested vs model returned (identity)

The point is to stop guessing about "QG is unreliable" and instead say which
budget was exhausted, how often, and with what residue.
"""
import json, os, sys
from collections import Counter, defaultdict

sys.path.insert(0, 'src')
os.environ.setdefault('SITEWISE_TEST_ISOLATION', 'off')

from sqlalchemy import create_engine, text
from sitewise.core.config import settings

engine = create_engine(settings.database_url)

RUNS = text("""
    SELECT r.run_id, r.assessment_id, r.created_at, r.model_requested, r.model_returned,
           r.contract_version, r.input_adapter_version, r.qg_authorization_id,
           a.v7_consent_id, c.consent_block, r.receipt_json
      FROM public.m2_qg_v7_runs r
      LEFT JOIN public.m2_qg_authorizations a ON a.authorization_id = r.qg_authorization_id
      LEFT JOIN public.m2_qg_v7_execution_consents c ON c.consent_id = a.v7_consent_id
     ORDER BY r.created_at
""")

rows = []
with engine.connect() as conn:
    for r in conn.execute(RUNS).mappings():
        rows.append(dict(r))

print(f"runs: {len(rows)}")
if not rows:
    sys.exit(0)


def consumption(block):
    """The timeout / token budget the consent actually disclosed."""
    if not block:
        return None
    if isinstance(block, str):
        try:
            block = json.loads(block)
        except ValueError:
            return None
    m = block.get('manifest') if isinstance(block, dict) else None
    if isinstance(m, dict) and isinstance(m.get('execution_limits'), dict):
        return m['execution_limits']
    if isinstance(block, dict) and isinstance(block.get('execution_limits'), dict):
        return block['execution_limits']
    return None


def usage_of(ex):
    u = ex.get('usage') or {}
    if not isinstance(u, dict):
        return {}
    out = {'prompt': u.get('prompt_tokens'), 'completion': u.get('completion_tokens'),
           'total': u.get('total_tokens')}
    det = u.get('completion_tokens_details') or {}
    if isinstance(det, dict):
        out['reasoning'] = det.get('reasoning_tokens')
    return out


by_timeout = Counter()
by_max_tokens = Counter()
by_finish = Counter()
by_http = Counter()
by_status = Counter()
by_reason = Counter()
by_model_req = Counter()
by_model_ret = Counter()
identity_mismatch = 0
identity_null = 0
truncation = []          # finish_reason == length  (the provider hit max_tokens)
incomplete_refusals = []  # PROVIDER_INCOMPLETE_RESPONSE
unknown_outcome = []      # E_PROVIDER_*_OUTCOME_UNKNOWN
durations = []           # provider_seconds per run
completion_tokens = []
prompt_tokens = []
reasoning_tokens = []
cap_saturated = 0        # completion_tokens >= max_tokens - 2
objective_not_measurable = []
partial_shapes = Counter()
usage_keys = Counter()
counters = defaultdict(int)
counters['runs'] = len(rows)

for r in rows:
    rec = r['receipt_json'] or {}
    if isinstance(rec, str):
        try:
            rec = json.loads(rec)
        except ValueError:
            rec = {}
    ex = rec.get('execution') or {}
    if not isinstance(ex, dict):
        ex = {}
    lim = consumption(r['consent_block'])
    if lim:
        by_timeout[lim.get('timeout_seconds')] += 1
        by_max_tokens[lim.get('maximum_output_tokens')] += 1
    else:
        by_timeout['no-consent-block'] += 1

    mt = ex.get('max_tokens')
    if mt is not None:
        by_max_tokens[('receipt-max_tokens', mt)] += 1

    fr = ex.get('finish_reason')
    by_finish[str(fr)] += 1
    by_http[str(ex.get('http_status'))] += 1

    vr = rec.get('validation_result')
    by_status[str(vr)] += 1
    reason = rec.get('reason')
    if reason:
        by_reason[str(reason)] += 1

    mr, mret = ex.get('model_requested') or r['model_requested'], ex.get('model_returned')
    by_model_req[str(mr)] += 1
    by_model_ret[str(mret)] += 1
    if mret is None:
        identity_null += 1
    elif mr and mret != mr:
        identity_mismatch += 1

    if isinstance(ex.get('usage'), dict):
        for k in ex['usage']:
            usage_keys[k] += 1
    u = usage_of(ex)
    if isinstance(u.get('completion'), int):
        completion_tokens.append(u['completion'])
        if isinstance(mt, int) and mt and u['completion'] >= mt - 2:
            cap_saturated += 1
    if isinstance(u.get('prompt'), int):
        prompt_tokens.append(u['prompt'])
    if isinstance(u.get('reasoning'), int):
        reasoning_tokens.append(u['reasoning'])

    d = ex.get('duration_seconds')
    if isinstance(d, (int, float)):
        durations.append(float(d))

    if fr == 'length':
        truncation.append((str(r['run_id'])[:8], mt, ex.get('partial_chars'),
                           (ex.get('failure_detail') or {}).get('shape') if isinstance(ex.get('failure_detail'), dict) else None,
                           str(reason)))
    if ex.get('failure_code') == 'PROVIDER_INCOMPLETE_RESPONSE' or reason == 'PROVIDER_INCOMPLETE_RESPONSE':
        incomplete_refusals.append((str(r['run_id'])[:8], fr, mt, ex.get('partial_chars')))
    if isinstance(reason, str) and reason.startswith('E_PROVIDER_') and reason.endswith('OUTCOME_UNKNOWN'):
        unknown_outcome.append((str(r['run_id'])[:8], reason, ex.get('duration_seconds'), mt))
    if reason == 'QG_OBJECTIVE_NOT_MEASURABLE':
        objective_not_measurable.append((str(r['run_id'])[:8], mt, ex.get('http_status'),
                                         fr, u.get('completion'), ex.get('duration_seconds'),
                                         (ex.get('failure_detail') or {}).get('shape')
                                         if isinstance(ex.get('failure_detail'), dict) else None))
    fd = ex.get('failure_detail')
    if isinstance(fd, dict) and fd.get('shape'):
        partial_shapes[str(fd.get('shape'))] += 1

print('\n--- effective timeout disclosed by the governing consent ---')
for k, v in by_timeout.most_common():
    print(f'  {k!s:>20}  {v}')

print('\n--- output cap (disclosed manifest) ---')
for k, v in by_max_tokens.most_common(10):
    print(f'  {k!s:>24}  {v}')

print('\n--- finish_reason ---')
for k, v in by_finish.most_common():
    print(f'  {k:>24}  {v}')

print('\n--- http_status ---')
for k, v in by_http.most_common():
    print(f'  {k:>24}  {v}')

print('\n--- validation_result / terminal status ---')
for k, v in by_status.most_common():
    print(f'  {k:>24}  {v}')

print('\n--- terminal reason/refusal code (top 20) ---')
for k, v in by_reason.most_common(20):
    print(f'  {k:>44}  {v}')

print('\n--- model identity ---')
for k, v in by_model_req.most_common(10):
    print(f'  requested {k:>34}  {v}')
for k, v in by_model_ret.most_common(10):
    print(f'  returned  {k:>34}  {v}')
print(f'  returned==NULL {identity_null}   returned!=requested {identity_mismatch}')


def stats(name, xs):
    if not xs:
        print(f'  {name:>28}: (none)')
        return
    s = sorted(xs)
    n = len(s)
    print(f'  {name:>28}: n={n} min={s[0]:g} p50={s[n//2]:g} p90={s[min(n-1, int(n*0.9))]:g} '
          f'p95={s[min(n-1, int(n*0.95))]:g} max={s[-1]:g} mean={sum(s)/n:.1f}')


print('\n--- distributions ---')
stats('provider duration s', durations)
stats('prompt tokens', prompt_tokens)
stats('completion tokens', completion_tokens)
stats('reasoning tokens', reasoning_tokens)
print(f'  completion at/above (max_tokens-2): {cap_saturated} of {len(completion_tokens)}')

print('\n--- usage keys present in receipts ---')
for k, v in usage_keys.most_common(20):
    print(f'  {k:>36}  {v}')

print('\n--- failure_detail shape ---')
for k, v in partial_shapes.most_common(10):
    print(f'  {k:>36}  {v}')

print(f'\n--- truncated (finish_reason=length): {len(truncation)} ---')
for t in truncation[:20]:
    print(f'  run={t[0]} max_tokens={t[1]} partial_chars={t[2]} shape={t[3]} reason={t[4]}')

print(f'\n--- PROVIDER_INCOMPLETE_RESPONSE: {len(incomplete_refusals)} ---')
for t in incomplete_refusals[:20]:
    print(f'  run={t[0]} finish={t[1]} max_tokens={t[2]} partial_chars={t[3]}')

print(f'\n--- unknown outcome (E_PROVIDER_*_OUTCOME_UNKNOWN): {len(unknown_outcome)} ---')
for t in unknown_outcome[:20]:
    print(f'  run={t[0]} reason={t[1]} duration={t[2]}s max_tokens={t[3]}')

print(f'\n--- QG_OBJECTIVE_NOT_MEASURABLE: {len(objective_not_measurable)} ---')
for t in objective_not_measurable[:20]:
    print(f'  run={t[0]} max_tokens={t[1]} http={t[2]} finish={t[3]} completion_tokens={t[4]} '
          f'duration={t[5]} shape={t[6]}')
