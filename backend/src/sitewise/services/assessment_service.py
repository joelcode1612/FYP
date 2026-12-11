"""Web Location Assessment Workspace orchestration.

Five decision-support stages, each backed by a persisted timestamp rather than
a client-side flag:

1. select_property          - the catalogue listing exists and was chosen
2. business_requirements    - validated requirements were stored
3. location_evidence        - analysed evidence exists and was reviewed
4. ai_explanation           - a trained model can explain its recommendation
5. assessment_report        - a report was actually generated

Stages 4 and 5 are capability-gated by runtime probes (model artifact, ``shap``
dependency, report generator). While those probes fail the API refuses to mark
the stages complete, so progress can never exceed what the backend can really
do. No score, explanation or report is fabricated to fill the gap.

This service is web-only. The Flutter mobile data-collection workflow keeps its
own session store and never calls it.
"""

from __future__ import annotations

import importlib.util
import json
import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session
from sqlalchemy import func, select, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from sitewise.core.exceptions import AssessmentError, ModelUnavailableError
from sitewise.core.logging import logger
from sitewise.db.models.assessment import Assessment
from sitewise.db.models import cq_runtime_schema as cq
from sitewise.ml.model_loader import ModelLoader
from sitewise.repositories.assessment_repository import AssessmentRepository
from sitewise.repositories.catalog_repository import CatalogRepository
from sitewise.repositories.favourite_repository import FavouriteRepository
from sitewise.services import assessment_progress
from sitewise.services.assessment_progress import (
    BLOCKED as progress_blocked,
    COMPLETE as progress_complete,
    IN_PROGRESS as progress_in_progress,
    NOT_AVAILABLE as progress_not_available,
)

# (key, title, timestamp column) in workflow order.
STAGES: tuple[tuple[str, str, str], ...] = (
    ("select_property", "Select property", "property_selected_at"),
    ("business_requirements", "Business requirements", "requirements_saved_at"),
    ("location_evidence", "Location evidence", "evidence_reviewed_at"),
    ("ai_explanation", "AI recommendation explanation", "explanation_reviewed_at"),
    ("assessment_report", "Assessment report", "report_generated_at"),
)
STAGE_KEYS = tuple(key for key, _, _ in STAGES)
TOTAL_STAGES = len(STAGES)

_MAX_TEXT = 240
_MAX_LIST_ITEMS = 20


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _model_capability() -> dict:
    """Probe the real artifact loader instead of asserting a fixed boolean.

    The loader's own message names an absolute server path, so it is logged
    server-side and replaced with a client-safe reason.
    """
    try:
        loaded = ModelLoader().load_cached()
    except ModelUnavailableError as exc:
        logger.info("Suitability model unavailable: %s", exc)
        contract_problem = "feature contract" in str(exc)
        return {
            "available": False,
            "reason": (
                "The trained model artifact is present but its feature contract "
                "is missing or mismatched, so it cannot be run."
                if contract_problem
                else "No trained suitability model artifact is installed. The "
                "backend will not produce a score or a model-based explanation "
                "until one exists."
            ),
        }
    except Exception as exc:  # noqa: BLE001 - a corrupt artifact must not 500 the workspace
        logger.exception("Suitability model artifact could not be loaded")
        return {
            "available": False,
            "reason": f"The trained model artifact could not be loaded: {type(exc).__name__}.",
        }
    return {
        "available": True,
        "reason": None,
        "model_version": loaded.meta.get("model_variant"),
    }


def decision_support_capabilities(property_id: str, session: Session) -> dict:
    """Availability of the two stages that need real model output."""
    model = _model_capability()
    shap_installed = importlib.util.find_spec("shap") is not None

    if not model["available"]:
        explanation = {"available": False, "reason": model["reason"]}
    elif not shap_installed:
        explanation = {
            "available": False,
            "reason": (
                "The 'shap' package is not installed, so per-feature "
                "contributions cannot be computed for the trained model."
            ),
        }
    else:
        explanation = {"available": True, "reason": None}

    if not model["available"]:
        report = {"available": False, "reason": model["reason"]}
    else:
        # The assessment report assembler (ReportService.generate_assessment_report)
        # is implemented and served by GET /assessments/{id}/report. Its only
        # hard dependency is the research score, which needs the artifact, so
        # availability tracks the model probe rather than a second guess.
        report = {"available": True, "reason": None}

    return {"model": model, "explanation": explanation, "report": report}


# ---------------------------------------------------------------------------
# Requirements validation
# ---------------------------------------------------------------------------

_TEXT_FIELDS = {
    "business_type": 120,
    "property_type": 60,
    "target_market": _MAX_TEXT,
    "seating_model": 60,
}
_REQUIRED_TEXT = ("business_type", "property_type")
_NUMBER_FIELDS = (
    "min_budget_rm",
    "max_budget_rm",
    "min_size_sqft",
    "max_size_sqft",
)
_LIST_FIELDS = ("requirements", "preferred_areas")

# --- Eight-question business preferences (requirements schema v2) -----------
#
# The entrepreneur questionnaire defined for the assessment workflow. Answers
# are stored as stable snake_case tokens, never display labels, so the web and
# mobile clients cannot drift apart and a label can be re-worded without
# reinterpreting an already-saved answer.
#
# These preferences belong to the personalized constraint/matching layer ONLY.
# They are never fed to the trained PU model, whose 47-feature contract is
# fixed by the artifact.
SINGLE_SELECT_V2: dict[str, tuple[str, ...]] = {
    "fnb_concept": (
        "cafe_coffee_shop",
        "restaurant",
        "bakery_dessert_shop",
        "fast_food_quick_service",
        "beverage_shop_kiosk",
        "other_fnb",
    ),
    "service_model": (
        "dine_in",
        "takeaway_quick_service",
        "delivery_focused",
        "hybrid",
    ),
    "recommendation_priority": (
        "high_customer_demand",
        "affordable_operating_location",
        "easy_customer_accessibility",
        "favorable_competition",
        "balanced_suitability",
    ),
    "target_price_segment": (
        "budget_friendly",
        "mid_range",
        "premium",
        "mixed_price_range",
    ),
    "customer_access_mode": (
        "walking",
        "public_transportation",
        "private_vehicle",
        "mixed_transportation",
    ),
}

MULTI_SELECT_V2: dict[str, tuple[str, ...]] = {
    "target_customers": (
        "nearby_residents",
        "office_workers",
        "students",
        "commuters",
        "general_public",
    ),
}

# --- Five-question V3 questionnaire (requirements schema v3, 2026-11-11) -----
#
# Q1 fnb_concept and Q2 service_model reuse the v2 enums verbatim; Q3
# target_customers is the same multi-select. Q4 extends the v2 priority enum
# with the two V3 tokens; Q5 is a new categorical space-size answer scored
# against the calibrated sqft percentiles. Enum tuples are imported from the
# domain scoring module so the API contract and the scoring engine cannot
# drift apart.
from sitewise.domain.recommendation_scoring import (  # noqa: E402
    RECOMMENDATION_PRIORITY_V3,
    SPACE_SIZE_PREFERENCE_V3,
)

SINGLE_SELECT_V3: dict[str, tuple[str, ...]] = {
    "fnb_concept": SINGLE_SELECT_V2["fnb_concept"],
    "service_model": SINGLE_SELECT_V2["service_model"],
    "recommendation_priority": SINGLE_SELECT_V2["recommendation_priority"]
    + RECOMMENDATION_PRIORITY_V3,
    "space_size_preference": SPACE_SIZE_PREFERENCE_V3,
}

# Only the NEW v3-specific keys route a payload to the v3 validator: a v2
# payload shares fnb_concept / service_model / recommendation_priority with
# v3 and must keep validating as v2 (backward compatibility).
V3_ONLY_KEYS = frozenset({"space_size_preference"})

# Required positive numeric answers, in the questionnaire's own units.
NUMBER_V2 = ("max_monthly_rent_myr", "min_floor_area_sqft")

V2_ONLY_KEYS = frozenset(SINGLE_SELECT_V2) | frozenset(MULTI_SELECT_V2) | frozenset(NUMBER_V2)

# Safe legacy equivalences. These two pairs mean exactly the same thing, so a
# v1 record can be *displayed* against the new questions without inventing an
# answer. Nothing else is mapped: a free-text concept is not the fnb_concept
# enum, and guessing would silently rewrite the entrepreneur's answer.
_LEGACY_TO_V2_NUMBERS = {
    "max_budget_rm": "max_monthly_rent_myr",
    "min_size_sqft": "min_floor_area_sqft",
}


def requirements_version_of(stored: Any) -> int:
    """0 = nothing stored, 1 = legacy criteria form, 2 = eight-question form,
    3 = five-question V3 form."""
    if not isinstance(stored, dict) or not stored:
        return 0
    explicit = stored.get("requirements_version")
    if isinstance(explicit, int) and explicit in (1, 2, 3):
        return explicit
    return 3 if any(key in stored for key in V3_ONLY_KEYS) else (
        2 if any(key in stored for key in V2_ONLY_KEYS) else 1
    )


def legacy_requirements_view(stored: dict) -> dict:
    """The two numbers a v1 record can honestly answer for the v2 questions."""
    view: dict[str, Any] = {"derived_from_legacy": True}
    for legacy, modern in _LEGACY_TO_V2_NUMBERS.items():
        value = stored.get(legacy)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            view[modern] = float(value)
    return view



def validate_requirements(
    raw: Any, *, require_business_type: bool = True
) -> dict:
    """Normalise and validate the business-requirements payload.

    Two schemas are accepted so a record saved before the eight-question
    questionnaire keeps working:

    * **v2** — the eight business-preference answers (detected by any
      v2-only key being present)
    * **v1** — the legacy criteria form

    Raises ``AssessmentError`` (422) listing every problem at once, so the form
    can show all field errors rather than one per round trip.
    """
    if not isinstance(raw, dict):
        raise AssessmentError(
            "Business requirements must be an object.",
            code="invalid_requirements",
            status_code=422,
        )
    if any(key in raw for key in V3_ONLY_KEYS):
        return _validate_v3(raw)
    if any(key in raw for key in V2_ONLY_KEYS):
        return _validate_v2(raw)
    return _validate_v1(raw, require_business_type=require_business_type)


def _validate_v1(
    raw: dict, *, require_business_type: bool = True
) -> dict:

    problems: list[str] = []
    clean: dict[str, Any] = {}

    for field, limit in _TEXT_FIELDS.items():
        value = raw.get(field, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            problems.append(f"{field} must be text.")
            continue
        value = value.strip()
        if (
            field in _REQUIRED_TEXT
            and not value
            and (field != 'business_type' or require_business_type)
        ):
            problems.append(f"{field} is required.")
        if len(value) > limit:
            problems.append(f"{field} must be {limit} characters or fewer.")
        clean[field] = value

    for field in _NUMBER_FIELDS:
        value = raw.get(field)
        if value is None or value == "":
            if field in ("max_budget_rm", "max_size_sqft"):
                problems.append(f"{field} is required.")
            else:
                clean[field] = 0.0
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            problems.append(f"{field} must be a number.")
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            problems.append(f"{field} must be a number.")
            continue
        if not math.isfinite(number):
            problems.append(f"{field} must be a finite number.")
            continue
        if number < 0:
            problems.append(f"{field} cannot be negative.")
            continue
        if field in ("max_budget_rm", "max_size_sqft") and number <= 0:
            problems.append(f"{field} must be greater than zero.")
            continue
        clean[field] = number

    for field in _LIST_FIELDS:
        value = raw.get(field, [])
        if value is None:
            value = []
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            problems.append(f"{field} must be a list of text values.")
            clean[field] = []
            continue
        items = [v.strip() for v in value if v.strip()]
        if len(items) > _MAX_LIST_ITEMS:
            problems.append(f"{field} accepts at most {_MAX_LIST_ITEMS} entries.")
        if any(len(v) > 120 for v in items):
            problems.append(f"{field} entries must be 120 characters or fewer.")
        clean[field] = items[:_MAX_LIST_ITEMS]

    if (
        "min_budget_rm" in clean
        and "max_budget_rm" in clean
        and clean["min_budget_rm"] > clean["max_budget_rm"]
    ):
        problems.append("Minimum monthly rent cannot exceed the maximum.")
    if (
        "min_size_sqft" in clean
        and "max_size_sqft" in clean
        and clean["min_size_sqft"] > clean["max_size_sqft"]
    ):
        problems.append("Minimum floor area cannot exceed the maximum.")

    if problems:
        raise AssessmentError(" ".join(problems), code="invalid_requirements", status_code=422)
    clean["requirements_version"] = 1
    return clean


def _validate_v2(raw: dict) -> dict:
    """Validate the eight-question business preferences.

    Every single-select answer is required and must be one of the published
    tokens; ``target_customers`` requires at least one pick; both numbers must
    be present and strictly positive. Legacy descriptive fields are preserved
    verbatim when supplied so an upgraded record loses nothing.
    """
    problems: list[str] = []
    clean: dict[str, Any] = {}

    for field, allowed in SINGLE_SELECT_V2.items():
        value = raw.get(field)
        token = value.strip().lower() if isinstance(value, str) else ""
        if not token:
            problems.append(f"{field} is required.")
            continue
        if token not in allowed:
            problems.append(f"{field} must be one of: {', '.join(allowed)}.")
            continue
        clean[field] = token

    for field, allowed in MULTI_SELECT_V2.items():
        value = raw.get(field)
        if not isinstance(value, list):
            problems.append(f"{field} must be a list.")
            continue
        picks: list[str] = []
        for item in value:
            token = item.strip().lower() if isinstance(item, str) else ""
            if not token or token not in allowed:
                problems.append(f"{field} contains an unknown value.")
                continue
            if token not in picks:
                picks.append(token)
        if not picks:
            problems.append(f"{field} requires at least one selection.")
            continue
        clean[field] = picks

    for field in NUMBER_V2:
        value = raw.get(field)
        if value is None or value == "":
            problems.append(f"{field} is required.")
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            problems.append(f"{field} must be a number.")
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            problems.append(f"{field} must be a number.")
            continue
        if not math.isfinite(number) or number <= 0:
            problems.append(f"{field} must be greater than zero.")
            continue
        clean[field] = number

    for field, limit in _TEXT_FIELDS.items():
        value = raw.get(field)
        if value is None:
            continue
        if not isinstance(value, str):
            problems.append(f"{field} must be text.")
            continue
        text_value = value.strip()
        if len(text_value) > limit:
            problems.append(f"{field} must be {limit} characters or fewer.")
            continue
        clean[field] = text_value

    for field in _LIST_FIELDS:
        value = raw.get(field)
        if value is None:
            continue
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            problems.append(f"{field} must be a list of text values.")
            continue
        clean[field] = [v.strip() for v in value if v.strip()][:_MAX_LIST_ITEMS]

    if problems:
        raise AssessmentError(" ".join(problems), code="invalid_requirements", status_code=422)
    clean["requirements_version"] = 2
    return clean


def _validate_v3(raw: dict) -> dict:
    """Validate the five-question V3 business preferences.

    Q1 (fnb_concept), Q2 (service_model), Q4 (recommendation_priority) and Q5
    (space_size_preference) are required single-selects; Q3 (target_customers)
    requires at least one pick. The v2 numeric answers
    (``max_monthly_rent_myr`` / ``min_floor_area_sqft``) are OPTIONAL here: Q5
    replaces the categorical size numbers with calibrated bands, and the V3
    affordability component falls back to the calibrated rent percentiles
    when no budget is stated. A stated budget is still accepted and stays
    authoritative for affordability and eligibility. Legacy v2-only fields
    present in the payload are preserved verbatim so an upgraded record loses
    nothing.
    """
    problems: list[str] = []
    clean: dict[str, Any] = {}

    for field, allowed in SINGLE_SELECT_V3.items():
        value = raw.get(field)
        token = value.strip().lower() if isinstance(value, str) else ""
        if not token:
            problems.append(f"{field} is required.")
            continue
        if token not in allowed:
            problems.append(f"{field} must be one of: {', '.join(allowed)}.")
            continue
        clean[field] = token

    for field, allowed in MULTI_SELECT_V2.items():
        value = raw.get(field)
        if not isinstance(value, list):
            problems.append(f"{field} must be a list.")
            continue
        picks: list[str] = []
        for item in value:
            token = item.strip().lower() if isinstance(item, str) else ""
            if not token or token not in allowed:
                problems.append(f"{field} contains an unknown value.")
                continue
            if token not in picks:
                picks.append(token)
        if not picks:
            problems.append(f"{field} requires at least one selection.")
            continue
        clean[field] = picks

    # Optional numeric answers (positive when present).
    for field in NUMBER_V2:
        value = raw.get(field)
        if value is None or value == "":
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            problems.append(f"{field} must be a number.")
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            problems.append(f"{field} must be a number.")
            continue
        if not math.isfinite(number) or number <= 0:
            problems.append(f"{field} must be greater than zero.")
            continue
        clean[field] = number

    # Preserve any legacy descriptive fields supplied alongside.
    for field, limit in _TEXT_FIELDS.items():
        value = raw.get(field)
        if value is None:
            continue
        if not isinstance(value, str):
            problems.append(f"{field} must be text.")
            continue
        text_value = value.strip()
        if len(text_value) > limit:
            problems.append(f"{field} must be {limit} characters or fewer.")
            continue
        clean[field] = text_value

    for field in _LIST_FIELDS:
        value = raw.get(field)
        if value is None:
            continue
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            problems.append(f"{field} must be a list of text values.")
            continue
        clean[field] = [v.strip() for v in value if v.strip()][:_MAX_LIST_ITEMS]

    if problems:
        raise AssessmentError(" ".join(problems), code="invalid_requirements", status_code=422)
    clean["requirements_version"] = 3
    return clean


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class AssessmentService:
    def __init__(self, session: Session, analytics_session: Session):
        self.session = session
        self.repo = AssessmentRepository(session)
        self.catalog = CatalogRepository(analytics_session)
        # Per-request cache of current M2 confirmations, keyed by marketplace
        # assessment id. Filled by _load_m2_confirmations, which the history
        # endpoint calls once for the whole page.
        self._m2_confirmations: dict[str, dict] = {}
        # Per-request cache of progress evidence, keyed by marketplace
        # assessment id. Filled by _load_progress once per page.
        self._progress_evidence: dict[str, dict] = {}

    # -- reads --------------------------------------------------------------

    def get_owned(self, assessment_id: uuid.UUID, user_id: uuid.UUID) -> Assessment:
        assessment = self.repo.get_by_id(assessment_id)
        if assessment is None:
            raise AssessmentError(
                "That assessment does not exist.",
                code="assessment_not_found",
                status_code=404,
            )
        if assessment.user_id != user_id:
            # 403 rather than 404: the id is well-formed, the caller simply has
            # no claim on it. Never return another user's record.
            raise AssessmentError(
                "This assessment belongs to another account.",
                code="assessment_forbidden",
                status_code=403,
            )
        from sitewise.services.assessment_discard_service import AssessmentDiscardService
        AssessmentDiscardService(self.session.get_bind()).assert_available(assessment_id, user_id)
        return assessment

    def find_by_property(self, user_id: uuid.UUID, property_id: str) -> Assessment | None:
        assessment = self.repo.get_by_user_and_property(user_id, property_id)
        if assessment is not None:
            from sitewise.services.assessment_discard_service import AssessmentDiscardService
            AssessmentDiscardService(self.session.get_bind()).assert_available(assessment.assessment_id, user_id)
        return assessment

    def delete_owned(self, assessment_id: uuid.UUID, user_id: uuid.UUID) -> None:
        """Use the durable CP-12 coordinator; never delete only the FLA row."""
        from sitewise.services.assessment_discard_service import AssessmentDiscardService
        # Authenticated owner is passed by the existing route dependency. The
        # database interface rechecks ownership under the row lock on every retry.
        AssessmentDiscardService(self.session.get_bind()).discard(assessment_id, user_id)

    def create_or_resume(self, user_id: uuid.UUID, property_id: str) -> tuple[Assessment, bool]:
        prop = self.catalog.get_property(property_id)
        if prop is None:
            raise AssessmentError(
                f"No property with id '{property_id}' exists in the catalogue.",
                code="property_not_found",
                status_code=404,
            )
        existing = self.repo.get_by_user_and_property(user_id, property_id)
        if existing is not None:
            # Resume is always allowed: the entrepreneur may have removed the
            # property from their shortlist after starting, and losing access to
            # in-progress work because of that would destroy data.
            self.get_owned(existing.assessment_id, user_id)
            return existing, False

        # Starting a NEW assessment requires the property to be on the caller's
        # own Saved Properties list. Ownership comes from the verified token, so
        # a property saved by another account (or never saved at all) cannot be
        # assessed by supplying its id.
        if FavouriteRepository(self.session).get_by_user_and_property(
            user_id, property_id
        ) is None:
            raise AssessmentError(
                "Save this property to your shortlist before starting an "
                "assessment.",
                code="property_not_saved",
                status_code=403,
            )

        now = _now()
        assessment = Assessment(
            user_id=user_id,
            property_id=property_id,
            status="in_progress",
            property_selected_at=now,
            created_at=now,
            updated_at=now,
        )
        return self.repo.create(assessment), True

    def update(
        self,
        assessment: Assessment,
        *,
        requirements: Any = None,
        complete_stage: str | None = None,
    ) -> Assessment:
        changed = False
        if requirements is not None:
            clean = validate_requirements(requirements)
            assessment.requirements = json.dumps(clean, ensure_ascii=False)
            changed = True

        if complete_stage is not None:
            self._complete_stage(assessment, complete_stage)
            changed = True

        if changed:
            assessment.updated_at = _now()
            # Lifecycle completion follows the same authoritative verdict as the
            # dashboard and /workflow-readiness. Legacy stage timestamps are no
            # longer enough: a questionnaire can be assembled and still be an
            # unfinished draft until S5-05 sees a persisted, verified release.
            self._progress_evidence.pop(str(assessment.assessment_id), None)
            progress = self._progress(assessment)
            assessment.status = (
                "completed"
                if progress["completed_stages"] == TOTAL_STAGES
                else "in_progress"
            )
            assessment = self.repo.save(assessment)
        return assessment

    def _complete_stage(self, assessment: Assessment, stage_key: str) -> None:
        if stage_key not in STAGE_KEYS:
            raise AssessmentError(
                f"Unknown stage '{stage_key}'.",
                code="unknown_stage",
                status_code=422,
            )
        index = STAGE_KEYS.index(stage_key)
        for prior_key, _, prior_column in STAGES[:index]:
            if getattr(assessment, prior_column) is None:
                raise AssessmentError(
                    f"Complete '{prior_key}' before '{stage_key}'.",
                    code="stage_order",
                )

        if stage_key == "business_requirements":
            if not assessment.requirements:
                raise AssessmentError(
                    "Save your business requirements before completing this stage.",
                    code="requirements_missing",
                )
            # Re-validate what is stored: a record written before a rule
            # tightened must not silently pass.
            validate_requirements(json.loads(assessment.requirements))
        elif stage_key == "location_evidence":
            evidence = self.catalog.get_evidence(assessment.property_id)
            if not evidence.get("available"):
                raise AssessmentError(
                    evidence.get("reason") or "Location evidence is unavailable for this property.",
                    code="evidence_unavailable",
                )
        elif stage_key in ("ai_explanation", "assessment_report"):
            capabilities = decision_support_capabilities(assessment.property_id, self.session)
            capability = (
                capabilities["explanation"]
                if stage_key == "ai_explanation"
                else capabilities["report"]
            )
            if not capability["available"]:
                raise AssessmentError(
                    capability["reason"],
                    code=f"{stage_key}_unavailable",
                )

        setattr(assessment, STAGES[index][2], _now())

    # -- stage 2 is owned by the M2 declaration ----------------------------
    #
    # ``requirements_saved_at`` is the legacy proof for stage 2, written by the
    # v1 requirements form. The web workspace no longer collects requirements:
    # stage 2 is the M2 business declaration, and confirming it never wrote that
    # timestamp. The record therefore stayed at 1/5 while workflow-readiness
    # (which is M2-derived) already reported stage 2 complete, and the two
    # surfaces disagreed.
    #
    # Rather than copy confirmation state into the legacy column -- which would
    # need its own invalidation write on every answer revision, and which cannot
    # be atomic with the M2 transaction when the two live in different databases
    # -- stage 2 completeness is *derived* at read time. There is nothing to
    # synchronise, so there is nothing to drift: a later answer revision makes
    # the confirmation non-current and stage 2 reverts in the same read.
    def _load_m2_confirmations(self, actor_id, assessment_ids) -> None:
        """Fill the per-request cache of current M2 confirmations.

        The M2 tables are RLS-scoped to ``project1.actor_id`` and the assessment
        session has no SELECT on ``m2_assessment_links`` at all, so this read
        goes through the owner-scoped M2 session -- the same one the M2 routes
        use. Called once per page so the history endpoint does not open a
        connection per row, mirroring how ``capabilities`` and ``participation``
        are probed once for the page.

        Every failure mode degrades to "no confirmation", which leaves stage 2
        on its persisted timestamp: an unreadable M2 store must not invent
        progress, and must not break the assessment list either.
        """
        ids = [str(i) for i in assessment_ids if i is not None]
        if not ids:
            return
        try:
            from sitewise.db.m2_session import m2_session_for

            with m2_session_for(actor_id) as session:
                rows = session.execute(text("""
                    SELECT l.marketplace_assessment_id AS mid,
                           c.id, c.assessment_revision, c.created_at,
                           a.id AS m2_id
                    FROM public.m2_assessment_links l
                    JOIN public.m2_assessments a ON a.id = l.m2_assessment_id
                    JOIN public.m2_confirmation_snapshots c ON c.assessment_id = a.id
                    WHERE l.marketplace_assessment_id = ANY(CAST(:ids AS uuid[]))
                      AND l.revoked_at IS NULL
                      AND a.owner_user_id = l.user_id
                      AND a.confirmed_revision = a.revision
                      AND c.assessment_revision = a.revision
                      AND c.actor_user_id = l.user_id
                """), {'ids': ids}).mappings().all()
        except Exception as exc:  # noqa: BLE001 - M2 storage is optional for this read
            logger.warning(
                'M2 confirmation state is not readable from the assessment '
                'service (%s); stage 2 falls back to its persisted timestamp.',
                type(exc).__name__,
            )
            return
        logger.info('M2 confirmations loaded for %d of %d assessment(s).',
                    len(rows), len(ids))
        for row in rows:
            self._m2_confirmations[str(row['mid'])] = dict(row)

    def _m2_confirmation(self, assessment) -> dict | None:
        """The current, bound M2 confirmation for one assessment, if any."""
        key = str(assessment.assessment_id)
        if key not in self._m2_confirmations:
            self._load_m2_confirmations(assessment.user_id, [assessment.assessment_id])
        return self._m2_confirmations.get(key)

    # -- progress is evidence, not timestamps -------------------------------
    #
    # ``assessment_progress`` owns the predicate. This service only supplies the
    # evidence, once per page, from the same owner-scoped M2 session the M2
    # routes use -- the marketplace session has no SELECT on the M2 tables at
    # all. Every failure degrades to "no evidence": an unreadable M2 store must
    # not invent progress, and must not break the list either.
    def _load_progress(self, actor_id, assessments) -> None:
        records = list(assessments)
        if not records:
            return
        stamps = {str(r.assessment_id): getattr(r, "property_selected_at", None)
                  for r in records}
        requirements = {str(r.assessment_id): getattr(r, "requirements_saved_at", None)
                        for r in records}
        ids = [str(r.assessment_id) for r in records]
        try:
            from sitewise.db.m2_session import m2_session_for

            with m2_session_for(actor_id) as session:
                evidence = assessment_progress.load_evidence(
                    session, actor_id, ids, property_selected_at=stamps,
                    requirements_saved_at=requirements)
        except Exception as exc:  # noqa: BLE001 - M2 storage is optional here
            logger.warning(
                'M2 progress evidence is not readable from the assessment '
                'service (%s); stages 2-5 report their storage as unavailable.',
                type(exc).__name__,
            )
            evidence = {
                mid: {**assessment_progress.empty_evidence(stamps.get(mid),
                                                           requirements.get(mid)),
                      "store_readable": False,
                      "declaration_reason": assessment_progress.REASON_M2_STORAGE_UNAVAILABLE}
                for mid in ids
            }
        self._progress_evidence.update(evidence)

    def _progress(self, assessment) -> dict:
        key = str(assessment.assessment_id)
        if key not in self._progress_evidence:
            self._load_progress(assessment.user_id, [assessment])
        evidence = self._progress_evidence.get(key)
        if evidence is None:
            evidence = assessment_progress.empty_evidence(
                getattr(assessment, "property_selected_at", None))
        return assessment_progress.evaluate(evidence)

    def _persisted_progress(self, assessment) -> dict:
        """A list-first progress view built only from persisted stage stamps.

        This is deliberately NOT the evidence-based verdict: stages 2-5 need
        the M2/CQ chain, and reading that chain for every row is what held the
        list open. A timestamp that exists is a real persisted fact; one that
        does not is reported as not complete. The separate progress read
        replaces this projection with the authoritative evidence verdict, so
        nothing is fabricated and no completion claim is widened here.
        """
        stages = []
        for number, (key, title, column) in enumerate(STAGES, start=1):
            completed_at = getattr(assessment, column, None)
            stages.append({
                'key': key,
                'number': number,
                'title': title,
                'state': progress_complete if completed_at is not None else progress_in_progress,
                'complete': completed_at is not None,
                'reason': None,
                'completed_at': completed_at,
            })
        completed = sum(1 for stage in stages if stage['complete'])
        current_index = next(
            (index for index, stage in enumerate(stages) if not stage['complete']),
            TOTAL_STAGES - 1,
        )
        return {
            'completed_stages': completed,
            'remaining_stages': TOTAL_STAGES - completed,
            'total_stages': TOTAL_STAGES,
            'progress_percent': round(completed / TOTAL_STAGES * 100),
            'current_stage': current_index + 1,
            'current_stage_key': STAGES[current_index][0],
            'stages': stages,
        }

    # -- serialization ------------------------------------------------------

    def payload(
        self,
        assessment: Assessment,
        *,
        prop: dict | None = None,
        capabilities: dict | None = None,
        progress: dict | None = None,
        stage_2_basis: str | None = None,
        confirmation: dict | None = None,
    ) -> dict:
        """Serialise one owned record.

        Callers that need the fast list pass an explicit persisted-only
        [progress] and empty [capabilities]; the default path keeps the
        evidence-based verdict and capability probe for single-record routes.
        The wire shape is identical in both modes.
        """
        if prop is None:
            # Catalogue decoration is optional to the *record*: a transient
            # analytics-side failure must not hide a persisted assessment.
            try:
                prop = self.catalog.get_property(assessment.property_id)
            except Exception as exc:  # noqa: BLE001 - optional decoration
                logger.warning(
                    'Catalogue decoration unavailable for assessment %s (%s); '
                    'the record is returned with its property_id only.',
                    assessment.assessment_id, type(exc).__name__,
                )
                prop = None
        if capabilities is None:
            # An empty map is read by the web client as "not available", which
            # is the honest fallback when the capability probe itself failed.
            try:
                capabilities = decision_support_capabilities(
                    assessment.property_id, self.session)
            except Exception as exc:  # noqa: BLE001 - optional probe
                logger.warning(
                    'Capability probe unavailable for assessment %s (%s).',
                    assessment.assessment_id, type(exc).__name__,
                )
                capabilities = {}

        requirements = None
        if assessment.requirements:
            try:
                requirements = json.loads(assessment.requirements)
            except (TypeError, ValueError):
                logger.warning(
                    "Assessment %s has unreadable requirements text",
                    assessment.assessment_id,
                )

        # Progress is evidence, not timestamps. ``assessment_progress`` reads the
        # M2 chain once per page (see ``_load_progress``) and every surface --
        # this payload, the history list and /workflow-readiness -- evaluates the
        # same evidence with the same predicate, so the dashboard card and the
        # workspace stepper cannot print different numbers.
        if progress is None:
            confirmation = self._m2_confirmation(assessment)
            stage_2_basis = 'M2_CONFIRMATION' if confirmation is not None else None
            if confirmation is None and assessment.requirements_saved_at is not None:
                # The legacy requirements form is still a supported way to reach
                # stage 2; it is not, however, a way to skip it.
                stage_2_basis = 'REQUIREMENTS'
            progress = self._progress(assessment)
        elif stage_2_basis is None and assessment.requirements_saved_at is not None:
            stage_2_basis = 'REQUIREMENTS'

        completed = progress["completed_stages"]
        current_index = progress["current_stage"] - 1

        stages = []
        for stage in progress["stages"]:
            state = stage["state"]
            if state == progress_complete:
                status = "complete"
            elif state in (progress_blocked, progress_not_available):
                status = "unavailable"
            else:
                status = "current" if stage["number"] == progress["current_stage"] else "incomplete"
            stages.append(
                {
                    "key": stage["key"],
                    "number": stage["number"],
                    "title": stage["title"],
                    "status": status,
                    # The finer verdict, so a reader can tell a governance block
                    # from work in progress without parsing the reason string.
                    "state": state,
                    "reason": stage["reason"],
                    "completed_at": _iso(stage["completed_at"]),
                    "unavailable_reason": (stage["reason"]
                                           if status == "unavailable" else None),
                }
            )

        return {
            "assessment_id": str(assessment.assessment_id),
            "user_id": str(assessment.user_id),
            "property_id": assessment.property_id,
            "status": assessment.status,
            "current_stage": progress["current_stage"],
            "current_stage_key": progress["current_stage_key"],
            "completed_stages": completed,
            "remaining_stages": progress["remaining_stages"],
            "total_stages": TOTAL_STAGES,
            "progress_percent": progress["progress_percent"],
            # Which record made stage 2 complete. Named so a reader never has to
            # guess whether the timestamp was written by the legacy form or
            # derived from the M2 declaration.
            "stage_2_basis": stage_2_basis,
            "m2_confirmation": (
                {
                    "confirmation_id": str(confirmation['id']),
                    "m2_assessment_id": str(confirmation['m2_id']),
                    "assessment_revision": confirmation['assessment_revision'],
                }
                if confirmation is not None and stage_2_basis == 'M2_CONFIRMATION'
                else None
            ),
            # DEPRECATED, kept for compatibility: this key means "a report
            # snapshot was persisted". Nothing in this checkout writes
            # ``report_generated_at`` — there is no report snapshot store — so it
            # is false for every record while the report page renders perfectly
            # well. Consumers that mean "can the reader open the report" must
            # read ``report_access.page_accessible`` instead.
            "report_available": assessment.report_generated_at is not None,
            # Four facts that were previously collapsed into the single key
            # above. They answer different questions and must not be read as
            # each other:
            #   page_accessible      — the report route can render this record,
            #                          because its report subject (the property)
            #                          has been selected.
            #   composable           — the nine-section composition can be built.
            #                          It always can: ``report_composition``
            #                          degrades each missing source to a named
            #                          state, so this tracks the same subject
            #                          precondition and never implies evidence.
            #   snapshot_persisted   — a frozen report snapshot exists. Never
            #                          true today; this is what the legacy key
            #                          has always reported.
            #   release_authorized   — the scientific report release is
            #                          authorized. No A10 admission decision is
            #                          adopted anywhere in this checkout, so this
            #                          is false by the same rule that keeps every
            #                          measurement withheld. Its authority is
            #                          ``report-composition``'s ``admission``
            #                          block, not this payload.
            "report_access": {
                "page_accessible": assessment.property_selected_at is not None,
                "composable": assessment.property_selected_at is not None,
                "snapshot_persisted": assessment.report_generated_at is not None,
                "release_authorized": False,
                "release_authorization_source": "report-composition#admission",
            },
            "requirements": requirements,
            "requirements_version": requirements_version_of(requirements),
            # Only a v1 record gets a derived view. A v2 record's own answers are
            # already the questionnaire and are never re-derived.
            "requirements_legacy_view": (
                legacy_requirements_view(requirements)
                if requirements and requirements_version_of(requirements) == 1
                else None
            ),
            "stages": stages,
            "capabilities": capabilities,
            "next_action": self._next_action(stages, current_index, completed),
            "property": prop,
            "created_at": _iso(assessment.created_at),
            "updated_at": _iso(assessment.updated_at),
        }

    @staticmethod
    def _next_action(stages: list[dict], current_index: int, completed: int) -> dict:
        if completed == TOTAL_STAGES:
            return {
                "kind": "view_report",
                "stage_key": "assessment_report",
                "label": "Open assessment report",
                "reason": None,
            }
        stage = stages[current_index]
        if stage["status"] == "unavailable":
            return {
                "kind": "blocked",
                "stage_key": stage["key"],
                "label": stage["title"],
                "reason": stage["unavailable_reason"],
            }
        return {
            "kind": "continue",
            "stage_key": stage["key"],
            "label": stage["title"],
            "reason": None,
        }

    _cq_tables_verified: bool | None = None

    def _cq_runtime_available(self) -> bool:
        """Whether the CQ runtime tables exist in this database.

        The questionnaire runtime is explicit-migration-only (no startup
        provisioning), and fielding is under a production hold, so a database
        without the migration is the NORMAL state, not an error. Counting
        against missing tables would 500 every history read, so availability
        is probed once per process and the counts are omitted when absent —
        the UI renders "—" for absent fields.
        """
        if AssessmentService._cq_tables_verified is None:
            inspector = inspect(self.session.get_bind())
            AssessmentService._cq_tables_verified = inspector.has_table(
                cq.campaigns.name
            )
        return AssessmentService._cq_tables_verified

    def _participation_counts(self, assessment_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
        """Respondent and submission counts per assessment, from the CQ runtime.

        * respondent_count — distinct registered respondents across the
          assessment's questionnaire campaigns (``cq_participants``);
        * response_count — distinct sessions with at least one persisted
          submission receipt (``cq_submission_receipts``), i.e. actually
          submitted questionnaires, not merely consented or started sessions.

        One grouped query each, scoped to the page's assessment ids. A missing
        campaign simply yields no rows, and the row omits the fields entirely
        rather than asserting zero — the UI renders "—" for absent fields.
        """
        if not assessment_ids or not self._cq_runtime_available():
            return {}
        counts: dict[uuid.UUID, dict[str, int]] = {}
        respondents = self.session.execute(
            select(
                cq.campaigns.c.assessment_id,
                func.count(func.distinct(cq.participants.c.respondent_user_id)),
            )
            .join(
                cq.participants,
                cq.participants.c.campaign_id == cq.campaigns.c.id,
            )
            .where(cq.campaigns.c.assessment_id.in_(assessment_ids))
            .group_by(cq.campaigns.c.assessment_id)
        ).all()
        for assessment_id, respondent_count in respondents:
            counts.setdefault(assessment_id, {})["respondent_count"] = int(respondent_count)
        responses = self.session.execute(
            select(
                cq.campaigns.c.assessment_id,
                func.count(func.distinct(cq.receipts.c.session_id)),
            )
            .join(cq.sessions, cq.sessions.c.campaign_id == cq.campaigns.c.id)
            .join(cq.receipts, cq.receipts.c.session_id == cq.sessions.c.id)
            .where(cq.campaigns.c.assessment_id.in_(assessment_ids))
            .group_by(cq.campaigns.c.assessment_id)
        ).all()
        for assessment_id, response_count in responses:
            counts.setdefault(assessment_id, {})["response_count"] = int(response_count)
        return counts

    @staticmethod
    def _optional_read(label: str, read, fallback):
        """An enrichment failure must not hide an already-read record."""
        try:
            return read()
        except Exception as exc:  # noqa: BLE001 - optional dependency
            logger.warning(
                'Assessment history %s is unavailable (%s); the records are '
                'returned without that decoration.',
                label, type(exc).__name__,
            )
            return fallback

    def history_payload(
        self,
        user_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
        *,
        include_supplementary: bool = False,
    ) -> dict:
        """Owner-scoped assessment list.

        CP26: the initial read returns the persisted records plus one batched
        catalogue decoration and one combined count query. The M2 evidence
        chain, model capability probe and CQ participation counts are moved to
        the independent progress read, so an optional store cannot hold the
        cards open. ``include_supplementary=True`` keeps the former full read
        available for an explicit caller without changing the wire shape.
        """
        records = self.repo.list_by_user(user_id, limit=limit, offset=offset)
        counts = self.repo.summary_counts_by_user(user_id)
        properties = self._optional_read(
            'catalogue properties',
            lambda: self.catalog.get_properties([r.property_id for r in records]),
            {},
        ) or {}

        if include_supplementary:
            capabilities = self._optional_read(
                'capabilities',
                lambda: decision_support_capabilities(
                    records[0].property_id if records else "", self.session),
                {},
            ) or {}
            participation = self._optional_read(
                'participation counts',
                lambda: self._participation_counts([r.assessment_id for r in records]),
                {},
            ) or {}
            self._optional_read(
                'stage progress', lambda: self._load_progress(user_id, records), None)
        else:
            # No model load and no M2/CQ reads on the critical list path.
            capabilities = {}
            participation = {}

        rows = []
        for record in records:
            if include_supplementary:
                row = self.payload(
                    record,
                    prop=properties.get(record.property_id),
                    capabilities=capabilities,
                )
            else:
                basis = (
                    'REQUIREMENTS'
                    if record.requirements_saved_at is not None else None
                )
                row = self.payload(
                    record,
                    prop=properties.get(record.property_id),
                    capabilities={},
                    progress=self._persisted_progress(record),
                    stage_2_basis=basis,
                    confirmation=None,
                )
            row.update(participation.get(record.assessment_id, {}))
            rows.append(row)

        return {
            "data": rows,
            "meta": {
                **counts,
                "limit": limit,
                "offset": offset,
                # A client may use this to know that a later progress read is
                # still outstanding. Old clients ignore unknown meta keys.
                "progress_deferred": not include_supplementary,
            },
        }

    def history_progress_payload(
        self,
        user_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
        assessment_ids=None,
    ) -> dict:
        """Evidence-based progress for the page, read after the list is shown.

        The supplementary read reuses the same owner-scoped records and the
        same batched progress query as the full history path. The M2
        confirmation is derived from that batched evidence instead of issuing
        a second confirmation query, so the two surfaces cannot disagree and
        the list is not charged twice for the same link read.
        """
        if assessment_ids is None:
            records = self.repo.list_by_user(user_id, limit=limit, offset=offset)
        else:
            records = self.repo.list_by_ids_for_user(user_id, assessment_ids)
        if not records:
            return {
                'data': [],
                'meta': {'total': 0, 'limit': limit, 'offset': offset},
            }

        def _optional(label: str, read, fallback):
            try:
                return read()
            except Exception as exc:  # noqa: BLE001 - optional dependency
                logger.warning(
                    'Assessment progress %s is unavailable (%s); the records '
                    'keep their persisted-only progress.',
                    label, type(exc).__name__,
                )
                return fallback

        # Server-wide capability probe, once for the page. Its result is part
        # of the supplementary read and never blocks the initial list.
        capabilities = _optional(
            'capabilities',
            lambda: decision_support_capabilities(
                records[0].property_id, self.session),
            {},
        )
        participation = _optional(
            'participation counts',
            lambda: self._participation_counts(
                [r.assessment_id for r in records]),
            {},
        )
        _optional('stage progress', lambda: self._load_progress(user_id, records), None)

        rows = []
        for r in records:
            evidence = self._progress_evidence.get(str(r.assessment_id)) or {}
            declaration = evidence.get('declaration')
            confirmation = None
            basis = None
            if declaration is not None:
                basis = 'M2_CONFIRMATION'
                confirmation = {
                    'id': declaration.get('confirmation_id'),
                    'm2_id': evidence.get('m2_assessment_id'),
                    'assessment_revision': declaration.get('assessment_revision'),
                }
            elif r.requirements_saved_at is not None:
                basis = 'REQUIREMENTS'
            row = self.payload(
                r,
                # The summary read already decorated the property. Avoiding a
                # second catalogue read keeps this phase independent.
                prop={},
                capabilities=capabilities or {},
                progress=self._progress(r),
                stage_2_basis=basis,
                confirmation=confirmation,
            )
            row.update(participation.get(r.assessment_id, {}))
            rows.append(row)
        return {
            'data': rows,
            'meta': {'total': len(rows), 'limit': limit, 'offset': offset},
        }
