"""Progress must describe the same dynamic questionnaire as Stage 5."""
from uuid import uuid4
from unittest.mock import Mock
from sitewise.services import assessment_progress as progress
from sitewise.services import confirmed_question_pool, questionnaire_composition
from sitewise.cq_successor.preview_catalogue import PreviewQuestionCatalogue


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
