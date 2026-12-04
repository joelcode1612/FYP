"""Focused verification for the four final 54-feature CLSM models.

Runs WITHOUT a database. Every vector comes from the supplied research
dataset, so each assertion is checked against the source of truth:

* each of the four artefacts loads with the SAME ordered 54-feature manifest,
  with no undocumented seventh addition;
* algorithm, positive/unlabelled counts and archived grid metric match the
  forced final configuration;
* inference reproduces the final prediction fixtures for MD-00510;
* category selection routes to the correct model and never compares outputs;
* SHAP additivity holds in each model's own output space;
* the retired multiclass path is no longer imported or called.

Nothing here trains, writes, or touches a database.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from sitewise.ml import category_clsm, fnb_category

BACKEND = Path(__file__).resolve().parents[1]
PKG = BACKEND / "ml_reference" / "four_category_pu_2026_12"
DATASET = PKG / "SiteWise_FNB_Category_61_1796.csv"
EXPECTED = {
    "Restaurant": ("ExtraTreesClassifier", 327, 0.7574297444),
    "Cafe / Coffee": ("LogisticRegression", 253, 0.6894466324),
    "Bakery / Dessert / Beverage": ("HistGradientBoostingClassifier", 183, 0.6931249901),
    "Fast Food / Takeaway": ("HistGradientBoostingClassifier", 117, 0.7213319204),
}
SEVEN = {
    "office_residential_supply_ratio_500m",
    "poi_diversity_index_500m",
    "pedestrian_activity_proxy_500m",
    "median_household_income_state_rm",
    "mean_household_expenditure_state_rm",
    "state_gini_coefficient",
    "state_poverty_rate_pct",
}


def _rows():
    with DATASET.open(encoding="utf-8-sig", newline="") as stream:
        return {r["subject_id"]: r for r in csv.DictReader(stream)}


ROWS = _rows()
CARD = json.loads((PKG / "DATA_CARD.json").read_text(encoding="utf-8"))
FINAL = json.loads((PKG / "FINAL_54_EVALUATION.json").read_text(encoding="utf-8"))


def _features(subject_id: str, names: tuple[str, ...]) -> dict[str, float | None]:
    row = ROWS[subject_id]
    out: dict[str, float | None] = {}
    for name in names:
        raw = (row.get(name) or "").strip()
        out[name] = float(raw) if raw and raw.lower() not in ("nan", "null") else None
    return out


def test_shared_manifest_has_no_undocumented_features():
    manifests = {
        category: category_clsm.load(category).feature_names
        for category in category_clsm.ARTIFACTS
    }
    reference = manifests["Restaurant"]
    assert len(reference) == 54
    assert list(reference) == CARD["feature_columns"][:54]
    assert all(list(names) == list(reference) for names in manifests.values())
    assert not (set(reference) & SEVEN)
    assert fnb_category.category_feature_names() == list(reference)


def test_all_four_artifacts_match_forced_configuration():
    for category, (algorithm, positives, archived_auc) in EXPECTED.items():
        bundle = category_clsm.load(category)
        assert bundle.feature_count == 54
        assert type(bundle.model.steps[-1][1]).__name__ == algorithm
        assert bundle.counts[category]["P"] == positives
        assert bundle.counts[category]["U"] == 916
        final = next(s for s in FINAL["selected"] if s["category"] == category)
        assert final["features"] == 54
        assert abs(final["grid_proxy_auc"] - archived_auc) < 1e-9
        assert final["loso_proxy_auc"] > 0


def test_category_selection_and_fixture_scores():
    fixtures = FINAL["prediction_fixtures"]
    for category in EXPECTED:
        assert category_clsm.resolve_category(category) == category
        assert category_clsm.resolve_category(category.lower()) == category
        bundle = category_clsm.load(category)
        result = category_clsm.evaluate(
            _features("MD-00510", bundle.feature_names), category
        )
        assert result["available"] is True
        assert result["feature_count"] == 54
        assert result["score_kind"] == "p_vs_u_proxy"
        assert math.isfinite(result["score"])
        assert abs(result["score"] - fixtures[category]["MD-00510"]) < 1e-6
    assert category_clsm.resolve_category("something else") is None
    assert fnb_category.match_business_type("Café / Coffee Shop") == "Cafe / Coffee"
    unsupported = fnb_category.category_prediction(None, "MD-00510", business_type=None)
    assert unsupported["available"] is False
    assert unsupported["reason"]["code"] == "unsupported_category"


def test_shap_additivity_for_every_model():
    for category in EXPECTED:
        bundle = category_clsm.load(category)
        explanation = category_clsm.explain(
            _features("MD-00510", bundle.feature_names), category
        )
        assert explanation["available"] is True, explanation
        assert explanation["additivity_verified"] is True, explanation
        assert explanation["additivity_error"] < 1e-5
        assert explanation["output_space"] in {"log_odds", "probability"}
        assert len(explanation["top_contributions"]) == 8
        assert all(c["feature"] in bundle.feature_names for c in explanation["top_contributions"])


def test_superseded_multiclass_is_not_a_runtime_contract():
    assert not hasattr(category_clsm, "REQUIRED_ADDITIONS")
    assert "54" in category_clsm.MODEL_VERSION
    for artifact in category_clsm.ARTIFACTS.values():
        assert (category_clsm.ARTIFACT_DIR / artifact).is_file()
    src_ml = BACKEND / "src" / "sitewise" / "ml"
    assert not (src_ml / "category_aware.py").exists()
    assert not (src_ml / "sitewise_fnb_category_v2.joblib").exists()
    assert not (src_ml / "sitewise_fnb_category.joblib").exists()
