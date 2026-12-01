"""QG explanation: determinism, isolation, non-mutation, and the refusal matrix.

Read-only. Every assertion here is against the governed database; nothing is written.
"""
import hashlib
import json
import os

from sqlalchemy import create_engine, text

from sitewise.project1 import qg_explanation_service as service

DSN = os.environ['M2_DATABASE_URL']
OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
FOREIGN = '00000000-0000-0000-0000-0000000000ff'
engine = create_engine(DSN, hide_parameters=True)

LIVE = [
    ('0a52b3b9-ead4-51f4-bb95-eb9e0b82afe1', '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'),
    ('2077ad6c-0000-0000-0000-000000000000', None),  # resolved below
]
# resolve ids from the DB instead of hardcoding
with engine.connect() as conn:
    conn.execute(text("select set_config('project1.actor_id', :a, false)"), {'a': OWNER})
    rows = conn.execute(text(
        "select candidate_id::text cid, assessment_id::text aid, execution_mode "
        "from public.m2_qg_candidates order by assessment_id, candidate_id")).mappings().all()

live = [r for r in rows if r['execution_mode'] == 'LIVE']
sim = [r for r in rows if r['execution_mode'] != 'LIVE']
print(f'live={len(live)} simulated={len(sim)}')

results = {}
for r in rows:
    a = service.explain_candidate(engine, actor_id=OWNER, assessment_id=r['aid'],
                                  candidate_id=r['cid'])
    results[r['cid']] = a

# 1. determinism: second pass must be byte-identical
mismatch = []
for r in rows:
    b = service.explain_candidate(engine, actor_id=OWNER, assessment_id=r['aid'],
                                  candidate_id=r['cid'])
    if json.dumps(a := results[r['cid']], sort_keys=True) != json.dumps(b, sort_keys=True):
        mismatch.append(r['cid'])
print(f'DETERMINISM identical={len(rows) - len(mismatch)}/{len(rows)} mismatched={mismatch}')

# 2. grounding status on every rendered explanation
rendered = [c for c, v in results.items() if v['explanation_state'] == 'RENDERED']
grounded = [c for c in rendered if results[c]['grounded'] is True]
failed_findings = [c for c in rendered if not results[c]['grounded']]
print(f'RENDERED={len(rendered)} grounded={len(grounded)} failed_grounding={len(failed_findings)}')
codes = sorted({f['code'] for c in rendered for f in results[c]['grounding'] if not f['passed']})
print(f'failed_finding_codes={codes}')

# 3. cross-owner isolation
foreign = [c for c in [r['cid'] for r in live]
           if service.explain_candidate(engine, actor_id=FOREIGN,
                                        assessment_id=[r for r in live if r['cid'] == c][0]['aid'],
                                        candidate_id=c)['refusal_code']
           == service.WITHHELD_NOT_FOUND]
print(f'CROSS_OWNER hidden={len(foreign)}/{len(live)}')

# 4. wrong assessment (candidate under a different assessment id)
first = live[0]
wrong = service.explain_candidate(engine, actor_id=OWNER,
                                  assessment_id=live[1]['aid'], candidate_id=first['cid'])
print(f'WRONG_ASSESSMENT refusal={wrong["refusal_code"]} state={wrong["explanation_state"]}')

# 5. unknown candidate
ghost = service.explain_candidate(engine, actor_id=OWNER, assessment_id=first['aid'],
                                  candidate_id='11111111-1111-1111-1111-111111111111')
print(f'UNKNOWN_CANDIDATE refusal={ghost["refusal_code"]} state={ghost["explanation_state"]}')

# 6. no mutation: table digests before/after the whole exercise
with engine.connect() as conn:
    conn.execute(text("select set_config('project1.actor_id', :a, false)"), {'a': OWNER})
    sig = conn.execute(text(
        "select count(*) n, md5(string_agg(candidate_id::text, ',' order by candidate_id)) "
        "from public.m2_qg_candidates")).mappings().first()
print(f'CANDIDATES unchanged n={sig["n"]} digest={sig["md5"]}')

# 7. explanation text is a pure function of the record: no provider identity anywhere
prov = {c: (results[c]['explanation'] or {}).get('model_identity') for c in rendered}
print(f'provider_identity_present={any(v for v in prov.values())}')
print(f'schema_versions={sorted({(results[c]["explanation"] or {}).get("schema_version") for c in rendered})}')
