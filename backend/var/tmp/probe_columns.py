"""Column inventory for the tables that decide a second objective pass."""
from __future__ import annotations

import psycopg2

DSN = "postgresql://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/project1_pg18_migrated_tests"

TABLES = [
    "public.m2_bdj_objective_proposals",
    "public.m2_bdj_objective_decisions",
    "public.m2_bdj_objective_admissions",
    "public.m2_qg_consent_grants",
    "project1_ai.attempts",
    "project1_ai.runs",
    "project1_ai.attempt_receipts",
]


def main() -> None:
    conn = psycopg2.connect(DSN, connect_timeout=8)
    conn.autocommit = True
    cur = conn.cursor()
    for t in TABLES:
        schema, name = t.split(".")
        print(f"\n=== {t} ===")
        try:
            cur.execute(
                """
                select column_name, data_type
                  from information_schema.columns
                 where table_schema = %s and table_name = %s
                 order by ordinal_position
                """,
                (schema, name),
            )
            rows = cur.fetchall()
            if not rows:
                print("  (table not found)")
                continue
            for col, typ in rows:
                print(f"  {col:<34} {typ}")
        except Exception as exc:  # noqa: BLE001
            print(f"  FAILED: {type(exc).__name__}: {str(exc).splitlines()[0]}")
    cur.close()
    conn.close()


if __name__ == "__main__":
    main()
