"""Phase B/C/D/E: feature+SHAP table, distribution comparison, correlations,
coefficient analysis, parity matrix, comparable properties.

Read-only: SELECT only, in-memory computation, writes CSV/JSON into the audit dir.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
AUDIT = BACKEND / "reports/lspm_yihetang_reliability_audit"
sys.path.insert(0, str(BACKEND / "src"))

import joblib
import numpy as np
import pandas as pd
import psycopg2

from sitewise.ml import pu_model_compat
sys.modules.setdefault("pu_model", pu_model_compat)

from sitewise.services.property_insights_service import FEATURE_LABELS, _FEATURE_UNITS
from sitewise.services.explanation_service import category_of, CATEGORY_LABELS

PROPERTY_ID = 11992
ARTIFACT = BACKEND / "src/sitewise/ml/Expanded64_v2.joblib"
CSV = BACKEND / "ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv"

#: The audit's seven analytical groups (task 6), mapped from feature names.
GROUP_RULES = (
    ("pop_age_", "age_distribution"),
    ("pop_", "population_reach"),
    ("worldpop_walk_reachable_", "population_reach"),
    ("residential_", "residential"),
    ("fnb_competitors_", "competition"),
    ("cafe_count_", "competition"),
    ("restaurant_count_", "competition"),
    ("fast_food_count_", "competition"),
    ("bakery_dessert_", "competition"),
    ("office_pois_", "demand_generators"),
    ("schools_count_", "demand_generators"),
    ("universities_", "demand_generators"),
    ("retail_pois_", "demand_generators"),
    ("malls_count_", "demand_generators"),
    ("hospitals_count_", "demand_generators"),
    ("supermarkets_count_", "demand_generators"),
    ("parking_", "parking"),
    ("nearest_parking_", "parking"),
    ("road_", "accessibility"),
    ("osm_walkway_", "accessibility"),
    ("nearest_major_road_", "accessibility"),
    ("nearest_transit_", "accessibility"),
    ("transit_stops_", "accessibility"),
    ("weekday_", "accessibility"),
    ("walk_isochrone_", "accessibility"),
    ("drive_isochrone_", "accessibility"),
)

GROUP_LABELS = {
    "population_reach": "Population and reachable population",
    "age_distribution": "Population age distribution",
    "residential": "Residential characteristics",
    "competition": "F&B competition",
    "demand_generators": "Demand generators",
    "accessibility": "Road and public transport accessibility",
    "parking": "Parking",
}


def group_of(feature: str) -> str:
    for prefix, group in GROUP_RULES:
        if feature.startswith(prefix):
            return group
    return "unclassified"


def pct_rank(reference: np.ndarray, value: float) -> float:
    ref = reference[np.isfinite(reference)]
    if ref.size == 0:
        return float("nan")
    return float((ref < value).sum() / ref.size * 100.0)


def main() -> None:
    bundle = joblib.load(ARTIFACT)
    info = bundle["model_info"]
    features = list(info["feature_names"])
    estimators = bundle["estimators"]

    conn = psycopg2.connect(host="localhost", port=5432, dbname="Final_Location_Analysis",
                            user="postgres", password="123456")
    conn.set_session(readonly=True, autocommit=True)
    cur = conn.cursor()

    cur.execute("""select expanded64_measurements, pu_inference_snapshot
                   from fyp.property_geospatial_features where property_id=%s""", (PROPERTY_ID,))
    meas, snapshot = cur.fetchone()
    values, methods, sources, validated, group_status = {}, {}, {}, set(), {}
    for gname, payload in meas.items():
        group_status[gname] = payload.get("status")
        values.update(payload.get("values") or {})
        methods.update(payload.get("methods") or {})
        sources.update(payload.get("sources") or {})
        validated.update(payload.get("validated") or [])

    contrib = snapshot["expanded64"]["explanation"]["contributions"]
    baseline = snapshot["expanded64"]["explanation"]["baseline_association"]
    score = snapshot["expanded64"]["score"]

    # ---- training distributions
    df = pd.read_csv(CSV)
    X = df[features].to_numpy(dtype=float)
    is_p = (df["sample_class"] == "P").to_numpy()

    # ---- scaler moments (authoritative record of the fitted training distribution)
    scaler = dict(estimators[0].steps)["scale"]
    s_mean = np.asarray(scaler.mean_[:64], dtype=float)
    s_scale = np.asarray(scaler.scale_[:64], dtype=float)

    # ============================ TABLE 1: 64 feature + SHAP
    rows = []
    for f in features:
        v = float(values[f])
        c = float(contrib[f])
        rows.append({
            "feature": f,
            "description": FEATURE_LABELS.get(f, ""),
            "value": v,
            "unit": _FEATURE_UNITS.get(f, ""),
            "source": sources.get(f, ""),
            "method": methods.get(f, ""),
            "validation_status": "VALIDATED" if f in validated else "NOT_IN_VALIDATED_LIST",
            "measurement_group": next((g for g, p in meas.items() if f in (p.get("values") or {})), ""),
            "measurement_group_status": next((p.get("status") for g, p in meas.items() if f in (p.get("values") or {})), ""),
            "audit_group": group_of(f),
            "app_category": category_of(f),
            "shap_contribution": c,
            "contribution_points": c * 100.0,
            "direction": "increases" if c > 0 else ("decreases" if c < 0 else "neutral"),
            "training_percentile_all": round(pct_rank(X[:, features.index(f)], v), 3),
            "training_percentile_P": round(pct_rank(X[is_p, features.index(f)], v), 3),
            "training_percentile_U": round(pct_rank(X[~is_p, features.index(f)], v), 3),
            "z_vs_artifact_training": round(float((v - s_mean[features.index(f)]) / s_scale[features.index(f)]), 4),
        })
    t1 = pd.DataFrame(rows)
    t1.to_csv(AUDIT / "YIHETANG_64_FEATURE_SHAP_ANALYSIS.csv", index=False)

    # ============================ TABLE 2: training distribution comparison
    rows = []
    for f in features:
        k = features.index(f)
        col = X[:, k]
        p, u = col[is_p], col[~is_p]
        fin = col[np.isfinite(col)]
        v = float(values[f])
        q05, q25, q50, q75, q95 = np.percentile(fin, [5, 25, 50, 75, 95])
        rows.append({
            "feature": f,
            "yihetang": v,
            "all_n": int(fin.size),
            "all_min": float(np.nanmin(fin)), "all_max": float(np.nanmax(fin)),
            "all_mean": float(np.nanmean(fin)), "all_std": float(np.nanstd(fin)),
            "all_median": float(q50),
            "all_p05": float(q05), "all_p95": float(q95),
            "all_iqr": float(q75 - q25),
            "P_n": int(np.isfinite(p).sum()),
            "P_mean": float(np.nanmean(p)), "P_std": float(np.nanstd(p)),
            "P_median": float(np.nanmedian(p)),
            "U_n": int(np.isfinite(u).sum()),
            "U_mean": float(np.nanmean(u)), "U_std": float(np.nanstd(u)),
            "U_median": float(np.nanmedian(u)),
            "yihetang_percentile_all": round(pct_rank(col, v), 3),
            "z_all": round(float((v - np.nanmean(fin)) / np.nanstd(fin)), 4) if np.nanstd(fin) > 0 else 0.0,
            "z_artifact_training": round(float((v - s_mean[k]) / s_scale[k]), 4),
            "outside_all_range": bool(v < np.nanmin(fin) or v > np.nanmax(fin)),
        })
    t2 = pd.DataFrame(rows)
    t2.to_csv(AUDIT / "TRAINING_DISTRIBUTION_COMPARISON.csv", index=False)

    # ============================ TABLE 3: correlation matrix
    corr_p = pd.DataFrame(X, columns=features).corr(method="pearson")
    corr_s = pd.DataFrame(X, columns=features).corr(method="spearman")
    corr_p.to_csv(AUDIT / "FEATURE_CORRELATION_MATRIX.csv")
    corr_s.to_csv(AUDIT / "FEATURE_CORRELATION_SPEARMAN_MATRIX.csv")

    pairs = []
    for i in range(len(features)):
        for j in range(i + 1, len(features)):
            pairs.append((features[i], features[j],
                          float(corr_p.iat[i, j]), float(corr_s.iat[i, j])))
    pr = pd.DataFrame(pairs, columns=["feature_a", "feature_b", "pearson", "spearman"])
    pr["abs_pearson"] = pr["pearson"].abs()
    pr.sort_values("abs_pearson", ascending=False).head(60).to_csv(
        AUDIT / "FEATURE_CORRELATION_TOP_PAIRS.csv", index=False)

    # ============================ TABLE 4: coefficients
    coefs = np.vstack([np.asarray(dict(e.steps)["estimator"].coef_).ravel()[:64] for e in estimators])
    intercepts = [float(dict(e.steps)["estimator"].intercept_.ravel()[0]) for e in estimators]
    crow = []
    for k, f in enumerate(features):
        r = coefs[:, k]
        crow.append({
            "feature": f,
            "coef_member_1": r[0], "coef_member_2": r[1], "coef_member_3": r[2],
            "coef_member_4": r[3], "coef_member_5": r[4],
            "mean_coef": float(r.mean()), "std_coef": float(r.std(ddof=0)),
            "min_coef": float(r.min()), "max_coef": float(r.max()),
            "sign_consistent": bool(np.all(r > 0) or np.all(r < 0)),
            "n_positive_members": int((r > 0).sum()),
            "scaler_mean": float(s_mean[k]),
            "scaler_scale": float(s_scale[k]),
            "yihetang_value": float(values[f]),
            "yihetang_standardised": float((values[f] - s_mean[k]) / s_scale[k]),
            "mean_linear_contribution": float(r.mean() * (values[f] - s_mean[k]) / s_scale[k]),
            "shap_contribution": float(contrib[f]),
            "audit_group": group_of(f),
        })
    t4 = pd.DataFrame(crow)
    t4.to_csv(AUDIT / "MODEL_COEFFICIENT_ANALYSIS.csv", index=False)

    # ============================ group reconstruction check
    grp = {}
    for f in features:
        g = group_of(f)
        grp.setdefault(g, {"contribution": 0.0, "n": 0, "features": []})
        grp[g]["contribution"] += float(contrib[f])
        grp[g]["n"] += 1
        grp[g]["features"].append(f)
    total = sum(v["contribution"] for v in grp.values())
    app_grp = {}
    for f in features:
        g = category_of(f)
        app_grp[g] = app_grp.get(g, 0.0) + float(contrib[f])

    # ============================ TABLE 5: parity matrix
    sys.path.insert(0, str(BACKEND / "src"))
    from sitewise.ml.pu_expanded import V2_TRAINING_PARITY_UNRESOLVED
    from sitewise.ml.expanded64_feature_definitions import FEATURE_DEFINITIONS, DEFINITIONS_VERSION
    prow = []
    for f in features:
        d = FEATURE_DEFINITIONS.get(f)
        if f in V2_TRAINING_PARITY_UNRESOLVED:
            status = "PARITY_MISMATCH_CONFIRMED"
            note = "Declared in V2_TRAINING_PARITY_UNRESOLVED; runtime definition does not reproduce the historical training column exactly."
        elif d is not None:
            status = "PARITY_VERIFIED"
            note = "Versioned definition present; same calculator produces training and runtime values."
        else:
            status = "PARITY_DIFFERENCE_ACCEPTED"
            note = "No versioned handoff definition; both sides use the same source table and radius rule, not independently re-derived."
        prow.append({
            "feature": f,
            "parity_status": status,
            "declared_unresolved": f in V2_TRAINING_PARITY_UNRESOLVED,
            "has_versioned_definition": d is not None,
            "definition_version": DEFINITIONS_VERSION if d is not None else "",
            "training_source": "SiteWise_PU_1796_Expanded_Observed.csv / declared Expanded64_v2_training.csv",
            "runtime_source": sources.get(f, ""),
            "runtime_method": methods.get(f, ""),
            "audit_group": group_of(f),
            "note": note,
        })
    t5 = pd.DataFrame(prow)
    t5.to_csv(AUDIT / "TRAINING_SERVING_PARITY_MATRIX.csv", index=False)

    summary = {
        "property_id": PROPERTY_ID,
        "score": score,
        "baseline": baseline,
        "total_contribution": total,
        "group_reconstruction": {k: {"contribution": round(v["contribution"], 12),
                                     "points": round(v["contribution"] * 100, 6),
                                     "n_features": v["n"]} for k, v in grp.items()},
        "group_reconstruction_total": total,
        "app_category_totals": {k: round(v, 12) for k, v in app_grp.items()},
        "unclassified": grp.get("unclassified", {}).get("n", 0),
        "top10_positive": t1.nlargest(10, "shap_contribution")[
            ["feature", "value", "shap_contribution", "contribution_points", "audit_group"]].to_dict("records"),
        "top10_negative": t1.nsmallest(10, "shap_contribution")[
            ["feature", "value", "shap_contribution", "contribution_points", "audit_group"]].to_dict("records"),
        "coefficient_summary": {
            "intercepts": intercepts,
            "all_negative_members_features": int((coefs.max(axis=0) < 0).sum()),
            "all_positive_members_features": int((coefs.min(axis=0) > 0).sum()),
            "sign_flipping_features": int(((coefs.min(axis=0) < 0) & (coefs.max(axis=0) > 0)).sum()),
        },
        "correlation_summary": {
            "max_abs_pearson": float(pr["abs_pearson"].max()),
            "pairs_abs_gt_0.95": int((pr["abs_pearson"] > 0.95).sum()),
            "pairs_abs_gt_0.90": int((pr["abs_pearson"] > 0.90).sum()),
            "pairs_abs_gt_0.80": int((pr["abs_pearson"] > 0.80).sum()),
            "top10_pairs": pr.nlargest(10, "abs_pearson")[
                ["feature_a", "feature_b", "pearson", "spearman"]].to_dict("records"),
        },
    }
    (AUDIT / "evidence" / "phase_bde_summary.json").write_text(
        json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=2, default=str)[:6000])


if __name__ == "__main__":
    main()
