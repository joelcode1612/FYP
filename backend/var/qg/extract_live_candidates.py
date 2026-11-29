"""Extract the actual generated question and options from LIVE candidates.

Read-only. Prints the candidate JSON exactly as persisted, plus the receipt
columns that prove how it was made. No field is reconstructed or repaired.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / 'src'))

ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
values = {}
for line in ENV.read_text(encoding='utf-8', errors='replace').splitlines():
    m = re.match(r'^\s*([A-Z0-9_]+)\s*=\s*(.*)$', line)
    if m:
        values[m.group(1)] = m.group(2).strip().strip('"').strip("'")
for k, v in values.items():
    os.environ.setdefault(k, v)

from sqlalchemy import create_engine, event, text  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
engine = create_engine(values['M2_DATABASE_URL'], future=True)


@event.listens_for(engine, 'begin')
def _bind(conn):
    conn.execute(text("SELECT set_config('project1.actor_id', :a, true)"), {'a': ACTOR})


out = []
with engine.connect() as conn:
    rows = conn.execute(text("""
        SELECT candidate_id, assessment_id, confirmation_id, assessment_revision,
               objective_id, objective_decision_id, measurement_id, measurement_basis,
               qg_authorization_id, run_id, attempt_no, prompt_version, prompt_sha256,
               request_sha256, output_sha256, execution_mode, model_provider,
               model_requested, model_returned, response_format, candidate_state,
               structural_status, semantic_status, provenance_status,
               contract_version, adapter_version, candidate_json, created_at
        FROM public.m2_qg_candidates
        WHERE execution_mode = 'LIVE'
        ORDER BY created_at
    """)).mappings().all()

for row in rows:
    record = {k: str(v) for k, v in row.items()}
    raw = row['candidate_json']
    try:
        # The column is JSONB: psycopg2 hands back a dict, not a string.
        record['candidate'] = json.loads(raw) if isinstance(raw, (str, bytes, bytearray)) else raw
    except Exception as exc:  # noqa: BLE001
        record['candidate_parse_error'] = str(exc)
        record['candidate_raw'] = str(raw)[:2000]
    record.pop('candidate_json', None)
    out.append(record)

Path(BACKEND / 'var' / 'qg' / 'live_candidates.json').write_text(
    json.dumps(out, indent=2, default=str), encoding='utf-8')

for record in out:
    print('=' * 78)
    print(f"candidate {record['candidate_id']}  {record['created_at']}")
    print(f"  assessment {record['assessment_id']} rev {record['assessment_revision']}")
    print(f"  objective  {record['objective_id']}  decision {record['objective_decision_id']}")
    print(f"  basis      {record['measurement_basis']}  measurement {record['measurement_id']}")
    print(f"  prompt     {record['prompt_version']}  sha {record['prompt_sha256'][:16]}…")
    print(f"  provider   {record['model_provider']}  {record['model_requested']} -> {record['model_returned']}")
    print(f"  run        {record['run_id']}  attempt {record['attempt_no']}")
    print(f"  state      {record['candidate_state']}  structural={record['structural_status']} "
          f"semantic={record['semantic_status']} provenance={record['provenance_status']}")
    candidate = record.get('candidate') or {}
    print(f"  QUESTION   {candidate.get('question')}")
    print(f"  FORMAT     {candidate.get('response_format')}")
    measurement = candidate.get('fixed_measurement') or {}
    for option in measurement.get('options') or []:
        print(f"    - {option.get('code'):<18} {option.get('label')}")
    for key in ('construct', 'population', 'interpretation', 'limitations', 'reference_period'):
        if measurement.get(key):
            print(f"  {key.upper():<10} {measurement[key]}")
    for key in ('measurement_description', 'denominator_specification', 'justification',
                'missing_business_facts', 'used_confirmed_facts', 'unresolved_assumptions'):
        if candidate.get(key):
            print(f"  {key.upper():<10} {candidate[key]}")

print(f'\nWROTE var/qg/live_candidates.json ({len(out)} LIVE rows)')
