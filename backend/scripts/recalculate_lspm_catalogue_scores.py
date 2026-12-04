"""Prepare (and optionally apply) an LSPM v2 recalculation of legacy PU scores.

Context
-------
``fyp.rental_properties.catalogue_source_data->>'research_p_association_score'``
is the ORIGINAL 47-feature PU model's stored output. Recommendation search and
generation already ignore it in favour of live Expanded64_v2 inference, but the
value remains in the catalogue and must not be presented as a current
suitability prediction.

This script scores ALL rows that carry the legacy key, using the retained
Expanded64_v2 implementation only. It is SAFE BY DEFAULT:

* ``--dry-run`` (the default) performs reads and prints counts/samples; it
  executes no UPDATE, DELETE, DDL or migration.
* ``--apply`` writes only TWO NEW JSON keys per row —
  ``expanded64_v2_association_score`` and ``expanded64_v2_score_provenance``.
  The legacy ``research_p_association_score`` is left untouched, so the old
  research value is preserved until the new prediction has been validated by a
  human and a separate decision is made about switching readers.

Every written score carries the model name, version, artifact SHA-256, a
canonical feature digest, the calculation timestamp and the inference source.
Rows whose 64-feature vector does not resolve are reported and skipped — no
value is fabricated and no geospatial table is modified.

Run from ``backend`` (no database write by default):

    .venv/Scripts/python.exe scripts/recalculate_lspm_catalogue_scores.py
    .venv/Scripts/python.exe scripts/recalculate_lspm_catalogue_scores.py --apply --limit 20

This script does NOT retrain a model, change feature definitions, drop tables,
delete records or run a migration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "src"))

from sitewise.db.session import engine
from sitewise.ml.model_loader import (
    GENERAL_MODEL_NAME,
    GENERAL_MODEL_SHA256,
    GENERAL_MODEL_VERSION,
    ModelLoader,
)
from sitewise.ml.pu_expanded import expanded_scores_many

LEGACY_KEY = "research_p_association_score"
NEW_SCORE_KEY = "expanded64_v2_association_score"
NEW_PROVENANCE_KEY = "expanded64_v2_score_provenance"
BATCH_SIZE = 100


def eligible_ids(session: Session, limit: int | None) -> list[int]:
    """Determine the REAL eligible catalogue — no assumed 916/955 count."""
    statement = """
        SELECT p.id
        FROM fyp.rental_properties p
        WHERE p.catalogue_source_data ? :legacy
        ORDER BY p.id
        """
    params: dict[str, object] = {"legacy": LEGACY_KEY}
    if limit is not None:
        statement += " LIMIT :limit"
        params["limit"] = int(limit)
    return [int(row[0]) for row in session.execute(text(statement), params).all()]


def feature_digest(values: dict[str, object]) -> str:
    """Stable fingerprint of the exact 64-feature vector used for inference."""
    payload = json.dumps(
        {
            name: (None if value is None else float(value))
            for name, value in sorted(values.items())
        },
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the two new JSON keys. Default: dry-run, no writes.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Cap the number of rows read.")
    args = parser.parse_args(argv)

    loaded = ModelLoader().load_cached(GENERAL_MODEL_NAME)
    version = str(loaded.meta.get("model_variant") or "")
    if version != GENERAL_MODEL_VERSION:
        raise SystemExit(
            f"Active model version {version!r} differs from the pinned "
            f"{GENERAL_MODEL_VERSION!r}; refusing to recalculate."
        )

    calculated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    scored: list[tuple[int, float, str, dict]] = []
    unavailable: list[dict] = []

    with Session(engine) as session:
        ids = eligible_ids(session, args.limit)
        for start in range(0, len(ids), BATCH_SIZE):
            batch = ids[start : start + BATCH_SIZE]
            coverage: dict[str, dict] = {}
            results = expanded_scores_many(
                session,
                [str(pid) for pid in batch],
                coverage_sink=coverage,
            )
            for pid in batch:
                result = results.get(str(pid)) or {}
                if not result.get("available"):
                    unavailable.append(
                        {
                            "property_id": pid,
                            "missing_features": (result.get("feature_coverage") or {}).get(
                                "missing_features", []
                            ),
                            "reason": result.get("reason"),
                        }
                    )
                    continue
                score = float(result["score"])
                if not math.isfinite(score) or not 0.0 <= score <= 1.0:
                    unavailable.append(
                        {"property_id": pid, "reason": "score outside [0, 1]"}
                    )
                    continue
                values = (coverage.get(str(pid)) or {}).get("values") or {}
                provenance = {
                    "model": GENERAL_MODEL_NAME,
                    "descriptive_name": "Location Suitability Prediction Model (LSPM)",
                    "model_version": version,
                    "artifact_sha256": GENERAL_MODEL_SHA256,
                    "feature_digest": feature_digest(values),
                    "feature_count": len(loaded.feature_names),
                    "calculated_at": calculated_at,
                    "score_source": "expanded64_v2_live_inference",
                }
                scored.append((pid, score, version, provenance))

        summary = {
            "mode": "apply" if args.apply else "dry-run",
            "eligible_rows": len(ids),
            "scored_rows": len(scored),
            "unavailable_rows": len(unavailable),
            "model": GENERAL_MODEL_NAME,
            "model_version": version,
            "artifact_sha256": GENERAL_MODEL_SHA256,
            "sample": [
                {
                    "property_id": pid,
                    "score": score,
                    "provenance": provenance,
                }
                for pid, score, _, provenance in scored[:3]
            ],
            "unavailable_sample": unavailable[:3],
        }
        print(json.dumps(summary, indent=2, default=str))

        if args.apply and scored:
            update = text(
                """
                UPDATE fyp.rental_properties
                SET catalogue_source_data = jsonb_set(
                      jsonb_set(
                        catalogue_source_data,
                        :score_path,
                        to_jsonb(:score::double precision),
                        true
                      ),
                      :provenance_path,
                      :provenance::jsonb,
                      true
                    )
                WHERE id = :property_id
                """
            )
            for pid, score, _, provenance in scored:
                # jsonb_set creates ONLY the two new keys. No existing key —
                # in particular the legacy research score — is touched.
                session.execute(
                    update,
                    {
                        "property_id": pid,
                        "score": score,
                        "score_path": "{" + NEW_SCORE_KEY + "}",
                        "provenance_path": "{" + NEW_PROVENANCE_KEY + "}",
                        "provenance": json.dumps(provenance),
                    },
                )
            session.commit()
            print(json.dumps({"applied_rows": len(scored)}))
        elif args.apply:
            print(json.dumps({"applied_rows": 0, "reason": "no validated scores"}))

    return 0


if __name__ == "__main__":  # pragma: no cover - manual operational script
    raise SystemExit(main())
