"""Why does the second BDJ objective pass not happen? Corrected probe.

Read-only. Superuser is used for inspection only (RLS bypass).
"""
from __future__ import annotations

import sys

import psycopg2

DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"
TARGET = "0e1d23c9-7b6a-4fc0-83d8-82f0ac4fdefc"


def show(cur, title, sql, params=None, limit_rows=40):
    print(f"\n=== {title} ===")
    try:
        cur.execute(sql, params or {})
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        if not rows:
            print("  (no rows)")
            return []
        print("  " + " | ".join(cols))
        for r in rows[:limit_rows]:
            print("  " + " | ".join("" if v is None else str(v) for v in r))
        if len(rows) > limit_rows:
            print(f"  ... {len(rows) - limit_rows} more")
        return [dict(zip(cols, r)) for r in rows]
    except Exception as exc:  # noqa: BLE001
        print(f"  QUERY FAILED: {type(exc).__name__}: {str(exc).splitlines()[0]}")
        return []


def main() -> int:
    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()

    show(cur, "confirmations of the target assessment",
         """
         select confirmation_id, assessment_revision, created_at
           from public.m2_business_contexts
          where assessment_id = %(a)s
          order by created_at desc
         """, {"a": TARGET})

    show(cur, "its proposals",
         """
         select proposal_id, confirmation_revision, confirmation_id, review_state,
                recommendation_status, validation_status, execution_mode,
                prompt_version, run_id, attempt_no, attempt_stage,
                left(research_objective, 60) objective, created_at
           from public.m2_bdj_objective_proposals
          where assessment_id = %(a)s
          order by created_at
         """, {"a": TARGET})

    show(cur, "its decisions",
         """
         select decision, proposal_id, decided_at
           from public.m2_bdj_objective_decisions
          where proposal_id in (select proposal_id
                                  from public.m2_bdj_objective_proposals
                                 where assessment_id = %(a)s)
          order by decided_at
         """, {"a": TARGET})

    show(cur, "ledger runs for this assessment",
         """
         select id, assessment_revision, left(coalesce(source_fingerprint,''),12) fp,
                created_at
           from project1_ai.runs
          where assessment_id = %(a)s
          order by created_at
         """, {"a": TARGET})

    show(cur, "ledger BDJ-OBJECTIVE attempts",
         """
         select a.run_id, a.attempt_no, a.attempt_slot, a.prompt_version,
                a.reserved_at,
                (select count(*) from project1_ai.attempt_receipts r
                  where r.run_id = a.run_id and r.attempt_no = a.attempt_no) receipt
           from project1_ai.attempts a
           join project1_ai.runs r on r.id = a.run_id
          where r.assessment_id = %(a)s
            and a.stage = 'BDJ'
            and a.prompt_version like 'BDJ-OBJECTIVE-%%'
          order by a.reserved_at
         """, {"a": TARGET})

    show(cur, "receipts",
         """
         select r.assessment_revision, ar.attempt_no, ar.outcome,
                ar.provider_response_status, ar.created_at
           from project1_ai.attempt_receipts ar
           join project1_ai.runs r on r.id = ar.run_id
          where r.assessment_id = %(a)s
          order by ar.created_at
         """, {"a": TARGET})

    show(cur, "consent grants for this assessment",
         """
         select purpose, scope, assessment_revision, revoked_at, expires_at,
                granted_at, left(coalesce(objective_id,''), 20) objective_id
           from public.m2_qg_consent_grants
          where assessment_id = %(a)s
          order by granted_at desc
         """, {"a": TARGET})

    show(cur, "admissions",
         """
         select proposal_id, confirmation_revision, decision, objective_id,
                policy_disposition, created_at
           from public.m2_bdj_objective_admissions
          where assessment_id = %(a)s
          order by created_at
         """, {"a": TARGET})

    cur.close()
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
