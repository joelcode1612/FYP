"""Before/after on the real stored pair, plus the adoption gate. Read-only."""
from __future__ import annotations

import json
import sys

sys.path.insert(0, r"C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\src")

import psycopg2  # noqa: E402

DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"
AID = "0e1d23c9-7b6a-4fc0-83d8-82f0ac4fdefc"


def main() -> int:
    from sitewise.project1 import objective_duplicates as dup
    from sitewise.project1 import artifact_adoption

    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(
        """
        select proposal_id, review_state, research_objective
          from public.m2_bdj_objective_proposals
         where assessment_id = %s order by created_at
        """, (AID,))
    rows = [{"proposal_id": str(p), "review_state": s, "research_objective": t}
            for p, s, t in cur.fetchall()]
    cur.close()
    conn.close()

    approved = [r for r in rows if r["review_state"] == "APPROVED"]
    candidate = [r for r in rows if r["review_state"] == "CANDIDATE"][0]

    print("=== the real pair, through the fixed guard ===")
    print(f"  approved  : {approved[0]['research_objective']}")
    print(f"  candidate : {candidate['research_objective']}")
    found = dup.find([candidate], approved)
    print(f"\n  find(candidate, [approved]) = {json.dumps(found, indent=2)}")
    print(f"  -> would the repeat be stored now? {'YES' if not found else 'NO'}")

    print("\n=== adoption gate for the prompt this path dispatches ===")
    key = artifact_adoption.OBJECTIVE_PROMPT_KEY
    print(f"  pinned key  = {key}")
    print(f"  fingerprint = {artifact_adoption.prompt_fingerprint(key)}")
    try:
        result = artifact_adoption.require_objective_artifacts_adopted(key)
        print(f"  gate        = PASS  ({json.dumps(result, default=str)[:160]})")
    except Exception as exc:  # noqa: BLE001
        print(f"  gate        = REFUSED {type(exc).__name__}: {exc}")

    print("\n=== is the QG V6.2.2 prompt reachable from the objective path? ===")
    from sitewise.project1 import prompts
    print(f"  OBJECTIVE_PROMPT_KEYS = {prompts.OBJECTIVE_PROMPT_KEYS}")
    print(f"  'QG_FIXED_OPTION_V6_2_2' in objective keys: "
          f"{'QG_FIXED_OPTION_V6_2_2' in prompts.OBJECTIVE_PROMPT_KEYS.values()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
