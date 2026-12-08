"""Synthetic tests for the versioned, read-only assessment readiness contract."""
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sitewise.core.exceptions import ConflictError
from sitewise.services.assessment_link_service import AssessmentLinkError
from sitewise.services.assessment_workflow_readiness import workflow_readiness


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.actor = uuid4()
        self.assessment = SimpleNamespace(assessment_id=uuid4(), property_selected_at="set")
        self.m2_id = uuid4()
        self.receipt = uuid4()
        outer = self

        class Link:
            def resolve(self, **kwargs):
                assert kwargs["user_id"] == outer.actor
                assert kwargs["create_if_missing"] is False
                return SimpleNamespace(m2_assessment_id=outer.m2_id)

        class Repo:
            def latest_confirmation(self, assessment_id, actor):
                assert assessment_id == outer.m2_id and actor == outer.actor
                return {"id": outer.receipt, "assessment_revision": 7, "is_current": True}

        class M2:
            repo = Repo()

            @contextmanager
            def locked_confirmed_source(self, assessment_id, actor, *, confirmation_id, expected_revision):
                assert assessment_id == outer.m2_id and actor == outer.actor
                assert confirmation_id == outer.receipt and expected_revision == 7
                yield {"confirmation_id": confirmation_id, "assessment_revision": 7,
                       "snapshot_digest": "fixture-digest"}

        self.link, self.m2 = Link(), M2()

    def run_read(self):
        return workflow_readiness(self.assessment, self.actor, "test@example.invalid", self.link, self.m2)

    def test_current_confirmation_enables_stage_three_without_downstream_completion(self):
        result = self.run_read()
        self.assertTrue(result["stage_2"]["complete"])
        self.assertTrue(result["stage_3"]["enterable"])
        self.assertFalse(result["stage_3"]["complete"])
        self.assertFalse(result["stage_4"]["complete"])
        self.assertFalse(result["stage_5"]["complete"])
        self.assertTrue(result["stage_5"]["preview_enterable"])
        self.assertEqual(result["stage_2"]["assessment_revision"], 7)

    def test_unlinked_and_stale_confirmation_fail_closed(self):
        self.link.resolve = lambda **kw: (_ for _ in ()).throw(AssessmentLinkError("ASSESSMENT_NOT_LINKED", "missing", 404))
        # Enforcement pinned on: this asserts the rule, not the deployment's
        # temporary CP-TEMP-02 deferral.
        unlinked = self._read_with_enforcement(False)
        self.assertFalse(unlinked["stage_3"]["enterable"])
        self.assertTrue(unlinked["stage_5"]["preview_enterable"])
        self.assertFalse(unlinked["stage_5"]["complete"])
        self.setUp()
        self.m2.repo.latest_confirmation = lambda *args: {"is_current": False}
        self.assertEqual(self.run_read()["stage_2"]["reason"], "CURRENT_CONFIRMATION_REQUIRED")

    def test_invalid_provenance_fails_closed(self):
        @contextmanager
        def invalid(*args, **kwargs):
            raise ConflictError("stale")
            yield
        self.m2.locked_confirmed_source = invalid
        self.assertEqual(self.run_read()["stage_2"]["reason"], "CONFIRMATION_STALE_OR_INVALID")
        self.assertFalse(self._read_with_enforcement(False)["stage_3"]["enterable"])

    def test_foreign_owner_refusal_is_not_swallowed(self):
        self.link.resolve = lambda **kw: (_ for _ in ()).throw(AssessmentLinkError("ASSESSMENT_NOT_OWNED", "forbidden", 403))
        with self.assertRaises(AssessmentLinkError):
            self.run_read()

    def test_stage_one_still_required(self):
        self.assessment.property_selected_at = None
        self.assertFalse(self._read_with_enforcement(False)["stage_3"]["enterable"])

    def test_readiness_and_record_share_one_progress_number(self):
        """The stepper and the dashboard must not derive the count themselves."""
        result = self.run_read()
        self.assertEqual(result["contract_version"], "sitewise-assessment-workflow/4")
        self.assertEqual(result["progress"]["completed_stages"], 2)
        self.assertEqual(result["progress"]["total_stages"], 5)
        self.assertEqual(result["progress"]["progress_percent"], 40)
        self.assertEqual(result["progress"]["remaining_stages"], 3)

    def test_loaded_evidence_reaches_the_stage_four_and_five_evaluators(self):
        """Every key the loader produces must survive ``_read_objectives``.

        ``_read_objectives`` used to copy a fixed allow-list of seven keys and
        silently dropped ``composition``, ``coverage``, ``readiness`` and
        ``report``. ``evaluate()`` reads those four for stages 4 and 5, so this
        endpoint reported stage 4 as QUESTIONNAIRE_COMPOSITION_NOT_VALID and
        stage 5 as STAGE_4_INCOMPLETE on a record whose composed document was
        valid and every objective was covered -- while the stage panels, which
        read the loader directly, showed the opposite. The allow-list is gone;
        this test pins the behaviour it was hiding.
        """
        from sitewise.services import assessment_progress

        loaded = {
            # Authoritative keys the caller re-derives; these must NOT win.
            "property_selected_at": "set",
            "requirements_saved_at": None,
            "linked": True,
            "declaration": {"confirmation_id": str(self.receipt),
                            "assessment_revision": 7,
                            "snapshot_digest": "fixture-digest"},
            "declaration_reason": None,
            # Everything the loader adds, including the four that were dropped.
            "store_readable": True,
            "instrument_version": "M2V1-20261114-1",
            "m2_assessment_id": str(self.m2_id),
            "objectives": {"total": 1, "verified": 1, "completed_at": None},
            "candidates": {"current": 1, "approved": 1, "rejected": 0,
                           "pending": 0, "completed_at": None},
            "stage3": {"complete": True, "reason": None, "completed_at": None},
            "composition": {"status": assessment_progress.COMPOSITION_VALID,
                            "reason": None},
            "coverage": {"complete": True, "reason": None},
            "readiness": {"ready": False},
            "report": {"sections": 0},
            "publication": {
                "state": "PUBLISHED",
                "release_complete": True,
                "is_current_for_revision": True,
                "release_id": str(uuid4()),
                "manifest_hash": "a" * 64,
                "release_created_at": "2026-12-08T00:00:00+00:00",
                "question_count": 5,
            },
            "stage5": {},
            "preview": {"status": "DRAFT_AVAILABLE", "reason": None},
        }
        # A non-None session makes ``_read_objectives`` take the loader branch.
        self.m2.repo.session = object()

        with patch.object(assessment_progress, "load_evidence",
                          return_value={str(self.assessment.assessment_id): loaded}):
            result = self.run_read()

        # Stage 4 is only COMPLETE when composition and coverage both arrived;
        # before the fix it reported QUESTIONNAIRE_COMPOSITION_NOT_VALID here.
        self.assertTrue(result["stage_4"]["complete"],
                        result["stage_4"]["reason"])
        # Stage 5 completes on S5-01..S5-05. Readiness alone is not enough; the
        # loaded fixture also carries a persisted, current, verified release.
        self.assertTrue(result["stage_5"]["complete"],
                        result["stage_5"]["reason"])
        self.assertEqual(result["progress"]["progress_percent"], 100)

        # Pin the propagation directly, including the four keys that were dropped.
        from sitewise.services import assessment_workflow_readiness as readiness_mod

        with patch.object(assessment_progress, "load_evidence",
                          return_value={str(self.assessment.assessment_id): loaded}):
            evidence = assessment_progress.empty_evidence("set", None)
            sentinel = {"confirmation_id": "already-validated"}
            evidence["declaration"] = sentinel
            evidence["declaration_reason"] = None
            readiness_mod._read_objectives(evidence, self.assessment, self.actor, self.m2)

        for key in ("composition", "coverage", "readiness", "report",
                    "publication", "stage3", "candidates", "objectives",
                    "instrument_version", "store_readable", "m2_assessment_id",
                    "preview"):
            self.assertEqual(evidence[key], loaded[key], key)
        # The provenance-validated declaration is authoritative and must not be
        # replaced by the loader's plain link query.
        self.assertIs(evidence["declaration"], sentinel)
        # The stages the progress block counts are the same stage objects.
        completed = sum(1 for key in ("stage_1", "stage_2", "stage_3", "stage_4", "stage_5")
                        if result[key]["complete"])
        self.assertEqual(completed, result["progress"]["completed_stages"])

    def test_ready_but_unpublished_stays_at_four_of_five(self):
        """An assembled draft is 80%, never 100%, until S5-05 sees a release."""
        from sitewise.services import assessment_progress

        loaded = {
            "property_selected_at": "set",
            "requirements_saved_at": None,
            "linked": True,
            "declaration": {"confirmation_id": str(self.receipt),
                            "assessment_revision": 7,
                            "snapshot_digest": "fixture-digest"},
            "declaration_reason": None,
            "store_readable": True,
            "instrument_version": "M2V1-20261114-1",
            "m2_assessment_id": str(self.m2_id),
            "objectives": {"total": 1, "verified": 1, "completed_at": None},
            "candidates": {"current": 1, "approved": 1, "rejected": 0,
                           "pending": 0, "completed_at": None},
            "stage3": {"complete": True, "reason": None, "completed_at": None},
            "composition": {"status": assessment_progress.COMPOSITION_VALID,
                            "reason": None},
            "coverage": {"complete": True, "reason": None},
            "readiness": {"ready_for_publication": True,
                          "questionnaire_available": True},
            "report": {"section_count": 9},
            "publication": {"state": "NOT_PUBLISHED"},
            "stage5": {},
            "preview": {"status": "DRAFT_AVAILABLE", "reason": None},
        }
        self.m2.repo.session = object()
        with patch.object(assessment_progress, "load_evidence",
                          return_value={str(self.assessment.assessment_id): loaded}):
            result = self.run_read()

        self.assertTrue(result["stage_4"]["complete"])
        self.assertFalse(result["stage_5"]["complete"])
        self.assertEqual(result["stage_5"]["reason"],
                         "QUESTIONNAIRE_PUBLICATION_NOT_PERSISTED")
        self.assertEqual(result["progress"]["completed_stages"], 4)
        self.assertEqual(result["progress"]["remaining_stages"], 1)
        self.assertEqual(result["progress"]["progress_percent"], 80)
        self.assertEqual(result["progress"]["current_stage"], 5)
        self.assertIn("sitewise-stage5-completion/2",
                      result["applied_completion_rules"]["stage_5"])

    def test_blocked_stages_name_their_reason(self):
        result = self.run_read()
        outstanding = {entry["stage"]: entry["reason"] for entry in result["outstanding"]}
        self.assertEqual(outstanding["location_evidence"], "NO_RESEARCH_OBJECTIVE")
        self.assertEqual(outstanding["ai_explanation"], "STAGE_3_INCOMPLETE")
        # Every outstanding stage is one of the "remaining" count.
        self.assertEqual(len(result["outstanding"]),
                         result["progress"]["remaining_stages"])
        # "blocked" is the narrower list: governance/storage holds only.
        blocked = {entry["stage"] for entry in result["blocked"]}
        self.assertNotIn("location_evidence", blocked)
        self.assertIn("ai_explanation", blocked)

    def test_stage_five_rule_is_applied_not_proposed(self):
        """CP-INT-07: stage 5's rule is implemented, so it is *applied*.

        Until 2026-11-29 this test asserted the opposite -- that stage 5's rule
        was still a proposal -- because no adopted questionnaire-preview contract
        existed and the rule could not be enforced. ``sitewise-stage5-completion/1``
        replaced the proposal, so the two keys swapped roles. The distinction is
        kept in the payload precisely so a rule that is merely reported can never
        read as one that is enforced; that property is what is asserted here.
        """
        result = self.run_read()
        self.assertFalse(result["stage_5"]["complete"])
        self.assertIn("stage_5", result["applied_completion_rules"])
        self.assertTrue(result["applied_completion_rules"]["stage_5"])
        # Nothing is left reported-but-unenforced.
        self.assertEqual(result["proposed_completion_rules"], {})
        # Every stage names an applied rule.
        for key in ("stage_3", "stage_4", "stage_5"):
            self.assertIn(key, result["applied_completion_rules"])

    # -- Readiness contract: valid, blocked, malformed -----------------------
    #
    # One decision (CP-TEMP-02: is completion enforcement suspended?) is carried
    # twice: as a policy report (`interim_testing.completion_enforced`) and as a
    # per-stage echo (`stage_N.enforcement`). The client accepts an enterable
    # stage over unmet prerequisites *only* when both carriers say DEFERRED, and
    # rejects a payload where they disagree. These tests pin the server half of
    # that agreement: the server must always emit both, always in agreement, and
    # must never leave `enterable` open over unmet prerequisites without saying
    # why.

    def _read_with_enforcement(self, deferred):
        with patch("sitewise.services.interim_testing_policy.active",
                   return_value=deferred):
            return self.run_read()

    def test_valid_deferred_enforcement_declares_itself_on_both_carriers(self):
        """Navigation may open while stage 1 is unmet -- and says so."""
        self.assessment.property_selected_at = None
        result = self._read_with_enforcement(True)
        self.assertFalse(result["stage_1"]["complete"])
        self.assertTrue(result["stage_3"]["enterable"])
        # Navigation opened; completion did not move.
        self.assertFalse(result["stage_3"]["complete"])
        self.assertEqual(result["stage_3"]["enforcement"], "DEFERRED")
        self.assertIs(result["interim_testing"]["completion_enforced"], False)
        self.assertIs(result["interim_testing"]["active"], True)
        self.assertEqual(result["interim_testing"]["policy_version"],
                         "project1-interim-testing/1")

    def test_blocked_enforcement_keeps_the_stage_closed(self):
        """With enforcement active, an unmet prerequisite closes navigation."""
        self.assessment.property_selected_at = None
        result = self._read_with_enforcement(False)
        self.assertFalse(result["stage_1"]["complete"])
        self.assertFalse(result["stage_3"]["enterable"])
        self.assertEqual(result["stage_3"]["enforcement"], "ENFORCED")
        self.assertIs(result["interim_testing"]["completion_enforced"], True)
        self.assertIs(result["interim_testing"]["active"], False)

    def test_enterable_over_unmet_prerequisites_always_declares_deferral(self):
        """The invariant the client enforces, asserted at the source.

        For both policy states and every prerequisite combination the server can
        produce, an enterable stage over an incomplete stage 1/2 must carry the
        deferral declaration on both carriers. This is what makes the client's
        stricter parser safe rather than merely lenient.
        """
        for deferred in (False, True):
            for stage_one_done in (False, True):
                self.setUp()
                if not stage_one_done:
                    self.assessment.property_selected_at = None
                result = self._read_with_enforcement(deferred)
                enterable = result["stage_3"]["enterable"]
                prerequisites = (result["stage_1"]["complete"]
                                 and result["stage_2"]["complete"])
                if enterable and not prerequisites:
                    self.assertIs(
                        result["interim_testing"]["completion_enforced"], False,
                        "enterable over unmet prerequisites without a policy declaration")
                    self.assertEqual(
                        result["stage_3"]["enforcement"], "DEFERRED",
                        "enterable over unmet prerequisites without a stage declaration")

    def test_the_two_deferral_carriers_cannot_disagree(self):
        """Both carriers derive from one call, so a malformed pairing is impossible."""
        for deferred in (False, True):
            self.setUp()
            result = self._read_with_enforcement(deferred)
            report = result["interim_testing"]
            self.assertEqual(report["completion_enforced"], not report["active"])
            expected = "DEFERRED" if report["completion_enforced"] is False else "ENFORCED"
            self.assertEqual(result["stage_3"]["enforcement"], expected)
            self.assertEqual(result["stage_4"]["enforcement"], expected)
            self.assertEqual(result["stage_3"]["enforcement"],
                             result["stage_4"]["enforcement"])

    def test_deferral_never_reports_a_stage_complete(self):
        """CP-TEMP-02 is navigation only: the stage flags are untouched."""
        deferred = self._read_with_enforcement(True)
        enforced = self._read_with_enforcement(False)
        for key in ("stage_1", "stage_2", "stage_3", "stage_4", "stage_5"):
            self.assertEqual(deferred[key]["complete"], enforced[key]["complete"],
                             f"{key} completion moved when enforcement was deferred")
            self.assertEqual(deferred[key]["state"], enforced[key]["state"])
        self.assertEqual(deferred["progress"], enforced["progress"])

    def test_unlinked_assessment_reports_no_progress_beyond_stage_one(self):
        self.link.resolve = lambda **kw: (_ for _ in ()).throw(
            AssessmentLinkError("ASSESSMENT_NOT_LINKED", "missing", 404))
        result = self.run_read()
        self.assertEqual(result["progress"]["completed_stages"], 1)
        self.assertEqual(result["stage_2"]["reason"], "M2_NOT_LINKED")

    def test_authenticated_http_route_uses_owned_assessment(self):
        from sitewise.api.v1 import assessments
        app = FastAPI()
        app.include_router(assessments.router, prefix="/assessments")
        app.dependency_overrides[assessments.get_db] = lambda: object()
        app.dependency_overrides[assessments.get_analytics_db] = lambda: object()
        app.dependency_overrides[assessments.require_entrepreneur] = lambda: SimpleNamespace(
            user_id=self.actor, email="test@example.invalid")
        app.dependency_overrides[assessments.get_assessment_link_service] = lambda: self.link
        app.dependency_overrides[assessments.get_m2_service] = lambda: self.m2
        service = SimpleNamespace(get_owned=lambda aid, owner: self.assessment
                                  if aid == self.assessment.assessment_id and owner == self.actor
                                  else None)
        with patch.object(assessments, "_service", return_value=service):
            response = TestClient(app).get(f"/assessments/{self.assessment.assessment_id}/workflow-readiness")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertTrue(response.json()["stage_3"]["enterable"])

    def test_preview_http_exposes_only_bound_unavailable_state(self):
        from sitewise.api.v1 import assessments
        app = FastAPI()
        app.include_router(assessments.router, prefix="/assessments")
        app.dependency_overrides[assessments.get_db] = lambda: object()
        app.dependency_overrides[assessments.get_analytics_db] = lambda: object()
        app.dependency_overrides[assessments.require_entrepreneur] = lambda: SimpleNamespace(
            user_id=self.actor, email="test@example.invalid")
        app.dependency_overrides[assessments.get_assessment_link_service] = lambda: self.link
        app.dependency_overrides[assessments.get_m2_service] = lambda: self.m2
        service = SimpleNamespace(get_owned=lambda aid, owner: self.assessment)
        with patch.object(assessments, "_service", return_value=service):
            response = TestClient(app).get(f"/assessments/{self.assessment.assessment_id}/questionnaire-preview")
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result['marketplace_assessment_id'], str(self.assessment.assessment_id))
        self.assertEqual(result['m2_assessment_id'], str(self.m2_id))
        self.assertEqual(result['confirmation_id'], str(self.receipt))
        self.assertEqual(result['assessment_revision'], 7)
        self.assertEqual(result['status'], 'UNAVAILABLE')
        self.assertEqual(result['question_items'], [])
        self.assertFalse(result['fielding_authorized'])
        self.assertFalse(result['publication_authorized'])

    def test_preview_refuses_cross_owner_before_link_read(self):
        from fastapi import HTTPException
        from sitewise.api.v1 import assessments
        app = FastAPI()
        app.include_router(assessments.router, prefix="/assessments")
        app.dependency_overrides[assessments.get_db] = lambda: object()
        app.dependency_overrides[assessments.get_analytics_db] = lambda: object()
        app.dependency_overrides[assessments.require_entrepreneur] = lambda: SimpleNamespace(
            user_id=self.actor, email="test@example.invalid")
        def forbidden(**kwargs):
            raise AssertionError('foreign assessment must not resolve a link')
        self.link.resolve = forbidden
        app.dependency_overrides[assessments.get_assessment_link_service] = lambda: self.link
        app.dependency_overrides[assessments.get_m2_service] = lambda: self.m2
        def refuse(aid, owner):
            raise HTTPException(status_code=404, detail='Assessment not found')
        with patch.object(assessments, "_service", return_value=SimpleNamespace(get_owned=refuse)):
            response = TestClient(app).get(f"/assessments/{uuid4()}/questionnaire-preview")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
