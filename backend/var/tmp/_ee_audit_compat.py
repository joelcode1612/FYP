"""§7 compatibility proof: store a REAL rendered explanation in the secured schema.

The explanation and its provenance are read from the governed database (read-only).
The audit row is written to the throwaway proof database, as the real runtime role,
so both the CHECK constraints and the RLS policy are exercised by the actual payload
rather than by a hand-built fixture.
"""
import json
import os

from sqlalchemy import create_engine, text

from sitewise.project1 import qg_explanation_service as service
from sitewise.project1 import qg_explanation_audit as audit

OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
GOVERNED = os.environ['M2_DATABASE_URL']
PROOF = os.environ['QG_AUDIT_PROOF_DSN']

gov = create_engine(GOVERNED, hide_parameters=True)
proof = create_engine(PROOF, hide_parameters=True)

with gov.connect() as conn:
    conn.execute(text("select set_config('project1.actor_id', :a, false)"), {'a': OWNER})
    rows = conn.execute(text(
        "select candidate_id::text cid, assessment_id::text aid, source_fingerprint, "
        "context_packet_hash, output_sha256, assessment_revision, execution_mode "
        "from public.m2_qg_candidates where execution_mode='LIVE' "
        "order by candidate_id limit 3")).mappings().all()

print('installed(proof) =', audit.installed(proof))
for r in rows:
    result = service.explain_candidate(gov, actor_id=OWNER, assessment_id=r['aid'],
                                       candidate_id=r['cid'])
    rec = audit.record_explanation(proof, actor_id=OWNER, result=result, provenance=dict(r))
    print(f"{r['cid'][:8]} state={result['explanation_state']:<9} -> recorded={rec.recorded} "
          f"audit_id={(rec.audit_id or '-')[:8]} reason={rec.reason} detail={rec.detail}")
    if not rec.recorded:
        continue
    state = audit.view_state(proof, actor_id=OWNER, audit_id=rec.audit_id)
    print('   view:', {k: state.get(k) for k in ('source', 'outcome', 'served', 'displayed',
                                                'owner_reviewed', 'view_state')})

    disp = audit.record_event(proof, actor_id=OWNER, audit_id=rec.audit_id,
                              event_kind=audit.EVENT_DISPLAYED, detail={'surface': 's4-review'})
    print(f'   DISPLAYED recorded={disp.recorded} event={str(disp.event_id)[:8]} reason={disp.reason}')
    rev = audit.record_event(proof, actor_id=OWNER, audit_id=rec.audit_id,
                             event_kind=audit.EVENT_OWNER_REVIEWED, detail={'action': 'expand'})
    print(f'   OWNER_REVIEWED recorded={rev.recorded} event={str(rev.event_id)[:8]} reason={rev.reason}')
    state = audit.view_state(proof, actor_id=OWNER, audit_id=rec.audit_id)
    print('   view after:', {k: state.get(k) for k in ('source', 'served', 'displayed',
                                                      'owner_reviewed', 'view_state')})

# idempotency: the same explanation again must not create a second row
r = rows[0]
result = service.explain_candidate(gov, actor_id=OWNER, assessment_id=r['aid'], candidate_id=r['cid'])
again = audit.record_explanation(proof, actor_id=OWNER, result=result, provenance=dict(r))
print(f"\nIDEMPOTENT second write recorded={again.recorded} detail={again.detail}")

# cross-owner: a foreign actor must not be able to write against this evidence
foreign = audit.record_event(proof, actor_id='00000000-0000-0000-0000-0000000000ff',
                             audit_id=again.audit_id, event_kind=audit.EVENT_DISPLAYED)
print(f'FOREIGN event recorded={foreign.recorded} reason={foreign.reason} detail={foreign.detail}')
