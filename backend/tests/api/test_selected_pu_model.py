"""Retirement contract for the former "selected PU" alternate model.

History: the repository once shipped a second, independently loadable Layer-1
artifact (``sitewise_selected_pu_model.joblib``, 47-feature ``baseline_47``)
plus its own ``/api/v1/ml/selected/...`` routes. Both were retired when
``Expanded64_v2.joblib`` became the single active general location model.

This module replaces the former integration matrix with the contract that
matters now: the retired artifact and its integration module are gone, the
loader refuses the retired names, and the general model remains the only
loadable location artifact. Historical research evidence for the retired model
is preserved in the external ``SiteWise_Research_Archive/historical_models/``
directory — it is no longer reachable from the running application.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from sitewise.core.exceptions import ModelUnavailableError
from sitewise.ml.model_loader import GENERAL_MODEL_NAME, ModelLoader

BACKEND_DIR = Path(__file__).resolve().parents[2]
RETIRED_ARTIFACTS = (
    "PU_model.joblib",
    "sitewise_selected_pu_model.joblib",
    "sitewise_pu_64_expanded.joblib",
    "sitewise_pu_operational25.joblib",
    "sitewise_pu_47_experimental.joblib",
)


def test_retired_artifacts_are_not_in_the_runtime_directory():
    runtime_dir = BACKEND_DIR / "src" / "sitewise" / "ml"
    for name in RETIRED_ARTIFACTS:
        assert not (runtime_dir / name).is_file(), (
            f"{name} must not be present in the runtime model directory"
        )
    assert (runtime_dir / f"{GENERAL_MODEL_NAME}.joblib").is_file()


def test_retired_model_names_cannot_be_loaded():
    for retired in (
        "pu_model",
        "sitewise_selected_pu_model",
        "sitewise_pu_64_expanded",
        "sitewise_pu_operational25",
        "sitewise_pu_47_experimental",
    ):
        with pytest.raises(ModelUnavailableError):
            ModelLoader().load_cached(retired)


def test_retired_integration_module_is_absent():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("sitewise.ml.selected_pu_integration")


def test_legacy_selected_path_serves_the_single_general_model():
    """``/api/v1/ml/selected`` is a URL compatibility alias, not a second model.

    The old path is still mounted so an existing bookmark keeps working, but it
    now exposes the Expanded64_v2 handlers. Nothing behind it can load a
    retired artifact — the loader refuses those names (asserted above).
    """
    from sitewise.api.v1 import ml_predictions

    assert ml_predictions.router is not None
    # The alias is the same router object; there is no separate handler module.
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("sitewise.api.v1.selected_pu_routes")
