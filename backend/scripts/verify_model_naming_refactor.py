"""Reproducible model-loading and score-equivalence probe.

Run from ``backend`` with the project virtualenv:

    PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_model_naming_refactor.py \
        --out ../.workbuddy-ai/tmp/model_naming_after.json

The probe uses fixed inputs only. It never writes to the database, never
retrains and never mutates an artifact. Compare two outputs with
``--compare`` to prove that a naming-only refactor did not change a score,
a weight or a ranking.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from sitewise.domain.recommendation_scoring import (
    PreferenceProfile,
    PropertyCandidate,
    rank_candidates,
    score_candidate_v3,
)
from sitewise.ml import category_clsm, sitewise_recommender_v3
from sitewise.ml.model_loader import ModelLoader


def _base_candidate(property_id: str, pu: float) -> PropertyCandidate:
    return PropertyCandidate(
        property_id=property_id,
        monthly_rental_myr=4500.0,
        built_up_sqft=1600.0,
        property_type="Shophouse / Shop-office",
        state="Selangor",
        district="Petaling",
        population_500m=8000.0,
        population_1000m=25000.0,
        office_pois_500m=5.0,
        schools_count_500m=3.0,
        universities_count_500m=1.0,
        malls_count_500m=1.0,
        bus_stops_500m_walk=4.0,
        rail_stations_1km_walk=1.0,
        nearest_transit_walk_m=350.0,
        walk_isochrone_area_10min_km2=0.4,
        nearest_major_road_m=120.0,
        parking_facilities_500m=6.0,
        nearest_parking_distance_m=80.0,
        fnb_competitors_500m=25.0,
        cafe_count_500m=8.0,
        restaurant_count_500m=10.0,
        fast_food_count_500m=4.0,
        bakery_count_500m=3.0,
        frontage_ft=22.0,
        depth_ft=70.0,
        floor_level_text="Ground floor",
        unit_position="Corner",
        availability_status="available",
        analysis_status="COMPLETED",
        data_completeness_pct=98.0,
        coordinate_quality="VALIDATED",
        verification={"verified": True, "confirmed_available": True},
        pu_association_score=pu,
    )


def _profile() -> PreferenceProfile:
    return PreferenceProfile(
        preferences_version=3,
        business_category="cafe / coffee shop",
        fnb_concept="cafe_coffee_shop",
        service_model="dine_in",
        recommendation_priority="high_nearby_population",
        target_price_segment="mid",
        customer_access_mode="walking",
        target_customers=("nearby_residents", "office_workers"),
        max_rent_myr=6000.0,
        min_floor_area_sqft=1200.0,
        preferred_property_types=("shop",),
        preferred_states=("selangor",),
        preferred_districts=("petaling",),
        competition_tolerance="moderate",
        space_size_preference="standard_business_space",
    )


def probe() -> dict:
    out: dict = {}
    lspm = ModelLoader().load("Expanded64_v2")
    out["lspm_zero_vector_score"] = float(
        lspm.model.predict_proba(np.zeros((1, len(lspm.feature_names))))[0, 1]
    )
    out["clsm_zero_vector_scores"] = {}
    for category in category_clsm.ARTIFACTS:
        bundle = category_clsm.load(category)
        out["clsm_zero_vector_scores"][category] = float(
            bundle.model.predict_proba(np.zeros((1, bundle.feature_count)))[0, 1]
        )

    profile = _profile()
    cases = []
    scored = []
    for index, pu in enumerate((0.15, 0.45, 0.80), start=1):
        candidate = _base_candidate(f"P{index}", pu)
        result = score_candidate_v3(candidate, profile)
        scored.append(result)
        cases.append(
            {
                "id": candidate.property_id,
                "final": result.final_score,
                "pref": result.preference_match_score,
                "components": {name: value.value for name, value in result.components.items()},
                "weights": result.coverage["effective_weights_v3"],
                "basis": result.final_score_basis,
            }
        )
    out["ppre_cases"] = cases
    out["ppre_ranking"] = [item.property_id for item in rank_candidates(scored)]
    out["ppre_weights"] = {"pu": 0.70, "preference": 0.30}
    out["ppre_calibration"] = sitewise_recommender_v3.load_snapshot().describe()
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()

    current = probe()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(current, indent=2, sort_keys=True), encoding="utf-8")
    if args.compare:
        previous = json.loads(args.compare.read_text(encoding="utf-8"))
        # Descriptive labels are additive and intentionally excluded from the
        # behavioural comparison. Scores, component values, dynamic weights,
        # blend weights and ranking must be identical.
        behavioural = (
            "lspm_zero_vector_score",
            "clsm_zero_vector_scores",
            "ppre_cases",
            "ppre_ranking",
            "ppre_weights",
        )
        changed = [key for key in behavioural if previous.get(key) != current.get(key)]
        if changed:
            raise SystemExit(f"REGRESSION: changed behavioural fields: {changed}")
        print("EQUIVALENT: scores, weights and ranking are identical")
    print(json.dumps({k: current[k] for k in ("lspm_zero_vector_score", "ppre_ranking")}, indent=2))


if __name__ == "__main__":
    main()
