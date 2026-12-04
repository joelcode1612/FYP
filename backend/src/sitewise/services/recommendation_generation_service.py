"""Layer 2 + Layer 3 orchestration for personalised recommendations.

Pipeline
========
1. Read the AUTHENTICATED entrepreneur's saved preferences (never a request id).
2. Read eligible research-catalogue candidates with verified field mappings.
3. Resolve and score the Layer 1 PU input with the expanded 64-feature model.
4. Apply eligibility filters, then the versioned rule-based Layer 2 scoring.
5. Rank deterministically and persist the batch in PostgreSQL.
6. On demand, produce two SEPARATED explanations:
     A. a SHAP explanation of the research PU model only, and
     B. the Layer 2 rule engine's own reasons / cautions.
   SHAP is never used to justify a rule it did not calculate.

No trained ``recommender.joblib`` exists in this repository or in the supplied
packages; Layer 2 is explicitly rule-based. See ``LIMITATIONS`` below.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import uuid
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlmodel import Session

from sitewise.core.logging import logger
from sitewise.domain.recommendation_scoring import (
    SCORE_MEANING,
    SCORING_CONFIG,
    SCORING_CONFIG_V3,
    PropertyCandidate,
    eligibility_failures,
    preference_profile_from,
    rank_candidates,
    score_candidate,
)
from sitewise.ml import shap_explainer as shap_explainer_module
from sitewise.ml.model_loader import GENERAL_MODEL_SHA256, GENERAL_MODEL_VERSION, ModelLoader
from sitewise.ml.pu_variant import resolve_variant
from sitewise.ml.pu_expanded import (
    active_artifact_sha256,
    active_expanded_model_name,
    expanded_scores_many,
)
from sitewise.ml.sitewise_recommender_v3 import load_snapshot
from sitewise.repositories.generated_recommendation_store import (
    DatabaseRecommendationStore,
    GeneratedRecommendationStore,
)
from sitewise.repositories.recommendation_candidate_repository import (
    RecommendationCandidateRepository,
)
from sitewise.services.preferences_service import PreferencesService
from sitewise.services.explanation_cache import (
    ExplanationIdentity,
    cached_file_sha256,
    feature_digest,
    get_ready_raw,
    store_ready,
)

LIMITATIONS: tuple[str, ...] = (
    (
        "Layer 1 is an uncalibrated P-vs-U association index, not a calibrated "
        "probability of commercial success, profitability or survival."
    ),
    (
        "Layer 2 is a transparent RULE-BASED engine, not a trained recommender. "
        "No trained recommender.joblib exists in the repository or supplied packages."
    ),
    (
        "The 70/30 combination and all component weights are a configurable "
        "research baseline; they have NOT been fitted to or validated against "
        "business outcomes."
    ),
    (
        "Catalogue availability is UNKNOWN_NOT_VERIFIED for every research row. "
        "These are research candidates, NOT confirmed available listings; pending "
        "verification fyp.rental_properties rows are excluded entirely."
    ),
    (
        "Generated results persist in PostgreSQL (recommendation_result, one "
        "row per ranked property with its payload and preference snapshot "
        "context) and survive restarts and worker boundaries; the process-local "
        "store remains available only for isolated tests."
    ),
)


def _artifact_sha256(filename: str | None) -> str | None:
    if not filename:
        return None
    artifact_root = Path(__file__).resolve().parents[1] / "ml"
    artifact_path = (artifact_root / Path(filename).name).resolve()
    if artifact_root not in artifact_path.parents or not artifact_path.is_file():
        return None
    try:
        return hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    except OSError:
        return None


# Permutation SHAP over 47 features and the 25 real background rows is
# expensive (~1 minute for the first property). Cache the VERIFIED payload per
# property/model so repeated explanation reads are cheap. Failures are NOT
# cached, so a transient database problem can recover on the next request.


def _feature_labels(shap_payload: dict[str, Any] | None) -> dict[str, str]:
    """Plain-English labels for the features actually present in a SHAP payload.

    Reuses the single 47-feature label map owned by
    :mod:`sitewise.services.property_insights_service` rather than keeping a
    second copy that could drift. Imported lazily to avoid a module cycle, and
    a missing map degrades to an empty dict - a client then falls back to the
    technical name instead of the endpoint failing.
    """
    if not shap_payload:
        return {}
    try:
        from sitewise.services.property_insights_service import FEATURE_LABELS
    except Exception:  # noqa: BLE001 - labels are presentation, never fatal
        return {}
    names = set((shap_payload.get("contributions") or {}).keys())
    return {name: FEATURE_LABELS[name] for name in sorted(names) if name in FEATURE_LABELS}


class RecommendationGenerationService:
    """Application service: framework-free orchestration over domain + repos."""

    def __init__(
        self,
        app_session: Session,
        analytics_session: Session,
        store: GeneratedRecommendationStore | DatabaseRecommendationStore | None = None,
    ):
        self.app_session = app_session
        self.analytics_session = analytics_session
        self.preferences = PreferencesService(app_session)
        self.candidates = RecommendationCandidateRepository(analytics_session)
        # Default to the DURABLE PostgreSQL store: generated batches must
        # survive a backend restart and cross uvicorn worker boundaries
        # (Phase 5). The process-local store remains injectable for tests.
        self.store = store if store is not None else DatabaseRecommendationStore(app_session)

    # ------------------------------------------------------------- generation
    @staticmethod
    def _inputs_hash(
        profile: Any,
        limit: int,
        state: str | None,
        property_ids: list[str] | None,
        *,
        layer1_key: str,
        layer1_version: str | None,
        engine_version: str,
        artifact_digest: str | None = None,
    ) -> str:
        """Stable hash of every input that can change the ranked output.

        Covers the normalised preference profile, the request filters, the
        Layer-2 engine version, AND the Layer-1 variant + artifact version -
        a preference edit, a different limit, a new scoring version or a
        model-variant switch all produce a different hash, so a cached batch
        can never be served for changed inputs (cache invalidation on model,
        preference or calibration change).
        """
        material = json.dumps(
            {
                "profile": profile.as_dict(),
                "limit": limit,
                "state": state,
                "property_ids": sorted(property_ids or []),
                "scoring_version": engine_version,
                "layer1_variant": layer1_key,
                "layer1_version": layer1_version,
                "layer1_artifact_sha256": artifact_digest,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def generate(
        self,
        user_id: uuid.UUID,
        *,
        limit: int = 20,
        state: str | None = None,
        property_ids: list[str] | None = None,
        refresh: bool = False,
    ) -> dict[str, Any]:
        """Score and rank the eligible catalogue for one entrepreneur.

        ``property_ids`` optionally narrows the search to a shortlist (useful
        for regenerating an explanation for one known property). It can only
        RESTRICT the eligible set - it never adds a property that failed the
        repository's verification / availability exclusions.

        If nothing that influences the output has changed since the user's
        most recent batch (preferences, filters, scoring version), the stored
        batch is returned without recomputing (``reused_existing_batch``).
        """
        limit = max(1, min(int(limit), 100))
        variant = resolve_variant()
        artifact_digest = _artifact_sha256(variant.artifact)
        payload = self.preferences.payload(user_id)
        stored = payload.get("preferences")
        profile = preference_profile_from(stored)
        # Layer-2 engine follows the stored preferences' schema version: v3
        # (five-question) answers score with the V3 rule engine whose
        # calibration is verified against RECOMMENDER_V3.joblib. v1/v2
        # records keep the original engine and are never re-interpreted.
        recommender = None
        if profile.preferences_version == 3:
            recommender = load_snapshot()
            engine_version = SCORING_CONFIG_V3.version
        else:
            engine_version = SCORING_CONFIG.version
        inputs_hash = self._inputs_hash(
            profile,
            limit,
            state,
            property_ids,
            layer1_key=variant.key,
            layer1_version=variant.version,
            engine_version=engine_version,
            artifact_digest=artifact_digest,
        )

        existing = None if refresh else self.store.latest(user_id)
        if existing and existing.get("results") and all(
            self._has_expanded_score(row) for row in existing["results"]
        ):
            first = existing["results"][0]
            if first.get("generation_inputs_hash") == inputs_hash:
                return self._reused_response(user_id, existing, profile, stored, payload, variant)

        rows = self.candidates.list_candidates(
            max_rent=profile.max_rent_myr,
            min_size=profile.min_floor_area_sqft,
            state=state,
        )
        # Owner/agent listings without an imported research-catalogue key are
        # still canonical properties. Include only approved, published rows;
        # the repository enforces those lifecycle conditions and maps their
        # geospatial evidence through the same candidate contract. Imported
        # catalogue-backed rows remain represented by the research view, so
        # this cannot add a second copy of the same listing.
        operational_ids = self.analytics_session.execute(
            text("""
                SELECT id::text
                FROM fyp.rental_properties
                WHERE catalogue_id IS NULL
                  AND is_published IS TRUE
                  AND verification_status = 'approved'
                  AND (:max_rent IS NULL OR rental_price <= :max_rent)
                  AND (:min_size IS NULL OR size_sqft >= :min_size)
                  AND (:state IS NULL OR state ILIKE :state)
                ORDER BY id
            """),
            {
                "max_rent": profile.max_rent_myr,
                "min_size": profile.min_floor_area_sqft,
                "state": f"%{state.strip()}%" if state else None,
            },
        ).scalars().all()
        if operational_ids:
            rows.extend(
                self.candidates.list_operational_candidates(
                    [str(pid) for pid in operational_ids],
                    operational_session=self.analytics_session,
                )
            )
        shortlist: set[str] | None = None
        if property_ids is not None:
            shortlist = {str(pid).strip() for pid in property_ids if str(pid).strip()}
            rows = [row for row in rows if str(row.get("property_id")) in shortlist]

        rejections: Counter[str] = Counter()
        scored: list[Any] = []
        unavailable: list[dict[str, Any]] = []
        scores = expanded_scores_many(
            self.analytics_session, [str(row["property_id"]) for row in rows],
            refresh=refresh,
        )
        inferred_count = 0
        for row in rows:
            candidate = PropertyCandidate.from_row(row)
            prediction = scores.get(str(candidate.property_id), {})
            if not prediction.get("available"):
                rejections[f"{variant.key}_inference_unavailable"] += 1
                if len(unavailable) < 10:
                    coverage = prediction.get("feature_coverage") or {}
                    unavailable.append({
                        "property_id": candidate.property_id,
                        "missing_features": coverage.get("missing_features", []),
                        "inference_state": prediction.get("inference_state"),
                    })
                continue
            candidate = replace(
                candidate,
                pu_association_score=float(prediction["score"]),
                pu_score_source=variant.score_source,
                pu_feature_set=variant.key,
                pu_model_method="live_inference",
            )
            inferred_count += 1
            failures = eligibility_failures(candidate, profile)
            if failures:
                for reason in failures:
                    rejections[reason] += 1
                continue
            try:
                if recommender is not None:
                    scored.append(
                        recommender.score_preference(
                            profile,
                            candidate,
                            config=SCORING_CONFIG_V3,
                            layer1_model=variant.layer1_model,
                        )
                    )
                else:
                    item = score_candidate(candidate, profile, config=SCORING_CONFIG)
                    if item.layer1_model != variant.layer1_model:
                        item = replace(item, layer1_model=variant.layer1_model)
                    scored.append(item)
            except ValueError as exc:
                # Fail closed on an invalid PU score or out-of-range component:
                # never substitute a demonstration value.
                logger.warning(
                    "Skipping recommendation candidate %s: %s", row.get("property_id"), exc
                )
                rejections["scoring_failed_closed"] += 1

        ranked = rank_candidates(scored)
        top = ranked[:limit]
        candidate_summary = {
            "catalogue_rows_read": len(rows),
            "eligible": len(ranked),
            "returned": len(top),
            "rejected": len(rows) - len(ranked),
            "rejection_reasons": dict(sorted(rejections.items())),
            "pre_filters": {
                "max_rent_myr": profile.max_rent_myr,
                "min_floor_area_sqft": profile.min_floor_area_sqft,
                "state": state,
                "property_ids": sorted(shortlist) if shortlist is not None else None,
            },
            "limit": limit,
            "layer1_variant": variant.key,
            "layer1_model": variant.layer1_model,
            "layer2_engine_version": engine_version,
            # Variant-agnostic key for new clients; the legacy key stays only
            # for the deployed Expanded64 response shape.
            "layer1_coverage": {
                "scored_live_inference": inferred_count,
                "unavailable_examples": unavailable,
            },
            **({"expanded64_coverage": {
                "scored_live_inference": inferred_count,
                "unavailable_examples": unavailable,
            }} if variant.key == "expanded64" else {}),
            "ranking": "final_score desc, preference_match_score desc, "
                       "pu_association_score desc, property_id asc",
        }
        payloads = []
        for item in top:
            item_dict = item.as_dict()
            # Pin artifact identity per result. This lets later SHAP calls load
            # the same model version that actually supplied the ranking score.
            item_dict["model"]["version"] = variant.version
            item_dict["model"]["artifact"] = variant.artifact
            item_dict["model"]["feature_count"] = variant.feature_count
            item_dict["model"]["artifact_sha256"] = artifact_digest
            item_dict["model"]["score_source_mode"] = "live_inference"
            item_dict["model"]["production_ready"] = variant.production_ready
            # Batch-level provenance travels on every stored row so an
            # unchanged-input reuse can reconstruct the full response.
            item_dict["generation_inputs_hash"] = inputs_hash
            item_dict["batch_summary"] = candidate_summary
            payloads.append(item_dict)
        batch = self.store.save_batch(user_id, payloads)

        return {
            "user_id": str(user_id),
            "batch_id": batch["batch_id"],
            "generated_at": batch["generated_at"],
            "status": "ok" if top else "no_eligible_properties",
            "reused_existing_batch": False,
            "preferences": {
                "saved": bool(stored),
                "updated_at": payload.get("updated_at"),
                "profile": profile.as_dict(),
                "note": (
                    None if stored else
                    "No saved preferences. Only components measurable from the "
                    "property's own verified features were scored; all "
                    "preference-dependent components are reported as unknown, "
                    "never as zero."
                ),
            },
            "model": self._model_section(variant, artifact_digest),
            "layer2": self._layer2_section(recommender),
            "scoring": self._scoring_section(recommender),
            "candidate_summary": candidate_summary,
            "results": batch["results"],
            "explanation_endpoint": (
                "GET /api/v1/recommendations/{result_id}/explanation"
            ),
            "limitations": list(LIMITATIONS),
        }

    # ------------------------------------------------------------ sections
    @staticmethod
    def _model_section(
        variant: Any, artifact_digest: str | None = None
    ) -> dict[str, Any]:
        """Layer-1 section describing the ACTIVE PU variant."""
        section = variant.as_dict()
        section["artifact_sha256"] = artifact_digest or _artifact_sha256(variant.artifact)
        section["used_for_ranking"] = True
        return section

    @staticmethod
    def _layer2_section(recommender: Any | None) -> dict[str, Any]:
        """Layer-2 section for the engine actually used by this batch."""
        if recommender is not None:
            describe = recommender.describe()
            return {
                "engine": "rule_based_5q_v3",
                "trained_recommender": False,
                "config_version": SCORING_CONFIG_V3.version,
                "status": (
                    "Five-question V3 rule engine. The calibration constants are "
                    "restored from the supplied RECOMMENDER_V3.joblib snapshot and "
                    "verified field-by-field at load time; the package's original "
                    ".py source was not supplied, so the deterministic rules are a "
                    "documented reconstruction anchored on the snapshot's own "
                    "values. Nothing here is a trained model output."
                ),
                "calibration": describe.get("calibration"),
                "training_data_needed": [
                    "Per-entrepreneur preference snapshots linked to a decision",
                    (
                        "Observed outcomes (shortlist, viewing, lease signed, outlet "
                        "survival/revenue) with explicit negative feedback"
                    ),
                    "Consent, de-identification and a time-based train/test split",
                    (
                        "Offline evaluation (NDCG / MAP / CTR calibration) before "
                        "replacing the research baseline weights"
                    ),
                ],
            }
        return {
            "engine": "rule_based",
            "trained_recommender": False,
            "status": (
                "No genuine trained Layer 2 recommender.joblib was found in "
                "the repository or the supplied training/SHAP packages. None "
                "was fabricated; a transparent versioned scoring engine is used."
            ),
            "training_data_needed": [
                "Per-entrepreneur preference snapshots linked to a decision",
                (
                    "Observed outcomes (shortlist, viewing, lease signed, outlet "
                    "survival/revenue) with explicit negative feedback"
                ),
                "Consent, de-identification and a time-based train/test split",
                (
                    "Offline evaluation (NDCG / MAP / CTR calibration) before "
                    "replacing the research baseline weights"
                ),
            ],
        }

    @staticmethod
    def _scoring_section(recommender: Any | None) -> dict[str, Any]:
        if recommender is not None:
            section = SCORING_CONFIG_V3.as_dict()
            section["engine"] = "rule_based_5q_v3"
            section["calibration"] = recommender.describe().get("calibration")
            return section
        return SCORING_CONFIG.as_dict()

    def _reused_response(
        self,
        user_id: uuid.UUID,
        existing: dict[str, Any],
        profile: Any,
        stored: dict[str, Any] | None,
        payload: dict[str, Any],
        variant: Any,
    ) -> dict[str, Any]:
        """Return the stored batch unchanged when no input hash changed.

        Identical response shape to a fresh generation except
        ``reused_existing_batch`` is True and no catalogue scan or scoring
        pass runs.
        """
        recommender = load_snapshot() if profile.preferences_version == 3 else None
        results = existing["results"]
        first = results[0]
        return {
            "user_id": str(user_id),
            "batch_id": existing["batch_id"],
            "generated_at": existing["generated_at"],
            "status": "ok" if results else "no_eligible_properties",
            "reused_existing_batch": True,
            "preferences": {
                "saved": bool(stored),
                "updated_at": payload.get("updated_at"),
                "profile": profile.as_dict(),
                "note": (
                    None if stored else
                    "No saved preferences. Only components measurable from the "
                    "property's own verified features were scored; all "
                    "preference-dependent components are reported as unknown, "
                    "never as zero."
                ),
            },
            "model": self._model_section(variant),
            "layer2": self._layer2_section(recommender),
            "scoring": self._scoring_section(recommender),
            "candidate_summary": first.get("batch_summary") or {},
            "results": results,
            "explanation_endpoint": (
                "GET /api/v1/recommendations/{result_id}/explanation"
            ),
            "limitations": list(LIMITATIONS),
        }

    @staticmethod
    def _has_expanded_score(row: dict[str, Any]) -> bool:
        """Accept only a generated score from the pinned general artifact."""
        model = row.get("model") or {}
        return (
            model.get("name") == active_expanded_model_name()
            and model.get("version") == GENERAL_MODEL_VERSION
            and model.get("feature_count") == 64
            and model.get("artifact_sha256") == active_artifact_sha256() == GENERAL_MODEL_SHA256
            and model.get("score_source_mode") == "live_inference"
        )

    def latest(self, user_id: uuid.UUID) -> dict[str, Any]:
        batch = self.store.latest(user_id)
        if batch and not all(self._has_expanded_score(row) for row in batch["results"]):
            batch = None
        return {
            "user_id": str(user_id),
            "available": batch is not None,
            "batch": batch,
            "note": (
                None if batch else
                "No generated batch stored yet for this account. Call POST "
                "/api/v1/recommendations/generate. Results persist in "
                "PostgreSQL and remain available after a restart."
            ),
        }

    # ------------------------------------------------------------ explanation
    def explain(self, result_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any] | None:
        """Two separated explanation sections; SHAP is optional."""
        record = self.store.get(result_id, user_id)
        if record is None or not self._has_expanded_score(record):
            return None

        base_explanation = record.get("explanation") or {}
        ranked_model = record.get("model") or {}
        model_name = ranked_model["name"]
        model_version = ranked_model["version"]
        expected_artifact_sha256 = ranked_model["artifact_sha256"]
        # Only the vector- and background-bound cache in _resolve_shap is served.
        shap_payload, shap_status = self._resolve_shap(
            record["property_id"], float(ranked_model["association_score"]),
            model_name=model_name, model_version=model_version,
        )
        if shap_payload is not None:
            if (
                shap_payload.get("artifact_sha256") != expected_artifact_sha256
                or (shap_payload.get("relation_to_recommendation") or {}).get("scores_agree") is not True
            ):
                shap_payload = None
                shap_status = {
                    "available": False,
                    "reason": "The explanation does not match the saved PU score and artifact.",
                }
            else:
                self.store.attach_shap(result_id, user_id, shap_payload, shap_status)

        personalisation = record["personalisation"]
        personalised = {
            "engine": "rule_based",
            # The engine version is whatever actually scored this row (the
            # five-question V3 engine for v3 preferences). Hardcoding the
            # baseline config here would mislabel a V3 result as v1/v2.
            "config_version": (
                personalisation.get("config_version") or SCORING_CONFIG.version
            ),
            "preference_reasons": base_explanation.get("preference_reasons", []),
            "cautions": base_explanation.get("cautions", []),
            "preference_match_score": record["personalisation"]["preference_match_score"],
            "components": record["personalisation"]["components"],
            "component_status": record["personalisation"]["component_status"],
            "component_details": record["personalisation"]["component_details"],
            "coverage": record["personalisation"]["coverage"],
            "final_score": record["final_recommendation"]["score"],
            "rank": record["final_recommendation"]["rank"],
            "listing_verification": record["property"]["verification"],
            "explanation_method": (
                "These reasons, evidence values and cautions come directly from "
                "the Layer 2 rule engine's own component calculations. SHAP is "
                "NOT used to explain any rule, preference or filter."
            ),
        }
        pu_section = {
            "available": shap_payload is not None,
            "shap": shap_payload,
            "reason": shap_status.get("reason"),
            "note": (
                "SHAP in this section explains ONLY the research PU model's "
                "positive-label association score. It is not a personalised "
                "recommendation explanation and not a business-outcome prediction."
            ),
        }
        return {
            "result_id": str(result_id),
            "batch_id": record.get("batch_id"),
            "user_id": str(user_id),
            "property_id": record["property_id"],
            # The entrepreneur's selected business, from the SAME stored
            # preferences the recommendations pipeline ranks with. Surfaced so
            # the property-detail page can name the business it explains
            # without guessing it from the PU score or a query parameter.
            "selected_business": self._selected_business(user_id),
            # The stored property block, so the explanation surface can name
            # the unit it explains and link onward without a second request.
            # It carries the canonical id, the verified listing reference and
            # the verification state - never a promise of availability.
            "property": record.get("property") or {},
            "generated_at": record.get("generated_at"),
            "model": record["model"],
            "personalisation": record["personalisation"],
            "final_recommendation": record["final_recommendation"],
            "explanation": {
                "preference_reasons": base_explanation.get("preference_reasons", []),
                "cautions": base_explanation.get("cautions", []),
                "shap": shap_payload,
                "shap_status": shap_status,
                "score_meaning": SCORE_MEANING,
                # Plain-English names for every model feature, so no client has
                # to render a raw column name such as ``pop_500m`` or duplicate
                # a 47-entry map of its own. Only features present in the
                # deployed feature set are included.
                "feature_labels": _feature_labels(shap_payload),
                "sections": {
                    "pu_research_explanation": pu_section,
                    "personalised_recommendation_explanation": personalised,
                },
            },
        }

    def _selected_business(self, user_id: uuid.UUID) -> dict[str, Any]:
        """The entrepreneur's saved business type, or an explicit unsaved state.

        Read from the one stored preferences record the recommendations
        pipeline itself uses - never inferred from the property, the PU score
        or the request. A preference read failure degrades to ``saved: False``
        rather than failing the whole explanation.
        """
        try:
            payload = self.preferences.payload(user_id)
            stored = payload.get("preferences")
            profile = preference_profile_from(stored)
        except Exception:  # pragma: no cover - defensive, never blocks explain
            logger.warning("selected_business preference read failed", exc_info=True)
            return {"saved": False, "business_category": None, "fnb_concept": None}
        return {
            "saved": bool(payload.get("saved")) and bool(stored),
            "business_category": profile.business_category,
            "fnb_concept": profile.fnb_concept,
            "service_model": profile.service_model,
            "preferences_version": profile.preferences_version,
            # The entrepreneur's own saved inputs, from the SAME profile the
            # ranking scored — a read-only echo for the property-detail
            # comparison rows, so no client re-derives or re-reads preferences.
            "saved_inputs": {
                "max_rent_myr": profile.max_rent_myr,
                "min_rent_myr": profile.min_rent_myr,
                "min_floor_area_sqft": profile.min_floor_area_sqft,
                "max_floor_area_sqft": profile.max_floor_area_sqft,
                "preferred_property_types": list(profile.preferred_property_types),
                "target_customers": list(profile.target_customers),
                "customer_access_mode": profile.customer_access_mode,
                "preferred_states": list(profile.preferred_states),
                "preferred_districts": list(profile.preferred_districts),
                "parking_requirements": list(profile.parking_requirements),
                "competition_tolerance": profile.competition_tolerance,
            },
            # Present tense matters: this is the CURRENTLY saved preference.
            "note": (
                None
                if payload.get("saved")
                else "No saved preferences on the account, so the selected "
                "business is unavailable."
            ),
        }

    # ------------------------------------------------------------- SHAP internals
    def _resolve_shap(
        self,
        property_id: str,
        pu_score: float,
        *,
        model_name: str,
        model_version: str | None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        """Explain the exact v2 vector used for the ranked association score."""
        if model_name != active_expanded_model_name() or model_version != GENERAL_MODEL_VERSION:
            return None, {"available": False, "reason": "Generate new recommendations using Expanded64 v2."}
        try:
            loaded = ModelLoader().load_cached(model_name)
        except Exception as exc:  # noqa: BLE001 - optional subsystem: fail closed, never 500
            return None, {
                "available": False,
                "reason": f"Ranked PU model could not be loaded for SHAP: {exc}",
            }

        artifact_path = Path(__file__).resolve().parents[1] / "ml" / str(
            loaded.meta.get("artifact_filename") or ""
        )
        # mtime-keyed checksum: identical bytes reuse the previous hash, a
        # replaced artifact invalidates automatically.
        artifact_sha256 = cached_file_sha256(artifact_path)
        if artifact_sha256 is None:
            return None, {
                "available": False,
                "reason": "The exact ranked artifact bytes could not be verified for SHAP.",
            }
        resolved_model_version = str(
            model_version or loaded.meta.get("version") or loaded.meta.get("model_version")
            or loaded.meta.get("feature_set") or "unspecified"
        )

        from sitewise.services.property_insights_service import _background_path, _reference_background_rows

        vectors: dict[str, dict[str, Any]] = {}
        prediction = expanded_scores_many(
            self.analytics_session, [property_id], coverage_sink=vectors,
        ).get(property_id, {})
        if not prediction.get("available") or property_id not in vectors:
            return None, {"available": False, "reason": "The ranked v2 input vector is unavailable."}
        features = vectors[property_id]["values"]
        provenance = "Exact Expanded64 v2 inference inputs"
        background_file = _background_path("expanded64")
        background = _reference_background_rows(loaded.feature_names, background_file)
        background_sha256 = cached_file_sha256(background_file)
        background_label = background_file.name
        if not background or not background_sha256:
            return None, {"available": False, "reason": "Expanded64 v2 SHAP background is unavailable."}

        # -- persistent validated-SHAP cache ---------------------------------
        # Identity: property + ranked model name/version + artifact checksum +
        # RESOLVED feature-vector digest + background checksum + method. The
        # exact 47-feature vector is resolved above, so a changed feature row
        # yields a different key and can never serve a stale explanation.
        persistent_identity = ExplanationIdentity(
            property_id=property_id,
            model_name=model_name,
            model_version=resolved_model_version,
            artifact_sha256=artifact_sha256,
            feature_digest=feature_digest(features),
            background_sha256=background_sha256,
            background_size=len(background),
        )
        persistent_key = persistent_identity.cache_key()
        cached_payload = None
        if self.app_session is not None:
            candidate = get_ready_raw(self.app_session, persistent_key)
            if (
                candidate is not None
                and candidate.get("model_name") == model_name
                and candidate.get("artifact_sha256") == artifact_sha256
                and candidate.get("reconstruction_verified") is True
            ):
                cached_payload = candidate
        if cached_payload is not None:
            payload = copy.deepcopy(cached_payload)
            relation = payload.get("relation_to_recommendation") or {}
            relation["recommendation_pu_score"] = pu_score
            relation["scores_agree"] = (
                abs(float(payload.get("score", 0.0)) - pu_score) <= 1e-6
            )
            payload["relation_to_recommendation"] = relation
            return payload, {
                "available": True,
                "reason": None,
                "source": "persistent verified SHAP cache",
                "reconstruction_verified": True,
            }
        if self.app_session is not None and not shap_explainer_module.process_warm():
            # Freshly started process: the one-off SHAP compilation is still
            # running off-path. Never block this request on it (measured at
            # tens of seconds); the next request after warm-up computes in
            # well under a second, and the rule-based explanation remains
            # fully available meanwhile.
            return None, {
                "available": False,
                "pending": True,
                "reason": (
                    "The SHAP explanation is not yet available in this freshly "
                    "started backend process; please retry in a few seconds."
                ),
            }

        try:
            from sitewise.ml.shap_explainer import ShapExplainer

            explained = ShapExplainer(model_name=model_name).explain(
                features, background=background,
                allowed_missing=frozenset(loaded.model.imputable_features),
            )
            ranked = sorted(explained["contributions"].items(), key=lambda item: item[1])
            raw = {
                "model_name": model_name,
                "explainer": explained["explainer"],
                "score": explained["positive_label_association"],
                "baseline": explained["baseline_association"],
                "contributions": explained["contributions"],
                "top_positive_features": [
                    {"feature": name, "contribution": value} for name, value in reversed(ranked) if value > 0
                ][:5],
                "top_negative_features": [
                    {"feature": name, "contribution": value} for name, value in ranked if value < 0
                ][:5],
                "background_size": explained["background_size"],
                "score_meaning": resolve_variant().score_meaning,
                "explanation_scope": "Expanded64 v2 PU association",
            }
        except Exception as exc:  # noqa: BLE001 - SHAP is optional; omit, do not 500
            logger.warning("SHAP explanation failed for %s: %s", property_id, exc)
            return None, {
                "available": False,
                "reason": f"SHAP computation unavailable: {type(exc).__name__}: {exc}",
            }

        score = float(raw["score"])
        baseline = float(raw["baseline"])
        contributions = {str(k): float(v) for k, v in raw["contributions"].items()}
        reconstruction = baseline + math.fsum(contributions.values())
        error = abs(reconstruction - score)
        if error >= 1e-6:
            return None, {
                "available": False,
                "reason": (
                    f"SHAP reconstruction check failed (|baseline + "
                    f"sum(contributions) - score| = {error:.3g} >= 1e-6); "
                    "the explanation was withheld rather than shown as valid."
                ),
            }

        shap_payload = {
            "model_name": raw["model_name"],
            "model_version": resolved_model_version,
            "artifact": str(loaded.meta.get("artifact_filename") or ""),
            "artifact_sha256": artifact_sha256,
            "explainer": raw["explainer"],
            "score": score,
            "baseline": baseline,
            "baseline_plus_contributions": reconstruction,
            "reconstruction_error": error,
            "reconstruction_verified": True,
            "contributions": contributions,
            "top_positive_features": raw["top_positive_features"],
            "top_negative_features": raw["top_negative_features"],
            "feature_count": len(contributions),
            "data_provenance": {
                "feature_vector": provenance,
                "background": background_label,
                "background_sha256": background_sha256,
                "background_size": raw["background_size"],
                "feature_set": loaded.meta.get("feature_set"),
            },
            "score_meaning": raw["score_meaning"],
            "research_only": True,
            "explanation_scope": raw["explanation_scope"],
            "relation_to_recommendation": {
                "recommendation_pu_score": pu_score,
                "shap_explained_score": score,
                "scores_agree": abs(score - pu_score) <= 1e-6,
                "same_artifact_as_ranked_model": raw["model_name"] == model_name,
                "note": (
                    "SHAP uses the same named PU artifact that supplied this "
                    "result's ranking score. Its model output is compared with "
                    "the displayed six-decimal score; mismatch withholds the "
                    "explanation rather than substituting a different model."
                ),
            },
        }
        if self.app_session is not None:
            # Persist the validated explanation so restarts serve it from the
            # durable cache instead of recomputing permutation SHAP.
            try:
                store_ready(self.app_session, persistent_identity, shap_payload)
            except Exception:  # noqa: BLE001 - persistence must never void a valid result
                logger.warning(
                    "Persistent SHAP cache store failed for %s", property_id, exc_info=True
                )
        return shap_payload, {
            "available": True,
            "reason": None,
            "source": provenance,
            "reconstruction_verified": True,
        }
