#!/usr/bin/env python3
"""
Import the recovered LandScan 2024 1-km feature into the existing SiteWise
PostgreSQL tables.

Default mode is READ-ONLY (preflight + dry run).
Pass --apply to write data.

Expected source folder:
    backend/landscan_recovery_20261111/

Existing destinations only:
    sitewise_analytics.subject_features
        other_features.landscan_recovery_2026 (JSONB namespace)

    fyp_features.property_population_spatial
        ambient_population_1km
        landscan_source_year

No CREATE TABLE, ALTER TABLE, DROP TABLE, or DELETE statements are used.

Important:
- subject_id is always treated as TEXT.
- P/U class is taken from the existing subject_features table.
- P maps to FNB_POSITIVE.
- U maps to SITEWISE_U_PROPERTY.
- Missing LandScan observations remain NULL, never zero-filled.
- The P-only CSV is used as an independent cross-check.
- Existing JSONB namespaces are preserved.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from sqlalchemy import create_engine, text
except ImportError as exc:
    raise SystemExit(
        "SQLAlchemy is missing. Run this script with the SiteWise backend "
        "Python environment."
    ) from exc


EXPECTED_DATABASE_DEFAULT = "Final_Location_Analysis"
EXPECTED_P_COUNT = 894
EXPECTED_U_COUNT = 955
EXPECTED_TOTAL = EXPECTED_P_COUNT + EXPECTED_U_COUNT

FULL_CSV_NAME = "SiteWise_PU_47_Features_LandScan_Updated.csv"
POSITIVE_CSV_NAME = "SiteWise_P_LandScan_1000m_Recovered.csv"
AUDIT_JSON_NAME = "LandScan_Recovery_Audit.json"
RECOVERY_SCRIPT_NAME = "recover_landscan_1000m.py"

JSON_NAMESPACE = "landscan_recovery_2026"
SOURCE_YEAR_DEFAULT = 2024

SUBJECT_TABLE = "sitewise_analytics.subject_features"
SPATIAL_TABLE = "fyp_features.property_population_spatial"

SUBJECT_ID_ALIASES = (
    "subject_id",
    "research_subject_id",
    "subjectid",
)

LANDSCAN_VALUE_ALIASES = (
    "landscan_ambient_pop_1000m",
    "landscan_ambient_population_1000m",
    "landscan_ambient_pop_1km",
    "landscan_ambient_population_1km",
    "landscan_pop_1000m",
    "landscan_population_1000m",
    "landscan_1000m",
    "ambient_population_1km",
)


def normalize_name(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value)
    return value.strip("_")


def load_dotenv_file(path: Path) -> None:
    """Load simple KEY=VALUE lines without overriding existing environment."""
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()

        if not key:
            continue

        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]

        os.environ.setdefault(key, value)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required CSV not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header row: {path}")

        headers = [str(name).strip() for name in reader.fieldnames]
        rows: list[dict[str, str]] = []

        for line_number, row in enumerate(reader, start=2):
            cleaned = {
                str(key).strip(): ("" if value is None else str(value).strip())
                for key, value in row.items()
                if key is not None
            }
            if not any(cleaned.values()):
                continue
            cleaned["__source_line__"] = str(line_number)
            rows.append(cleaned)

    return rows, headers


def find_column(headers: list[str], aliases: tuple[str, ...], label: str) -> str:
    normalized = {normalize_name(header): header for header in headers}

    for alias in aliases:
        key = normalize_name(alias)
        if key in normalized:
            return normalized[key]

    raise ValueError(
        f"Could not identify the {label} column. "
        f"Tried: {', '.join(aliases)}. "
        f"Available columns: {', '.join(headers)}"
    )


def parse_optional_float(raw_value: Any, *, field_name: str, source_line: str = "?") -> float | None:
    if raw_value is None:
        return None

    raw = str(raw_value).strip()
    if raw.lower() in {"", "na", "n/a", "nan", "none", "null", "nodata", "no data"}:
        return None

    raw = raw.replace(",", "")
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(
            f"Invalid numeric value for {field_name} at CSV line {source_line}: {raw!r}"
        ) from exc

    if not math.isfinite(value):
        return None

    if value < 0:
        raise ValueError(
            f"Negative LandScan population at CSV line {source_line}: {value}"
        )

    return value


def json_scalar(column_name: str, raw_value: Any) -> Any:
    """Convert LandScan CSV cells to JSON-safe values without changing text flags."""
    if raw_value is None:
        return None

    raw = str(raw_value).strip()
    if raw.lower() in {"", "na", "n/a", "nan", "none", "null", "nodata", "no data"}:
        return None

    normalized = normalize_name(column_name)

    if raw.lower() in {"true", "false"}:
        return raw.lower() == "true"

    numeric_hints = (
        "pop", "population", "count", "coverage", "pct", "percent",
        "year", "pixel", "cell", "area", "distance", "radius",
        "buffer", "density", "value", "sum",
    )
    if any(hint in normalized for hint in numeric_hints):
        candidate = raw.replace(",", "")
        try:
            number = float(candidate)
            if math.isfinite(number):
                if number.is_integer():
                    return int(number)
                return number
        except ValueError:
            pass

    return raw


def load_audit_metadata(audit_path: Path) -> tuple[str, dict[str, Any]]:
    if not audit_path.is_file():
        raise FileNotFoundError(f"Required audit JSON not found: {audit_path}")

    digest = sha256_file(audit_path)
    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Audit JSON is invalid: {audit_path}") from exc

    if not isinstance(audit, dict):
        raise ValueError("LandScan audit JSON must contain a JSON object.")

    # Keep only a small, safe audit summary in the import report.
    summary = {
        "top_level_keys": sorted(str(key) for key in audit.keys())[:100],
        "sha256": digest,
        "file_name": audit_path.name,
    }
    return digest, summary


def load_source_records(input_dir: Path) -> dict[str, Any]:
    full_path = input_dir / FULL_CSV_NAME
    positive_path = input_dir / POSITIVE_CSV_NAME
    audit_path = input_dir / AUDIT_JSON_NAME
    recovery_script_path = input_dir / RECOVERY_SCRIPT_NAME

    full_rows, full_headers = read_csv(full_path)
    positive_rows, positive_headers = read_csv(positive_path)
    audit_sha, audit_summary = load_audit_metadata(audit_path)

    if not recovery_script_path.is_file():
        raise FileNotFoundError(
            f"Expected recovery script not found: {recovery_script_path}"
        )

    full_id_col = find_column(full_headers, SUBJECT_ID_ALIASES, "subject ID")
    full_value_col = find_column(
        full_headers, LANDSCAN_VALUE_ALIASES, "1-km LandScan population"
    )

    positive_id_col = find_column(
        positive_headers, SUBJECT_ID_ALIASES, "positive CSV subject ID"
    )
    positive_value_col = find_column(
        positive_headers, LANDSCAN_VALUE_ALIASES, "positive CSV 1-km LandScan population"
    )

    if len(full_rows) != EXPECTED_TOTAL:
        raise ValueError(
            f"Expected {EXPECTED_TOTAL:,} rows in {FULL_CSV_NAME}; "
            f"found {len(full_rows):,}."
        )

    if len(positive_rows) != EXPECTED_P_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_P_COUNT:,} rows in {POSITIVE_CSV_NAME}; "
            f"found {len(positive_rows):,}."
        )

    full_by_id: dict[str, dict[str, Any]] = {}
    for row in full_rows:
        subject_id = row.get(full_id_col, "").strip()
        if not subject_id:
            raise ValueError(
                f"Blank subject_id in {FULL_CSV_NAME}, "
                f"CSV line {row.get('__source_line__', '?')}."
            )
        if subject_id in full_by_id:
            raise ValueError(f"Duplicate subject_id in full CSV: {subject_id}")

        value = parse_optional_float(
            row.get(full_value_col),
            field_name=full_value_col,
            source_line=row.get("__source_line__", "?"),
        )

        # Preserve every source column containing "landscan" in its name.
        source_landscan_fields: dict[str, Any] = {}
        for header in full_headers:
            if "landscan" in normalize_name(header):
                source_landscan_fields[normalize_name(header)] = json_scalar(
                    header, row.get(header)
                )

        # Canonical key is always present, including JSON null for NoData.
        source_landscan_fields["landscan_ambient_pop_1000m"] = value

        # The previous SiteWise LandScan import documented these source-rights
        # flags. Retain them if present; otherwise apply the documented source
        # restriction so the recovered feature is not accidentally treated as
        # training-approved.
        source_landscan_fields.setdefault(
            "landscan_licence_status",
            "LICENCE_UNDOCUMENTED_IN_LOCAL_COPY",
        )
        source_landscan_fields.setdefault(
            "landscan_ml_training_eligible",
            "NO_PENDING_LICENCE",
        )
        source_landscan_fields.setdefault(
            "landscan_source_year",
            SOURCE_YEAR_DEFAULT,
        )

        payload = {
            **source_landscan_fields,
            "landscan_import_source_file": FULL_CSV_NAME,
            "landscan_recovery_script": RECOVERY_SCRIPT_NAME,
            "landscan_recovery_audit_file": AUDIT_JSON_NAME,
            "landscan_recovery_audit_sha256": audit_sha,
            "landscan_imported_at_utc": datetime.now(timezone.utc).isoformat(),
        }

        full_by_id[subject_id] = {
            "subject_id": subject_id,
            "landscan_value": value,
            "payload": payload,
            "source_line": row.get("__source_line__", "?"),
        }

    if len(full_by_id) != EXPECTED_TOTAL:
        raise ValueError("Full CSV subject_id uniqueness validation failed.")

    positive_by_id: dict[str, float | None] = {}
    for row in positive_rows:
        subject_id = row.get(positive_id_col, "").strip()
        if not subject_id:
            raise ValueError(
                f"Blank subject_id in {POSITIVE_CSV_NAME}, "
                f"CSV line {row.get('__source_line__', '?')}."
            )
        if subject_id in positive_by_id:
            raise ValueError(f"Duplicate positive subject_id: {subject_id}")

        positive_by_id[subject_id] = parse_optional_float(
            row.get(positive_value_col),
            field_name=positive_value_col,
            source_line=row.get("__source_line__", "?"),
        )

    if len(positive_by_id) != EXPECTED_P_COUNT:
        raise ValueError("Positive CSV subject_id uniqueness validation failed.")

    return {
        "records": full_by_id,
        "positive_records": positive_by_id,
        "full_csv_sha256": sha256_file(full_path),
        "positive_csv_sha256": sha256_file(positive_path),
        "audit_summary": audit_summary,
        "audit_sha256": audit_sha,
        "recovery_script_sha256": sha256_file(recovery_script_path),
        "full_value_column": full_value_col,
        "positive_value_column": positive_value_col,
        "full_id_column": full_id_col,
        "positive_id_column": positive_id_col,
    }


def verify_positive_crosscheck(
    records: dict[str, dict[str, Any]],
    positive_records: dict[str, float | None],
    class_by_id: dict[str, str],
) -> None:
    p_ids_in_database = {
        subject_id for subject_id, sample_class in class_by_id.items()
        if sample_class == "P"
    }

    if set(positive_records) != p_ids_in_database:
        missing_from_positive = sorted(p_ids_in_database - set(positive_records))[:10]
        unexpected_in_positive = sorted(set(positive_records) - p_ids_in_database)[:10]
        raise ValueError(
            "The 894-row positive CSV does not match the database P subject IDs. "
            f"Missing examples: {missing_from_positive}; "
            f"unexpected examples: {unexpected_in_positive}."
        )

    for subject_id, positive_value in positive_records.items():
        full_value = records[subject_id]["landscan_value"]
        if full_value is None and positive_value is None:
            continue
        if full_value is None or positive_value is None:
            raise ValueError(
                f"LandScan null/value mismatch between the two CSVs for {subject_id}: "
                f"full={full_value}, positive={positive_value}."
            )
        if not math.isclose(full_value, positive_value, rel_tol=1e-10, abs_tol=1e-8):
            raise ValueError(
                f"LandScan value mismatch between the two CSVs for {subject_id}: "
                f"full={full_value}, positive={positive_value}."
            )


def get_table_columns(conn, schema: str, table: str) -> dict[str, dict[str, str]]:
    rows = conn.execute(
        text(
            """
            SELECT column_name, data_type, udt_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = :schema
              AND table_name = :table
            ORDER BY ordinal_position
            """
        ),
        {"schema": schema, "table": table},
    ).mappings()

    return {
        row["column_name"]: {
            "data_type": row["data_type"],
            "udt_name": row["udt_name"],
            "is_nullable": row["is_nullable"],
        }
        for row in rows
    }


def get_primary_key_columns(conn, qualified_table: str) -> list[str]:
    rows = conn.execute(
        text(
            """
            SELECT a.attname
            FROM pg_constraint c
            JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
              ON TRUE
            JOIN pg_attribute a
              ON a.attrelid = c.conrelid
             AND a.attnum = k.attnum
            WHERE c.conrelid = to_regclass(:qualified_table)
              AND c.contype = 'p'
            ORDER BY k.ord
            """
        ),
        {"qualified_table": qualified_table},
    ).scalars().all()

    return list(rows)


def database_preflight(conn, expected_database: str) -> dict[str, Any]:
    db = conn.execute(
        text(
            """
            SELECT current_database() AS database_name,
                   current_user AS database_user,
                   inet_server_addr()::text AS server_address,
                   inet_server_port() AS server_port
            """
        )
    ).mappings().one()

    if db["database_name"] != expected_database:
        raise RuntimeError(
            f"Connected to database {db['database_name']!r}, but this importer "
            f"is configured for {expected_database!r}. No changes were made."
        )

    subject_exists = conn.execute(
        text("SELECT to_regclass(:name) IS NOT NULL"),
        {"name": SUBJECT_TABLE},
    ).scalar_one()

    spatial_exists = conn.execute(
        text("SELECT to_regclass(:name) IS NOT NULL"),
        {"name": SPATIAL_TABLE},
    ).scalar_one()

    if not subject_exists:
        raise RuntimeError(f"Required existing table is missing: {SUBJECT_TABLE}")
    if not spatial_exists:
        raise RuntimeError(f"Required existing table is missing: {SPATIAL_TABLE}")

    subject_columns = get_table_columns(conn, "sitewise_analytics", "subject_features")
    spatial_columns = get_table_columns(
        conn, "fyp_features", "property_population_spatial"
    )

    required_subject = {"subject_id", "sample_class", "other_features"}
    required_spatial = {
        "source_record_type",
        "source_record_id",
        "ambient_population_1km",
        "landscan_source_year",
    }

    missing_subject = required_subject - set(subject_columns)
    missing_spatial = required_spatial - set(spatial_columns)

    if missing_subject:
        raise RuntimeError(
            f"{SUBJECT_TABLE} is missing required columns: {sorted(missing_subject)}"
        )
    if missing_spatial:
        raise RuntimeError(
            f"{SPATIAL_TABLE} is missing required columns: {sorted(missing_spatial)}"
        )

    if subject_columns["other_features"]["udt_name"] != "jsonb":
        raise RuntimeError(
            f"{SUBJECT_TABLE}.other_features is not JSONB; refusing to write."
        )

    spatial_pk = get_primary_key_columns(conn, SPATIAL_TABLE)
    if spatial_pk != ["source_record_type", "source_record_id"]:
        raise RuntimeError(
            f"{SPATIAL_TABLE} primary key is {spatial_pk}, expected "
            "['source_record_type', 'source_record_id']; refusing to upsert."
        )

    class_rows = conn.execute(
        text(
            f"""
            SELECT subject_id, upper(trim(sample_class::text)) AS sample_class
            FROM {SUBJECT_TABLE}
            """
        )
    ).mappings().all()

    class_by_id: dict[str, str] = {}
    for row in class_rows:
        subject_id = str(row["subject_id"]).strip()
        sample_class = str(row["sample_class"]).strip().upper()
        if sample_class not in {"P", "U"}:
            raise RuntimeError(
                f"Unexpected sample_class {sample_class!r} for {subject_id}."
            )
        if subject_id in class_by_id:
            raise RuntimeError(f"Duplicate subject_id in {SUBJECT_TABLE}: {subject_id}")
        class_by_id[subject_id] = sample_class

    p_count = sum(1 for value in class_by_id.values() if value == "P")
    u_count = sum(1 for value in class_by_id.values() if value == "U")

    if p_count != EXPECTED_P_COUNT or u_count != EXPECTED_U_COUNT:
        raise RuntimeError(
            f"Database P/U counts are P={p_count}, U={u_count}; expected "
            f"P={EXPECTED_P_COUNT}, U={EXPECTED_U_COUNT}. No changes were made."
        )

    bad_namespace_rows = conn.execute(
        text(
            f"""
            SELECT COUNT(*)
            FROM {SUBJECT_TABLE}
            WHERE other_features ? :namespace
              AND jsonb_typeof(other_features -> :namespace) <> 'object'
            """
        ),
        {"namespace": JSON_NAMESPACE},
    ).scalar_one()

    if bad_namespace_rows:
        raise RuntimeError(
            f"{bad_namespace_rows} existing {SUBJECT_TABLE} rows contain a "
            f"non-object {JSON_NAMESPACE!r} JSON value. No changes were made."
        )

    return {
        "database_name": db["database_name"],
        "database_user": db["database_user"],
        "server_address": db["server_address"],
        "server_port": db["server_port"],
        "subject_rows": len(class_by_id),
        "p_count": p_count,
        "u_count": u_count,
        "class_by_id": class_by_id,
        "subject_columns": subject_columns,
        "spatial_columns": spatial_columns,
    }


def build_import_batches(
    records: dict[str, dict[str, Any]],
    class_by_id: dict[str, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    source_ids = set(records)
    database_ids = set(class_by_id)

    missing_in_database = sorted(source_ids - database_ids)
    missing_in_csv = sorted(database_ids - source_ids)

    if missing_in_database or missing_in_csv:
        raise RuntimeError(
            "The 1,849 CSV subject IDs do not exactly match the existing "
            f"{SUBJECT_TABLE} IDs. Missing in DB: {missing_in_database[:10]}; "
            f"missing in CSV: {missing_in_csv[:10]}."
        )

    json_batch: list[dict[str, Any]] = []
    spatial_batch: list[dict[str, Any]] = []

    for subject_id, record in records.items():
        sample_class = class_by_id[subject_id]
        source_record_type = (
            "FNB_POSITIVE" if sample_class == "P" else "SITEWISE_U_PROPERTY"
        )

        json_batch.append(
            {
                "subject_id": subject_id,
                "payload": json.dumps(
                    record["payload"],
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                ),
            }
        )

        spatial_batch.append(
            {
                "source_record_type": source_record_type,
                "source_record_id": subject_id,
                "ambient_population_1km": record["landscan_value"],
                "landscan_source_year": SOURCE_YEAR_DEFAULT,
            }
        )

    return json_batch, spatial_batch


def find_existing_value_conflicts(
    conn,
    records: dict[str, dict[str, Any]],
    class_by_id: dict[str, str],
) -> list[str]:
    """
    Detect values that would be replaced by the recovered dataset.

    Filling an existing NULL with a measured value is allowed.
    Replacing an existing measured value with NULL, or replacing it with a
    different number, requires the explicit --replace-conflicting-values flag.
    """
    rows = conn.execute(
        text(
            f"""
            SELECT source_record_type, source_record_id,
                   ambient_population_1km, landscan_source_year
            FROM {SPATIAL_TABLE}
            WHERE source_record_type IN ('FNB_POSITIVE', 'SITEWISE_U_PROPERTY')
            """
        )
    ).mappings().all()

    existing = {
        (row["source_record_type"], row["source_record_id"]): row
        for row in rows
    }

    conflicts: list[str] = []

    for subject_id, record in records.items():
        sample_class = class_by_id[subject_id]
        source_record_type = (
            "FNB_POSITIVE" if sample_class == "P" else "SITEWISE_U_PROPERTY"
        )
        key = (source_record_type, subject_id)
        old = existing.get(key)
        if old is None:
            continue

        old_year = old["landscan_source_year"]
        if old_year is not None and int(old_year) != SOURCE_YEAR_DEFAULT:
            conflicts.append(
                f"{key}: existing LandScan source year is {old_year}, "
                f"new source year is {SOURCE_YEAR_DEFAULT}"
            )

        old_value = old["ambient_population_1km"]
        new_value = record["landscan_value"]

        if old_value is not None and new_value is None:
            conflicts.append(
                f"{key}: existing value {old_value} would be replaced by NULL"
            )
        elif old_value is not None and new_value is not None:
            if not math.isclose(
                float(old_value), float(new_value),
                rel_tol=1e-10, abs_tol=1e-8
            ):
                conflicts.append(
                    f"{key}: existing value {old_value} differs from recovered "
                    f"value {new_value}"
                )

    # The earlier U-only import stored the original 955 LandScan values in
    # this JSON namespace. Compare them before adding the recovered 1,849-row
    # namespace, while leaving the old namespace untouched.
    legacy_rows = conn.execute(
        text(
            f"""
            SELECT subject_id,
                   other_features #>> '{{
                       landscan_property_2024_licence_pending,
                       landscan_ambient_pop_1000m
                   }}' AS old_landscan_value
            FROM {SUBJECT_TABLE}
            WHERE sample_class = 'U'
              AND other_features ? 'landscan_property_2024_licence_pending'
            """
        )
    ).mappings().all()

    for row in legacy_rows:
        subject_id = row["subject_id"]
        old_raw = row["old_landscan_value"]
        if old_raw is None or subject_id not in records:
            continue

        old_value = parse_optional_float(
            old_raw, field_name="existing U LandScan JSON value"
        )
        new_value = records[subject_id]["landscan_value"]

        if old_value is not None and new_value is None:
            conflicts.append(
                f"{subject_id}: previous U JSON value {old_value} would be "
                "replaced by NULL in the recovered dataset"
            )
        elif old_value is not None and new_value is not None:
            if not math.isclose(
                old_value, new_value, rel_tol=1e-10, abs_tol=1e-8
            ):
                conflicts.append(
                    f"{subject_id}: previous U JSON value {old_value} differs "
                    f"from recovered value {new_value}"
                )

    return conflicts


def count_existing_spatial_keys(conn, spatial_batch: list[dict[str, Any]]) -> int:
    rows = conn.execute(
        text(
            f"""
            SELECT source_record_type, source_record_id
            FROM {SPATIAL_TABLE}
            WHERE source_record_type IN ('FNB_POSITIVE', 'SITEWISE_U_PROPERTY')
            """
        )
    ).all()

    existing = {(row[0], row[1]) for row in rows}
    requested = {
        (row["source_record_type"], row["source_record_id"])
        for row in spatial_batch
    }
    return len(existing & requested)


def verify_after_import(
    conn,
    records: dict[str, dict[str, Any]],
    class_by_id: dict[str, str],
) -> dict[str, Any]:
    json_result = conn.execute(
        text(
            f"""
            SELECT
                COUNT(*) FILTER (
                    WHERE other_features ? :namespace
                ) AS namespace_rows,
                COUNT(*) FILTER (
                    WHERE other_features #> ARRAY[
                        :namespace, 'landscan_ambient_pop_1000m'
                    ] = 'null'::jsonb
                ) AS null_landscan_rows
            FROM {SUBJECT_TABLE}
            """
        ),
        {"namespace": JSON_NAMESPACE},
    ).mappings().one()

    spatial_rows = conn.execute(
        text(
            f"""
            SELECT source_record_type, source_record_id,
                   ambient_population_1km, landscan_source_year
            FROM {SPATIAL_TABLE}
            WHERE source_record_type IN ('FNB_POSITIVE', 'SITEWISE_U_PROPERTY')
            """
        )
    ).mappings().all()

    spatial_by_key = {
        (row["source_record_type"], row["source_record_id"]): row
        for row in spatial_rows
    }

    verified_spatial = 0
    mismatches: list[str] = []

    for subject_id, record in records.items():
        sample_class = class_by_id[subject_id]
        source_record_type = (
            "FNB_POSITIVE" if sample_class == "P" else "SITEWISE_U_PROPERTY"
        )
        key = (source_record_type, subject_id)
        stored = spatial_by_key.get(key)

        if stored is None:
            mismatches.append(f"Missing spatial row: {key}")
            continue

        if stored["landscan_source_year"] != SOURCE_YEAR_DEFAULT:
            mismatches.append(f"Wrong source year: {key}")
            continue

        expected = record["landscan_value"]
        actual = stored["ambient_population_1km"]

        if expected is None and actual is None:
            verified_spatial += 1
            continue

        if expected is None or actual is None:
            mismatches.append(f"NULL/value mismatch: {key}")
            continue

        if not math.isclose(float(expected), float(actual), rel_tol=1e-10, abs_tol=1e-8):
            mismatches.append(
                f"Value mismatch: {key}, expected={expected}, actual={actual}"
            )
            continue

        verified_spatial += 1

    namespace_rows = int(json_result["namespace_rows"])
    if namespace_rows < EXPECTED_TOTAL:
        mismatches.append(
            f"Only {namespace_rows} subject rows contain the JSON namespace; "
            f"expected at least {EXPECTED_TOTAL}."
        )

    if verified_spatial != EXPECTED_TOTAL:
        mismatches.append(
            f"Only {verified_spatial} spatial rows verified; expected {EXPECTED_TOTAL}."
        )

    if mismatches:
        raise RuntimeError(
            "Post-import verification failed: " + "; ".join(mismatches[:20])
        )

    return {
        "json_namespace_rows": namespace_rows,
        "json_null_landscan_rows": int(json_result["null_landscan_rows"]),
        "spatial_rows_verified": verified_spatial,
    }


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Safely import SiteWise LandScan recovery data."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="SiteWise repository root (default: parent of backend/).",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help="LandScan recovery folder. Defaults to backend/landscan_recovery_20261111.",
    )
    parser.add_argument(
        "--database-url-env",
        default="DATABASE_URL",
        help="Environment variable containing the local PostgreSQL URL.",
    )
    parser.add_argument(
        "--expected-database",
        default=EXPECTED_DATABASE_DEFAULT,
        help=f"Database name safety check (default: {EXPECTED_DATABASE_DEFAULT}).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit the import. Without this flag, the script is read-only.",
    )
    parser.add_argument(
        "--replace-conflicting-values",
        action="store_true",
        help=(
            "Explicitly allow recovered LandScan values to replace conflicting "
            "existing LandScan values, including replacing an old value with NULL."
        ),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Import report path (default: backend/reports/landscan_import_report.json).",
    )
    args = parser.parse_args()

    repo_root = args.repo_root.resolve()
    backend_dir = repo_root / "backend"
    input_dir = (
        args.input_dir.resolve()
        if args.input_dir
        else backend_dir / "landscan_recovery_20261111"
    )
    report_path = (
        args.report.resolve()
        if args.report
        else backend_dir / "reports" / "landscan_import_report.json"
    )

    # Load backend and root environment files, without printing their contents.
    load_dotenv_file(backend_dir / ".env")
    load_dotenv_file(repo_root / ".env")

    database_url = os.getenv(args.database_url_env)
    if not database_url:
        raise RuntimeError(
            f"Environment variable {args.database_url_env!r} was not found. "
            "Set it in backend/.env or the process environment."
        )

    input_data = load_source_records(input_dir)
    records = input_data["records"]

    engine = create_engine(database_url, pool_pre_ping=True, future=True)

    # Refuse a remote database. This migration is intended for the local
    # Final_Location_Analysis processing database.
    url_host = engine.url.host
    if url_host and url_host.lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError(
            f"Database host {url_host!r} is not local. "
            "This importer will not write to a remote database."
        )

    try:
        with engine.connect() as conn:
            preflight = database_preflight(conn, args.expected_database)
            class_by_id = preflight["class_by_id"]

            verify_positive_crosscheck(
                records,
                input_data["positive_records"],
                class_by_id,
            )

            json_batch, spatial_batch = build_import_batches(
                records,
                class_by_id,
            )

            existing_spatial = count_existing_spatial_keys(conn, spatial_batch)
            missing_spatial = EXPECTED_TOTAL - existing_spatial
            conflicts = find_existing_value_conflicts(
                conn, records, class_by_id
            )
            null_count = sum(
                1 for row in records.values()
                if row["landscan_value"] is None
            )

            report: dict[str, Any] = {
                "status": "DRY_RUN_VALIDATED" if not args.apply else "IMPORTING",
                "mode": "apply" if args.apply else "dry_run",
                "created_at_utc": datetime.now(timezone.utc).isoformat(),
                "database": {
                    key: value
                    for key, value in preflight.items()
                    if key not in {"class_by_id", "subject_columns", "spatial_columns"}
                },
                "source": {
                    "folder": str(input_dir),
                    "full_csv": FULL_CSV_NAME,
                    "full_csv_rows": len(records),
                    "full_csv_sha256": input_data["full_csv_sha256"],
                    "positive_csv": POSITIVE_CSV_NAME,
                    "positive_csv_rows": len(input_data["positive_records"]),
                    "positive_csv_sha256": input_data["positive_csv_sha256"],
                    "audit_json": AUDIT_JSON_NAME,
                    "audit_sha256": input_data["audit_sha256"],
                    "audit_summary": input_data["audit_summary"],
                    "recovery_script": RECOVERY_SCRIPT_NAME,
                    "recovery_script_sha256": input_data["recovery_script_sha256"],
                    "subject_id_column": input_data["full_id_column"],
                    "landscan_value_column": input_data["full_value_column"],
                },
                "records": {
                    "total": len(records),
                    "positive_P": EXPECTED_P_COUNT,
                    "unlabelled_U": EXPECTED_U_COUNT,
                    "null_landscan_values": null_count,
                    "numeric_landscan_values": len(records) - null_count,
                    "existing_spatial_keys": existing_spatial,
                    "new_spatial_keys_to_insert": missing_spatial,
                    "existing_value_conflict_count": len(conflicts),
                    "existing_value_conflicts": conflicts[:50],
                },
                "destinations": {
                    "json": f"{SUBJECT_TABLE}.other_features.{JSON_NAMESPACE}",
                    "spatial": (
                        f"{SPATIAL_TABLE}.ambient_population_1km, "
                        f"{SPATIAL_TABLE}.landscan_source_year"
                    ),
                },
                "writes_committed": False,
            }

            if conflicts and not args.replace_conflicting_values:
                report["status"] = "BLOCKED_EXISTING_VALUE_CONFLICTS"
                write_report(report_path, report)
                print(
                    f"Found {len(conflicts)} existing LandScan value conflict(s). "
                    "No database changes were made.",
                    file=sys.stderr,
                )
                print(f"Review the conflict list in: {report_path}", file=sys.stderr)
                print(
                    "Only if the recovered CSV is the authoritative correction, "
                    "rerun with --replace-conflicting-values.",
                    file=sys.stderr,
                )
                return 2

            if not args.apply:
                report["status"] = "DRY_RUN_VALIDATED"
                write_report(report_path, report)

                print("LandScan preflight passed. No database changes were made.")
                print(f"Database: {preflight['database_name']}")
                print(f"Subjects checked: {len(records):,} (P={EXPECTED_P_COUNT}, U={EXPECTED_U_COUNT})")
                print(f"LandScan numeric values: {len(records) - null_count:,}")
                print(f"LandScan NULL values preserved: {null_count:,}")
                print(f"Existing spatial keys: {existing_spatial:,}")
                print(f"New spatial keys to insert: {missing_spatial:,}")
                print(f"Report: {report_path}")
                print("Run again with --apply only after reviewing the report.")
                return 0

        # A separate transaction is opened only when --apply is supplied.
        with engine.begin() as conn:
            database_preflight(conn, args.expected_database)

            json_update_sql = text(
                f"""
                UPDATE {SUBJECT_TABLE}
                SET other_features = jsonb_set(
                    COALESCE(other_features, '{{}}'::jsonb),
                    ARRAY[:namespace],
                    COALESCE(other_features -> :namespace, '{{}}'::jsonb)
                        || CAST(:payload AS jsonb),
                    true
                )
                WHERE subject_id = :subject_id
                """
            )

            spatial_upsert_sql = text(
                f"""
                INSERT INTO {SPATIAL_TABLE} (
                    source_record_type,
                    source_record_id,
                    ambient_population_1km,
                    landscan_source_year
                )
                VALUES (
                    :source_record_type,
                    :source_record_id,
                    :ambient_population_1km,
                    :landscan_source_year
                )
                ON CONFLICT (source_record_type, source_record_id)
                DO UPDATE SET
                    ambient_population_1km = EXCLUDED.ambient_population_1km,
                    landscan_source_year = EXCLUDED.landscan_source_year
                """
            )

            json_result = conn.execute(
                json_update_sql,
                [
                    {
                        **row,
                        "namespace": JSON_NAMESPACE,
                    }
                    for row in json_batch
                ],
            )

            spatial_result = conn.execute(
                spatial_upsert_sql,
                spatial_batch,
            )

            if json_result.rowcount != EXPECTED_TOTAL:
                raise RuntimeError(
                    f"Expected to update {EXPECTED_TOTAL} JSON rows; "
                    f"updated {json_result.rowcount}."
                )

            if spatial_result.rowcount != EXPECTED_TOTAL:
                raise RuntimeError(
                    f"Expected to upsert {EXPECTED_TOTAL} spatial rows; "
                    f"upserted {spatial_result.rowcount}."
                )

            verification = verify_after_import(
                conn,
                records,
                preflight["class_by_id"],
            )

        report["status"] = "IMPORTED_AND_VERIFIED"
        report["writes_committed"] = True
        report["write_counts"] = {
            "subject_features_json_rows": EXPECTED_TOTAL,
            "property_population_spatial_rows": EXPECTED_TOTAL,
        }
        report["verification"] = verification
        write_report(report_path, report)

        print("LandScan import completed and database verification passed.")
        print(f"Database: {args.expected_database}")
        print(f"JSONB rows updated: {EXPECTED_TOTAL:,}")
        print(f"Spatial rows inserted/updated: {EXPECTED_TOTAL:,}")
        print(f"NULL LandScan values preserved: {null_count:,}")
        print(f"Verified spatial rows: {verification['spatial_rows_verified']:,}")
        print(f"Report: {report_path}")
        print("No tables or columns were created or altered.")
        return 0

    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
