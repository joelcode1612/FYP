"""Evidence for the BDJ V6.2.2 / duplicate-objective investigation.

Read-only. Nothing here writes to the database or calls a provider.
"""
from __future__ import annotations

import json
import sys

sys.path.insert(0, r"C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\src")

import psycopg2  # noqa: E402

DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"
AID = "0e1d23c9-7b6a-4fc0-83d8-82f0ac4fdefc"


def hr(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def main() -> int:
    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()

    # ---------------------------------------------------------------- 1
    hr("1. PROMPT IDENTITY")
    from sitewise.project1 import prompts
    from sitewise.project1.objective_cardinality import MODEL_FIELD as REQUEST_FIELD, plan
    from sitewise.project1.objective_duplicates import (
        MODEL_FIELD as EXISTING_FIELD, brief, find, signature)
    from sitewise.project1.objective_registry import OBJECTIVE_IDS

    print("  OBJECTIVE_PROMPT_KEYS =", prompts.OBJECTIVE_PROMPT_KEYS)
    key = prompts.OBJECTIVE_PROMPT_KEYS["M2V2"]
    p = prompts.PROMPTS[key]
    fp = getattr(p, "fingerprint", None)
    print(f"  resolved key for M2V2 = {key}")
    print(f"    version     = {p.version}")
    print(f"    fingerprint = {fp}")
    print(f"    chars       = {len(p.instruction)} instruction")

    qg = prompts.PROMPTS.get("QG_FIXED_OPTION_V6_2_2")
    if qg is not None:
        print("\n  V6.2.2 (the prompt named in the brief):")
        print(f"    key         = QG_FIXED_OPTION_V6_2_2")
        print(f"    version     = {qg.version}")
        print(f"    fingerprint = {getattr(qg, 'fingerprint', None)}")
        print(f"    chars       = {len(qg.instruction)} instruction")
        print("    role (first line) =",
              (qg.role or "").strip().splitlines()[0][:110] if qg.role else "")
    print("\n  QG_PRODUCTION_PROMPT_KEY_DEFAULT =",
          getattr(prompts, "QG_PRODUCTION_PROMPT_KEY_DEFAULT", None))
    print("  Is V6.2.2 reachable from the objective path?",
          key == "QG_FIXED_OPTION_V6_2_2")

    # What actually dispatched, from the record.
    cur.execute(
        "select distinct prompt_version, model_requested, model_returned, execution_mode"
        "  from public.m2_bdj_objective_proposals where assessment_id = %s", (AID,))
    print("\n  dispatched identity recorded on the proposal rows:")
    for row in cur.fetchall():
        print("   ", row)

    # ---------------------------------------------------------------- 2
    hr("2. INPUT PACKET")
    cur.execute(
        """
        select context_id, confirmation_id, assessment_revision, schema_version,
               builder_version, packet_hash, snapshot_digest,
               length(packet_json::text) bytes, packet_json
          from public.m2_business_contexts
         where assessment_id = %s
         order by created_at desc
         limit 1
        """, (AID,))
    ctx = cur.fetchone()
    if ctx:
        cid, conf, rev, schema, builder, phash, sdig, nbytes, pj = ctx
        print(f"  context_id      = {cid}")
        print(f"  confirmation_id = {conf}  revision {rev}")
        print(f"  schema/builder  = {schema} / {builder}")
        print(f"  packet_hash     = {phash}")
        print(f"  snapshot_digest = {sdig}")
        print(f"  packet_json     = {nbytes} bytes")
        print(f"  top-level keys  = {sorted(pj.keys())}")
        print(f"\n  carries {REQUEST_FIELD!r}?  {REQUEST_FIELD in pj}")
        print(f"  carries {EXISTING_FIELD!r}? {EXISTING_FIELD in pj}")
        sd = pj.get("source_data")
        if isinstance(sd, dict):
            print(f"  source_data keys = {sorted(sd.keys())}")

    # ---------------------------------------------------------------- 2b
    hr("2b. WHAT THE MODEL WAS TOLD (reconstructed from the same functions)")
    print("  six fixed objectives (never proposed, always present):")
    for oid in OBJECTIVE_IDS:
        print(f"    {oid}")
    print(f"\n  {REQUEST_FIELD!r} sent with pass 4 (approved=1, pending=0):")
    print("   ", json.dumps(plan(1, pending=0), sort_keys=True))

    cur.execute(
        """
        select proposal_id, review_state, research_objective, created_at
          from public.m2_bdj_objective_proposals
         where assessment_id = %s order by created_at
        """, (AID,))
    rows = [{"proposal_id": str(r[0]), "review_state": r[1],
             "research_objective": r[2], "created_at": r[3]} for r in cur.fetchall()]

    # Pass 4 was dispatched at 23:44:05.6; only the approved row existed then.
    at_pass4 = [r for r in rows if r["created_at"].isoformat() < "2026-11-29T23:44:05.6"]
    print(f"\n  {EXISTING_FIELD!r} sent with pass 4 (rows current at dispatch):")
    print("   ", json.dumps(brief(at_pass4), indent=2))
    print("\n  ... and the full current list, as the next pass would see it:")
    print("   ", json.dumps(brief(rows), indent=2))

    # ---------------------------------------------------------------- 3
    hr("3. SIDE BY SIDE")
    if len(rows) >= 2:
        a, b = rows[0], rows[1]
        print(f"  APPROVED {a['proposal_id']}")
        print(f"    {a['research_objective']}")
        print(f"  CANDIDATE {b['proposal_id']}")
        print(f"    {b['research_objective']}")
        ta, tb = a["research_objective"], b["research_objective"]
        i = 0
        while i < min(len(ta), len(tb)) and ta[i] == tb[i]:
            i += 1
        print(f"\n  first difference at character {i} of {len(ta)}/{len(tb)}")
        print(f"    approved tail : ...{ta[max(0, i-40):]!r}")
        print(f"    candidate tail: ...{tb[max(0, i-40):]!r}")
        print(f"\n  identical before that point: {ta[:i] == tb[:i]}")
        print(f"  signature(approved)  = {signature(ta)!r}")
        print(f"  signature(candidate) = {signature(tb)!r}")
        print(f"  signatures equal     = {signature(ta) == signature(tb)}")
        print(f"  find(candidate, [approved]) = "
              f"{json.dumps(find([{'research_objective': tb}], [a]))}")

        cur.execute(
            """
            select proposal_id, problem_type, source_refs, problem, reason
              from public.m2_bdj_objective_proposals
             where assessment_id = %s order by created_at
            """, (AID,))
        det = cur.fetchall()
        print("\n  construct / coverage evidence:")
        for pid, ptype, refs, problem, reason in det:
            keys = [r.get("item_key") for r in (refs or [])]
            vers = [r.get("item_version_id") for r in (refs or [])]
            ansv = [r.get("answer_revision_id") for r in (refs or [])]
            print(f"    {str(pid)[:8]}  problem_type={ptype}")
            print(f"              items={keys} versions={vers} answers={ansv}")
            print(f"              problem={(problem or '')[:100]}")
        if len(det) == 2:
            same_refs = json.dumps(det[0][2], sort_keys=True) == json.dumps(det[1][2], sort_keys=True)
            print(f"\n  identical source_refs = {same_refs}")
            print(f"  identical problem_type = {det[0][1] == det[1][1]}")

    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
