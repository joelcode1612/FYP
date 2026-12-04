"""Reconcile regression-era rows from ``public`` into the canonical ``fyp`` tables.

Context: a merge regression pinned four ORM models to ``public``. Because
``assessment`` and ``ml_explanation_cache`` also existed in ``public``, the
application wrote REAL user rows there after the canonical ``SET SCHEMA`` move.
Those rows must be preserved, not dropped.

Guarantees:
  * INSERT-only. No UPDATE, no DELETE, no TRUNCATE.
  * Idempotent: re-running inserts nothing new.
  * Rows whose natural key already exists in ``fyp`` are skipped and reported
    (the canonical row wins; duplicates are empty shells in the observed data).
  * ``--dry-run`` is the default. ``--apply`` is required to write.

Usage:
    python scripts/reconcile_assessment_schema.py            # dry run
    python scripts/reconcile_assessment_schema.py --apply
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import text  # noqa: E402

from sitewise.db.session import engine  # noqa: E402

ASSESSMENT_COLUMNS = [
    "assessment_id", "user_id", "property_id", "status",
    "property_selected_at", "requirements_saved_at", "evidence_reviewed_at",
    "explanation_reviewed_at", "report_generated_at", "requirements",
    "created_at", "updated_at",
]

CACHE_COLUMNS = [
    "cache_key", "property_id", "model_name", "model_version",
    "artifact_sha256", "background_sha256", "method", "status", "payload",
    "reason", "attempt_count", "claimed_at", "created_at", "updated_at",
]


def _plan(conn, table: str, columns: list[str], key: str) -> dict:
    """Rows present in public but not resolvable in fyp."""
    present = set(
        conn.execute(text(f"SELECT {key} FROM fyp.{table}")).scalars().all()
    )
    rows = conn.execute(
        text(f"SELECT {', '.join(columns)} FROM public.{table}")
    ).mappings().all()
    insertable = [dict(r) for r in rows if r[key] not in present]
    return {
        "public_total": len(rows),
        "fyp_total": len(present),
        "insertable": insertable,
    }


def _unique_conflicts(conn, table: str, rows: list[dict]) -> list[str]:
    """Rows whose (user_id, property_id) already exists in fyp."""
    if table != "assessment":
        return []
    conflicts = []
    for row in rows:
        hit = conn.execute(
            text(
                "SELECT 1 FROM fyp.assessment "
                "WHERE user_id=:u AND property_id=:p"
            ),
            {"u": row["user_id"], "p": row["property_id"]},
        ).first()
        if hit:
            conflicts.append(f"{row['user_id']}/{row['property_id']}")
    return conflicts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"mode: {mode}\n")

    with engine.begin() as conn:
        plans = {
            "assessment": _plan(conn, "assessment", ASSESSMENT_COLUMNS, "assessment_id"),
            "ml_explanation_cache": _plan(
                conn, "ml_explanation_cache", CACHE_COLUMNS, "cache_key"
            ),
        }

        for table, plan in plans.items():
            conflicts = _unique_conflicts(conn, table, plan["insertable"])
            skipped = [r for r in plan["insertable"]
                       if table == "assessment"
                       and f"{r['user_id']}/{r['property_id']}" in conflicts]
            to_insert = [r for r in plan["insertable"] if r not in skipped]
            print(f"{table}: public={plan['public_total']} fyp={plan['fyp_total']} "
                  f"insertable={len(to_insert)} skipped_unique_conflict={len(skipped)}")
            for row in to_insert:
                key = row.get("assessment_id") or row.get("cache_key")
                print(f"   + {key}  ({row.get('property_id')})")
            if not args.apply or not to_insert:
                continue
            columns = list(to_insert[0].keys())
            stmt = text(
                f"INSERT INTO fyp.{table} ({', '.join(columns)}) "
                f"VALUES ({', '.join(':' + c for c in columns)}) "
                "ON CONFLICT DO NOTHING"
            )
            for row in to_insert:
                conn.execute(stmt, row)
            print(f"   inserted: {len(to_insert)}")

        if not args.apply:
            conn.rollback()
            print("\nDRY RUN: nothing written. Re-run with --apply to insert.")
            return 0

    print("\nAPPLIED. Verifying counts...")
    with engine.connect() as conn:
        for table in plans:
            n = conn.execute(text(f"SELECT count(*) FROM fyp.{table}")).scalar()
            p = conn.execute(text(f"SELECT count(*) FROM public.{table}")).scalar()
            print(f"  fyp.{table}={n}  public.{table}={p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
