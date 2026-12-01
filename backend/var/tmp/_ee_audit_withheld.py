"""Withheld-branch compatibility: a refusal must fit the audit CHECKs too."""
import os

from sqlalchemy import create_engine, text

from sitewise.project1 import qg_explanation_service as service
from sitewise.project1 import qg_explanation_audit as audit

OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
gov = create_engine(os.environ['M2_DATABASE_URL'], hide_parameters=True)
proof = create_engine(os.environ['QG_AUDIT_PROOF_DSN'], hide_parameters=True)

with gov.connect() as conn:
    conn.execute(text("select set_config('project1.actor_id', :a, false)"), {'a': OWNER})
    rows = conn.execute(text(
        "select candidate_id::text cid, assessment_id::text aid, source_fingerprint, "
        "context_packet_hash, output_sha256, assessment_revision "
        "from public.m2_qg_candidates where execution_mode<>'LIVE' "
        "order by candidate_id limit 2")).mappings().all()

for r in rows:
    result = service.explain_candidate(gov, actor_id=OWNER, assessment_id=r['aid'],
                                       candidate_id=r['cid'])
    rec = audit.record_explanation(proof, actor_id=OWNER, result=result, provenance=dict(r))
    print(f"{r['cid'][:8]} state={result['explanation_state']} code={result['refusal_code']}")
    print(f"   recorded={rec.recorded} reason={rec.reason} detail={rec.detail}")
    if rec.recorded:
        st = audit.view_state(proof, actor_id=OWNER, audit_id=rec.audit_id)
        print(f"   outcome={st.get('outcome')} served={st.get('served')} "
              f"view_state={st.get('view_state')}")

with proof.connect() as conn:
    rows = conn.execute(text(
        "select outcome, validation_status, served, count(*) n "
        "from project1_ai.qg_explanation_audit group by 1,2,3 order by 1,2")).all()
print('\naudit rows by state:')
for r in rows:
    print(f'  {r[0]:<9} {r[1]:<14} served={r[2]!s:<5} n={r[3]}')
