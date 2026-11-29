"""Prove the second-pass gate and compare the two proposals.

Read-only. Calls the real cardinality / generation-state functions so the
answer comes from the shipped code, not from a re-implementation.
"""
from __future__ import annotations

import json
import sys

import psycopg2

sys.path.insert(0, r"C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\src")

DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"
TARGET = "0e1d23c9-7b6a-4fc0-83d8-82f0ac4fdefc"


def main() -> int:
    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()

    cur.execute(
        """
        select proposal_id, review_state, recommendation_status,
               research_objective, problem_type, problem, reason,
               source_refs, created_at
          from public.m2_bdj_objective_proposals
         where assessment_id = %s
         order by created_at
        """,
        (TARGET,),
    )
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]

    print("=== the two proposals, in full ===")
    for r in rows:
        print(f"\n  proposal      : {r['proposal_id']}")
        print(f"  review_state  : {r['review_state']}")
        print(f"  status        : {r['recommendation_status']}")
        print(f"  problem_type  : {r['problem_type']}")
        print(f"  objective     : {r['research_objective']}")
        print(f"  problem       : {(r['problem'] or '')[:160]}")
        print(f"  source_refs   : {json.dumps(r['source_refs'], default=str)}")

    if len(rows) == 2:
        a, b = rows[0]["research_objective"], rows[1]["research_objective"]
        print("\n=== are the two objectives the same text? ===")
        print(f"  identical (exact)  : {a == b}")
        print(f"  identical (strip)  : {str(a).strip() == str(b).strip()}")
        ra = json.dumps(rows[0]["source_refs"], sort_keys=True, default=str)
        rb = json.dumps(rows[1]["source_refs"], sort_keys=True, default=str)
        print(f"  same source_refs   : {ra == rb}")
        print(f"  refs A = {ra}")
        print(f"  refs B = {rb}")

    # --- the shipped gate -------------------------------------------------
    from sitewise.project1 import objective_cardinality as card
    from sitewise.project1.runs import objective_generation_state

    shaped = [{"review_state": r["review_state"]} for r in rows]
    approved = card.approved_count(shaped)
    pending = card.pending_count(shaped)
    print("\n=== cardinality (shipped functions) ===")
    print(f"  FIXED_OBJECTIVES = {card.FIXED_OBJECTIVES}")
    print(f"  APPROVED_CAP     = {card.APPROVED_CAP}")
    print(f"  ACTIVE_CAP       = {card.ACTIVE_CAP}")
    print(f"  PER_PASS         = {card.PER_PASS}")
    print(f"  approved_count   = {approved}")
    print(f"  pending_count    = {pending}")
    print(f"  plan()           = {json.dumps(card.plan(approved, pending=pending))}")

    # The state machine needs a ledger engine; an unreachable one yields
    # UNAVAILABLE, but capacity/pending are decided before any ledger read.
    state = objective_generation_state(
        engine=None,
        actor_id="00000000-0000-0000-0000-000000000000",
        assessment_id=TARGET,
        revision=19,
        source_fingerprint="e44ba8adaa18",
        rows=shaped,
    )
    print("\n=== objective_generation_state (shipped function) ===")
    print("  " + json.dumps(state, indent=2, default=str))

    print("\n=== what this means ===")
    if state["reason"] == "AWAITING_DECISION":
        print("  The next pass is withheld because one generated objective")
        print("  (review_state = CANDIDATE) has no decision yet.")
        print(f"  remaining slots after decisions: {state['remaining']}")

    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
