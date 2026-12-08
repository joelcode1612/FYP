"""Canonical descriptive names for SiteWise models and geospatial services.

This module is descriptive only. It never loads an artifact, changes a feature
order, alters a score or renames a persistence identifier. Legacy identifiers
remain the runtime contract; the constants here are the names used in
documentation, API descriptions and user-facing methodology copy.

Compatibility rule: ``legacy_identifiers`` must keep every name that appears in
serialized artifacts, database columns/JSON keys, queue categories, API
payloads or historical scripts.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelIdentity:
    descriptive_name: str
    abbreviation: str
    legacy_identifiers: tuple[str, ...]
    artifact_filename: str
    model_version: str
    feature_count: int | None


@dataclass(frozen=True)
class ServiceIdentity:
    descriptive_name: str
    abbreviation: str
    legacy_identifiers: tuple[str, ...]


LSPM = ModelIdentity(
    descriptive_name="Location Suitability Prediction Model",
    abbreviation="LSPM",
    legacy_identifiers=("Expanded64", "Expanded64_v2", "expanded64_v2"),
    artifact_filename="Expanded64_v2.joblib",
    model_version="Expanded64_v2_candidate",
    feature_count=64,
)

CLSM = ModelIdentity(
    descriptive_name="Category-Specific Location Suitability Models",
    abbreviation="CLSM",
    legacy_identifiers=(
        "Four Category PU",
        "Final 54",
        "sitewise_clsm_four_category_pu",
        "2026_12_clsm_54_v1",
    ),
    artifact_filename="SiteWise_Four_Category_PU_FINAL_54.joblib",
    model_version="2026_12_clsm_54_v1",
    feature_count=54,
)

CLSM_BY_CATEGORY: dict[str, str] = {
    "Restaurant": "Restaurant Location Suitability Model",
    "Cafe / Coffee": "Café Location Suitability Model",
    "Bakery / Dessert / Beverage": (
        "Bakery, Dessert and Beverage Location Suitability Model"
    ),
    "Fast Food / Takeaway": "Fast Food and Takeaway Location Suitability Model",
}

PPRE = ModelIdentity(
    descriptive_name="Personalised Property Recommendation Engine",
    abbreviation="PPRE",
    legacy_identifiers=(
        "Five-Question Recommender V3",
        "Five Question Recommender V3",
        "five_question_recommender_v3",
        "sitewise_rule_based_5q_dosm_v3_2026_11_11",
        "recommender_v3",
    ),
    artifact_filename="recommender_v3.joblib",
    model_version="sitewise_rule_based_5q_dosm_v3_2026_11_11",
    feature_count=None,
)

LFES = ServiceIdentity(
    descriptive_name="Location Feature Enrichment Service",
    abbreviation="LFES",
    legacy_identifiers=(
        "Expanded64 enrichment",
        "expanded64_enrichment",
        "expanded64_worker",
    ),
)

GFE = ServiceIdentity(
    descriptive_name="Geospatial Feature Extractor",
    abbreviation="GFE",
    legacy_identifiers=(
        "Expanded64CoordinateExtractor",
        "expanded64_network",
        "expanded64_feature_definitions",
        "expanded64_display",
    ),
)

#: Descriptive label for the 70/30 final combination. The formula itself is
#: implemented in ``sitewise.domain.recommendation_scoring`` and is unchanged.
PPRE_FINAL_SCORE_FORMULA = (
    "Final Recommendation Score = "
    "(0.70 × Location Suitability Score) + "
    "(0.30 × Entrepreneur Preference Score)"
)

LEGACY_ALIASES: dict[str, str] = {
    "Expanded64": LSPM.descriptive_name,
    "Expanded64_v2": LSPM.descriptive_name,
    "expanded64": LSPM.descriptive_name,
    "Four Category PU": CLSM.descriptive_name,
    "Final 54": CLSM.descriptive_name,
    "Five-Question Recommender V3": PPRE.descriptive_name,
    "Five Question Recommender V3": PPRE.descriptive_name,
    "Expanded64 enrichment": LFES.descriptive_name,
    "Expanded64CoordinateExtractor": GFE.descriptive_name,
}
