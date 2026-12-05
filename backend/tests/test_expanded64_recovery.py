"""Regression coverage for Expanded64 recovery and worker readiness."""
from types import SimpleNamespace

from sitewise.ml.expanded64_feature_definitions import DEFINITIONS_VERSION
from sitewise.ml.model_loader import GENERAL_MODEL_NAME
from sitewise.ml.pu_expanded import active_expanded_model_name
from sitewise.services import expanded64_enrichment as enrich
from sitewise.services import expanded64_worker as worker
from sitewise.services.age_band_raster_service import (
    SOURCE_NAME as AGE_SOURCE_NAME,
    SOURCE_YEAR as AGE_SOURCE_YEAR,
)
from sitewise.services.property_enrichment_service import coordinate_hash

LAT, LON = 3.2127569, 101.7279309
AGE_NAMES = {"pop_age_0_14_500m", "pop_age_0_14_1km"}


def _age_snapshot(**overrides):
    snapshot = {
        "status": "current",
        "coordinate_hash": coordinate_hash(LAT, LON),
        "calculation_version": enrich.VERSION,
        "definition_version": DEFINITIONS_VERSION,
        "uses_v2_feature_definitions": True,
        "model_name": active_expanded_model_name(),
        "feature_definition_versions": {},
        "values": {
            "age_data_year": AGE_SOURCE_YEAR,
            "age_data_source": AGE_SOURCE_NAME,
            "age_data_status": "500m:COMPLETED; 1km:PARTIAL_COVERAGE",
            "pop_age_0_14_500m": 123,
            "pop_age_0_14_1km": 456,
        },
        "sources": {
            "pop_age_0_14_500m": AGE_SOURCE_NAME,
            "pop_age_0_14_1km": AGE_SOURCE_NAME,
        },
        "methods": {},
        "validated": ["pop_age_0_14_500m"],
    }
    snapshot.update(overrides)
    return snapshot


class _SnapshotSession:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    def execute(self, query, params=None):
        return SimpleNamespace(first=lambda: ({"expanded64_age": self.snapshot},))


def test_stored_age_measurements_are_reused_only_when_compatible():
    reused = enrich._reusable_age_measurements(
        _SnapshotSession(_age_snapshot()), 11991, LAT, LON, AGE_NAMES
    )
    assert reused is not None
    assert reused["values"] == {
        "pop_age_0_14_500m": 123,
        "pop_age_0_14_1km": 456,
    }
    assert reused["validated"] == ["pop_age_0_14_500m"]
    assert reused["reason"] is None

    stale = _age_snapshot(calculation_version="older-version")
    assert enrich._reusable_age_measurements(
        _SnapshotSession(stale), 11991, LAT, LON, AGE_NAMES
    ) is None

    wrong_source = _age_snapshot()
    wrong_source["values"]["age_data_year"] = 2015
    assert enrich._reusable_age_measurements(
        _SnapshotSession(wrong_source), 11991, LAT, LON, AGE_NAMES
    ) is None


def test_age_reuse_accepts_the_general_model_identity():
    snapshot = _age_snapshot(model_name=GENERAL_MODEL_NAME)
    assert enrich._reusable_age_measurements(
        _SnapshotSession(snapshot), 11991, LAT, LON, AGE_NAMES
    ) is not None


def test_failed_radius_is_not_reused_as_zero():
    snapshot = _age_snapshot()
    snapshot["values"]["age_data_status"] = "500m:COMPLETED; 1km:OUT_OF_RASTER"
    reused = enrich._reusable_age_measurements(
        _SnapshotSession(snapshot), 11991, LAT, LON, AGE_NAMES
    )
    assert reused is not None
    assert set(reused["values"]) == {"pop_age_0_14_500m"}


def test_enqueue_outstanding_reports_already_queued(monkeypatch):
    class FakeSession:
        def execute(self, query, params=None):
            text = str(query)
            result = SimpleNamespace(
                first=lambda: (LAT, LON),
                scalars=lambda: iter(["pending"]),
            )
            return result

    monkeypatch.setattr(
        enrich, "outstanding_categories",
        lambda session, property_id, latitude, longitude: ["age"],
    )
    monkeypatch.setattr(
        enrich, "enqueue",
        lambda session, property_id, *, category=None, force=False: False,
    )
    result = enrich.enqueue_outstanding(FakeSession(), 11991)
    assert result["queued"] == []
    assert "already queued" in result["reason"]


class _FakeThread:
    name = "expanded64-enrichment"

    def is_alive(self):
        return True


class _FakeWorkerSession:
    def execute(self, query, params=None):
        text = str(query).lower()
        if "to_regclass" in text:
            return SimpleNamespace(scalar=lambda: "fyp.property_enrichment_category")
        return SimpleNamespace(scalar_one=lambda: 0)


class _FakeWorkerContext:
    def __enter__(self):
        return _FakeWorkerSession()

    def __exit__(self, exc_type, exc, tb):
        return False


def _install_worker(monkeypatch, alive):
    monkeypatch.setattr(
        worker, "_thread", _FakeThread() if alive else None, raising=False
    )
    monkeypatch.setattr(worker, "_stop", object(), raising=False)
    monkeypatch.setattr(worker, "_last_error", None, raising=False)
    monkeypatch.setattr(worker, "_last_success_at", None, raising=False)
    monkeypatch.setattr(worker, "_processed", 7, raising=False)
    monkeypatch.setattr(worker, "Session", lambda engine: _FakeWorkerContext())


def test_worker_status_is_ready_when_thread_and_queue_are_present(monkeypatch):
    _install_worker(monkeypatch, alive=True)
    snapshot = worker.status()
    assert snapshot["running"] is True
    assert snapshot["queue_table"] == "fyp.property_enrichment_category"
    assert snapshot["pending_jobs"] == 0
    assert snapshot["jobs_processed"] == 7
    assert snapshot["ready"] is True
    assert snapshot["status"] == "running"


def test_worker_status_is_unavailable_without_a_live_thread(monkeypatch):
    _install_worker(monkeypatch, alive=False)
    snapshot = worker.status()
    assert snapshot["running"] is False
    assert snapshot["ready"] is False
    assert snapshot["status"] == "unavailable"


def test_location_projection_keeps_prediction_and_explanation(monkeypatch):
    state = {
        "feature_values": {"pop_500m": 10},
        "calculated_features": 69,
        "calculation_status": "current",
        "has_coordinates": True,
        "available": True,
        "score": 0.1234,
        "model_name": "Expanded64_v2",
        "explanation": {"contributions": {"pop_500m": 0.01}},
        "unavailable_reason": None,
    }
    monkeypatch.setattr(enrich, "persisted_association", lambda *a, **k: state)
    monkeypatch.setattr(
        enrich, "measurement_report",
        lambda value: {"measurement_coverage": {"measured": 69}},
    )
    payload = enrich.location_intelligence_projection(
        None, 11992, LAT, LON, address_validation_status="validated"
    )
    assert payload["score"] == 0.1234
    assert payload["explanation"]["contributions"] == {"pop_500m": 0.01}
    assert payload["measurements_available"] is True
    assert payload["measurement_coverage"] == {"measured": 69}
    assert payload["address_validation_status"] == "validated"
