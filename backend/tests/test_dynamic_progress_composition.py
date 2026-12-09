"""Progress must describe the same dynamic questionnaire as Stage 5."""
from uuid import uuid4
from unittest.mock import Mock
from sitewise.services import assessment_progress as progress
from sitewise.services import confirmed_question_pool, questionnaire_composition
from sitewise.cq_successor.preview_catalogue import PreviewQuestionCatalogue
from sitewise.api.v1.project1_stage5_composed import _objective_authority


def test_dynamic_progress_excludes_legacy_population_obligations(monkeypatch):
    pool = {"assessment_id": str(uuid4()), "contract": "sitewise-confirmed-question-pool/1",
            "questions": [{"v7_question": True}], "excluded": []}
    monkeypatch.setattr(confirmed_question_pool, "build", lambda **kwargs: pool)
    monkeypatch.setattr(questionnaire_composition, "load_declarations", lambda *args, **kwargs:
                        {"study_area": None, "concept_version": None, "priced_offer": None})
    monkeypatch.setattr(questionnaire_composition, "count_authorised_objectives", lambda *args, **kwargs: 0)
    dynamic = {"composition_status": "VALID", "counts": {"fixed_core": 0, "additional": 1},
               "population_status": "POPULATED", "additional_status": "AVAILABLE",
               "admitted_objective_count": 1, "validation": {"status": "VALID"},
               "unresolved_requirements": [], "items": [], "sections": []}
    compose = Mock(return_value=dynamic)
    monkeypatch.setattr(questionnaire_composition, "compose_confirmed_dynamic", compose)
    legacy = Mock(side_effect=AssertionError("Legacy catalogue must not be read"))
    monkeypatch.setattr(PreviewQuestionCatalogue, "load", legacy)
    result = progress._compose_evidence(Mock(), m2_id=uuid4(), actor_id=uuid4(),
                                       revision=14, confirmation_id=uuid4())
    assert result["status"] == "VALID"
    assert result["counts"]["fixed_core"] == 0
    assert result["blocking_requirements"] == []
    assert result["confirmed_questions"] == 1
    compose.assert_called_once()
    legacy.assert_not_called()


def test_objective_authority_is_shared_and_distinguishes_unavailable():
    resolution = {
        "contract_version": "objective-resolution/1",
        "counts": {"objectives": 3},
        "objectives": [
            {"objective_id": "O01", "kind": "FIXED", "in_scope": True},
            {"objective_id": "AO03", "qg_identity": "AO03", "kind": "ADDITIONAL",
             "in_scope": True, "applicable": True, "decision": "APPROVED"},
            {"objective_id": "AO04", "qg_identity": "AO04", "kind": "ADDITIONAL",
             "in_scope": True, "applicable": False, "decision": "APPROVED"},
        ],
    }
    coverage = {"contract_version": "coverage/1", "counts": {"covered": 1},
                "complete": False, "blockers": [{"code": "X"}]}
    view = _objective_authority(resolution, coverage)
    assert view["objective_scope"]["status"] == "VERIFIED"
    assert view["objective_scope"]["permanent_objective_ids"] == ["O01"]
    assert view["objective_scope"]["approved_additional_objective_ids"] == ["AO03"]
    assert view["objective_coverage"] == {
        "contract_version": "coverage/1", "counts": {"covered": 1},
        "complete": False, "blockers": [{"code": "X"}]}
    assert "O1" in view["objective_resolution"]["objectives"][0]["objective_id"] or \
        view["objective_resolution"]["objectives"][0]["objective_id"] == "O01"

    unavailable = _objective_authority({}, {})
    assert unavailable["objective_scope"]["status"] == "UNAVAILABLE"
    assert unavailable["objective_scope"]["approved_additional_objective_ids"] == []
