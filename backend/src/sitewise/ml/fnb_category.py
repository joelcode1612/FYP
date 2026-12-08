"""Business-Type Suitability via four INDEPENDENT 54-feature CLSM models.

The entrepreneur's selected business category selects exactly one model. The
four scores come from separately trained binary P-versus-U models and are NOT
comparable with each other: no softmax, ranking, "highest wins" rule or
calibration to business success is performed here.

P is an established outlet of the selected category; U is an *unlabelled*
commercial property, not a confirmed failure. The score is supplementary
geographical association evidence, never a success/profit probability and
never an input to the general location model or the primary recommendation.

The superseded four-class multiclass model is no longer loaded or called.
"""
from __future__ import annotations

import json
import math
import threading
from typing import Any

from sqlmodel import Session

from sitewise.ml import category_clsm
from sitewise.ml.feature_bridge import merge_bridge_features
from sitewise.ml.model_naming import CLSM
from sitewise.ml.property_features import FeatureResolutionError, PropertyFeatureRepository
from sitewise.ml.pu_expanded import merge_expanded_bridge_features

CATEGORY_MODEL_NAME = "sitewise_clsm_four_category_pu"
CATEGORY_MODEL_DESCRIPTIVE_NAME = f"{CLSM.descriptive_name} ({CLSM.abbreviation})"
CANONICAL_CATEGORIES: tuple[str, ...] = tuple(category_clsm.ARTIFACTS)

#: The ten competitor-count columns are display context only. They are not
#: inputs to any of the four models (self-inclusion leakage control).
COMPETITOR_CONTEXT_FEATURES: tuple[str, ...] = (
    "fnb_competitors_500m",
    "fnb_competitors_1000m",
    "cafe_count_500m",
    "cafe_count_1000m",
    "restaurant_count_500m",
    "restaurant_count_1000m",
    "fast_food_count_500m",
    "fast_food_count_1000m",
    "bakery_dessert_beverage_count_500m",
    "bakery_dessert_beverage_count_1000m",
)

_CACHE: dict[tuple[str, str, str, str], dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


def clear_category_cache() -> int:
    with _CACHE_LOCK:
        count = len(_CACHE)
        _CACHE.clear()
        return count


def match_business_type(value: str | None) -> str | None:
    """Map an entrepreneur-facing label onto one of the four CLSM categories."""
    return category_clsm.resolve_category(value)


def category_feature_names() -> list[str]:
    """The shared ordered 54-feature manifest (identical across the four models)."""
    return list(category_clsm.load("Restaurant").feature_names)


def validation_summary(meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Actual reproduced evaluation figures for the four final models.

    The archived grid results and the leave-one-state-out results are reported
    as development proxy ROC-AUC (P versus U); they are not business-category
    classification accuracy or business-success validation.
    """
    if meta is not None and "selected" in meta:
        return meta
    path = category_clsm.ARTIFACT_DIR.parent / "FINAL_54_EVALUATION.json"
    if not path.is_file():
        return {"available": False, "reason": "evaluation_results_unavailable"}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "available": True,
        "selected": payload.get("selected", []),
        "mean_grid_proxy_auc": payload.get("mean_grid_proxy_auc"),
        "protocol": "P_vs_U_proxy_ROC_AUC; geographic_grid + leave_one_state_out",
        "research_only": True,
    }


def competition_context(values: dict[str, Any]) -> dict[str, float]:
    """Competitor counts retained for display only — never model inputs."""
    out: dict[str, float] = {}
    for name in COMPETITOR_CONTEXT_FEATURES:
        raw = values.get(name)
        if raw is None:
            continue
        try:
            number = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            out[name] = number
    return out


def category_prediction(
    analytics_session: Session,
    property_id: str,
    *,
    business_type: str | None = None,
) -> dict[str, Any]:
    """Resolve the 54 features and evaluate ONLY the selected category model."""
    label = category_clsm.resolve_category(business_type)
    if label is None:
        return {
            "available": False,
            "model_version": category_clsm.MODEL_VERSION,
            "model_kind": "four_independent_54_feature_p_vs_u_category_models",
            "reason": {
                "code": "unsupported_category",
                "message": (
                    "Select one of the four supported F&B categories to receive "
                    "a category-specific geographical association."
                ),
            },
            "research_only": True,
        }

    bundle = category_clsm.load(label)
    cache_key = (
        category_clsm.MODEL_FAMILY,
        category_clsm.MODEL_VERSION,
        bundle.sha256,
        str(property_id),
        label,
    )
    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
    if cached is not None:
        return dict(cached)

    names = list(bundle.feature_names)
    resolution_features = list(names) + [
        n for n in COMPETITOR_CONTEXT_FEATURES if n not in names
    ]
    try:
        feature_bundle = PropertyFeatureRepository(analytics_session).get(
            str(property_id), resolution_features, source="catalog"
        )
        coverage = merge_bridge_features(
            feature_bundle, expected_features=resolution_features
        )
        coverage = merge_expanded_bridge_features(
            coverage, expected_features=resolution_features
        )
    except FeatureResolutionError as exc:
        return {
            "available": False,
            "model_version": category_clsm.MODEL_VERSION,
            "model_kind": "four_independent_54_feature_p_vs_u_category_models",
            "category": label,
            "reason": {"code": "features_unresolved", "message": str(exc)},
            "research_only": True,
        }
    except Exception as exc:  # noqa: BLE001 - fail closed, never fabricate
        return {
            "available": False,
            "model_version": category_clsm.MODEL_VERSION,
            "model_kind": "four_independent_54_feature_p_vs_u_category_models",
            "category": label,
            "reason": {
                "code": "features_unresolved",
                "message": f"{type(exc).__name__}: {exc}",
            },
            "research_only": True,
        }

    values = dict(coverage.values)
    association = category_clsm.evaluate(values, label)
    if association.get("available"):
        association["explanation"] = category_clsm.explain(values, label)
    result: dict[str, Any] = {
        "available": association.get("available") is True,
        "model_version": category_clsm.MODEL_VERSION,
        "model_kind": "four_independent_54_feature_p_vs_u_category_models",
        "category": label,
        "property_id": str(property_id),
        "category_location_association": association,
        "feature_coverage": {
            "available_features": sum(v is not None for v in values.values()),
            "feature_count": len(names),
            "missing_features": [n for n in names if values.get(n) is None],
            "flags": list(coverage.flags),
        },
        "competition_context_NOT_used_by_model": competition_context(values),
        "research_only": True,
    }
    if not result["available"]:
        result["reason"] = association.get("reason")
    with _CACHE_LOCK:
        _CACHE[cache_key] = dict(result)
    return result


def category_explanation(
    features: dict[str, Any], business_type: str | None = None
) -> dict[str, Any]:
    """SHAP explanation for the selected category's own model only."""
    return category_clsm.explain(features, business_type)
