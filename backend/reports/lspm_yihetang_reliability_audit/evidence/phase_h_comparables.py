"""Phase H: comparable-property investigation.

Selection is by explicit geographic and feature criteria, never by score.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
AUDIT = BACKEND / "reports/lspm_yihetang_reliability_audit"
sys.path.insert(0, str(BACKEND / "src"))

import numpy as np
import pandas as pd
import psycopg2

TARGET = 11992
AGE_BANDS = ["0_14", "15_24", "25_34", "35_49", "50_64", "65_plus"]

conn = psycopg2.connect(host="localhost", port=5432, dbname="Final_Location_Analysis",
                        user="postgres", password="123456")
conn.set_session(readonly=True, autocommit=True)
cur = conn.cursor()

cur.execute("""
    select g.property_id, r.name, r.latitude, r.longitude, r.city, r.state, r.property_type,
           g.expanded64_measurements, g.pu_inference_snapshot
    from fyp.property_geospatial_features g
    join fyp.rental_properties r on r.id = g.property_id
    where g.pu_inference_snapshot ? 'expanded64'
""")
rows = cur.fetchall()
records = []
for pid, name, lat, lon, city, state, ptype, meas, snap in rows:
    vals = {}
    for grp in (meas or {}).values():
        vals.update(grp.get("values") or {})
    if len(vals) < 64:
        continue
    e = snap["expanded64"]
    records.append({
        "property_id": pid, "name": name, "lat": lat, "lon": lon,
        "city": city, "state": state, "property_type": ptype,
        "score": e["score"], "score_100": round(e["score"] * 100, 2),
        "baseline": e["explanation"]["baseline_association"],
        "contrib": e["explanation"]["contributions"],
        "values": vals,
    })

df = pd.DataFrame([{**{k: r[k] for k in ("property_id", "name", "lat", "lon", "city", "state",
                                          "property_type", "score", "score_100", "baseline")},
                     **{f"v_{k}": v for k, v in r["values"].items()},
                     **{f"c_{k}": v for k, v in r["contrib"].items()}}
                    for r in records])

target = df[df.property_id == TARGET].iloc[0]
features = list(records[0]["values"].keys())

GROUPS = {
    "population_reach": [f for f in features if f.startswith("pop_") and not f.startswith("pop_age_")] + ["worldpop_walk_reachable_10min"],
    "age_distribution": [f for f in features if f.startswith("pop_age_")],
    "residential": [f for f in features if f.startswith("residential_")],
    "competition": [f for f in features if f.startswith(("fnb_competitors", "cafe_count", "restaurant_count", "fast_food", "bakery"))],
    "demand_generators": [f for f in features if f.startswith(("office_pois", "schools_count", "universities", "retail_pois", "malls", "hospitals", "supermarkets"))],
    "accessibility": [f for f in features if f.startswith(("road_", "osm_walkway", "nearest_major", "nearest_transit", "transit_stops", "weekday", "walk_iso", "drive_iso"))],
    "parking": [f for f in features if f.startswith(("parking_", "nearest_parking"))],
}

# ---- rank of the target
df = df.sort_values("score").reset_index(drop=True)
rank = int(df.index[df.property_id == TARGET][0]) + 1
summary = {
    "scored_properties": int(len(df)),
    "target_rank_ascending": rank,
    "target_percentile": round(rank / len(df) * 100, 2),
    "score_min": float(df.score.min()), "score_p05": float(df.score.quantile(0.05)),
    "score_p25": float(df.score.quantile(0.25)), "score_median": float(df.score.median()),
    "score_p75": float(df.score.quantile(0.75)), "score_p95": float(df.score.quantile(0.95)),
    "score_max": float(df.score.max()),
    "properties_below_target": int((df.score < target.score).sum()),
    "properties_at_or_below_10": int((df.score_100 <= 10).sum()),
    "properties_at_or_below_15": int((df.score_100 <= 15).sum()),
}

# ---- (1) geographic neighbours within 1.5 km
lat0, lon0 = float(target.lat), float(target.lon)
d_km = np.sqrt(((df.lat - lat0) * 111.0) ** 2 + ((df.lon - lon0) * 111.0 * np.cos(np.radians(lat0))) ** 2)
df["dist_km"] = d_km

# ---- (2) feature-space nearest neighbours on standardised demographics+accessibility
sel = GROUPS["population_reach"] + GROUPS["age_distribution"] + GROUPS["residential"]
M = df[[f"v_{f}" for f in sel]].to_numpy(dtype=float)
mu, sd = M.mean(axis=0), M.std(axis=0)
sd[sd == 0] = 1
Z = (M - mu) / sd
zt = Z[df.index[df.property_id == TARGET][0]]
df["feature_dist"] = np.sqrt(((Z - zt) ** 2).sum(axis=1))

cols_out = ["property_id", "name", "lat", "lon", "city", "score", "score_100", "baseline",
            "dist_km", "feature_dist"]

def pack(sub: pd.DataFrame) -> list[dict]:
    out = []
    for _, r in sub.iterrows():
        groups = {g: round(float(sum(r[f"c_{f}"] for f in cols) * 100), 3) for g, cols in GROUPS.items()}
        out.append({
            "property_id": int(r.property_id), "name": r["name"],
            "lat": float(r.lat), "lon": float(r.lon), "city": r.city,
            "score": float(r.score), "score_100": float(r.score_100),
            "baseline": float(r.baseline),
            "dist_km": round(float(r.dist_km), 3),
            "feature_distance": round(float(r.feature_dist), 3),
            "feature_completeness": int(sum(1 for f in features if pd.notna(r[f"v_{f}"]))),
            "pop_500m": float(r["v_pop_500m"]), "pop_1000m": float(r["v_pop_1000m"]),
            "pop_age_35_49_500m": float(r["v_pop_age_35_49_500m"]),
            "pop_age_25_34_500m": float(r["v_pop_age_25_34_500m"]),
            "pop_age_0_14_500m": float(r["v_pop_age_0_14_500m"]),
            "fnb_competitors_500m": float(r["v_fnb_competitors_500m"]),
            "nearest_transit_walk_m": float(r["v_nearest_transit_walk_m"]),
            "parking_facilities_500m": float(r["v_parking_facilities_500m"]),
            "residential_building_count_500m": float(r["v_residential_building_count_500m"]),
            "shap_points_by_group": groups,
            "net_contribution_points": round(sum(groups.values()), 3),
        })
    return out

nearby = df[(df.dist_km <= 1.5) & (df.property_id != TARGET)].sort_values("dist_km")
similar = df[df.property_id != TARGET].sort_values("feature_dist").head(12)

prop316 = df[df.property_id == 316]

out = {
    "catalogue_score_distribution": summary,
    "target": pack(df[df.property_id == TARGET])[0],
    "geographic_neighbours_within_1_5km": pack(nearby),
    "feature_space_nearest_12": pack(similar),
    "property_316": pack(prop316),
    "lowest_10_in_catalogue": pack(df.head(10)),
    "highest_10_in_catalogue": pack(df.tail(10).iloc[::-1]),
}
(AUDIT / "evidence" / "phase_h_comparables.json").write_text(
    json.dumps(out, indent=2, default=str), encoding="utf-8")

flat = []
for bucket in ("geographic_neighbours_within_1_5km", "feature_space_nearest_12",
               "property_316", "lowest_10_in_catalogue", "highest_10_in_catalogue"):
    for r in out[bucket]:
        flat.append({"selection_bucket": bucket, **{k: v for k, v in r.items()
                                                    if k != "shap_points_by_group"},
                     **{f"pts_{g}": v for g, v in r["shap_points_by_group"].items()}})
flat.append({"selection_bucket": "TARGET",
             **{k: v for k, v in out["target"].items() if k != "shap_points_by_group"},
             **{f"pts_{g}": v for g, v in out["target"]["shap_points_by_group"].items()}})
pd.DataFrame(flat).to_csv(AUDIT / "COMPARABLE_PROPERTY_ANALYSIS.csv", index=False)

print(json.dumps(summary, indent=2))
print("\nTARGET:", out["target"]["score_100"], out["target"]["shap_points_by_group"])
print("\nNEARBY (<=1.5km):", len(nearby))
for r in out["geographic_neighbours_within_1_5km"][:12]:
    print(f"  {r['property_id']:6d} {r['dist_km']:5.2f}km {r['score_100']:6.2f} {r['name'][:45]}")
print("\nFEATURE-SPACE NEAREST:")
for r in out["feature_space_nearest_12"]:
    print(f"  {r['property_id']:6d} fd={r['feature_distance']:5.2f} {r['score_100']:6.2f} pop1k={r['pop_1000m']:9.0f} a35={r['pop_age_35_49_500m']:6.0f} {r['name'][:38]}")
print("\n316:", out["property_316"])
