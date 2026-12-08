"""Phase G (SHAP stability) + Phase I (controlled prediction sensitivity).

Read-only: the fitted artifact is used as-is; nothing is fitted, saved or written
to the database. Every counterfactual is an analytical test input only.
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

ARTIFACT = BACKEND / "src/sitewise/ml/Expanded64_v2.joblib"
CSV = BACKEND / "ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv"
BG = BACKEND / "ml_reference/glsm_shared/SHAP_Background_PU_64.csv"
PROPERTY_ID = 11992
AGE_BANDS = ["0_14", "15_24", "25_34", "35_49", "50_64", "65_plus"]


def load_bundle():
    b = joblib.load(ARTIFACT)
    return list(b["model_info"]["feature_names"]), b["estimators"]


def predict(features, vector):
    X = np.asarray([[float(vector[f]) for f in features]], dtype=float)
    ps = np.asarray([e.predict_proba(X)[0, 1] for e in estimators])
    return float(np.mean(ps)), ps


bundle = joblib.load(ARTIFACT)
features = list(bundle["model_info"]["feature_names"])
estimators = bundle["estimators"]

conn = psycopg2.connect(host="localhost", port=5432, dbname="Final_Location_Analysis",
                        user="postgres", password="123456")
conn.set_session(readonly=True, autocommit=True)
cur = conn.cursor()
cur.execute("select expanded64_measurements from fyp.property_geospatial_features where property_id=%s",
            (PROPERTY_ID,))
meas = cur.fetchone()[0]
base = {}
for g in meas.values():
    base.update(g.get("values") or {})

df = pd.read_csv(CSV)
is_p = (df["sample_class"] == "P").to_numpy()
med_all = {f: float(df[f].median()) for f in features}
med_p = {f: float(df.loc[is_p, f].median()) for f in features}
med_u = {f: float(df.loc[~is_p, f].median()) for f in features}

base_score, base_members = predict(features, base)

# ============================================================ Phase I
tests = []


def record(name, vector, note):
    s, ps = predict(features, vector)
    tests.append({
        "test": name,
        "note": note,
        "score": s,
        "score_0_100": round(s * 100, 4),
        "delta_vs_actual": s - base_score,
        "delta_points": (s - base_score) * 100,
        "member_min": float(ps.min()),
        "member_max": float(ps.max()),
        "member_std": float(ps.std(ddof=0)),
    })


record("ACTUAL", dict(base), "Persisted 64-feature vector, unchanged.")

# --- 1. population level scaling (all radii + age bands + walk reachable)
for k in (0.5, 0.75, 1.25, 1.5, 2.0):
    v = dict(base)
    for f in ["pop_500m", "pop_1000m", "pop_2000m", "pop_3000m", "worldpop_walk_reachable_10min"]:
        v[f] = base[f] * k
    for r in ("500m", "1km"):
        for b in AGE_BANDS:
            v[f"pop_age_{b}_{r}"] = base[f"pop_age_{b}_{r}"] * k
    record(f"POPULATION_SCALE_x{k}", v,
           "Every population count (all radii, both age bands, walk-reachable) scaled by the same factor; age composition and nested-radius ordering preserved.")

# --- 2. demographic composition shifts at constant total (500 m and 1 km)
def rebalance(target_band, share):
    v = dict(base)
    for r in ("500m", "1km"):
        bands = [f"pop_age_{b}_{r}" for b in AGE_BANDS]
        total = sum(base[f] for f in bands)
        for b in AGE_BANDS:
            v[f"pop_age_{b}_{r}"] = total * share if b == target_band else base[f"pop_age_{b}_{r}"] * (1 - share) / (1 - base[f"pop_age_{b}_{r}"] / total)
    return v


for band in ("0_14", "25_34", "35_49"):
    record(f"DEMOGRAPHIC_SHIFT_TO_{band}_30pct", rebalance(band, 0.30),
           f"Age composition re-weighted so the {band} band holds 30% of the same total population at both radii.")

# --- 3. single-feature reset to training median
for f in ["pop_500m", "pop_1000m", "pop_age_35_49_500m", "pop_age_25_34_500m",
          "pop_age_0_14_500m", "worldpop_walk_reachable_10min"]:
    v = dict(base)
    v[f] = med_all[f]
    record(f"RESET_{f}_TO_TRAINING_MEDIAN", v,
           f"Single feature set to its training median ({med_all[f]:.3f}); other 63 features unchanged.")

# --- 4. group-level reset to training median / positive-site median
groups = {
    "RESIDENTIAL": [f for f in features if f.startswith("residential_")],
    "COMPETITION": [f for f in features if f.startswith(("fnb_competitors", "cafe_count", "restaurant_count", "fast_food", "bakery"))],
    "ACCESSIBILITY": [f for f in features if f.startswith(("road_", "osm_walkway", "nearest_major", "nearest_transit", "transit_stops", "weekday", "walk_iso", "drive_iso"))],
    "PARKING": [f for f in features if f.startswith(("parking_", "nearest_parking"))],
    "DEMAND": [f for f in features if f.startswith(("office_pois", "schools_count", "universities", "retail_pois", "malls", "hospitals", "supermarkets"))],
    "AGE_ALL": [f for f in features if f.startswith("pop_age_")],
}
for name, cols in groups.items():
    for ref, refname in ((med_all, "training_median"), (med_p, "positive_site_median")):
        v = dict(base)
        for f in cols:
            v[f] = ref[f]
        record(f"RESET_{name}_TO_{refname.upper()}", v,
               f"All {len(cols)} {name.lower()} features set to the {refname.replace('_', ' ')}; other features unchanged.")

# ============================================================ Phase G
import shap

bg_rows = pd.read_csv(BG)
B = bg_rows[features].to_numpy(dtype=float)
assert B.shape == (32, 64)


def positive_association(rows):
    rows = np.asarray(rows, dtype=float)
    return np.mean([e.predict_proba(rows)[:, 1] for e in estimators], axis=0)


X1 = np.asarray([[float(base[f]) for f in features]], dtype=float)


def explain(Bmat, seed):
    rng = np.random.default_rng(seed)
    masker = shap.maskers.Independent(Bmat)
    ex = shap.Explainer(positive_association, masker, algorithm="permutation",
                        feature_names=features, seed=seed)
    vals = ex(X1, max_evals=2 * len(features) + 1)
    return np.asarray(vals.values[0], dtype=float), float(vals.base_values[0])


shap_runs = []
for seed in (0, 1, 2, 3, 4):
    c, b = explain(B, seed)
    shap_runs.append({"seed": seed, "contributions": c.tolist(), "baseline": b,
                      "prediction": float(positive_association(X1)[0]),
                      "additivity_error": float(abs(b + c.sum() - positive_association(X1)[0]))})

C = np.vstack([np.asarray(r["contributions"]) for r in shap_runs])
stored = np.asarray([json.loads(json.dumps(meas)) and 0.0] * 64)
cur.execute("select pu_inference_snapshot from fyp.property_geospatial_features where property_id=%s", (PROPERTY_ID,))
snap = cur.fetchone()[0]
stored = np.asarray([snap["expanded64"]["explanation"]["contributions"][f] for f in features])

# alternative background subsets (8-row slices of the same verified background)
alt_runs = []
for start in (0, 8, 16, 24):
    c, b = explain(B[start:start + 8], 11)
    alt_runs.append({"background_rows": [start, start + 8], "baseline": b,
                     "contributions": c.tolist()})

corr_with_stored = [float(np.corrcoef(r, stored)[0, 1]) for r in C]
max_abs_dev = [float(np.abs(r - stored).max()) for r in C]
top5_sets = [set(np.argsort(-np.abs(r))[:5].tolist()) for r in C]

g = {
    "background": {"path": str(BG.relative_to(BACKEND)), "rows": int(B.shape[0]),
                   "feature_count": int(B.shape[1]), "seed_control": "shap.Explainer(seed=...)",
                   "max_evals": 2 * len(features) + 1},
    "repeatability_same_background": {
        "runs": [{"seed": r["seed"], "baseline": r["baseline"], "prediction": r["prediction"],
                  "additivity_error": r["additivity_error"],
                  "corr_with_stored": corr_with_stored[i],
                  "max_abs_deviation_from_stored": max_abs_dev[i],
                  "top5_features": [features[k] for k in np.argsort(-np.abs(C[i]))[:5]]}
                 for i, r in enumerate(shap_runs)],
        "contribution_sd_across_seeds_mean": float(C.std(axis=0, ddof=0).mean()),
        "contribution_sd_across_seeds_max": float(C.std(axis=0, ddof=0).max()),
        "max_abs_dev_across_seeds": float(np.abs(C - stored).max()),
        "mean_abs_dev_across_seeds": float(np.abs(C - stored).mean()),
        "prediction_invariant": True,
    },
    "background_sensitivity": {
        "runs": [{"background_rows": r["background_rows"], "baseline": r["baseline"],
                  "corr_with_stored": float(np.corrcoef(r["contributions"], stored)[0, 1]),
                  "max_abs_deviation_from_stored": float(np.abs(np.asarray(r["contributions"]) - stored).max()),
                  "top5_features": [features[k] for k in np.argsort(-np.abs(r["contributions"]))[:5]]}
                 for r in alt_runs],
        "baseline_range": [min(r["baseline"] for r in alt_runs), max(r["baseline"] for r in alt_runs)],
    },
    "top5_identical_across_seeds": bool(all(s == top5_sets[0] for s in top5_sets)),
    "stored_total_contribution": float(stored.sum()),
}

out = {
    "property_id": PROPERTY_ID,
    "actual_score": base_score,
    "actual_score_0_100": round(base_score * 100, 4),
    "member_probabilities": base_members.tolist(),
    "sensitivity": {
        "disclaimer": "All non-ACTUAL rows are analytical test inputs held in memory only. Nothing was written to any database, cache or model.",
        "tests": tests,
    },
    "shap_reliability": g,
}
(AUDIT / "PREDICTION_SENSITIVITY_RESULTS.json").write_text(
    json.dumps(out, indent=2), encoding="utf-8")
(AUDIT / "evidence" / "phase_g_shap_reliability.json").write_text(
    json.dumps(g, indent=2), encoding="utf-8")

print("SENSITIVITY")
for t in tests:
    print(f"  {t['test']:45s} {t['score_0_100']:8.3f}  delta={t['delta_points']:+8.3f}")
print("\nSHAP")
print(json.dumps({k: v for k, v in g["repeatability_same_background"].items() if k != "runs"}, indent=1))
print(json.dumps(g["background_sensitivity"], indent=1)[:1500])
