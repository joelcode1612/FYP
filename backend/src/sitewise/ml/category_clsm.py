"""Category-Specific Location Suitability Models (CLSM), research mode.

Four INDEPENDENT binary P-versus-U models, one per F&B category, supplied in
``ml_reference/four_category_pu_2026_12``. They answer a different question
from the legacy multiclass Business-Type model: *given that the entrepreneur
has chosen this category, how closely do the property's geographical
characteristics resemble established outlets of that category?*

What this module deliberately does NOT do
-----------------------------------------
* It never compares the four outputs with each other. They come from separately
  trained, separately calibrated models; a softmax or a "highest wins" rule
  would invent a comparison the research does not support.
* It never feeds the score into ranking, eligibility or the GLSM.
* It never presents the score as a success, survival or profitability
  probability. P is "established outlet", U is *unlabelled* — not a confirmed
  failure.

All four models share ONE ordered 54-feature manifest, taken from each
artefact's own ``feature_names``. The order is never inferred from a database
column order. The seven undocumented additions used by the superseded
61-feature experiments are absent from the final contract.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import joblib
import numpy as np

ARTIFACT_DIR = (
    Path(__file__).resolve().parents[3]
    / "ml_reference"
    / "four_category_pu_2026_12"
    / "models"
)
TRAINING_CSV = ARTIFACT_DIR.parent / "SiteWise_FNB_Category_61_1796.csv"

ARTIFACTS: dict[str, str] = {
    "Restaurant": "SiteWise_Restaurant_PU_RESEARCH_ONLY.joblib",
    "Cafe / Coffee": "SiteWise_Cafe_Coffee_PU_RESEARCH_ONLY.joblib",
    "Bakery / Dessert / Beverage": (
        "SiteWise_Bakery_Dessert_Beverage_PU_RESEARCH_ONLY.joblib"
    ),
    "Fast Food / Takeaway": "SiteWise_Fast_Food_Takeaway_PU_RESEARCH_ONLY.joblib",
}

MODEL_FAMILY = "sitewise_clsm_four_category_pu"
MODEL_VERSION = "2026_12_clsm_54_v1"

SCORE_MEANING = (
    "P-versus-U research association score. P is an established outlet of the "
    "selected category; U is unlabelled commercial property, NOT a confirmed "
    "failure. Scores are not calibrated business-success probabilities and are "
    "not comparable across categories."
)

LIMITATION = (
    "This research model evaluates how closely the property's geographical "
    "characteristics resemble established outlets of your selected business "
    "category. It does not predict business success or profitability."
)


class ClsmUnavailable(RuntimeError):
    """The requested category cannot be scored without fabricating a result."""


@dataclass(frozen=True)
class ClsmBundle:
    category: str
    model: Any
    feature_names: tuple[str, ...]
    sha256: str
    counts: dict[str, Any]
    warning: str

    @property
    def feature_count(self) -> int:
        return len(self.feature_names)


@lru_cache(maxsize=8)
def load(category: str) -> ClsmBundle:
    """Load one category's artefact exactly once per process."""
    filename = ARTIFACTS.get(category)
    if filename is None:
        raise ClsmUnavailable(f"No category-specific model for {category!r}.")
    path = ARTIFACT_DIR / filename
    if not path.is_file():
        raise ClsmUnavailable(f"Model artefact missing: {filename}")
    payload = joblib.load(path)
    model = payload.get("model")
    names = payload.get("feature_names")
    if model is None or not names:
        raise ClsmUnavailable(f"Artefact {filename} has no model/feature manifest.")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return ClsmBundle(
        category=str(payload.get("category", category)),
        model=model,
        feature_names=tuple(str(n) for n in names),
        sha256=digest,
        counts=dict(payload.get("counts") or {}),
        warning=str(payload.get("warning") or ""),
    )


def resolve_category(value: str | None) -> str | None:
    """Map an entrepreneur-facing label onto one of the four artefacts."""
    if not value:
        return None
    raw = value.strip().lower()
    if not raw:
        return None
    for label in ARTIFACTS:
        if raw == label.lower():
            return label
    aliases = {
        "cafe": "Cafe / Coffee",
        "café": "Cafe / Coffee",
        "coffee": "Cafe / Coffee",
        "cafe / coffee": "Cafe / Coffee",
        "bakery": "Bakery / Dessert / Beverage",
        "dessert": "Bakery / Dessert / Beverage",
        "beverage": "Bakery / Dessert / Beverage",
        "fast food": "Fast Food / Takeaway",
        "takeaway": "Fast Food / Takeaway",
        "restaurant": "Restaurant",
    }
    for key, label in aliases.items():
        if key in raw:
            return label
    return None


def _vector(features: dict[str, Any], names: tuple[str, ...]) -> tuple[np.ndarray, list[str]]:
    """Build the manifest-ordered vector; NaN only where the value is absent.

    The saved pipeline's own median imputer is what the research used, so a
    missing value follows the TRAINING treatment rather than an invented zero.
    The imputed names are reported so the UI can be honest about coverage.
    """
    values: list[float] = []
    imputed: list[str] = []
    for name in names:
        raw = features.get(name)
        if raw is None:
            values.append(float("nan"))
            imputed.append(name)
            continue
        if isinstance(raw, bool):
            raise ClsmUnavailable(f"Feature {name} must be numeric.")
        try:
            number = float(raw)
        except (TypeError, ValueError) as exc:
            raise ClsmUnavailable(f"Feature {name} must be numeric.") from exc
        if not math.isfinite(number):
            values.append(float("nan"))
            imputed.append(name)
            continue
        values.append(number)
    if len(imputed) == len(names):
        raise ClsmUnavailable(
            "None of this category's required geographical features is "
            "available for the property."
        )
    return np.asarray([values], dtype=float), imputed


def evaluate(features: dict[str, Any], category: str | None) -> dict[str, Any]:
    """Score ONE property for the entrepreneur's selected category."""
    label = resolve_category(category)
    if label is None:
        return {
            "available": False,
            "model": MODEL_FAMILY,
            "model_version": MODEL_VERSION,
            "research_only": True,
            "reason": {
                "code": "unsupported_category",
                "message": (
                    "Select one of the four supported F&B categories to receive "
                    "a category-specific evaluation."
                ),
            },
        }
    bundle = load(label)
    X, imputed = _vector(features, bundle.feature_names)
    try:
        probability = float(bundle.model.predict_proba(X)[0, 1])
    except Exception as exc:  # noqa: BLE001 - surfaced, never guessed
        return {
            "available": False,
            "model": MODEL_FAMILY,
            "model_version": MODEL_VERSION,
            "category": label,
            "research_only": True,
            "reason": {
                "code": "inference_failed",
                "message": f"{type(exc).__name__}: {exc}",
            },
        }
    if not math.isfinite(probability):
        return {
            "available": False,
            "model": MODEL_FAMILY,
            "model_version": MODEL_VERSION,
            "category": label,
            "research_only": True,
            "reason": {
                "code": "non_finite_output",
                "message": "The category model returned a non-finite score.",
            },
        }
    return {
        "available": True,
        "model": MODEL_FAMILY,
        "model_version": MODEL_VERSION,
        "category": label,
        "artifact": ARTIFACTS[label],
        "artifact_sha256": bundle.sha256,
        "algorithm": type(bundle.model.steps[-1][1]).__name__,
        "feature_count": bundle.feature_count,
        "available_features": bundle.feature_count - len(imputed),
        "feature_completeness": round(
            (bundle.feature_count - len(imputed)) / bundle.feature_count, 3
        ),
        "imputed_features": imputed,
        "score": round(probability, 6),
        "score_kind": "p_vs_u_proxy",
        "score_meaning": SCORE_MEANING,
        "interpretation": LIMITATION,
        "training_counts": bundle.counts.get(label),
        "research_only": True,
    }


# --------------------------------------------------------------- explanation

@lru_cache(maxsize=4)
def _background(category: str) -> np.ndarray:
    """Real training observations for the model's own feature manifest."""
    import pandas as pd

    bundle = load(category)
    frame = pd.read_csv(TRAINING_CSV, usecols=list(bundle.feature_names))
    sample = frame.dropna(how="all").head(200)
    return sample.to_numpy(dtype=float)


def explain(features: dict[str, Any], category: str | None) -> dict[str, Any]:
    """Category-specific SHAP contributions, verified for additivity.

    The explained output space is stated explicitly: log-odds for the linear
    model, positive-class probability for the tree ensembles. Contributions
    are never rescaled into "percentage points".
    """
    label = resolve_category(category)
    if label is None:
        return {"available": False, "reason": "unsupported_category"}
    bundle = load(label)
    try:
        import shap
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"shap_unavailable: {exc}"}

    X, _imputed = _vector(features, bundle.feature_names)
    imputer = bundle.model.steps[0][1]
    estimator = bundle.model.steps[-1][1]
    Xt = imputer.transform(X)
    background = _background(label)
    background_t = imputer.transform(background)

    try:
        if type(estimator).__name__ == "LogisticRegression":
            explainer = shap.LinearExplainer(estimator, background_t)
            values = np.asarray(explainer.shap_values(Xt), dtype=float)
            base = float(np.asarray(explainer.expected_value).reshape(-1)[0])
            output = float(estimator.decision_function(Xt)[0])
            output_space = "log_odds"
            method = "LinearExplainer"
        else:
            # Path-dependent explanations are exact for tree ensembles: the
            # base value plus contributions reconstructs the model output to
            # machine precision. Interventional explanations depend on the
            # background sample and leave a small residual, which would make
            # the additivity check meaningless.
            explainer = shap.TreeExplainer(
                estimator, feature_perturbation="tree_path_dependent"
            )
            raw = explainer.shap_values(Xt)
            values = np.asarray(raw, dtype=float)
            if values.ndim == 3:  # (rows, features, classes)
                values = values[0, :, 1]
            elif values.ndim == 2 and values.shape[0] == 1:
                values = values[0]
            # A single-row explanation is flattened to (features,); normalise
            # back to (1, features) so indexing stays uniform across shap
            # versions and estimator families.
            values = values.reshape(1, Xt.shape[1])
            base_arr = np.asarray(explainer.expected_value, dtype=float).reshape(-1)
            base = float(base_arr[1] if base_arr.size > 1 else base_arr[0])
            # HistGradientBoosting explanations are additive in the raw margin,
            # not in the sigmoid probability. Comparing the sum against
            # predict_proba would report a false additivity failure.
            if hasattr(estimator, "decision_function"):
                output = float(estimator.decision_function(Xt)[0])
                output_space = "log_odds"
            else:
                output = float(estimator.predict_proba(Xt)[0, 1])
                output_space = "probability"
            method = "TreeExplainer"
    except Exception as exc:  # noqa: BLE001 - explicit unavailable, never invented
        return {
            "available": False,
            "reason": f"explainer_failed: {type(exc).__name__}: {exc}",
        }

    contributions = [
        {
            "feature": name,
            "value": (None if not math.isfinite(float(Xt[0, i])) else float(Xt[0, i])),
            "contribution": float(values[0, i]),
        }
        for i, name in enumerate(bundle.feature_names)
    ]
    total = base + float(values.sum())
    additivity_error = abs(total - output)
    contributions.sort(key=lambda c: -abs(c["contribution"]))
    return {
        "available": True,
        "method": method,
        "output_space": output_space,
        "base_value": base,
        "model_output": output,
        "reconstructed_output": total,
        "additivity_error": additivity_error,
        "additivity_verified": additivity_error <= max(1e-6, abs(output) * 1e-6),
        "top_contributions": contributions[:8],
        "note": (
            "Contributions explain this model's own output; they are not "
            "percentage-point changes in business success."
        ),
    }
