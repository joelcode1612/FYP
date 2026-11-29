"""Simulate the generation gate across every capacity level. Read-only.

Uses the shipped objective_generation_state against the real ledger engine.
Capacity levels are simulated on a synthetic assessment id that has no ledger
rows, so the ledger cannot influence the capacity answer; the live case is then
read with its real id.
"""
from __future__ import annotations

import json
import sys
from uuid import UUID

sys.path.insert(0, r"C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\src")

import psycopg2  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from sitewise.project1.runs import objective_generation_state  # noqa: E402

AID = "0e1d23c9-7b6a-4fc0-83d8-82f0ac4fdefc"
SYNTHETIC = "aaaaaaaa-0000-4000-8000-000000000001"  # no ledger rows
DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"
ENGINE_DSN = ("postgresql+psycopg2://postgres:p1_pg18_dev_only_5544"
              "@127.0.0.1:5544/project1_pg18_migrated_tests")


def rows(approved: int, pending: int, rejected: int = 0) -> list[dict]:
    out = [{"review_state": "APPROVED"}] * approved
    out += [{"review_state": "CANDIDATE"}] * pending
    out += [{"review_state": "REJECTED"}] * rejected
    return out


def main() -> int:
    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(
        "select owner_user_id, source_fingerprint from public.m2_bdj_objective_proposals"
        " where assessment_id = %s limit 1", (AID,))
    owner, fp = cur.fetchone()
    cur.close()
    conn.close()
    print(f"owner = {owner}\nsource_fingerprint = {fp}\n")

    engine = create_engine(ENGINE_DSN, pool_pre_ping=True)

    def state(assessment, r) -> dict:
        try:
            return objective_generation_state(
                engine=engine,
                actor_id=UUID(str(owner)),
                assessment_id=assessment,
                revision=19,
                source_fingerprint=fp,
                rows=r,
            )
        except Exception as exc:  # noqa: BLE001
            return {"eligible": None, "reason": f"RAISED {type(exc).__name__}",
                    "remaining": "-"}

    print("=== walking the gate to the ceiling (capacity only, no ledger rows) ===")
    print(f"{'situation':<36}{'eligible':<10}{'reason':<24}{'remaining'}")
    steps = [
        ("fresh, nothing proposed", rows(0, 0)),
        ("1 approved, nothing pending", rows(1, 0)),
        ("1 approved + 1 undecided", rows(1, 1)),
        ("2 approved, nothing pending", rows(2, 0)),
        ("3 approved", rows(3, 0)),
        ("3 approved + 1 undecided", rows(3, 1)),
        ("2 approved + 1 rejected", rows(2, 0, 1)),
    ]
    for label, r in steps:
        s = state(SYNTHETIC, r)
        print(f"{label:<36}{str(s['eligible']):<10}{s['reason']:<24}{s['remaining']}")

    print("\n=== the live assessment, exactly as it stands ===")
    live = state(AID, rows(1, 1))
    print("  " + json.dumps(live, indent=2, default=str))

    print("\n=== the same assessment once the pending one is decided ===")
    print("  (real ledger: 4 BDJ-OBJECTIVE attempts, all with receipts)")
    after = state(AID, rows(1, 0))
    print("  " + json.dumps(after, indent=2, default=str))

    print("\n=== duplicate identity: why a repeat got through ===")
    from sitewise.project1.objective_duplicates import find, signature  # noqa: E402

    base = ("To investigate what the confirmed M2V2-01 declaration leaves "
            "unresolved for the proposed concept.")
    p1 = base + " (generation pass 1)"
    p4 = base + " (generation pass 4)"
    print(f"  signature(pass 1) = {signature(p1)!r}")
    print(f"  signature(pass 4) = {signature(p4)!r}")
    print(f"  same signature    = {signature(p1) == signature(p4)}")
    existing = [{"proposal_id": "52caf3ec", "review_state": "APPROVED",
                 "research_objective": p1}]
    print(f"  find(pass 4, [pass 1 approved]) = "
          f"{json.dumps(find([{'research_objective': p4}], existing))}")
    print("\n  -> the guard compares the sentence; the model's own")
    print("     '(generation pass N)' suffix makes the repeat a different sentence.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
