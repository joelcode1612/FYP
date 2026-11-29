"""Two read-only proofs for the live Direct-QG pathway.

1. The exact QG input packet the live runner puts on the transport, built by the
   production ``build_qg_input`` from the facts the adapter assembled — not a
   reconstruction.
2. The Stage 4 read surface (``qg_candidate_read.read_candidates``) returns the
   persisted LIVE candidates for the owning entrepreneur.

No dispatch, no write, no authorization consumed.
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
READY = 'eeb89e19-2a2a-5ea0-95c7-bb90840eddf5'
ASSESSMENT = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'

engine = create_engine(values['M2_DATABASE_URL'], future=True)


@event.listens_for(engine, 'begin')
def _bind(conn):
    conn.execute(text("SELECT set_config('project1.actor_id', :a, true)"), {'a': ACTOR})


out: dict = {}

# -- 1. the QG input packet --------------------------------------------------
from sitewise.project1.qg_binding import resolve_authorized  # noqa: E402
from sitewise.project1.qg_generation_eligibility import (  # noqa: E402
    derive_objective_authority,
)
from sitewise.project1.qg_live_candidate import build_qg_input  # noqa: E402

with engine.connect() as conn:
    row = conn.execute(text("""
        SELECT proposal_id, assessment_id, context_id
        FROM public.m2_bdj_objective_proposals WHERE proposal_id = :p
    """), {'p': READY}).mappings().one()

authority = derive_objective_authority(
    engine, actor_id=ACTOR, assessment_id=row['assessment_id'],
    proposal_id=row['proposal_id'], context_id=row['context_id'])
binding = resolve_authorized(
    engine, ACTOR, assessment_id=row['assessment_id'],
    proposal_id=row['proposal_id'], context_id=row['context_id'],
    authority=authority, prompt_key='QG_FIXED_OPTION', stimulus=None)

packet = build_qg_input(binding['facts'], policy_version=binding['policy_version'])
out['qg_input'] = packet
print('=== QG INPUT PACKET ===')
print(json.dumps(packet, indent=2, default=str))

print('\n=== BINDING / SOURCE AUTHORITY ===')
for key in ('assessment_id', 'confirmation_id', 'assessment_revision',
            'source_fingerprint', 'context_id', 'context_packet_hash',
            'objective_id', 'objective_text', 'proposal_id', 'policy_version'):
    print(f'  {key}: {binding.get(key)}')
print(f"  prompt: {binding['prompt'].version} sha256 {binding['prompt'].fingerprint}")
measurement = binding.get('measurement') or {}
print(f"  measurement outcome: {measurement.get('outcome')}")
print(f"  measurement population: {measurement.get('population')}")
out['binding'] = {k: str(binding.get(k)) for k in (
    'assessment_id', 'confirmation_id', 'assessment_revision',
    'source_fingerprint', 'context_id', 'context_packet_hash',
    'objective_id', 'objective_text', 'proposal_id', 'policy_version')}
out['prompt'] = {'version': binding['prompt'].version,
                 'sha256': binding['prompt'].fingerprint}
out['measurement'] = {k: str(v) for k, v in measurement.items()
                      if k in ('outcome', 'population', 'reason')}

# -- 2. Stage 4 read surface -------------------------------------------------
from sitewise.project1.qg_candidate_adapter import read_candidates  # noqa: E402

candidates = read_candidates(engine, actor_id=ACTOR,
                             assessment_id=ASSESSMENT, limit=50)
print(f'\n=== STAGE 4 READ: {len(candidates)} candidates for {ASSESSMENT} ===')
for candidate in candidates:
    print(f"  {candidate.get('candidate_id')}  {candidate.get('candidate_state')}  "
          f"{candidate.get('execution_mode')}  {candidate.get('prompt_version')}")
out['stage4_read_count'] = len(candidates)
out['stage4_read'] = [{k: str(v) for k, v in c.items()} for c in candidates]

Path(BACKEND / 'var' / 'qg' / 'qg_input_and_read.json').write_text(
    json.dumps(out, indent=2, default=str), encoding='utf-8')
print('\nWROTE var/qg/qg_input_and_read.json')
