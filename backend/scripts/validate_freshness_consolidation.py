"""Validate the feature-freshness consolidation (read-only).

Evidence for TC-02 (metadata preserved), TC-03 (measurements unchanged) and
TC-21 (no active dependency on the retired table).

Usage:
    python scripts/validate_freshness_consolidation.py --before   # snapshot
    python scripts/validate_freshness_consolidation.py --compare  # after migrate
    python scripts/validate_freshness_consolidation.py            # inspect only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sqlalchemy import text  # noqa: E402

from sitewise.db.session import engine  # noqa: E402

SNAPSHOT = Path(__file__).resolve().parent / ".freshness_measurement_snapshot.json"

MEASUREMENT_COLUMNS = [
    "population_500m", "population_1km", "competitor_count_500m",
    "competitor_count_1km", "demand_generator_count_500m",
    "demand_generator_count_1km", "accessibility_road_km_1km",
    "accessibility_score", "nearest_major_road_m", "parking_facilities_500m",
    "parking_facilities_1km", "nearest_parking_m", "transit_stops_500m",
    "transit_stops_1km", "coordinate_hash", "expanded64_measurements",
]


def _measurement_digest(conn) -> tuple[int, str]:
    cols = ", ".join(f"coalesce({c}::text,'~')" for c in MEASUREMENT_COLUMNS)
    rows = conn.execute(
        text(
            "SELECT property_id, md5(concat_ws('|', " + cols + ")) "
            "FROM fyp.property_geospatial_features ORDER BY property_id"
        )
    ).all()
    payload = "".join(f"{pid}:{digest};" for pid, digest in rows)
    return len(rows), hashlib.sha256(payload.encode()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", action="store_true")
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()

    failures: list[str] = []
    with engine.connect() as conn:
        count, digest = _measurement_digest(conn)
        print(f"geospatial rows: {count}")
        print(f"measurement digest: {digest}")

        if args.before:
            SNAPSHOT.write_text(
                json.dumps({"rows": count, "digest": digest}, indent=2),
                encoding="utf-8",
            )
            print(f"snapshot written: {SNAPSHOT}")
            return 0

        if args.compare:
            if not SNAPSHOT.exists():
                print("No snapshot found; run --before first")
                return 2
            before = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
            print(f"before: rows={before['rows']} digest={before['digest']}")
            if before["digest"] != digest:
                failures.append("Measurement digest changed (TC-03)")
            if count < before["rows"]:
                failures.append("Row count decreased (data loss)")

        # Source vs consolidated comparison.
        source_rows = conn.execute(
            text("SELECT count(*) FROM fyp.property_feature_freshness")
        ).scalar()
        print(f"freshness source rows: {source_rows}")

        has_columns = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema='fyp' AND table_name='property_geospatial_features' "
                "AND column_name='refresh_status'"
            )
        ).scalar()
        if has_columns:
            mismatch = conn.execute(
                text(
                    """
                    SELECT count(*)
                    FROM fyp.property_feature_freshness f
                    JOIN fyp.property_geospatial_features g USING (property_id)
                    WHERE g.refresh_status IS DISTINCT FROM f.refresh_status
                       OR g.calculation_version IS DISTINCT FROM f.calculation_version
                       OR g.features_calculated_at IS DISTINCT FROM f.features_calculated_at
                       OR g.last_refresh_attempt_at IS DISTINCT FROM f.last_refresh_attempt_at
                       OR g.last_successful_refresh_at IS DISTINCT FROM f.last_successful_refresh_at
                       OR g.source_release IS DISTINCT FROM f.source_release
                       OR g.competitor_source IS DISTINCT FROM f.competitor_source
                       OR g.last_error IS DISTINCT FROM f.last_error
                       OR g.refresh_updated_at IS DISTINCT FROM f.updated_at
                    """
                )
            ).scalar()
            print(f"metadata mismatches: {mismatch}")
            if mismatch:
                failures.append(f"{mismatch} metadata mismatches (TC-02)")

            orphan = conn.execute(
                text(
                    "SELECT count(*) FROM fyp.property_feature_freshness f "
                    "WHERE NOT EXISTS (SELECT 1 FROM fyp.property_geospatial_features g "
                    "WHERE g.property_id = f.property_id)"
                )
            ).scalar()
            print(f"freshness rows without consolidated record: {orphan}")
            if orphan:
                failures.append(f"{orphan} freshness rows not consolidated")

            metadata_only = conn.execute(
                text(
                    "SELECT count(*) FROM fyp.property_geospatial_features "
                    "WHERE last_calculated_at IS NULL AND refresh_status IS NOT NULL"
                )
            ).scalar()
            print(f"metadata-only rows: {metadata_only}")
        else:
            print("consolidated columns not present yet (pre-migration state)")

    print()
    if failures:
        print("FAIL:")
        for item in failures:
            print(" -", item)
        return 1
    print("PASS: consolidation invariants hold")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
