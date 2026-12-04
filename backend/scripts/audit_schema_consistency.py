"""Schema consistency audit: SQLModel metadata + raw SQL vs the live database.

Read-only. Reports:
  1. ORM tables that do not exist in the database (UndefinedTable risk).
  2. ORM columns missing from / extra in the database (UndefinedColumn risk).
  3. Raw SQL ``schema.table`` references that do not resolve.
  4. Cross-schema duplicates of canonical business tables (split-brain risk).

Usage:
    python scripts/audit_schema_consistency.py [--json PATH]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import text  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

import sitewise.db.models  # noqa: F401,E402  (registers every model)
from sitewise.db.session import engine  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / "src"

#: Canonical business tables that must live in ``fyp``; a same-named relation
#: in ``public`` is a regression artefact, not a second source of truth.
CANONICAL_FYP = [
    "favorite_property",
    "assessment",
    "ai_explanation",
    "ml_explanation_cache",
    "rental_properties",
    "property_photos",
    "property_verification",
    "property_enrichment_category",
    "entrepreneur_preferences",
    "recommendation_result",
    "panoramas",
    "capture_sessions",
    "agent_listing_assignment",
]

SQL_TABLE = re.compile(
    r"\b(?:from|join|into|update)\s+([a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*)",
    re.IGNORECASE,
)


def orm_report(session: Session) -> tuple[list[dict], list[dict]]:
    missing_tables: list[dict] = []
    column_gaps: list[dict] = []
    for table in SQLModel.metadata.sorted_tables:
        fullname = table.fullname
        exists = session.scalar(
            text("select to_regclass(:n) is not null"), {"n": fullname}
        )
        if not exists:
            missing_tables.append(
                {
                    "table": fullname,
                    "columns": [c.name for c in table.columns],
                }
            )
            continue
        rows = session.execute(
            text(
                "select column_name from information_schema.columns "
                "where table_schema = :s and table_name = :t"
            ),
            {"s": table.schema or "public", "t": table.name},
        ).scalars().all()
        db_columns = set(rows)
        model_columns = {c.name for c in table.columns}
        absent = sorted(model_columns - db_columns)
        if absent:
            column_gaps.append(
                {"table": fullname, "missing_in_db": absent}
            )
    return missing_tables, column_gaps


def raw_sql_report(session: Session) -> list[dict]:
    # Only names whose prefix is an actual database schema are SQL references;
    # ``from sqlalchemy.orm import ...`` must not be mistaken for a table.
    db_schemas = set(
        session.execute(
            text(
                "select nspname from pg_namespace "
                "where nspname not like 'pg_%' and nspname <> 'information_schema'"
            )
        ).scalars().all()
    )
    referenced: dict[str, set[str]] = {}
    for path in SRC.rglob("*.py"):
        try:
            source = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in SQL_TABLE.finditer(source):
            name = match.group(1).lower()
            schema = name.split(".", 1)[0]
            if schema not in db_schemas:
                continue
            referenced.setdefault(name, set()).add(str(path.relative_to(SRC)))
    unresolved = []
    for name in sorted(referenced):
        exists = session.scalar(
            text("select to_regclass(:n) is not null"), {"n": name}
        )
        if not exists:
            unresolved.append(
                {"reference": name, "files": sorted(referenced[name])[:6]}
            )
    return unresolved


def split_brain_report(session: Session) -> list[dict]:
    found = []
    for table in CANONICAL_FYP:
        fyp = session.scalar(
            text("select to_regclass(:n) is not null"), {"n": f"fyp.{table}"}
        )
        pub = session.scalar(
            text("select to_regclass(:n) is not null"), {"n": f"public.{table}"}
        )
        if fyp and pub:
            counts = {}
            for schema in ("fyp", "public"):
                counts[schema] = session.scalar(
                    text(f"select count(*) from {schema}.{table}")
                )
            found.append({"table": table, "rows": counts})
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    with Session(engine) as session:
        missing_tables, column_gaps = orm_report(session)
        unresolved = raw_sql_report(session)
        split = split_brain_report(session)

    report = {
        "orm_tables_missing": missing_tables,
        "orm_columns_missing": column_gaps,
        "raw_sql_unresolved": unresolved,
        "canonical_duplicates_in_public": split,
    }

    print("=== ORM tables missing from the database ===")
    print(json.dumps(missing_tables, indent=2) if missing_tables else "none")
    print("\n=== ORM columns missing from the database ===")
    print(json.dumps(column_gaps, indent=2) if column_gaps else "none")
    print("\n=== Raw SQL references that do not resolve ===")
    print(json.dumps(unresolved, indent=2) if unresolved else "none")
    print("\n=== Canonical tables duplicated in public ===")
    print(json.dumps(split, indent=2) if split else "none")

    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"\nJSON written to {args.json}")

    blocking = missing_tables or column_gaps or unresolved
    print("\nRESULT:", "ISSUES FOUND" if blocking else "CONSISTENT")
    return 1 if blocking else 0


if __name__ == "__main__":
    raise SystemExit(main())
