from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sitewise.ml.model_loader import GENERAL_MODEL_NAME, GENERAL_SCORE_MEANING, ModelLoader

@dataclass(frozen=True)
class VariantInfo:
    key: str
    layer1_model: str
    artifact: str
    version: str | None
    feature_count: int | None
    research_only: bool
    production_ready: bool | None
    score_source: str
    score_meaning: str
    notes: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.layer1_model,
            "layer1_model": self.layer1_model,
            "artifact": self.artifact,
            "version": self.version,
            "feature_count": self.feature_count,
            "research_only": self.research_only,
            "production_ready": self.production_ready,
            "score_source": self.score_source,
            "score_meaning": self.score_meaning,
            "notes": list(self.notes),
        }


def resolve_variant() -> VariantInfo:
    """Return metadata from the sole general location model's fitted artifact."""
    loaded = ModelLoader().load_cached()
    return VariantInfo(
        key="expanded64",
        layer1_model=GENERAL_MODEL_NAME,
        artifact=f"{GENERAL_MODEL_NAME}.joblib",
        version=loaded.meta["model_variant"],
        feature_count=len(loaded.feature_names),
        research_only=True,
        production_ready=bool(loaded.meta["production_ready"]),
        score_source="Expanded64 v2 inference on the property's resolved feature vector",
        score_meaning=GENERAL_SCORE_MEANING,
        notes=(f"Recorded spatial P-vs-U ROC-AUC: {loaded.meta['mean_cv_auc_P_vs_U']:.12g}.",),
    )
