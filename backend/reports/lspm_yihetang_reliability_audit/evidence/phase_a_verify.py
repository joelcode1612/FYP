"""Phase A: read-only model artifact + prediction integrity verification.

No writes. No retraining. In-memory inference only.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND / "src"))

import numpy as np
import joblib
import psycopg2

from sitewise.ml import pu_model_compat

sys.modules.setdefault("pu_model", pu_model_compat)

ARTIFACT = BACKEND / "src/sitewise/ml/Expanded64_v2.joblib"
PROPERTY_ID = 11992
EXPECTED_SCORE = 0.08741093050482532
EXPECTED_BASELINE = 0.4295716487805584
EXPECTED_DIGEST = "2b19a6bb5ed37527a20825487f234c6023eb2e180c844dda78a6878075ea06e3"
EXPECTED_SHA = "03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    out: dict = {}

    artifact_sha = sha256(ARTIFACT)
    out["artifact"] = {
        "path": str(ARTIFACT.relative_to(BACKEND)),
        "bytes": ARTIFACT.stat().st_size,
        "sha256": artifact_sha,
        "sha256_expected": EXPECTED_SHA,
        "sha256_match": artifact_sha == EXPECTED_SHA,
    }

    bundle = joblib.load(ARTIFACT)
    info = bundle["model_info"]
    features = list(info["feature_names"])
    estimators = bundle["estimators"]

    out["bundle"] = {
        "top_level_keys": sorted(bundle.keys()),
        "model_variant": info.get("model_variant"),
        "algorithm": info.get("algorithm"),
        "model_family": info.get("model_family"),
        "n_features": info.get("n_features"),
        "feature_count_actual": len(features),
        "sample_counts": info.get("sample_counts"),
        "source_csv": info.get("source_csv"),
        "random_seed": info.get("random_seed"),
        "sklearn_version": info.get("sklearn_version"),
        "mean_cv_auc_P_vs_U": info.get("mean_cv_auc_P_vs_U"),
        "production_ready": info.get("production_ready"),
        "research_only": info.get("research_only"),
        "activation_blockers": info.get("activation_blockers"),
        "pu_method": info.get("pu_method"),
        "prediction_semantics": info.get("prediction_semantics"),
        "definition_version": info.get("definition_version"),
        "n_ensemble_members": len(estimators),
    }

    # ---- preprocessing pipeline per member
    members = []
    for idx, est in enumerate(estimators):
        steps = dict(est.steps)
        imp = steps["imputer"]
        sc = steps["scale"]
        clf = steps["estimator"]
        ind = getattr(imp, "indicator_", None)
        ind_features = getattr(ind, "features_", None)
        member = {
            "index": idx,
            "pipeline_steps": [s[0] for s in est.steps],
            "imputer_strategy": imp.strategy,
            "imputer_missing_value": None if not hasattr(imp, "missing_values") else str(imp.missing_values),
            "imputer_indicator": ind is not None,
            "imputer_indicator_columns": None if ind_features is None else [int(i) for i in ind_features],
            "imputer_indicator_feature_names": None if ind_features is None else [features[int(i)] for i in ind_features],
            "scaler_type": type(sc).__name__,
            "scaler_with_mean": bool(getattr(sc, "with_mean", None)),
            "scaler_with_std": bool(getattr(sc, "with_std", None)),
            "classifier_type": type(clf).__name__,
            "classifier_classes": [int(c) for c in clf.classes_],
            "classifier_C": float(clf.C) if hasattr(clf, "C") else None,
            "classifier_penalty": getattr(clf, "penalty", None),
            "classifier_solver": getattr(clf, "solver", None),
            "classifier_max_iter": getattr(clf, "max_iter", None),
            "classifier_n_features_in": int(getattr(clf, "n_features_in_", -1)),
            "n_iter": getattr(clf, "n_iter_", None).tolist() if hasattr(getattr(clf, "n_iter_", None), "tolist") else getattr(clf, "n_iter_", None),
            "coefficient_shape": list(np.asarray(clf.coef_).shape),
            "intercept": float(np.asarray(clf.intercept_).ravel()[0]),
            "positive_class_index": [int(c) for c in clf.classes_].index(1),
        }
        members.append(member)
    out["members"] = members

    # ---- fetch persisted measurements
    conn = psycopg2.connect(host="localhost", port=5432, dbname="Final_Location_Analysis",
                            user="postgres", password="123456")
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()
    cur.execute("select expanded64_measurements, pu_inference_snapshot from fyp.property_geospatial_features where property_id=%s",
                (PROPERTY_ID,))
    meas, snapshot = cur.fetchone()
    values: dict[str, float] = {}
    for group in meas.values():
        values.update(group.get("values") or {})

    missing = [f for f in features if f not in values]
    extra = [f for f in values if f not in features]
    out["feature_vector"] = {
        "persisted_feature_count": len(values),
        "model_feature_count": len(features),
        "missing_in_persisted": missing,
        "extra_not_in_model": extra,
        "ordered_values": [float(values[f]) for f in features],
    }

    # ---- reproduce prediction
    X = np.asarray([[float(values[f]) for f in features]], dtype=float)
    per_member = []
    for est in estimators:
        p = est.predict_proba(X)
        per_member.append({
            "positive_class_probability": float(p[0, 1]),
            "negative_class_probability": float(p[0, 0]),
        })
    probs = np.asarray([m["positive_class_probability"] for m in per_member])
    reproduced = float(np.clip(np.mean(probs), 0.0, 1.0))
    out["prediction"] = {
        "per_member": per_member,
        "aggregation": "mean of member positive-class probabilities",
        "member_mean": float(probs.mean()),
        "member_std": float(probs.std(ddof=0)),
        "member_min": float(probs.min()),
        "member_max": float(probs.max()),
        "reproduced_raw": reproduced,
        "persisted_raw": EXPECTED_SCORE,
        "abs_diff": abs(reproduced - EXPECTED_SCORE),
        "tolerance": 1e-9,
        "within_tolerance": abs(reproduced - EXPECTED_SCORE) <= 1e-9,
        "score_0_100_float": reproduced * 100.0,
        "score_0_100_rounded_int": int(max(0, min(100, round(reproduced * 100)))),
    }

    # ---- feature digest reproduction (property_insights_service._feature_digest)
    payload = json.dumps(
        {n: (None if v is None else round(float(v), 6)) for n, v in sorted(values.items())},
        separators=(",", ":"), sort_keys=True,
    )
    digest_full = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    out["feature_digest"] = {
        "computed_full_sha256": digest_full,
        "expected_full_sha256": EXPECTED_DIGEST,
        "match": digest_full == EXPECTED_DIGEST,
        "method": "sha256 of sorted JSON, values rounded to 6dp, separators (',',':')",
    }

    # ---- snapshot cross-check
    exp = snapshot["expanded64"]["explanation"]
    contrib = exp["contributions"]
    total = sum(contrib.values())
    out["stored_explanation"] = {
        "contribution_count": len(contrib),
        "feature_set_matches_model": sorted(contrib) == sorted(features),
        "total_contribution": total,
        "baseline": exp["baseline_association"],
        "baseline_expected": EXPECTED_BASELINE,
        "baseline_match": abs(exp["baseline_association"] - EXPECTED_BASELINE) < 1e-15,
        "reconstruction": exp["baseline_association"] + total,
        "stored_score": exp["positive_label_association"],
        "additivity_error": abs(exp["baseline_association"] + total - exp["positive_label_association"]),
        "background_size": exp["background_size"],
        "explainer": exp["explainer"],
        "model_sha256_in_snapshot": snapshot["expanded64"]["model_sha256"],
        "model_version": snapshot["expanded64"]["model_version"],
        "coordinate_hash": snapshot["expanded64"]["coordinate_hash"],
        "definition_version": snapshot["expanded64"]["definition_version"],
        "calculation_version": snapshot["expanded64"]["calculation_version"],
        "score_meaning": snapshot["expanded64"]["score_meaning"],
    }

    # ---- properties / coordinates
    cur.execute("""select rp.id, rp.name, rp.latitude, rp.longitude, rp.city, rp.state,
                          rp.catalogue_suitability_score
                   from fyp.rental_properties rp where rp.id=%s""", (PROPERTY_ID,))
    row = cur.fetchone()
    out["property"] = {
        "id": row[0], "name": row[1], "lat": row[2], "lon": row[3],
        "city": row[4], "state": row[5], "catalogue_suitability_score": row[6],
    }

    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
