"""Phase D: multicollinearity, structural redundancy, VIF, rank, condition number."""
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

from sitewise.ml import pu_model_compat
sys.modules.setdefault("pu_model", pu_model_compat)

ARTIFACT = BACKEND / "src/sitewise/ml/Expanded64_v2.joblib"
CSV = BACKEND / "ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv"
AGE_BANDS = ["0_14", "15_24", "25_34", "35_49", "50_64", "65_plus"]


def vif_table(X: np.ndarray, names: list[str]) -> list[dict]:
    """VIF from the inverse correlation matrix (complete cases only)."""
    frame = pd.DataFrame(X, columns=names).dropna()
    corr = frame.corr().to_numpy()
    inv = np.linalg.pinv(corr)
    return [{"feature": n, "vif": float(inv[i, i])} for i, n in enumerate(names)]


def main() -> None:
    bundle = joblib.load(ARTIFACT)
    features = list(bundle["model_info"]["feature_names"])
    df = pd.read_csv(CSV)
    X = df[features].to_numpy(dtype=float)

    out: dict = {}

    # ---- structural: do age bands reconstruct total population?
    recon = {}
    for radius, total_col in [("500m", "pop_500m"), ("1km", "pop_1000m")]:
        bands = [f"pop_age_{b}_{radius}" for b in AGE_BANDS]
        s = df[bands].sum(axis=1)
        tot = df[total_col]
        ratio = (s / tot).replace([np.inf, -np.inf], np.nan).dropna()
        recon[radius] = {
            "bands": bands,
            "mean_ratio_bands_over_total": float(ratio.mean()),
            "median_ratio": float(ratio.median()),
            "p05_ratio": float(ratio.quantile(0.05)),
            "p95_ratio": float(ratio.quantile(0.95)),
            "corr_bands_vs_total": float(np.corrcoef(s, tot)[0, 1]),
            "max_abs_pct_deviation": float(((ratio - 1).abs().max()) * 100),
        }
    out["age_bands_reconstruct_population"] = recon

    # ---- structural: density = count / area ?
    dens = {}
    for radius, area in [("500m", np.pi * 0.5 ** 2), ("1000m", np.pi * 1.0 ** 2)]:
        c = df[f"residential_building_count_{radius}"]
        d = df[f"residential_building_density_{radius}_km2"]
        implied = c / area
        r = (d / implied).replace([np.inf, -np.inf], np.nan).dropna()
        dens[radius] = {
            "area_km2_used": float(area),
            "median_density_over_count_per_area": float(r.median()),
            "corr_count_vs_density": float(np.corrcoef(c.fillna(0), d.fillna(0))[0, 1]),
        }
    out["residential_density_is_derived"] = dens

    # ---- structural: competitor total vs category sum
    for radius in ["500m", "1000m"]:
        cats = [f"cafe_count_{radius}", f"restaurant_count_{radius}",
                f"fast_food_count_{radius}", f"bakery_dessert_beverage_count_{radius}"]
        s = df[cats].sum(axis=1)
        tot = df[f"fnb_competitors_{radius}"]
        out[f"competitor_overlap_{radius}"] = {
            "category_sum_mean": float(s.mean()),
            "total_mean": float(tot.mean()),
            "ratio": float((s / tot.replace(0, np.nan)).median()),
            "corr": float(np.corrcoef(s, tot)[0, 1]),
            "rows_total_lt_category_sum": int((tot < s).sum()),
        }

    # ---- VIF on complete cases
    vifs = vif_table(X, features)
    vt = pd.DataFrame(vifs).sort_values("vif", ascending=False)
    vt.to_csv(AUDIT / "FEATURE_VIF.csv", index=False)
    out["vif"] = {
        "n_complete_rows": int(pd.DataFrame(X, columns=features).dropna().shape[0]),
        "vif_gt_10": int((vt.vif > 10).sum()),
        "vif_gt_5": int((vt.vif > 5).sum()),
        "vif_gt_2.5": int((vt.vif > 2.5).sum()),
        "max_vif": float(vt.vif.max()),
        "top15": vt.head(15).to_dict("records"),
    }

    # ---- rank / condition of the design matrix
    frame = pd.DataFrame(X, columns=features).dropna()
    Z = (frame - frame.mean()) / frame.std(ddof=0)
    Zm = Z.to_numpy()
    sv = np.linalg.svd(Zm, compute_uv=False)
    out["design_matrix"] = {
        "rows": int(Zm.shape[0]),
        "cols": int(Zm.shape[1]),
        "matrix_rank": int(np.linalg.matrix_rank(Zm)),
        "condition_number": float(sv[0] / sv[-1]),
        "smallest_singular_value": float(sv[-1]),
        "largest_singular_value": float(sv[0]),
        "singular_values_below_0.05": int((sv < 0.05).sum()),
        "singular_values_below_0.01": int((sv < 0.01).sum()),
        "smallest_10_singular_values": [float(x) for x in sv[-10:]],
    }

    # ---- family-level max correlation
    fam = {
        "population_rings": [f"pop_{r}" for r in ["500m", "1000m", "2000m", "3000m"]],
        "age_500m": [f"pop_age_{b}_500m" for b in AGE_BANDS],
        "age_1km": [f"pop_age_{b}_1km" for b in AGE_BANDS],
        "residential": [f for f in features if f.startswith("residential_")],
        "competition": [f for f in features if f.startswith(("fnb_competitors", "cafe_count", "restaurant_count", "fast_food", "bakery"))],
        "demand": [f for f in features if f.startswith(("office_pois", "schools_count", "universities", "retail_pois", "malls", "hospitals", "supermarkets"))],
        "accessibility": [f for f in features if f.startswith(("road_", "osm_walkway", "nearest_major", "nearest_transit", "transit_stops", "weekday", "walk_iso", "drive_iso"))],
        "parking": [f for f in features if f.startswith(("parking_", "nearest_parking"))],
    }
    corr = pd.DataFrame(X, columns=features).corr()
    fam_stats = {}
    for name, cols in fam.items():
        sub = corr.loc[cols, cols].to_numpy()
        off = sub[~np.eye(len(cols), dtype=bool)]
        fam_stats[name] = {
            "n_features": len(cols),
            "max_abs_corr": float(np.abs(off).max()),
            "mean_abs_corr": float(np.abs(off).mean()),
            "pairs_gt_0.9": int((np.abs(off) > 0.9).sum() // 2),
        }
    out["within_family_correlation"] = fam_stats

    (AUDIT / "evidence" / "phase_d_multicollinearity.json").write_text(
        json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
