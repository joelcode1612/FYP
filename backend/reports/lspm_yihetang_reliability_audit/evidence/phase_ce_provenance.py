"""Phase C/E: dataset-to-artifact provenance + fitted coefficient inspection.

Read-only. Computes imputer medians and scaler moments from the reference CSV
and compares them to the values stored inside the deployed artifact. No
classifier is fitted here.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND / "src"))

import joblib
import numpy as np
import pandas as pd

from sitewise.ml import pu_model_compat

sys.modules.setdefault("pu_model", pu_model_compat)

ARTIFACT = BACKEND / "src/sitewise/ml/Expanded64_v2.joblib"
CSV = BACKEND / "ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv"
LANDSCAN = ["landscan_ambient_pop_1000m", "landscan_ambient_pop_2000m", "landscan_ambient_pop_3000m"]
AGE = [f"pop_age_{b}_{r}" for r in ["500m", "1km"] for b in ["0_14", "15_24", "25_34", "35_49", "50_64", "65_plus"]]
RES = [f"residential_{f}_{r}{s}" for f, s in
       [("building_count", ""), ("building_density", "_km2"),
        ("footprint_coverage", "_pct"), ("landuse_coverage", "_pct")]
       for r in ["500m", "1000m"]]


def main() -> None:
    bundle = joblib.load(ARTIFACT)
    info = bundle["model_info"]
    features = list(info["feature_names"])
    estimators = bundle["estimators"]

    df = pd.read_csv(CSV)
    headers = list(df.columns)
    original = headers[5:52]
    derived = [x for x in original if x not in LANDSCAN] + AGE + RES

    out: dict = {
        "dataset": {
            "path": str(CSV.relative_to(BACKEND)),
            "rows": int(len(df)),
            "columns": len(headers),
            "sample_class_counts": {k: int(v) for k, v in Counter(df["sample_class"]).items()},
            "unique_subject_ids": int(df["subject_id"].nunique()),
            "original_47_block": len(original),
            "derived_64_features": len(derived),
            "derived_feature_order_matches_artifact": derived == features,
            "landscan_columns_present": [c for c in LANDSCAN if c in headers],
        }
    }

    X = df[features].to_numpy(dtype=float)
    y = np.where(df["sample_class"] == "P", 1, 0)
    out["dataset"]["nan_cells_total"] = int(np.isnan(X).sum())
    out["dataset"]["nan_by_column"] = {
        f: int(n) for f, n in zip(features, np.isnan(X).sum(axis=0)) if n > 0
    }
    out["dataset"]["nan_residential_cells"] = int(np.isnan(X[:, 56:64]).sum())
    out["dataset"]["nan_walkway_cells"] = int(np.isnan(X[:, features.index("osm_walkway_length_density_500m_km_km2")]).sum())
    out["dataset"]["age_data_status"] = {k: int(v) for k, v in Counter(df["age_data_status"]).items()}

    # ---- per-member provenance verification (imputer medians, scaler moments)
    pi = np.flatnonzero(y == 1)
    ui = np.flatnonzero(y == 0)
    members = []
    for j, est in enumerate(estimators):
        rng = np.random.default_rng(20261115 + j * 17)
        chosen = rng.choice(ui, size=max(1, int(round(len(ui) * 0.78))), replace=False)
        ix = np.concatenate([pi, chosen])
        rng.shuffle(ix)
        sub = X[ix]

        steps = dict(est.steps)
        imp = steps["imputer"]
        sc = steps["scale"]
        clf = steps["estimator"]

        with np.errstate(all="ignore"):
            med = np.nanmedian(sub, axis=0)
        stored_med = np.asarray(imp.statistics_, dtype=float)
        med_diff = np.abs(med - stored_med)

        ind_cols = [int(i) for i in imp.indicator_.features_]
        # rebuild imputed + indicator matrix exactly as the pipeline does
        filled = sub.copy()
        for c in range(filled.shape[1]):
            m = np.isnan(filled[:, c])
            if m.any():
                filled[m, c] = stored_med[c]
        ind = (~np.isnan(sub[:, ind_cols])).astype(float)
        full = np.hstack([filled, ind])
        rec_mean = full.mean(axis=0)
        rec_scale = full.std(axis=0, ddof=0)
        rec_scale[rec_scale == 0] = 1.0
        stored_mean = np.asarray(sc.mean_, dtype=float)
        stored_scale = np.asarray(sc.scale_, dtype=float)

        members.append({
            "index": j,
            "subset_size": int(len(ix)),
            "subset_positives": int(len(pi)),
            "subset_unlabelled": int(len(chosen)),
            "imputer_indicator_features": [features[i] for i in ind_cols],
            "imputer_statistics_match": bool(np.allclose(med, stored_med, rtol=0, atol=1e-9)),
            "imputer_max_abs_diff": float(np.nanmax(med_diff)),
            "scaler_mean_match": bool(np.allclose(rec_mean, stored_mean, rtol=0, atol=1e-9)),
            "scaler_mean_max_abs_diff": float(np.max(np.abs(rec_mean - stored_mean))),
            "scaler_scale_match": bool(np.allclose(rec_scale, stored_scale, rtol=0, atol=1e-9)),
            "scaler_scale_max_abs_diff": float(np.max(np.abs(rec_scale - stored_scale))),
            "scaler_n_inputs": int(stored_mean.shape[0]),
            "coef_shape": list(np.asarray(clf.coef_).shape),
        })
    out["members"] = members

    # ---- coefficient table (original 64 features only; indicators are 65..73)
    coefs = np.vstack([np.asarray(dict(e.steps)["estimator"].coef_).ravel()[:64] for e in estimators])
    intercepts = np.asarray([float(dict(e.steps)["estimator"].intercept_.ravel()[0]) for e in estimators])
    coef_rows = []
    for k, f in enumerate(features):
        row = coefs[:, k]
        coef_rows.append({
            "feature": f,
            "coef_m0": float(row[0]), "coef_m1": float(row[1]), "coef_m2": float(row[2]),
            "coef_m3": float(row[3]), "coef_m4": float(row[4]),
            "mean": float(row.mean()), "std": float(row.std(ddof=0)),
            "min": float(row.min()), "max": float(row.max()),
            "sign_consistent": bool(np.all(row > 0) or np.all(row < 0)),
            "n_positive": int((row > 0).sum()),
        })
    out["coefficients"] = {
        "intercepts": intercepts.tolist(),
        "rows": coef_rows,
        "all_negative_count": int(sum(1 for r in coef_rows if r["max"] < 0)),
        "all_positive_count": int(sum(1 for r in coef_rows if r["min"] > 0)),
        "sign_flipping_count": int(sum(1 for r in coef_rows if r["min"] < 0 < r["max"])),
    }

    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
