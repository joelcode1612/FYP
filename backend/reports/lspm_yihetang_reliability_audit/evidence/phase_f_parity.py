"""Phase F: empirical training-vs-serving drift for all 64 features.

Compares the persisted runtime measurements across the scored catalogue with the
training dataset and with the artifact's own fitted scaler moments.
"""
from __future__ import annotations

import json
import sys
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
from sitewise.ml.pu_expanded import V2_TRAINING_PARITY_UNRESOLVED
from sitewise.ml.expanded64_feature_definitions import FEATURE_DEFINITIONS

ARTIFACT = BACKEND / "src/sitewise/ml/Expanded64_v2.joblib"
CSV = BACKEND / "ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv"

bundle = joblib.load(ARTIFACT)
features = list(bundle["model_info"]["feature_names"])
scaler = dict(bundle["estimators"][0].steps)["scale"]
s_mean = np.asarray(scaler.mean_[:64], dtype=float)
s_scale = np.asarray(scaler.scale_[:64], dtype=float)

conn = psycopg2.connect(host="localhost", port=5432, dbname="Final_Location_Analysis",
                        user="postgres", password="123456")
conn.set_session(readonly=True, autocommit=True)
cur = conn.cursor()
cur.execute("""select expanded64_measurements from fyp.property_geospatial_features
               where expanded64_measurements is not null and expanded64_measurements::text <> '{}'""")
runtime_rows = []
for (meas,) in cur.fetchall():
    v = {}
    for g in (meas or {}).values():
        v.update(g.get("values") or {})
    if len(v) == 64:
        runtime_rows.append(v)
rt = pd.DataFrame(runtime_rows)

df = pd.read_csv(CSV)
t = pd.read_csv(AUDIT / "YIHETANG_64_FEATURE_SHAP_ANALYSIS.csv").set_index("feature")
par = pd.read_csv(AUDIT / "TRAINING_SERVING_PARITY_MATRIX.csv").set_index("feature")

#: Evidence-based overrides. Two columns are shown by direct measurement to
#: differ between the committed training CSV and the artifact's own fitted
#: statistics, even though the runtime definition agrees with the artifact.
#: The mismatch is therefore on the DATASET side, not the serving side.
DATASET_SIDE_MISMATCH = {
    "road_length_density_500m_km_km2": (
        "Committed CSV median 16.745; artifact imputer median 30.046; runtime median 29.089. "
        "Artifact and runtime agree, the committed CSV column does not -> the dataset column, "
        "not the serving calculator, is on a different definition."
    ),
    "osm_walkway_length_density_500m_km_km2": (
        "Committed CSV has 0 missing values; the artifact's fitted SimpleImputer carries a "
        "missingness indicator for this column and the model metadata records 45 missing "
        "walkway values at fit time -> the committed CSV was back-filled relative to the "
        "matrix the artifact was fitted on."
    ),
}

rows = []
for k, f in enumerate(features):
    tr = df[f].astype(float).dropna()
    ru = rt[f].astype(float).dropna() if f in rt else pd.Series(dtype=float)
    tm, rm = float(tr.median()), float(ru.median()) if len(ru) else float("nan")
    ratio = rm / tm if tm not in (0.0,) and np.isfinite(tm) and np.isfinite(rm) else float("nan")
    status = par.loc[f, "parity_status"]
    note = par.loc[f, "note"]
    if f in DATASET_SIDE_MISMATCH:
        status = "PARITY_MISMATCH_CONFIRMED"
        note = DATASET_SIDE_MISMATCH[f]
    rows.append({
        "feature": f,
        "parity_status": status,
        "declared_unresolved": bool(par.loc[f, "declared_unresolved"]),
        "has_versioned_definition": bool(par.loc[f, "has_versioned_definition"]),
        "training_n": int(tr.size), "training_median": tm, "training_mean": float(tr.mean()),
        "training_std": float(tr.std(ddof=0)),
        "training_missing_values": int(df[f].isna().sum()),
        "artifact_scaler_mean": float(s_mean[k]), "artifact_scaler_scale": float(s_scale[k]),
        "runtime_n": int(ru.size), "runtime_median": rm,
        "runtime_missing_values": int(len(rt) - len(ru)),
        "runtime_mean": float(ru.mean()) if len(ru) else float("nan"),
        "runtime_median_over_training_median": round(ratio, 4) if np.isfinite(ratio) else None,
        "runtime_vs_artifact_mean_shift_in_sd": (
            round((float(ru.mean()) - s_mean[k]) / s_scale[k], 4) if len(ru) else None),
        "yihetang_value": float(t.loc[f, "value"]),
        "yihetang_shap_contribution": float(t.loc[f, "shap_contribution"]),
        "yihetang_contribution_points": float(t.loc[f, "contribution_points"]),
        "note": note,
    })

out = pd.DataFrame(rows)
out.to_csv(AUDIT / "TRAINING_SERVING_PARITY_MATRIX.csv", index=False)

material = out[(out.runtime_median_over_training_median.notna()) &
               ((out.runtime_median_over_training_median - 1).abs() > 0.25)]
print("features whose runtime median differs from the training median by >25%:")
print(material[["feature", "parity_status", "training_median", "runtime_median",
                "runtime_median_over_training_median"]].to_string(index=False))
print("\nstatus counts:", out.parity_status.value_counts().to_dict())
print("runtime rows compared:", len(rt))
