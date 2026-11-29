"""What does 'maximum' look like? The assessments that already hold 3 approvals.

Read-only.
"""
from __future__ import annotations

import sys

import psycopg2

DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"

IDS = [
    "9d64a7c2-f7b0-4101-b7f7-5328c1bcc937",
    "c672c169-e27f-4365-8efd-330828e9831e",
    "0841e91d-2d45-4131-8620-75304dc0280b",
]


def main() -> int:
    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()

    for aid in IDS:
        cur.execute(
            """
            select confirmation_revision, review_state,
                   left(research_objective, 95) objective,
                   (source_refs -> 0 ->> 'item_key') item,
                   created_at
              from public.m2_bdj_objective_proposals
             where assessment_id = %s
             order by created_at
            """,
            (aid,),
        )
        rows = cur.fetchall()
        print(f"\n=== assessment {aid}  ({len(rows)} proposals) ===")
        for rev, state, obj, item, created in rows:
            print(f"  rev {rev}  {state:<10} {item or '-':<9} {obj}")
            print(f"      {created}")

        if rows:
            items = [r[3] for r in rows]
            texts = [r[2] for r in rows]
            print(f"  distinct items    : {sorted(set(items))}")
            print(f"  distinct objectives: {len(set(texts))} of {len(texts)}")

    print("\n=== ledger attempts across those assessments ===")
    cur.execute(
        """
        select r.assessment_id, count(*) attempts,
               count(distinct a.run_id) runs
          from project1_ai.attempts a
          join project1_ai.runs r on r.id = a.run_id
         where a.stage = 'BDJ'
           and a.prompt_version like 'BDJ-OBJECTIVE-%%'
         group by 1
         order by 2 desc
         limit 12
        """
    )
    for aid, att, runs in cur.fetchall():
        print(f"  {aid}  attempts={att:<3} runs={runs}")

    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
