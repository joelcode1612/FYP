"""Property-specific SHAP explanation for a persisted assessment.

The explanation is produced by the SAME artifact the assessment scores with —
``Expanded64_v2.joblib``, the single active general location model — over the
property's actual 64 resolved features. Nothing here is synthesised:

* the subject features come from ``PropertyFeatureRepository`` with per-value
  provenance;
* the SHAP background comes from a frozen export of real reference rows
  rows, never zero-filled or invented;
* additivity (``base_value + sum(contributions) == model output``) is checked
  before the payload is returned, so an explanation that does not reconstruct
  the score is refused rather than shown;
* the score is labelled a research positive-label association, never a
  business-success probability.

Every failure mode raises ``AssessmentError`` with a stable code, which the
assessment API turns into an honest "unavailable" state. No mock SHAP values
are ever returned.
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from sqlmodel import Session

from sitewise.core.exceptions import AssessmentError, ModelUnavailableError
from sitewise.db.models.ai_explanation import AiExplanation
from sitewise.db.models.assessment import Assessment
from sitewise.ml import shap_explainer as shap_explainer_module
from sitewise.ml.model_loader import GENERAL_MODEL_NAME, GENERAL_MODEL_SHA256, GENERAL_MODEL_VERSION, ModelLoader
from sitewise.ml.shap_explainer import ShapExplainer
from sitewise.services.explanation_cache import (
    ExplanationIdentity,
    cached_file_sha256,
    feature_digest,
    get_ready_raw,
    store_ready,
)

_log = logging.getLogger(__name__)

#: The explanation store could not be read at all (relation absent, permission
#: refused, connection lost). This is an infrastructure state, not a research
#: result: it says nothing about whether an explanation exists.
EXPLANATION_STORE_UNAVAILABLE = 'EXPLANATION_STORE_UNAVAILABLE'
#: The store was read and holds no row for this assessment. Stage 4 has not
#: produced one yet, which is the honest "not computed" state.
EXPLANATION_NOT_STORED = 'EXPLANATION_NOT_STORED'
#: The store was read and a row for this assessment was found.
EXPLANATION_STORED = 'EXPLANATION_STORED'

# Deterministic feature -> analysis category mapping. The five categories are
# the ones the evidence stage presents, so a contribution is always shown next
# to the measurement it belongs to.
_CATEGORY_RULES: tuple[tuple[str, str], ...] = (
    ("pop_", "population"),
    ("landscan_", "population"),
    # Walk-reachable population is an accessibility measure in the approved
    # baseline_47 grouping (7/14/13/3/10), not a catchment population figure.
    ("worldpop_walk_reachable_", "accessibility"),
    ("worldpop_", "population"),
    ("office_pois_", "demand_generators"),
    ("schools_count_", "demand_generators"),
    ("universities_", "demand_generators"),
    ("retail_pois_", "demand_generators"),
    ("malls_count_", "demand_generators"),
    ("hospitals_count_", "demand_generators"),
    ("supermarkets_count_", "demand_generators"),
    ("nearest_transit_walk_m", "accessibility"),
    ("nearest_major_road_m", "accessibility"),
    ("road_", "accessibility"),
    ("osm_walkway_", "accessibility"),
    ("transit_stops_", "accessibility"),
    ("weekday_", "accessibility"),
    ("walk_isochrone_", "accessibility"),
    ("drive_isochrone_", "accessibility"),
    ("parking_", "parking"),
    ("nearest_parking_", "parking"),
    ("fnb_competitors_", "competitors"),
    ("cafe_count_", "competitors"),
    ("restaurant_count_", "competitors"),
    ("fast_food_count_", "competitors"),
    ("bakery_dessert_", "competitors"),
    # 2026-11-15 expanded 64-feature contract: OSM residential
    # building-density / coverage measurements form their own category so the
    # page can show residential evidence separately from population totals.
    ("residential_", "residential"),
)

CATEGORY_ORDER = (
    "population",
    "demand_generators",
    "accessibility",
    "parking",
    "competitors",
    "residential",
)

CATEGORY_LABELS = {
    "population": "Population",
    "demand_generators": "Demand generators",
    "accessibility": "Accessibility and transportation",
    "parking": "Parking",
    "competitors": "Competitors",
    "residential": "Residential environment",
}

# Additivity tolerance. float64 permutation SHAP over <=47 features accumulates
# well below this; a larger gap means the explanation does not describe the
# score and must not be shown.
_ADDITIVITY_TOLERANCE = 1e-6


def category_of(feature: str) -> str:
    """The analysis category a model feature belongs to."""
    for prefix, category in _CATEGORY_RULES:
        if feature.startswith(prefix):
            return category
    # Unknown names are grouped explicitly rather than silently dropped, so a
    # future feature addition is visible instead of vanishing from the totals.
    return "other"


def group_contributions(contributions: dict[str, float]) -> list[dict]:
    """Signed per-category totals, in the evidence stage's order."""
    totals: dict[str, float] = {key: 0.0 for key in CATEGORY_ORDER}
    members: dict[str, list[str]] = {key: [] for key in CATEGORY_ORDER}
    other_total = 0.0
    other_members: list[str] = []
    for feature, value in contributions.items():
        category = category_of(feature)
        if category in totals:
            totals[category] += value
            members[category].append(feature)
        else:
            other_total += value
            other_members.append(feature)

    groups = [
        {
            "key": key,
            "label": CATEGORY_LABELS[key],
            "contribution": round(totals[key], 10),
            "feature_count": len(members[key]),
            "features": sorted(members[key]),
        }
        for key in CATEGORY_ORDER
        if members[key]
    ]
    if other_members:
        groups.append(
            {
                "key": "other",
                "label": "Other model features",
                "contribution": round(other_total, 10),
                "feature_count": len(other_members),
                "features": sorted(other_members),
            }
        )
    return groups


class ExplanationService:
    def __init__(self, session: Session, analytics_session: Session | None = None):
        self.session = session
        self.analytics = analytics_session

    # -- persistence --------------------------------------------------------

    def create(self, explanation: AiExplanation) -> AiExplanation:
        self.session.add(explanation)
        self.session.commit()
        self.session.refresh(explanation)
        return explanation

    # -- explanation --------------------------------------------------------

    def explain_assessment(self, assessment: Assessment) -> dict:
        """Genuine SHAP for one assessment's property, or a coded refusal."""
        if self.analytics is None:
            raise AssessmentError(
                "The analytics database is not configured, so model features "
                "cannot be resolved.",
                code="analytics_unavailable",
                status_code=503,
            )

        from sitewise.ml.pu_expanded import expanded_scores_many
        from sitewise.services.property_insights_service import _background_path, _reference_background_rows

        property_id = str(assessment.property_id)
        vectors: dict[str, dict[str, Any]] = {}
        try:
            loaded = ModelLoader().load_cached()
            prediction = expanded_scores_many(self.analytics, [property_id], coverage_sink=vectors)[property_id]
        except ModelUnavailableError as exc:
            raise AssessmentError(str(exc), code="model_unavailable", status_code=503) from exc
        if not prediction.get("available") or property_id not in vectors:
            raise AssessmentError(
                prediction.get("reason") or "Expanded64 v2 features are unavailable.",
                code="features_missing", status_code=409,
            )

        vector = vectors[property_id]
        features = vector["values"]
        background_file = _background_path()
        background = _reference_background_rows(loaded.feature_names, background_file)
        background_sha256 = cached_file_sha256(background_file)
        if not background or not background_sha256:
            raise AssessmentError("Expanded64 v2 SHAP background is unavailable.",
                                  code="shap_background_missing", status_code=409)
        identity = ExplanationIdentity(
            property_id=property_id, model_name=loaded.name,
            model_version=loaded.meta["model_variant"],
            artifact_sha256=GENERAL_MODEL_SHA256,
            feature_digest=feature_digest(features),
            background_sha256=background_sha256, background_size=len(background),
        )
        if self.session is not None:
            cached = get_ready_raw(self.session, identity.cache_key())
            if (cached and cached.get("artifact_sha256") == GENERAL_MODEL_SHA256
                    and cached.get("model_version") == GENERAL_MODEL_VERSION
                    and cached.get("additivity_ok") is True
                    and abs(float(cached["output"]) - prediction["score"]) <= _ADDITIVITY_TOLERANCE):
                payload = {**cached, "assessment_id": str(assessment.assessment_id)}
                self._persist(assessment, payload)
                return payload
            if not shap_explainer_module.process_warm():
                raise AssessmentError("SHAP is warming up. Retry shortly.",
                                      code="shap_pending", status_code=503)
        try:
            explained = ShapExplainer(model_name=loaded.name).explain(
                features, background=background,
                allowed_missing=frozenset(loaded.model.imputable_features),
            )
        except ModelUnavailableError as exc:
            raise AssessmentError(str(exc), code="shap_unavailable", status_code=503) from exc

        contributions: dict[str, float] = explained["contributions"]
        base_value = float(explained["baseline_association"])
        output = float(explained["positive_label_association"])
        reconstructed = base_value + sum(contributions.values())

        if max(abs(reconstructed - output), abs(output - prediction["score"])) > _ADDITIVITY_TOLERANCE:
            raise AssessmentError(
                "The SHAP contributions do not reconstruct the model output "
                f"(base {base_value:.6f} + contributions {reconstructed:.6f} "
                f"!= output {output:.6f}), so the explanation is withheld.",
                code="shap_inconsistent",
                status_code=500,
            )

        ranked = sorted(contributions.items(), key=lambda kv: kv[1])
        payload = {
            "property_id": assessment.property_id,
            "assessment_id": str(assessment.assessment_id),
            "available": True,
            "model": explained.get("model"),
            "model_version": GENERAL_MODEL_VERSION,
            "artifact_sha256": GENERAL_MODEL_SHA256,
            "feature_set": GENERAL_MODEL_NAME,
            "feature_count": len(loaded.feature_names),
            "explainer": explained.get("explainer"),
            "score_meaning": explained.get("score_meaning")
            or "research_positive_label_association_NOT_business_success_probability",
            "research_only": True,
            "base_value": base_value,
            "output": output,
            "reconstructed": reconstructed,
            "additivity_ok": True,
            "background_size": explained.get("background_size"),
            "contributions": contributions,
            # The exact resolved values the contributions were computed from,
            # so a read-only consumer never pairs them with re-measured data.
            "values": dict(features),
            "groups": group_contributions(contributions),
            "strongest_negative": [
                {"feature": name, "contribution": value} for name, value in [(name, value) for name, value in ranked if value < 0][:5]
            ],
            "strongest_positive": [
                {"feature": name, "contribution": value}
                for name, value in [(name, value) for name, value in reversed(ranked) if value > 0][:5]
            ],
            "missing_features": prediction.get("missing_features", []),
            "flags": vector["flags"],
            "value_sources": vector["sources"],
        }

        self._persist(assessment, payload)
        # Persist the validated core so restarts (and later assessments of the
        # same property against the same background) serve it immediately.
        if self.session is not None:
            try:
                store_ready(self.session, identity, payload)
            except Exception:  # noqa: BLE001 - persistence must never void a valid result
                pass
        return payload

    def latest_for_assessment(self, assessment: Assessment) -> dict | None:
        """The newest persisted explanation that belongs to this assessment.

        Kept for callers that only need the payload. It discards the read state;
        use :meth:`latest_for_assessment_with_state` when the difference between
        "the store is unreadable" and "nothing is stored" has to be reported.
        """
        payload, _state = self.latest_for_assessment_with_state(assessment)
        return payload

    def latest_for_assessment_with_state(
            self, assessment: Assessment) -> tuple[dict | None, str]:
        """The stored explanation, and the state of the store that answered.

        Recomputing permutation SHAP on every report read would be wasteful, so
        the report reuses the stored payload. The row is only accepted when its
        embedded ``assessment_id`` matches, which is what keeps one
        assessment's explanation from being shown against another property.

        Three outcomes are reported separately because they mean different
        things and a single ``None`` conflated them:

        ``EXPLANATION_STORE_UNAVAILABLE``
            The read failed. Nothing can be said about whether an explanation
            exists. This is not "absent", and a report must not render it as a
            measured absence.
        ``EXPLANATION_NOT_STORED``
            The read succeeded and found no row for this assessment: Stage 4 has
            not produced one yet.
        ``EXPLANATION_STORED``
            A matching row was found.

        An unreadable store is reported as an infrastructure state rather than
        raised, because a missing store cannot make the rest of an assessment
        unreadable. The read runs inside a SAVEPOINT so a failed statement
        cannot abort the caller's transaction: without it PostgreSQL leaves the
        session in ``InFailedSqlTransaction`` and every later statement in the
        same request fails too.
        """
        import json

        from sqlalchemy.exc import SQLAlchemyError
        from sqlmodel import select

        try:
            with self.session.begin_nested():
                rows = self.session.exec(
                    select(AiExplanation)
                    .where(AiExplanation.user_id == assessment.user_id)
                    .order_by(AiExplanation.created_at.desc())
                    .limit(20)
                ).all()
        except SQLAlchemyError as exc:
            _log.warning(
                'explanation store unreadable for assessment %s: %s',
                assessment.assessment_id,
                exc,
            )
            return None, EXPLANATION_STORE_UNAVAILABLE
        for row in rows:
            try:
                content = json.loads(row.content)
            except (TypeError, ValueError):
                continue
            if (content.get("assessment_id") == str(assessment.assessment_id)
                    and content.get("property_id") == assessment.property_id
                    and content.get("model") == GENERAL_MODEL_NAME
                    and content.get("model_version") == GENERAL_MODEL_VERSION
                    and content.get("artifact_sha256") == GENERAL_MODEL_SHA256):
                return content, EXPLANATION_STORED
        return None, EXPLANATION_NOT_STORED

    def _persist(self, assessment: Assessment, payload: dict) -> None:
        """Store the explanation content; a storage failure never voids it."""
        import json

        try:
            self.create(
                AiExplanation(
                    user_id=assessment.user_id,
                    content=json.dumps(payload, default=str),
                )
            )
        except Exception:  # noqa: BLE001 - the response is still valid
            self.session.rollback()
