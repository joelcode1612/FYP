"""Authenticated read APIs for the single general location model."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import Session

from sitewise.core.exceptions import ModelUnavailableError
from sitewise.db.analytics_session import get_analytics_db
from sitewise.dependencies import CurrentUser
from sitewise.ml.model_loader import GENERAL_MODEL_DESCRIPTIVE_NAME, ModelLoader
from sitewise.ml.pu_expanded import expanded_prediction, expanded_scores_many
from sitewise.ml.pu_variant import resolve_variant
from sitewise.services.explanation_service import CATEGORY_LABELS, category_of
from sitewise.services.property_insights_service import PropertyInsightsService

router = APIRouter()
AnalyticsSession = Annotated[Session, Depends(get_analytics_db)]


@router.get("/model")
def model_metadata(_user: CurrentUser) -> dict:
    try:
        variant = resolve_variant()
        loaded = ModelLoader().load_cached()
    except ModelUnavailableError as exc:
        return {"available": False, "reason": str(exc), "research_only": True}
    return {
        **variant.as_dict(),
        "available": True,
        "model": variant.layer1_model,
        "descriptive_name": GENERAL_MODEL_DESCRIPTIVE_NAME,
        "feature_set": variant.layer1_model,
        "calibrated_probability": False,
        "features": [
            {"name": name, "category": category_of(name),
             "category_label": CATEGORY_LABELS.get(category_of(name), category_of(name))}
            for name in loaded.feature_names
        ],
    }


def _prediction(property_id: str, session: Session) -> dict:
    try:
        return expanded_prediction(session, property_id)
    except ModelUnavailableError as exc:
        return {"property_id": property_id, "available": False, "score": None,
                "reason": str(exc), "research_only": True}


@router.get("/properties/{property_id}/coverage")
def feature_coverage(property_id: str, session: AnalyticsSession, _user: CurrentUser) -> dict:
    vectors: dict[str, dict] = {}
    try:
        result = expanded_scores_many(session, [property_id], coverage_sink=vectors)[property_id]
    except ModelUnavailableError as exc:
        return {"property_id": property_id, "available": False, "reason": str(exc)}
    return {
        "property_id": property_id,
        "available": result["available"],
        "reason": result.get("reason"),
        **result.get("feature_coverage", {}),
        "values": vectors.get(property_id, {}).get("values", {}),
        "source": "expanded64_v2",
    }


@router.get("/properties/{property_id}/prediction")
def predict_catalog_property(property_id: str, session: AnalyticsSession, _user: CurrentUser) -> dict:
    return _prediction(property_id, session)


@router.get("/properties/{property_id}/explanation")
def explain_catalog_property(property_id: str, session: AnalyticsSession, _user: CurrentUser) -> dict:
    return PropertyInsightsService(session, analytics_session=session).insights(property_id)
