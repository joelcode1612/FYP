"""Governed preflight for the live Direct-QG route, as the real owner.

Binds ``project1.actor_id`` at engine level (transaction-local, exactly as
``m2_session_for`` does per session) so the RLS owner policies apply, then calls
the *real* functions the route calls, in the same order:

    evaluate_eligibility -> derive_objective_authority -> resolve_authorized
    -> consent_block

Nothing is written, nothing is dispatched, no authorization is consumed. The
report names the first unmet prerequisite per objective.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import create_engine, event, text

BACKEND = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(BACKEND / 'src'))

ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
values = {}
for line in ENV.read_text(encoding='utf-8', errors='replace').splitlines():
    m = re.match(r'^\s*([A-Z0-9_]+)\s*=\s*(.*)$', line)
    if m:
        values[m.group(1)] = m.group(2).strip().strip('"').strip("'")
import os
for k, v in values.items():
    os.environ.setdefault(k, v)

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

from sitewise.project1 import qg_authorization  # noqa: E402
from sitewise.project1 import measurement_library as ml  # noqa: E402
from sitewise.project1.qg_binding import resolve_authorized  # noqa: E402
from sitewise.project1.qg_generation_eligibility import (  # noqa: E402
    derive_objective_authority, evaluate as evaluate_eligibility,
)

engine = create_engine(values['M2_DATABASE_URL'], future=True)


@event.listens_for(engine, 'begin')
def _bind_actor(conn):
    conn.execute(text("SELECT set_config('project1.actor_id', :a, true)"),
                 {'a': ACTOR})


out: dict = {'actor': ACTOR}


def section(name, value):
    out[name] = value
    print(f'\n=== {name} ===')
    print(json.dumps(value, indent=2, default=str), flush=True)


# -- proposals and decisions -------------------------------------------------
with engine.connect() as conn:
    proposals = conn.execute(text("""
        SELECT p.proposal_id, p.assessment_id, p.confirmation_id,
               p.confirmation_revision, p.context_id, p.research_objective,
               p.recommendation_status, p.review_state, p.prompt_version,
               p.created_at,
               d.decision, d.decided_by, d.decided_at
        FROM public.m2_bdj_objective_proposals p
        LEFT JOIN public.m2_bdj_objective_decisions d
               ON d.proposal_id = p.proposal_id
        ORDER BY p.created_at DESC
    """)).mappings().all()
section('proposals', [
    {k: str(v) for k, v in row.items()} for row in proposals])

# -- existing candidates -----------------------------------------------------
with engine.connect() as conn:
    cols = conn.execute(text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema='public' AND table_name='m2_qg_candidates'
        ORDER BY ordinal_position
    """)).scalars().all()
    out['candidate_columns'] = list(cols)
    print('\ncandidate columns:', cols, flush=True)
    try:
        candidates = conn.execute(text("""
            SELECT * FROM public.m2_qg_candidates ORDER BY 1 DESC LIMIT 20
        """)).mappings().all()
        section('existing_candidates', [
            {k: str(v)[:200] for k, v in row.items()} for row in candidates])
    except Exception as exc:  # noqa: BLE001
        section('existing_candidates', f'ERR {exc}')

# -- per-proposal preflight --------------------------------------------------
reports = []
for row in proposals:
    pid = row['proposal_id']
    entry = {'proposal_id': str(pid),
             'assessment_id': str(row['assessment_id']),
             'decision': row['decision'],
             'objective': (row['research_objective'] or '')[:160]}
    if row['decision'] not in ('APPROVED', 'ADOPTED'):
        entry['blocked_by'] = f"decision={row['decision']}"
        reports.append(entry)
        continue
    try:
        elig = evaluate_eligibility(
            engine, actor_id=ACTOR, assessment_id=row['assessment_id'],
            proposal_id=pid, context_id=row['context_id'])
        entry['generation_status'] = elig.get('generation_status')
        entry['scientific_status'] = elig.get('scientific_status')
        entry['scientific_refusal'] = elig.get('scientific_refusal')
        entry['checks'] = [
            {'id': c['check_id'], 'status': c['status'],
             'reason': c.get('reason_code')}
            for c in elig.get('generation_checks', [])]
        blocking = [c for c in elig.get('generation_checks', [])
                    if c['check_id'] != 'G-06' and c['status'] != 'PASS']
        if blocking:
            entry['blocked_by'] = (f"{blocking[0]['check_id']}:"
                                   f"{blocking[0].get('reason_code')}")
            reports.append(entry)
            continue
        authority = derive_objective_authority(
            engine, actor_id=ACTOR, assessment_id=row['assessment_id'],
            proposal_id=pid, context_id=row['context_id'])
        entry['objective_id'] = authority.get('objective_id')
        binding = resolve_authorized(
            engine, ACTOR, assessment_id=row['assessment_id'],
            proposal_id=pid, context_id=row['context_id'],
            authority=authority, prompt_key='QG_FIXED_OPTION', stimulus=None)
        entry['prompt_version'] = binding['prompt'].version
        entry['prompt_sha256'] = binding['prompt'].fingerprint
        entry['policy_version'] = binding['policy_version']
        entry['measurement_outcome'] = (binding.get('measurement') or {}).get('outcome')
        entry['measurement_population'] = (binding.get('measurement') or {}).get('population')
        entry['source_fingerprint'] = binding['source_fingerprint']
        entry['context_packet_hash'] = binding['context_packet_hash']
        consent = qg_authorization.consent_block(
            engine, actor_id=ACTOR, assessment_id=row['assessment_id'],
            confirmation_id=row['confirmation_id'],
            revision=binding['assessment_revision'],
            objective_decision_id=authority['decision']['decision_id'])
        entry['consent_present'] = consent is not None
        entry['ready'] = consent is not None
        entry['blocked_by'] = None if consent is not None else 'AI_PROCESSING_QG_CONSENT_ABSENT'
    except Exception as exc:  # noqa: BLE001
        entry['blocked_by'] = f'{type(exc).__name__}: {exc}'
    reports.append(entry)

section('preflight', reports)
Path(BACKEND / 'var' / 'qg' / 'preflight_live.json').write_text(
    json.dumps(out, indent=2, default=str), encoding='utf-8')
print('\nWROTE var/qg/preflight_live.json', flush=True)
