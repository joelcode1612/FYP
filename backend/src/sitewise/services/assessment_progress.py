"""Evidence-based five-stage assessment progress.

One model, one number. The marketplace record (``completed_stages`` /
``progress_percent``), the history list and the versioned readiness contract all
read this module, so the dashboard card, the workspace stepper and the
``/workflow-readiness`` endpoint cannot disagree about how far an assessment has
actually got.

Why this replaced the previous derivation
-----------------------------------------
Progress used to be counted from five legacy timestamp columns on the
``assessment`` row. Three of them (``evidence_reviewed_at``,
``explanation_reviewed_at``, ``report_generated_at``) were only ever written by
``PATCH /assessments/{id} {"complete_stage": ...}``, and those writes were
refused whenever a capability probe said the model artifact or report was
unavailable. The result was a bar that could not pass 40% no matter what the
entrepreneur did, while the readiness contract reported its own separate
verdict. Neither number described the work.

A stage is now COMPLETE only when its own authoritative evidence exists:

===========================  ==========================================
stage                        authoritative evidence
===========================  ==========================================
1 ``select_property``        ``assessment.property_selected_at``
2 ``business_requirements``  a *current*, owner-bound M2 confirmation
3 ``location_evidence``      the Stage 3 contract's own verdict, T3-01..T3-06
4 ``ai_explanation``         an approved current question per verified objective
5 ``assessment_report``      an adopted questionnaire-preview contract
===========================  ==========================================

A button click, a saved draft or a legacy timestamp is not evidence and never
counts. Where a stage's contract is missing or a governance hold applies, the
stage reports BLOCKED with the specific reason instead of pretending to be
complete -- and because only COMPLETE stages are counted, the percentage cannot
run ahead of what actually happened.

Stage keys keep their historical names (``location_evidence`` etc.) because they
are the wire contract the workspace routes on; the labels shown to the
entrepreneur are the redesigned journey names and live in the frontend.
"""
from __future__ import annotations

from typing import Any, Iterable

import contextvars

#: Request-scoped cache for the confirmed question pool. ``workflow_readiness``
#: built the same pool three times per call -- once for canonical objectives,
#: once for coverage and once for the composed verdict -- which measured at
#: ~69% of a ~2s readiness read. The three call sites pass identical arguments
#: and read one consistent snapshot, so the pool is built once per request.
#: This lives in a ContextVar on purpose: it is scoped to a single ``load_evidence``
#: call, never global and never shared across users or requests. Where the cache
#: is unset (every other caller), behaviour is unchanged.
_POOL_CACHE: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "assessment_progress_pool_cache", default=None)


def _build_pool(session, *, assessment_id, actor_id, revision, confirmation_id):
    """Build the confirmed question pool, reused once per request."""
    from sitewise.services import confirmed_question_pool

    cache = _POOL_CACHE.get()
    key = (str(assessment_id), int(revision or 0), str(confirmation_id), str(actor_id))
    if cache is not None:
        pooled = cache.get(key)
        if pooled is not None:
            return pooled
    pool = confirmed_question_pool.build(
        session=session, actor_id=actor_id, assessment_id=assessment_id,
        revision=revision, confirmation_id=confirmation_id)
    if cache is not None:
        cache[key] = pool
    return pool


CONTRACT_VERSION = "sitewise-assessment-progress/1"

# (key, title) in workflow order. Titles are the server fallback; the workspace
# renders its own labels for the same keys.
STAGES: tuple[tuple[str, str], ...] = (
    ("select_property", "Select property"),
    ("business_requirements", "Business requirements"),
    ("location_evidence", "Location evidence"),
    ("ai_explanation", "AI recommendation explanation"),
    ("assessment_report", "Assessment report"),
)
STAGE_KEYS: tuple[str, ...] = tuple(key for key, _ in STAGES)
TOTAL_STAGES = len(STAGES)

# Stage states. COMPLETE is the only state that counts toward progress.
COMPLETE = "COMPLETE"
IN_PROGRESS = "IN_PROGRESS"
BLOCKED = "BLOCKED"
NOT_AVAILABLE = "NOT_AVAILABLE"

# Reasons. Named so a reader can tell "waiting for you" from "waiting for the
# system", and so a test can assert the exact blocker instead of a substring.
REASON_STAGE_1_INCOMPLETE = "STAGE_1_INCOMPLETE"
REASON_M2_NOT_LINKED = "M2_NOT_LINKED"
REASON_CURRENT_CONFIRMATION_REQUIRED = "CURRENT_CONFIRMATION_REQUIRED"
REASON_M2_STORAGE_UNAVAILABLE = "M2_STORAGE_UNAVAILABLE"
REASON_NO_RESEARCH_OBJECTIVE = "NO_RESEARCH_OBJECTIVE"
REASON_OBJECTIVE_AUTHORITY_UNVERIFIED = "OBJECTIVE_AUTHORITY_UNVERIFIED"
#: The confirmation's instrument has no adopted adapter that can record a
#: research objective from it, so the stage cannot be completed by any action
#: the entrepreneur takes. This is a contract gap, not a missing step.
REASON_OBJECTIVE_CONTRACT_UNAVAILABLE = "OBJECTIVE_CONTRACT_UNAVAILABLE_FOR_INSTRUMENT"
#: An objective exists, but the Stage 3 contract's predicates are not all
#: satisfied. An objective's *existence* is not completion: the approved
#: contract is ``sitewise-stage3-completion/1`` (T3-01..T3-06) and only its own
#: verdict may mark the stage COMPLETE. This reason exists because an earlier
#: version of this module counted ``verified > 0`` as completion and moved the
#: bar from 40% to 60% on a single objective -- a progress-calculation defect.
REASON_STAGE_3_CONTRACT_UNSATISFIED = "STAGE_3_CONTRACT_PREDICATES_UNSATISFIED"
REASON_QUESTION_GENERATION_REQUIRED = "QUESTION_GENERATION_AUTHORIZATION_REQUIRED"
REASON_CANDIDATE_REVIEW_PENDING = "CANDIDATE_REVIEW_PENDING"
REASON_CANDIDATE_REJECTED = "CANDIDATE_REJECTED"
#: Stage 4 holds questions that cover every applicable objective, but the owner
#: has already confirmed at least one valid question into the questionnaire
#: pool. The uncovered objectives are a research limitation (they stay in the
#: outstanding list and in coverage's own blockers), not a barrier: Stage 5
#: continuation and Adaptive Routing preparation need a non-empty confirmed
#: pool, not full coverage. Reporting BLOCKED here would contradict what the
#: owner can actually do.
REASON_RESEARCH_SCOPE_PARTIAL = "RESEARCH_SCOPE_PARTIALLY_COVERED"
REASON_PREVIEW_CONTRACT_UNADOPTED = "QUESTIONNAIRE_PREVIEW_CONTRACT_UNADOPTED"

# Stage 5's completion rule. This replaces the proposed rule that stood here
# until 2026-11-29, which could never be reached: it required a preview contract
# to return ``READY``, and no implementation of that contract does.
#
# Implemented by ``sitewise-stage5-completion/2``. Completion requires both a
# consistent assembled questionnaire and a successful persisted release for the
# current revision. Publication readiness and release authorization remain
# separate: readiness alone never completes the stage, and completion never
# grants fielding.
STAGE_5_RULE = (
    "Stage 5 completes when sitewise-stage5-completion/2 holds: S5-01 Stage 4 is "
    "COMPLETE by its own verdict; S5-02 the composed questionnaire is VALID; "
    "S5-03 no blocking composition requirement remains, so every required "
    "population slot is declared; S5-04 every applicable research objective is "
    "covered, per objective rather than by an aggregate count; and S5-05 an "
    "owner-scoped, read-only publication projection reports a PUBLISHED release "
    "whose manifest/policy integrity verifies, whose assignments cover the "
    "released questions and which was built from the current confirmed revision. "
    "A ready but unpublished questionnaire is 4/5 and 80%, never 100%. The "
    "Assessment Report skeleton is reported as evidence and never gated: its "
    "composer degrades every missing input to a named state, so a predicate over "
    "it could never fail. Completion is NOT fielding authorization: release "
    "authorization is always absent, and fielding and scientific acceptance stay "
    "false. ADOPTED and APPLIED 2026-11-29 (CP-INT-07), replacing the unreachable "
    "preview-contract rule; S5-05 AMENDED and APPLIED 2026-12-08 by owner "
    "decision to require persisted, verified publication before 100%."
)

#: Stage 3's completion rule, recovered from the existing contracts rather than
#: re-invented, and adopted by the owner on 2026-11-24. It is enforced by
#: ``stage3_completion.decide``; this string is the human-readable rendering of
#: the same predicate set, reported so the payload states its own rule.
#:
#: Recovered from:
#:   * ``sitewise/services/stage3_completion.py`` -- T3-01..T3-05, unchanged;
#:   * ``deliverables/phase5/PROJECT1_STAGE34_FINAL_TRANSITION_CONTRACT.md`` --
#:     the written contract, including the zero-proposal ruling;
#:   * ``deliverables/m2v2/phase3a_research_objective_decision_brief.md`` §6 item 3
#:     -- the ``M2V2-09 -> O1..O6`` mapping, now used by T3-06.
#:
#: The M2V2 instrument registers the six fixed objectives itself: M2V2-09 offers
#: exactly six substantive topic codes that map one-to-one onto O1..O6, plus an
#: exclusive ``NONE``. So "registration of the six fixed objectives" is expressed
#: in the instrument and needs no new data model.
STAGE_3_RULE = (
    "Stage 3 completes when sitewise-stage3-completion/3 holds: T3-01 ownership; "
    "T3-02 a current confirmation; T3-03 a PERSISTED business context bound to the "
    "confirmation digest; T3-04 an authorized BDJ disposition -- VALIDATED_OUTPUT "
    "or VALID_ABSTENTION, fixture modes excluded, authorization consumed, and "
    "evaluated under the source fingerprint, adopted ruleset and adopted prompt "
    "that are current today (a missing or superseded identity is a hold, never a "
    "pass); T3-05 "
    "every BDJ proposal decided and every approved one admitted; T3-06 no "
    "unresolved blocker AND all six fixed objectives O1..O6 registered from the "
    "M2V2-09 topic answer, with every SELECTED topic carrying a verified research "
    "objective. Registration is a disposition, never coverage: it does not raise "
    "objective_registry.coverage(), which stays 0 of 6 until an approved "
    "measurement exists. ADOPTED and APPLIED 2026-11-24; /3 AMENDED 2026-11-26 "
    "(fail closed on a missing or superseded ruleset/prompt identity)."
)

#: Stage 4's completion rule. Until 2026-11-24 stage 4 had an implementation but
#: no written rule, so its verdict could only be read out of the branch order in
#: :func:`evaluate` -- and a reader could not tell a deliberate predicate from an
#: accident. This constant is that rule, and the branch below is its only
#: implementation.
#:
#: Deliberately *not* "a candidate was generated". Generating a question is not
#: constructing a questionnaire, and treating it as progress is how a bar moves
#: without work. It is also not "the fixed core is complete": Q01-Q13 carries no
#: approval at all, so it can never be the evidence that stage 4 is done.
STAGE_4_RULE = (
    "Stage 4 completes when all four hold for the current confirmation: (a) "
    "Stage 3 is COMPLETE by its own contract verdict; (b) at least one research "
    "objective is verified; (c) every in-scope research objective is covered by "
    "at least one approved, validated and entrepreneur-confirmed current "
    "question **or** by an approved catalogue measurement item mapped to it "
    "-- a review alone never admitted a question -- verified per objective by "
    "sitewise-question-coverage/2, not by an aggregate count; the six fixed "
    "objectives are permanent scope whatever the M2V2-09 declaration selects, "
    "and an additional objective is never merged into the fixed objective it "
    "links to; and (d) the composed questionnaire "
    "validates (composition_status = VALID), so the document does not contain a "
    "duplicate stem, a colliding option code or an item claiming authority. "
    "Generation alone is not completion, and an unapproved fixed item is never "
    "evidence: none of Q01-Q13 is approved today. Fielding and publication stay "
    "false at every stage -- completion is not authorisation. "
    "ADOPTED and APPLIED 2026-11-24; (c) AMENDED 2026-11-29 (CP-INT-04) from "
    "'approved >= verified' to per-objective coverage, and (d) ENFORCED "
    "2026-11-29 (CP-INT-03) after having been written but unapplied; (c) "
    "RE-ADOPTED 2026-11-30 by owner decision: permanent six-objective scope, the "
    "catalogue-item path, and coverage contract /2; AMENDED 2026-12-01 (Phase 2) "
    "so APPROVE_FOR_REVIEW alone is not questionnaire admission (see "
    "deliverables/STAGE34_STAGE5_INTEGRATION_RECOVERY/"
    "18_COVERAGE_PREDICATE_ADOPTED_20261130.md)."
)

#: Composition verdict codes used by the stage-4 rule.
COMPOSITION_VALID = "VALID"
COMPOSITION_INVALID = "INVALID"
#: ``UNAVAILABLE`` is not a third verdict the composition service can return: it
#: is what *this* module records when it could not build the document at all.
#: Kept distinct from INVALID because "the document contradicts itself" and "I
#: could not read the material to build one" call for different owner actions.
COMPOSITION_UNAVAILABLE = "UNAVAILABLE"
REASON_COMPOSITION_INVALID = "QUESTIONNAIRE_COMPOSITION_INVALID"
REASON_COMPOSITION_UNAVAILABLE = "QUESTIONNAIRE_COMPOSITION_UNAVAILABLE"
REASON_COMPOSITION_NOT_VALID = "QUESTIONNAIRE_COMPOSITION_NOT_VALID"
#: Per-objective coverage (CP-INT-04). ``QUESTION_COVERAGE_UNAVAILABLE`` is this
#: module's own verdict when the resolver could not be read; the blocker codes
#: themselves come from ``question_coverage`` so the two cannot drift.
REASON_COVERAGE_UNAVAILABLE = "QUESTION_COVERAGE_UNAVAILABLE"


def empty_evidence(property_selected_at: Any = None,
                   requirements_saved_at: Any = None) -> dict:
    """Evidence for a record whose M2 store has not been read yet."""
    return {
        "property_selected_at": property_selected_at,
        # The legacy requirements form is still a supported way to record the
        # business declaration. Its timestamp is written only after the payload
        # validated, so it is persisted evidence -- but it is never allowed to
        # stand in for a confirmation in stage 3.
        "requirements_saved_at": requirements_saved_at,
        "linked": False,
        "store_readable": True,
        "instrument_version": None,
        "m2_assessment_id": None,
        "declaration": None,
        "declaration_reason": REASON_M2_NOT_LINKED,
        "objectives": {"total": 0, "verified": 0, "completed_at": None},
        # The Stage 3 contract's own verdict, when a caller has evaluated it
        # (``stage3_completion.decide``). Absent means "not evaluated", which is
        # BLOCKED -- never COMPLETE. Objective rows cannot substitute for it.
        "stage3": {},
        "candidates": {"current": 0, "approved": 0, "rejected": 0, "pending": 0,
                       "confirmed": 0},
        # The composed questionnaire's own verdict, when a caller has assembled
        # it. Absent means "not composed", which does not block stage 4 (the
        # candidate counts still decide it) but is never read as VALID.
        "composition": {},
        # Per-objective questionnaire coverage, when a caller has resolved it
        # (``question_coverage.derive``). Absent means "not resolved", which
        # blocks stage 4 rather than being read as covered.
        "coverage": {},
        # Publication readiness, derived from the composed document. Separate from
        # the composition verdict by design: a valid document is not a publishable
        # one, and no completion verdict may imply authority.
        "readiness": {},
        # Summary of the Assessment Report skeleton. Reported, never gated.
        "report": {},
        # Owner-scoped, read-only publication projection. Stage 5's S5-05 reads
        # this; absent means "not evaluated", which is a hold, never a pass.
        "publication": {},
        # The Stage 5 contract's own verdict, when a caller has evaluated it.
        # Absent means "not evaluated", which is BLOCKED -- never COMPLETE.
        "stage5": {},
        "preview": {"status": "UNAVAILABLE",
                    "reason": REASON_CURRENT_CONFIRMATION_REQUIRED},
    }


def preview_status(evidence: dict) -> dict:
    """Mirror of ``GET /m2/assessments/{id}/questionnaire-preview``.

    The endpoint is the authority; this reproduces its decision table from the
    same rows so progress does not need a second HTTP round trip. Kept in step by
    ``test_preview_status_matches_the_endpoint_contract``.
    """
    if evidence["declaration"] is None:
        reason = (REASON_CURRENT_CONFIRMATION_REQUIRED
                  if evidence["declaration_reason"] == REASON_M2_NOT_LINKED
                  else evidence["declaration_reason"])
        return {"status": "UNAVAILABLE", "reason": reason}
    objectives = evidence["objectives"]
    if objectives["verified"] == 0:
        return {"status": "UNAVAILABLE", "reason": REASON_NO_RESEARCH_OBJECTIVE}
    if evidence["candidates"]["current"] == 0:
        return {"status": "UNAVAILABLE", "reason": "NO_VALIDATED_QUESTION"}
    # A question exists, but the adopted preview contract does not.
    return {"status": "DRAFT_AVAILABLE",
            "reason": "QUESTIONNAIRE_SOURCE_PROJECTION_UNVERIFIED"}


#: The instrument whose research intention the objective path has always
#: accepted. Kept for reference; the authoritative list is the service's own map.
M2V1_INSTRUMENT = "M2V1-20261114-1"


def _objective_contract_missing(evidence: dict) -> bool:
    """True when the confirmed instrument has no adopted research intention.

    Read from ``confirmation_service.RESEARCH_INTENTION_ITEMS`` so this model and
    the write path cannot disagree about which instruments can record an
    objective. An instrument absent from that map has no path at all -- a
    contract gap rather than a step the owner skipped.
    """
    version = evidence.get("instrument_version")
    if not version:
        return False
    from sitewise.services.confirmation_service import RESEARCH_INTENTION_ITEMS
    return version not in RESEARCH_INTENTION_ITEMS


def evaluate(evidence: dict) -> dict:
    """Return the five stage verdicts and the progress they imply.

    Pure: no I/O, no clock, no session. ``evidence`` comes from
    :func:`load_evidence` in production and from a fixture in tests, which is
    what makes every transition testable without a database.
    """
    stages: list[dict[str, Any]] = []

    def add(key: str, number: int, state: str, reason: str | None = None,
            completed_at: Any = None) -> None:
        title = STAGES[number - 1][1]
        stages.append({
            "key": key,
            "number": number,
            "title": title,
            "state": state,
            "complete": state == COMPLETE,
            "reason": reason,
            "completed_at": completed_at,
        })

    # -- stage 1: the property is on the record -----------------------------
    if evidence["property_selected_at"] is not None:
        add("select_property", 1, COMPLETE, completed_at=evidence["property_selected_at"])
    else:
        add("select_property", 1, IN_PROGRESS, "PROPERTY_NOT_SELECTED")

    stage_1_done = stages[0]["complete"]

    # -- stage 2: a current, owner-bound M2 confirmation --------------------
    if not stage_1_done:
        add("business_requirements", 2, BLOCKED, REASON_STAGE_1_INCOMPLETE)
    elif evidence["declaration"] is not None:
        add("business_requirements", 2, COMPLETE,
            completed_at=evidence["declaration"].get("confirmed_at"))
    elif evidence.get("requirements_saved_at") is not None:
        # Legacy form: the declaration is saved and validated, just not through
        # the M2 instrument. It completes stage 2 and stops there -- stages 3-5
        # still require the M2 confirmation their evidence is bound to.
        add("business_requirements", 2, COMPLETE,
            completed_at=evidence["requirements_saved_at"])
    elif not evidence["store_readable"]:
        # An unreadable M2 store must not read as "you have not confirmed yet".
        add("business_requirements", 2, BLOCKED, REASON_M2_STORAGE_UNAVAILABLE)
    elif evidence["declaration_reason"] == REASON_M2_NOT_LINKED:
        add("business_requirements", 2, IN_PROGRESS, REASON_M2_NOT_LINKED)
    else:
        # A confirmation exists but is no longer current, or its provenance did
        # not validate. "Re-confirm" is the entrepreneur's own next action, so it
        # is progress waiting on them; a failed provenance check is not.
        reason = evidence["declaration_reason"] or REASON_CURRENT_CONFIRMATION_REQUIRED
        add("business_requirements", 2,
            IN_PROGRESS if reason == REASON_CURRENT_CONFIRMATION_REQUIRED else BLOCKED,
            reason)

    stage_2_done = stages[1]["complete"]

    # -- stage 3: the Stage 3 completion contract's own verdict -------------
    #
    # Stage 3 is NOT "an objective exists". The approved contract is
    # ``sitewise-stage3-completion/1`` (T3-01..T3-06), evaluated by
    # ``stage3_completion.decide``. This model reads that verdict; it never
    # derives one from a row count. Counting a verified objective as completion
    # is the defect that moved the bar 40% -> 60% on a single objective, so the
    # only path to COMPLETE here is ``stage3.complete is True``.
    objectives = evidence["objectives"]
    stage_3_contract = evidence.get("stage3") or {}
    if not stage_2_done:
        # Stage 2's own reason carries the detail (unlinked, stale, unreadable);
        # repeating it here would read as two separate blockers.
        add("location_evidence", 3, BLOCKED, "STAGE_2_INCOMPLETE")
    elif stage_3_contract.get("complete") is True:
        add("location_evidence", 3, COMPLETE,
            completed_at=stage_3_contract.get("completed_at"))
    elif objectives["total"] == 0 and _objective_contract_missing(evidence):
        # An M2V2 declaration has no adopted objective adapter: the entrepreneur
        # path is pinned to M2V1 and the BDJ path refuses a declaration-only
        # snapshot. Reported as BLOCKED so nobody reads it as "just do it".
        #
        # Gate only when *no* objective could be recorded. An instrument whose
        # objectives already exist and verify (the restored contract's
        # findings-based path: T3-01 OWNER_VERIFIED, T3-06 six fixed objectives
        # valid) obviously has a path, and reporting "no adapter" here masked
        # the contract verdict's own -- truthful -- predicate failures.
        add("location_evidence", 3, BLOCKED, REASON_OBJECTIVE_CONTRACT_UNAVAILABLE)
    elif objectives["total"] > 0 and objectives["verified"] == 0:
        # Objectives were saved but their provenance does not verify against
        # the current confirmation. Not progress, and not the owner's fault.
        add("location_evidence", 3, BLOCKED, REASON_OBJECTIVE_AUTHORITY_UNVERIFIED)
    elif stage_3_contract:
        # Evaluated and not satisfied: report the contract's own blocker.
        add("location_evidence", 3, BLOCKED,
            stage_3_contract.get("reason") or REASON_STAGE_3_CONTRACT_UNSATISFIED)
    elif objectives["verified"] > 0:
        # An objective exists and verifies, but the Stage 3 contract has not been
        # evaluated for this record. Its existence is not completion, so this is
        # a hold rather than progress -- and it is a contract gap, not the
        # entrepreneur's next action.
        add("location_evidence", 3, BLOCKED, REASON_STAGE_3_CONTRACT_UNSATISFIED)
    else:
        # Nothing written yet on an instrument that can record an objective:
        # this one really is the entrepreneur's own next action.
        add("location_evidence", 3, IN_PROGRESS, REASON_NO_RESEARCH_OBJECTIVE)

    stage_3_done = stages[2]["complete"]

    # -- stage 4: an approved current question per verified objective ------
    #
    # Implementation of ``STAGE_4_RULE``. The order of these branches *is* the
    # rule, which is why the rule is also written down as a constant: a reader
    # must be able to check one against the other.
    candidates = evidence["candidates"]
    composition = evidence.get("composition") or {}
    coverage = evidence.get("coverage") or {}
    if not stage_3_done:
        add("ai_explanation", 4, BLOCKED, "STAGE_3_INCOMPLETE")
    elif composition.get("status") == COMPOSITION_INVALID:
        # The document contradicts itself (duplicate stem, colliding option
        # code, or an item claiming authority). Reviewing more questions cannot
        # fix that, so it is a hold rather than progress.
        add("ai_explanation", 4, BLOCKED, REASON_COMPOSITION_INVALID)
    elif composition.get("status") != COMPOSITION_VALID:
        # Rule (d), enforced as of CP-INT-03. It had been *written* since
        # 2026-11-24 but never applied: the branch below completed stage 4 on the
        # candidate counts alone, so a document that contradicted itself -- or
        # one that was never composed at all, which is every record before this
        # change -- still read as complete.
        #
        # Fail closed: an absent composition blocks rather than passes. That is
        # the same discipline T3-04 applies to a missing fingerprint, and it is
        # why ``_attach_composition`` records an explicit UNAVAILABLE verdict
        # instead of leaving the key empty.
        add("ai_explanation", 4, BLOCKED,
            composition.get("reason") or REASON_COMPOSITION_NOT_VALID)
    elif not coverage or coverage.get("reason") == REASON_COVERAGE_UNAVAILABLE:
        # Rule (c) has no input. Reported separately from "not covered" because
        # the owner action is different: nothing is wrong with their questions,
        # the resolver could not be read.
        add("ai_explanation", 4, BLOCKED, REASON_COVERAGE_UNAVAILABLE)
    elif objectives["verified"] == 0:
        # Rule (b). Kept explicit even though coverage would also be incomplete:
        # "no objective has been established" and "an objective has no question"
        # are different states, and the first is not the owner's questionnaire to
        # fix.
        add("ai_explanation", 4, BLOCKED, REASON_NO_RESEARCH_OBJECTIVE)
    elif coverage.get("complete") is True:
        # Rule (c), per objective (CP-INT-04). The previous test was
        # ``approved >= verified``, an aggregate count that is satisfied by two
        # approvals on one objective and none on another. Coverage asks the
        # question the rule is actually about: does *this* objective have an
        # approved, validated question.
        add("ai_explanation", 4, COMPLETE,
            completed_at=candidates.get("completed_at"))
    elif _requirement_unresolved(coverage):
        # An objective whose evidence requirement could not be determined. No
        # amount of review or generation closes this: the authority record is
        # incomplete. Reported before the review-pending branch, because
        # "review your questions" would be the wrong instruction.
        add("ai_explanation", 4, BLOCKED, _first_coverage_blocker(coverage))
    elif coverage.get("blockers"):
        # Objectives that are in scope and questionnaire-measurable but not yet
        # covered. Reported as the coverage blocker itself: it names either an
        # approved question or an approved catalogue item as the way to close
        # the gap, so this is not a demand to generate more questions.
        #
        # Once at least one valid owner-confirmed question is in the pool, the
        # gap is a research limitation rather than a barrier: Stage 5
        # continuation and Adaptive Routing preparation read the confirmed
        # pool, which is non-empty. The stage still is not COMPLETE -- full
        # coverage of applicable objectives remains the adopted measurement
        # contract -- but it no longer claims a block the owner can walk past.
        if (evidence.get("confirmed_question_pool") or {}).get("accepted", 0) > 0:
            add("ai_explanation", 4, IN_PROGRESS, REASON_RESEARCH_SCOPE_PARTIAL)
        else:
            add("ai_explanation", 4, BLOCKED, _first_coverage_blocker(coverage))
    elif candidates["current"] > 0:
        # Questions exist but coverage is still incomplete, so the owner's next
        # action is a review, not a generation.
        add("ai_explanation", 4, IN_PROGRESS,
            REASON_CANDIDATE_REJECTED if candidates["approved"] == 0 and candidates["rejected"] > 0
            else REASON_CANDIDATE_REVIEW_PENDING)
    else:
        # Nothing approved and nothing to review: name the coverage blocker, which
        # is more specific than "generation required" when an objective is
        # unmeasured for a reason other than a missing question.
        blocker = _first_coverage_blocker(coverage)
        add("ai_explanation", 4, BLOCKED,
            blocker or REASON_QUESTION_GENERATION_REQUIRED)

    stage_4_done = stages[3]["complete"]

    # -- stage 5: sitewise-stage5-completion/2 ----------------------------
    #
    # The previous branch completed on ``preview["status"] == "READY"``, and
    # ``preview_status`` has no path that returns READY: the stage was blocked by
    # a constant, not by evidence. The /1 contract replaced that constant with
    # four assembly predicates; /2 adds S5-05 because an assembled but unpublished
    # questionnaire is a draft, not a completed assessment. Publication readiness
    # and release authorization stay in their own blocks so completion can never
    # be read as fielding authority.
    from sitewise.services import stage5_completion

    stage5 = stage5_completion.decide(
        stage4_complete=stage_4_done,
        composition=composition,
        coverage=coverage,
        publication=evidence.get("publication") or {},
        readiness=evidence.get("readiness") or {},
        report=evidence.get("report") or {},
    )
    evidence["stage5"] = stage5
    if stage5["complete"] is True:
        add("assessment_report", 5, COMPLETE)
    elif stage_4_done:
        # Stage 4 is done and stage 5 is not: the reason names which of S5-02..04
        # is outstanding, so the next action is not guessed.
        add("assessment_report", 5, BLOCKED, stage5.get("reason"))
    else:
        add("assessment_report", 5, BLOCKED, "STAGE_4_INCOMPLETE")

    completed = sum(1 for stage in stages if stage["complete"])
    current_index = next((i for i, stage in enumerate(stages) if not stage["complete"]),
                         TOTAL_STAGES - 1)
    return {
        "contract_version": CONTRACT_VERSION,
        "completed_stages": completed,
        # Rendered next to the completed count so "2 of 5" is not mistaken for
        # "almost done": the remainder is named, not implied.
        "remaining_stages": TOTAL_STAGES - completed,
        "total_stages": TOTAL_STAGES,
        "progress_percent": round(completed / TOTAL_STAGES * 100),
        "current_stage": current_index + 1,
        "current_stage_key": STAGE_KEYS[current_index],
        "stages": stages,
    }


# -- evidence loading -------------------------------------------------------
#
# The provenance predicate is the SQL twin of
# ``SqlModelM2Repository.research_workspace``. Both contracts are accepted and
# each verifies against its own authority fields: an entrepreneur objective is
# confirmed from the M2 declarations, an admitted objective from an owner
# admission. Neither may verify using the other's evidence.
#: SQL predicate: an objective row is *verified* against the current confirmation.
#: Public so ``stage3_completion`` can apply the identical test when it checks
#: that every selected M2V2-09 topic carries a verified objective. Two copies of
#: this predicate would eventually disagree about what "verified" means.
VERIFIED_OBJECTIVE_SQL = """
            (
              s.provenance->>'snapshot_digest' = cur.snapshot_digest
              AND s.provenance->>'confirmation_id' = cur.confirmation_id::text
              AND s.provenance->>'assessment_id' = cur.m2_id::text
              AND s.provenance->>'assessment_revision' = cur.assessment_revision::text
              AND s.provenance->>'objective_version' = u.id::text
              AND s.provenance->>'owner_user_id' = cur.owner_user_id::text
              AND s.provenance->>'owner_decision' = 'CONFIRMED'
              AND s.provenance->>'approval_status' = 'CONFIRMED_BY_OWNER'
              AND s.provenance->>'objective_text_sha256'
                  = encode(sha256(convert_to(u.exact_text, 'UTF8')), 'hex')
              AND (
                    (s.provenance->>'objective_contract' = 'entrepreneur-objective/1'
                     AND s.provenance->>'origin' = 'ENTREPRENEUR')
                 OR (s.provenance->>'objective_contract' = 'bdj-admitted-objective/1'
                     AND s.provenance->>'origin' = 'BDJ_ADMISSION'
                     AND nullif(s.provenance->>'admission_id', '') IS NOT NULL
                     AND nullif(s.provenance->>'objective_id', '') IS NOT NULL
                     AND s.provenance->>'finding_id' IS NULL)
              )
              AND NOT EXISTS (SELECT 1 FROM public.m2_research_revisions r
                              WHERE r.parent_id = u.id)
            )
"""
_VERIFIED = VERIFIED_OBJECTIVE_SQL

_LINKS_SQL = """
    SELECT l.marketplace_assessment_id AS mid,
           a.id AS m2_id,
           a.revision,
           a.confirmed_revision,
           i.version_tag AS instrument_version,
           c.id AS confirmation_id,
           c.assessment_revision,
           c.snapshot_digest,
           c.created_at AS confirmed_at
    FROM public.m2_assessment_links l
    JOIN public.m2_assessments a ON a.id = l.m2_assessment_id
    LEFT JOIN public.m2_instrument_versions i ON i.id = a.instrument_id
    LEFT JOIN public.m2_confirmation_snapshots c
           ON c.assessment_id = a.id
          AND c.assessment_revision = a.revision
          AND a.confirmed_revision = a.revision
          AND c.actor_user_id = a.owner_user_id
    WHERE l.marketplace_assessment_id = ANY(CAST(:ids AS uuid[]))
      AND l.revoked_at IS NULL
      AND a.owner_user_id = l.user_id
"""

_OBJECTIVES_SQL = f"""
    WITH cur AS (
        SELECT l.marketplace_assessment_id AS mid,
               a.id AS m2_id,
               a.owner_user_id,
               a.revision,
               c.id AS confirmation_id,
               c.assessment_revision,
               c.snapshot_digest
        FROM public.m2_assessment_links l
        JOIN public.m2_assessments a ON a.id = l.m2_assessment_id
        JOIN public.m2_confirmation_snapshots c
          ON c.assessment_id = a.id
         AND c.assessment_revision = a.revision
         AND a.confirmed_revision = a.revision
         AND c.actor_user_id = a.owner_user_id
        WHERE l.marketplace_assessment_id = ANY(CAST(:ids AS uuid[]))
          AND l.revoked_at IS NULL
          AND a.owner_user_id = l.user_id
    ),
    -- CP-INT-02: two arms, not four joins.
    --
    -- The previous form read candidates from ``m2_review_question_versions`` and
    -- decisions from ``m2_candidate_owner_reviews``. Neither holds the current
    -- approved candidates: those live in ``m2_qg_candidates`` and
    -- ``m2_qg_candidate_reviews``. Stage 4 therefore reported 0 approved while 14
    -- candidates and 12 reviews existed.
    --
    -- The two arms are UNION ALL rather than extra LEFT JOINs because a join
    -- would multiply every objective row by every candidate row. ``_absorb``
    -- de-duplicates objectives by id but counts candidates per row, so a
    -- cartesian product would silently inflate ``candidates['current']`` -- the
    -- same class of error as the dead-table read, in the opposite direction.
    objectives AS (
        SELECT cur.mid,
               u.id AS objective_id,
               u.created_at AS objective_created_at,
               COALESCE({_VERIFIED}, false) AS verified,
               NULL::uuid AS version_id,
               NULL::text AS review_decision,
               NULL::timestamptz AS review_recorded_at,
               NULL::boolean AS selection_confirmed
        FROM cur
        LEFT JOIN public.m2_confirmed_uncertainties u
               ON u.confirmation_id = cur.confirmation_id
              AND u.actor_user_id = cur.owner_user_id
        LEFT JOIN public.m2_research_objective_sources s ON s.objective_id = u.id
    ),
    candidates AS (
        SELECT cur.mid,
               NULL::uuid AS objective_id,
               NULL::timestamptz AS objective_created_at,
               false AS verified,
               qc.candidate_id AS version_id,
               rv.decision AS review_decision,
               rv.recorded_at AS review_recorded_at,
               NULL::boolean AS selection_confirmed
        FROM cur
        JOIN public.m2_qg_candidates qc
          ON qc.assessment_id = cur.m2_id
         AND qc.assessment_revision = cur.revision
         AND qc.owner_user_id = cur.owner_user_id
         -- An abstention produced no question, so it is not a current question
         -- version. Counting it would report progress the owner cannot see.
         AND qc.candidate_state <> 'ABSTAINED'
        -- LATERAL, not a plain join: ``m2_qg_candidate_reviews`` has no
        -- one-review-per-candidate guarantee (observed: candidate bcad0471 has an
        -- active row at 07:30:13 that predates its review at 07:30:48), so a
        -- plain join both fans out and can read a superseded decision.
        LEFT JOIN LATERAL (
            SELECT r.decision, r.recorded_at
              FROM public.m2_qg_candidate_reviews r
             WHERE r.candidate_id = qc.candidate_id
             ORDER BY r.recorded_at DESC
             LIMIT 1
        ) rv ON true
    ),
    -- The canonical V7 questions and their owner selection events. Without
    -- this arm stage 4 reported 0 current questions for an assessment whose
    -- eleven LIVE questions sat in ``m2_qg_v7_questions`` -- the same
    -- dead-source class of defect CP-INT-02 fixed for ``m2_qg_candidates``.
    -- The confirmed flag is the owner's own SELECT/CONFIRM act read from the
    -- newest pool event, so progress evidence and the confirmed pool readback
    -- answer from the same record.
    v7_questions AS (
        SELECT cur.mid,
               NULL::uuid AS objective_id,
               NULL::timestamptz AS objective_created_at,
               false AS verified,
               q.question_row_id AS version_id,
               CASE q.state
                    WHEN 'APPROVED' THEN 'APPROVE_FOR_REVIEW'
                    WHEN 'REJECTED' THEN 'REJECT'
                    ELSE NULL END AS review_decision,
               q.decided_at AS review_recorded_at,
               pd.action IN ('SELECT','CONFIRM') AS selection_confirmed
        FROM cur
        JOIN public.m2_qg_v7_questions q
          ON q.assessment_id = cur.m2_id
         AND q.owner_user_id = cur.owner_user_id
        LEFT JOIN LATERAL (
            SELECT d.action
              FROM public.m2_qg_v7_pool_decisions d
             WHERE d.question_row_id = q.question_row_id
             ORDER BY d.event_no DESC
             LIMIT 1
        ) pd ON true
    )
    SELECT * FROM objectives
    UNION ALL
    SELECT * FROM candidates
    UNION ALL
    SELECT * FROM v7_questions
"""


def load_evidence(session, actor_id, marketplace_ids: Iterable, *,
                  property_selected_at: dict | None = None,
                  requirements_saved_at: dict | None = None) -> dict:
    """Read progress evidence for a page of assessments in two queries.

    ``property_selected_at`` / ``requirements_saved_at`` map marketplace
    assessment id (str) to its timestamp. Every failure degrades to "no
    evidence" -- an unreadable M2 store must not invent progress and must not
    break the assessment list -- but the degradation is recorded as
    ``store_readable=False`` so the stage reports BLOCKED rather than "not
    started".
    """
    ids = [str(i) for i in marketplace_ids if i is not None]
    stamps = property_selected_at or {}
    requirements = requirements_saved_at or {}

    def blank(mid):
        return empty_evidence(stamps.get(mid), requirements.get(mid))

    result = {mid: blank(mid) for mid in ids}
    if not ids:
        return result

    try:
        links = session.execute(_sql(_LINKS_SQL), {"ids": ids}).mappings().all()
    except Exception:  # noqa: BLE001 - M2 storage is optional for this read
        for evidence in result.values():
            evidence["store_readable"] = False
            evidence["declaration_reason"] = REASON_M2_STORAGE_UNAVAILABLE
        return result

    linked = []
    for row in links:
        mid = str(row["mid"])
        evidence = result.setdefault(mid, blank(mid))
        evidence["linked"] = True
        evidence["instrument_version"] = row["instrument_version"]
        evidence["m2_assessment_id"] = str(row["m2_id"])
        if row["confirmation_id"] is None:
            evidence["declaration_reason"] = REASON_CURRENT_CONFIRMATION_REQUIRED
            continue
        evidence["declaration"] = {
            "confirmation_id": str(row["confirmation_id"]),
            "assessment_revision": row["assessment_revision"],
            "snapshot_digest": row["snapshot_digest"],
            "confirmed_at": row["confirmed_at"],
        }
        evidence["declaration_reason"] = None
        linked.append(mid)

    if linked:
        try:
            rows = session.execute(_sql(_OBJECTIVES_SQL), {"ids": linked}).mappings().all()
        except Exception:  # noqa: BLE001
            for mid in linked:
                result[mid]["store_readable"] = False
                result[mid]["declaration"] = None
                result[mid]["declaration_reason"] = REASON_M2_STORAGE_UNAVAILABLE
            rows = []
        _absorb(result, rows)

    # CP-PERF: one confirmed-pool build per request instead of three. The cache
    # is request-scoped (see _build_pool) and reset even if a helper raises.
    token = _POOL_CACHE.set({})
    try:
        _attach_stage3(result, session, actor_id, linked)
        _attach_canonical_objectives(result, session, actor_id, linked)
        # After Stage 3: only a record whose Stage 3 verdict is complete is
        # composed or resolved, because stage 4 never reads either before
        # ``STAGE_3_INCOMPLETE``.
        _attach_composition(result, session, actor_id, linked)
        _attach_coverage(result, session, actor_id, linked)
        _attach_publication(result, actor_id, linked)
    finally:
        _POOL_CACHE.reset(token)

    for evidence in result.values():
        evidence["preview"] = preview_status(evidence)
    return result


def _current_source_fingerprint(session, m2_id, actor_id, revision):
    """The projection fingerprint for this revision, or ``None``.

    ``stage3_completion`` compares a stored ``bdj_results.source_fingerprint``
    against the fingerprint of the source as it stands now, so the caller has to
    supply it (DD-122).

    The recipe is ``project1_workflow.source``'s, not the projection builder's:
    the stored value is ``digest(packet + confirmation receipt)``. The builder's
    own ``digest(packet)`` is a *different* hash -- measured on ``c3082df0``
    revision 20, the builder produced ``49cefb93…`` while the ledger and the
    candidate both recorded ``b404a3c8…``. Supplying the builder's digest would
    have made T3-04 fail ``EVALUATION_PROVENANCE_MISMATCH`` for every valid
    evaluation, which is a worse lie than the one DD-122 removed.

    Built through the same ``M2SourceProjection.read`` every writer uses, with
    ``read_only=True`` so the assessment row is not locked. A page read that
    merely compares a hash must not serialise the list behind an assessment
    someone else is editing.

    Returns ``None`` on any failure: an uncomputable fingerprint leaves T3-04
    failing closed with ``SOURCE_FINGERPRINT_UNAVAILABLE``, which is the honest
    answer, rather than being guessed.
    """
    try:
        from uuid import UUID

        from sitewise.project1.contracts import digest
        from sitewise.project1.projection import M2SourceProjection
        from sitewise.repositories.m2_repository import SqlModelM2Repository

        projected = M2SourceProjection(SqlModelM2Repository(session)).read(
            UUID(str(m2_id)), UUID(str(actor_id)), int(revision), read_only=True)
        if not isinstance(projected, dict):
            return None
        packet = dict(projected.get('projection')
                      if 'projection' in projected else projected)
        receipt = session.execute(
            _sql("SELECT id, snapshot_digest FROM public.m2_confirmation_snapshots "
                 "WHERE assessment_id = :id AND assessment_revision = :rev"),
            {"id": str(m2_id), "rev": int(revision)}).first()
        if receipt is None:
            return None
        packet['confirmation'] = {'confirmation_id': str(receipt[0]),
                                  'snapshot_digest': str(receipt[1])}
        return digest({k: v for k, v in packet.items() if k != 'source_fingerprint'})
    except Exception:  # noqa: BLE001 - an uncomputable hash is a stated hold
        return None


def _current_expected_identity(session, m2_id):
    """The adopted ruleset and prompt this assessment would run under today.

    Returns ``{}`` when either cannot be resolved. An empty result is a *stated
    hold*, not a pass: ``stage3_completion`` then reports
    ``EVALUATION_RULESET_UNVERIFIED`` instead of skipping the comparison, which
    is what it used to do when the caller supplied only the fingerprint
    (CP-PROG-02).

    Historical identity comes from the integrity-checked artifact manifest.
    This read compares provenance only; it cannot authorize retired execution.
    """
    try:
        from sitewise.project1.prompts import PROMPTS, source_prompt_key
        from sitewise.project1.research_artifacts import historical_ruleset_identity

        instrument = session.execute(
            _sql("SELECT i.version_tag FROM public.m2_assessments a "
                 "JOIN public.m2_instrument_versions i ON i.id = a.instrument_id "
                 "WHERE a.id = :id"), {"id": str(m2_id)}).scalar()
        if not instrument:
            return {}
        binding = historical_ruleset_identity(str(instrument))
        prompt = PROMPTS[source_prompt_key(str(instrument))]
        return {"ruleset_version": binding["version"],
                "prompt_version": prompt.version}
    except Exception:  # noqa: BLE001 - unresolvable identity is a stated hold
        return {}


#: The first-pass T3-04 reasons that mean "an input is missing, not that the
#: evidence is wrong". Named rather than inlined so a new ``stage3_completion``
#: reason cannot be added without this caller noticing: an unhandled reason leaves
#: Stage 3 BLOCKED for a cause nobody retries.
#:
#: ``SOURCE_FINGERPRINT_UNAVAILABLE`` -- the caller supplied no ``expected``
#: fingerprint. ``EVALUATION_RULESET_UNVERIFIED`` -- the fingerprint arrived but the
#: adopted ruleset/prompt identity did not. Both are resolved on a second pass.
STAGE3_RETRY_REASONS = frozenset({'SOURCE_FINGERPRINT_UNAVAILABLE',
                                  'EVALUATION_RULESET_UNVERIFIED'})


def _attach_stage3(result: dict, session, actor_id, linked: list) -> None:
    """Attach the Stage 3 contract's own verdict to each confirmed assessment.

    Purpose: stage 3 must complete on the contract's verdict, never on the
    presence of an objective row.
    Reason: an earlier version counted ``objectives["verified"] > 0`` and moved
    the bar 40% -> 60% on a single objective, which the owner rejected.
    Constraint: only assessments with a current confirmation are evaluated (the
    rest cannot reach stage 3 anyway), and any failure degrades to "not
    evaluated" -- which reports BLOCKED rather than inventing progress.

    DD-122: ``expected`` used to be passed empty, so T3-04 could never compare
    the evaluation's provenance and always failed with
    ``SOURCE_FINGERPRINT_UNAVAILABLE`` -- Stage 3 was unreachable by
    construction, not by evidence. The fingerprint is now supplied, but only
    after a first pass proves an *accepted* evaluation actually exists and the
    comparison is the only thing missing. An assessment with no evaluation
    therefore costs exactly what it cost before: no projection is built for it.
    """
    from sitewise.services import stage3_completion

    for mid in linked:
        evidence = result.get(mid)
        if evidence is None or evidence.get("declaration") is None:
            continue
        m2_id = evidence.get("m2_assessment_id")
        if not m2_id:
            continue
        if str(evidence.get('instrument_version') or '').startswith('M2V3-RESTORED-'):
            # Restored V3 persists deterministic findings and source-bound owner
            # decisions, not a BDJ objective-generation attempt.
            from sitewise.services.restored_v3_review import RestoredV3Review,CATALOGUE_VERSION
            savepoint=session.begin_nested()
            try:
                review=RestoredV3Review(session)._read(m2_id,actor_id,lock=False)
                pending=[f['id'] for f in review.get('findings',[]) if f.get('reviewable')
                         and f.get('decision') not in ('APPROVED','REJECTED')]
                complete=review.get('status')=='READY' and not pending
                evidence['stage3']={'contract_version':'restored-v3-review/1','complete':complete,
                    'reason':None if complete else review.get('code') or 'RESTORED_V3_REVIEW_PENDING',
                    'blockers':[{'finding_id':f,'reason':'OWNER_DECISION_REQUIRED'} for f in pending],
                    'registration':{'rows':[{'objective_id':o['id'],'registered':True}
                        for o in review.get('objectives',[]) if o['id'] in ('O01','O02','O03','O04','O05','O06')]},
                    'objective_catalogue_version':CATALOGUE_VERSION,
                    'completed_at':evidence['declaration'].get('confirmed_at') if complete else None}
                savepoint.commit()
            except Exception:
                savepoint.rollback()
                evidence['stage3']={'complete':False,'reason':'RESTORED_V3_REVIEW_UNAVAILABLE','blockers':[]}
            continue
        # ``stage3_completion`` is written against a DBAPI cursor (it uses
        # pyformat placeholders and ``cur.description``), while this module
        # holds a SQLAlchemy Session. The raw cursor is taken from the *same*
        # connection, so the RLS actor binding and the transaction are shared --
        # and a savepoint keeps a failure from aborting the page read.
        savepoint = session.begin_nested()
        try:
            raw = session.connection().connection.cursor()

            def _evaluate(expected):
                return stage3_completion.evaluate(
                    raw,
                    marketplace_assessment_id=mid,
                    m2_assessment_id=m2_id,
                    actor_id=actor_id,
                    # Ownership is already established by the link join in
                    # ``_LINKS_SQL`` (assessment owner = link user = M2 owner), so the
                    # app-side record is supplied from that fact rather than re-read.
                    assessment={"assessment_id": mid, "user_id": actor_id},
                    link=None,
                    ledger_cur=None,
                    expected=expected,
                )

            verdict = _evaluate({})
            t3_04 = (verdict.get("predicates") or {}).get("T3-04") or {}
            # Two inputs can be absent from the first pass: the projection
            # fingerprint and the adopted ruleset/prompt identity. Both are
            # resolved only when an *accepted* evaluation exists and the
            # comparison is the only thing missing, so an assessment with no
            # evaluation still costs nothing extra — no projection is built for
            # it (the DD-122 two-pass optimisation, preserved).
            if t3_04.get("reason") in STAGE3_RETRY_REASONS:
                revision = session.execute(
                    _sql("SELECT revision FROM public.m2_assessments WHERE id = :id"),
                    {"id": str(m2_id)}).scalar()
                expected = {}
                if revision is not None:
                    fingerprint = _current_source_fingerprint(
                        session, m2_id, actor_id, revision)
                    if fingerprint:
                        expected["source_fingerprint"] = fingerprint
                # Ruleset/prompt identity is cheap (one row + one hash), so it is
                # resolved whenever an evaluation exists. It is deliberately not
                # defaulted: an unresolvable identity leaves the predicate at
                # EVALUATION_RULESET_UNVERIFIED, which is a hold, not a pass.
                expected.update(_current_expected_identity(session, m2_id))
                if expected:
                    verdict = _evaluate(expected)
            savepoint.commit()
        except Exception:  # noqa: BLE001 - an unevaluated contract is a hold
            savepoint.rollback()
            evidence["stage3"] = {"complete": False,
                                  "reason": REASON_STAGE_3_CONTRACT_UNSATISFIED}
            continue
        evidence["stage3"] = {
            "complete": bool(verdict.get("complete")),
            "reason": _stage3_reason(verdict),
            "blockers": verdict.get("blockers") or [],
            "registration": verdict.get("registration") or {},
        }


def _attach_canonical_objectives(result: dict, session, actor_id, linked: list) -> None:
    """Replace legacy uncertainty counts with canonical registry authority.

    The six permanent objectives are registry facts, not rows in
    ``m2_confirmed_uncertainties``.  Stage 3 already proves each one is
    registered under the Restored V3 catalogue; Stage 4 must not re-derive its
    objective authority from an unrelated entrepreneur-uncertainty table.
    """
    from sitewise.project1 import objective_identity

    for mid in linked:
        evidence = result.get(mid)
        if evidence is None or evidence.get("declaration") is None:
            continue
        stage3 = evidence.get("stage3") or {}
        # The registry objectives exist independently of the stage-3 verdict:
        # they are catalogue facts the confirmation resolves, and the verdict's
        # own predicates (T3-06) read them. Attaching them whenever the verdict
        # was evaluated -- not only when it completes -- keeps the stage-3
        # reason truthful (the verdict names its real gap) without weakening
        # completion: every predicate must still hold for COMPLETE.
        if not stage3:
            continue
        savepoint = session.begin_nested()
        try:
            pool = _build_pool(
                session, assessment_id=evidence["m2_assessment_id"],
                actor_id=actor_id,
                revision=evidence["declaration"]["assessment_revision"],
                confirmation_id=evidence["declaration"]["confirmation_id"])
            resolution = pool["resolution"]
            registered = {
                objective_identity.canonical(row["objective_id"])
                for row in (stage3.get("registration") or {}).get("rows") or ()
                if row.get("registered")
            } | {
                objective_identity.canonical(o["qg_identity"])
                for o in resolution["objectives"]
                if o.get("kind") == "FIXED" and o.get("in_scope")
                and o.get("evidence_requirement") == "QUESTIONNAIRE"
            }
            fixed = [
                obj for obj in resolution["objectives"]
                if obj.get("kind") == "FIXED" and obj.get("in_scope")
                and obj.get("evidence_requirement") == "QUESTIONNAIRE"
                and obj.get("objective_id") in registered
            ]
            additional = [
                obj for obj in resolution["objectives"]
                if obj.get("kind") == "ADDITIONAL"
            ]
            completed_at = (stage3.get("completed_at")
                            or evidence["declaration"].get("confirmed_at"))
            evidence["objectives"] = {
                "total": len(resolution["objectives"]),
                "verified": len(fixed) + len(additional),
                "completed_at": completed_at,
            }
            evidence["objective_authority"] = {
                "source": "RESTORED_V3_CANONICAL_REGISTRY",
                "registry_version": objective_identity.REGISTRY_VERSION,
                "source_sha256": objective_identity.SOURCE_SHA256,
                "registered_fixed": len(fixed),
                "approved_additional": len(additional),
            }
            savepoint.commit()
        except Exception:  # noqa: BLE001 - an unreadable authority is a hold
            savepoint.rollback()
            evidence["objectives"] = {"total": 0, "verified": 0,
                                      "completed_at": None}
            evidence["objective_authority"] = {
                "source": "RESTORED_V3_CANONICAL_REGISTRY", "readable": False}


def _requirement_unresolved(coverage: dict) -> bool:
    """True when an objective's evidence requirement could not be determined.

    The code is imported from ``question_coverage`` rather than repeated, so the
    branch cannot silently stop matching if the vocabulary changes.
    """
    from sitewise.services.question_coverage import BLOCK_REQUIREMENT_UNRESOLVED

    return any(b.get("code") == BLOCK_REQUIREMENT_UNRESOLVED
               for b in (coverage.get("blockers") or []))


def _first_coverage_blocker(coverage: dict) -> str | None:
    """The first per-objective blocker code, or ``None``.

    Returned as the stage reason so the payload names the *specific* gap
    (``OBJECTIVE_NOT_MEASURED`` / ``OBJECTIVE_REQUIREMENT_UNRESOLVED``) instead of
    a generic "not complete". The code vocabulary belongs to
    ``question_coverage``; this function only selects one.
    """
    blockers = coverage.get("blockers") or []
    for blocker in blockers:
        code = blocker.get("code")
        if code:
            return str(code)
    return None


def _attach_coverage(result: dict, session, actor_id, linked: list) -> None:
    """Attach per-objective questionnaire coverage (CP-INT-04).

    Resolved through ``objective_resolution`` rather than re-derived here: this is
    the same service Stage 3's registration and the Stage 5 consumers read, so a
    disagreement between "which objectives exist" and "which are covered" is a
    resolver defect rather than two drifting copies.

    Only Stage-3-complete records are resolved, for the same reason composition is
    only built for them: stage 4 is BLOCKED on ``STAGE_3_INCOMPLETE`` before
    coverage is read.
    """
    from sitewise.services import question_coverage

    for mid in linked:
        evidence = result.get(mid)
        if evidence is None or evidence.get("declaration") is None:
            continue
        # Coverage is derived from the confirmed declaration's own pool, so it
        # is attached whenever the stage-3 verdict has been evaluated -- not
        # only when it completes. Stage 4's rule ordering still refuses to
        # complete on STAGE_3_INCOMPLETE; attaching the evidence early keeps
        # the reported limitation truthful (which objectives are held or
        # uncovered) without weakening any completion predicate.
        if not (evidence.get("stage3") or {}):
            continue
        m2_id = evidence.get("m2_assessment_id")
        if not m2_id:
            continue
        savepoint = session.begin_nested()
        try:
            pool = _build_pool(
                session, assessment_id=m2_id, actor_id=actor_id,
                revision=evidence["declaration"]["assessment_revision"],
                confirmation_id=evidence["declaration"]["confirmation_id"])
            evidence["confirmed_question_pool"] = {
                "contract": pool["contract"],
                "accepted": len(pool["questions"]),
                "excluded": len(pool["excluded"]),
                "v7_excluded": len(pool["v7_excluded"]),
                "authorized_baseline": sum(
                    1 for row in pool["baseline_questions"] if row["authorized"]),
            }
            evidence["coverage"] = question_coverage.derive(
                pool["resolution"], pool["questions"],
                fixed_items=pool["fixed_items"])
            savepoint.commit()
        except Exception:  # noqa: BLE001 - an unreadable resolver is a stated hold
            savepoint.rollback()
            evidence["coverage"] = {
                "contract_version": question_coverage.CONTRACT_VERSION,
                "complete": False,
                "reason": REASON_COVERAGE_UNAVAILABLE,
                "blockers": [],
                "counts": {},
            }


def _report_evidence(evidence: dict) -> dict:
    """A summary of the Assessment Report skeleton for this confirmation.

    Reported, never gated. ``report_composition.compose`` degrades every missing
    *value* to a named state and always returns its nine sections, so the
    summary cannot fail once the call is made correctly.

    It was not made correctly: ``compose`` takes ``report`` and ``measurement``
    as **required** keyword arguments, and this function passed neither. The call
    therefore raised ``TypeError`` on every assessment and the ``except`` below
    returned ``{'composed': False, 'section_count': 0}`` — permanently, for every
    record, no matter how complete the report actually was. The docstring's
    premise ("it cannot fail") was true of the composer and false of this call.

    The two inputs are now passed as empty mappings rather than being omitted.
    An empty measurement is *not* the same fact as an unread one, so the summary
    still reports composition only: ``composed`` says the document was built,
    ``section_count`` says how many sections it has. Section states are read from
    ``report-composition``, which resolves the real measurement association.
    """
    try:
        from sitewise.services import report_composition

        declaration = evidence.get("declaration") or {}
        composed = report_composition.compose(
            assessment={
                "assessment_id": evidence.get("m2_assessment_id"),
                "requirements_version": declaration.get("assessment_revision"),
                "m2_confirmation": {
                    "m2_assessment_id": evidence.get("m2_assessment_id"),
                    "confirmation_id": declaration.get("confirmation_id"),
                    "assessment_revision": declaration.get("assessment_revision"),
                    "snapshot_digest": declaration.get("snapshot_digest"),
                },
            },
            report={},
            measurement={},
        )
        return {
            "composed": True,
            "contract_version": composed.get("contract_version"),
            "section_count": len(composed.get("sections") or ()),
        }
    except Exception:  # noqa: BLE001 - a report summary is never a gate
        return {"composed": False, "section_count": 0}


def _attach_composition(result: dict, session, actor_id, linked: list) -> None:
    """Attach the composed questionnaire's own verdict to each Stage-3-complete record.

    CP-INT-03. ``empty_evidence`` has always declared a ``composition`` slot and
    nothing ever filled it, so the Stage 4 rule's predicate (d) had no input: the
    branch could only ever see ``{}``. Filling it and enforcing VALID are one
    checkpoint, because enforcement without population would block every record
    for a reason no owner action could clear.

    Only records whose Stage 3 verdict is complete are composed. That is not an
    optimisation: stage 4 is BLOCKED on ``STAGE_3_INCOMPLETE`` before the
    composition is read, so composing the rest would spend a catalogue read and a
    candidate read per row to produce a number no branch consults.

    Every failure is recorded as ``UNAVAILABLE`` with a reason, never as VALID and
    never as silence. A record whose composition cannot be built is held, and the
    reason says so.
    """
    for mid in linked:
        evidence = result.get(mid)
        if evidence is None or evidence.get("declaration") is None:
            continue
        stage3 = evidence.get("stage3") or {}
        if stage3.get("complete") is not True:
            continue
        m2_id = evidence.get("m2_assessment_id")
        if not m2_id:
            continue
        declaration = evidence["declaration"]
        savepoint = session.begin_nested()
        try:
            composed = _compose_evidence(
                session,
                m2_id=m2_id,
                actor_id=actor_id,
                revision=declaration["assessment_revision"],
                confirmation_id=declaration["confirmation_id"],
            )
            # Publication readiness is a sibling of the composition, not part of
            # its verdict. Split before storing so the composition payload keeps
            # exactly the shape the stage-4 rule reads.
            evidence["readiness"] = composed.pop("readiness", {})
            evidence["report"] = _report_evidence(evidence)
            evidence["composition"] = composed
            savepoint.commit()
        except Exception:  # noqa: BLE001 - an unbuildable document is a stated hold
            savepoint.rollback()
            evidence["composition"] = {
                "status": COMPOSITION_UNAVAILABLE,
                "reason": REASON_COMPOSITION_UNAVAILABLE,
            }
            evidence["readiness"] = {}
            evidence["report"] = {}


def _attach_publication(result: dict, actor_id, linked: list) -> None:
    """Attach the owner-scoped read-only publication record for S5-05.

    ``cq_publication_metadata`` opens its own restricted, read-only CQ connection
    and applies RLS with this actor. It never raises: a refused read becomes an
    explicit UNAVAILABLE record, so Stage 5 reports a stated hold rather than
    inventing "not published". The marketplace and workspace progress payloads
    therefore read the same release fact as the Activity History.
    """
    from sitewise.services import cq_publication_metadata

    for mid in linked:
        evidence = result.get(mid)
        if evidence is None or evidence.get("declaration") is None:
            continue
        m2_id = evidence.get("m2_assessment_id")
        if not m2_id:
            continue
        metadata = cq_publication_metadata.publication_metadata(actor_id, m2_id)
        if metadata.get("state") != "AVAILABLE":
            evidence["publication"] = {
                "state": "UNAVAILABLE",
                "reason": metadata.get("reason") or "CQ_METADATA_UNAVAILABLE",
                "detail": metadata.get("detail"),
                "assessment_id": str(m2_id),
            }
            continue
        record = (metadata.get("assessments") or {}).get(str(m2_id)) or {
            "state": "NOT_PUBLISHED",
            "detail": "No publication record was returned for this assessment.",
        }
        evidence["publication"] = dict(record, assessment_id=str(m2_id))


def _compose_evidence(session, *, m2_id, actor_id, revision: int,
                      confirmation_id) -> dict:
    """Build the composed questionnaire and project only what stage 4 reads.

    The assembly is the Stage 5 route's, in the same order and through the same
    service, so the progress verdict and the composed document cannot describe
    different questionnaires. Nothing here grants authority: the composed
    document's own ``fielding_authorized`` / ``publication_authorized`` flags are
    false and are not copied into this payload.
    """
    from sitewise.cq_successor.preview_catalogue import (
        PreviewCatalogueError,
        PreviewQuestionCatalogue,
        build_slot_values,
    )
    from sitewise.services import questionnaire_composition as composition

    # The objective-authority tables are RLS-scoped by ``project1_actor()``, and
    # this read runs on the M2 runtime session. Set the same transaction-local
    # actor ``list_candidates_in_session`` sets, so the count does not depend on
    # that call having happened first.
    session.execute(
        _sql("SELECT set_config('project1.actor_id', :actor, true)"),
        {"actor": str(actor_id)})

    declarations = composition.load_declarations(
        session, assessment_id=m2_id, revision=revision,
        confirmation_id=confirmation_id)
    values = build_slot_values(
        study_area=declarations["study_area"],
        concept_version=declarations["concept_version"],
        priced_offer=declarations["priced_offer"])

    pool = _build_pool(
        session, assessment_id=m2_id, actor_id=actor_id,
        revision=revision, confirmation_id=confirmation_id)
    admitted = composition.count_authorised_objectives(
        session, assessment_id=m2_id, confirmation_id=confirmation_id,
        revision=revision)

    # Match the Stage 5 composed endpoint: a confirmed dynamic instrument
    # has no legacy Q01-Q13 population obligations.
    if pool["questions"] and all(q.get("v7_question") for q in pool["questions"]):
        composed = composition.compose_confirmed_dynamic(
            pool, revision=revision, confirmation_id=confirmation_id)
        admitted = composed["admitted_objective_count"]
    else:
        try:
            populated = PreviewQuestionCatalogue.load().populate(values)
        except PreviewCatalogueError as exc:
            return {"status": COMPOSITION_UNAVAILABLE,
                    "reason": REASON_COMPOSITION_UNAVAILABLE,
                    "detail": str(exc)}

        context = declarations["context"]
        composed = composition.compose(
            populated=populated,
            candidates=pool["questions"],
            assessment_id=str(m2_id),
            confirmation_id=str(confirmation_id),
            revision=revision,
            declarations={
                "slot_values": values,
                # Same raw declarations the composed document receives, so the
                # stage predicate and the document explain an unresolved slot the
                # same way instead of drifting apart.
                "study_area": declarations["study_area"],
                "priced_offer": declarations["priced_offer"],
                "context_available": context is not None,
                "context_id": str(context["context_id"]) if context is not None else None,
                "context_packet_hash": context["packet_hash"] if context is not None else None,
            },
            admitted_objective_count=admitted,
        )

    validation = composed.get("validation") or {}
    # Blocking requirements only. An optional one ("no additional questions were
    # needed") must never be reported beside a blocker as though it were one.
    blocking = [{"code": r.get("code"), "detail": r.get("detail")}
                for r in (composed.get("unresolved_requirements") or [])
                if r.get("blocking")]
    # Publication readiness, derived from the same document. Kept beside the
    # composition and never folded into it: a valid, fully populated document is
    # still not publishable, and that separation is what the stage-5 contract
    # asserts.
    #
    # QR-04 is read from the one authority that can grant it. This used to pass a
    # hard ``False``, which was true when nothing could grant it but became a
    # second, disagreeing derivation once CP-TEMP-03 landed: the Stage 5 composed
    # route reported a TEST ONLY release as publishable while this evaluator
    # reported the same assessment as blocked, and both feed the same panel.
    # ``test_publication_allowed()`` still cannot grant scientific acceptance or
    # unrestricted fielding; those stay outside this module.
    from sitewise.project1 import questionnaire_readiness
    from sitewise.services import interim_testing_policy as interim

    readiness = questionnaire_readiness.derive(
        composed=composed,
        admitted_objective_count=admitted,
        publication_authorized=interim.test_publication_allowed(),
    )
    return {
        "status": composed["composition_status"],
        "contract_version": composition.CONTRACT_VERSION,
        "counts": composed["counts"],
        "population_status": composed["population_status"],
        "additional_status": composed["additional_status"],
        "admitted_objective_count": admitted,
        "confirmed_question_pool": pool["contract"],
        "confirmed_questions": len(pool["questions"]),
        "excluded_questions": len(pool["excluded"]),
        "blocking_requirements": blocking,
        "validation_status": validation.get("status"),
        "validation_issues": len(validation.get("issues") or ()),
        # Carried out of the composition so the caller can attach it separately;
        # it is not part of the composition verdict.
        "readiness": readiness,
    }


def _stage3_reason(verdict: dict) -> str:
    """Name the first thing standing between this record and stage completion."""
    blockers = verdict.get("blockers") or []
    if blockers:
        return str(blockers[0].get("reason") or REASON_STAGE_3_CONTRACT_UNSATISFIED)
    registration = verdict.get("registration") or {}
    if registration and not registration.get("ok"):
        return str(registration.get("reason") or REASON_STAGE_3_CONTRACT_UNSATISFIED)
    return "NO_UNRESOLVED_BLOCKERS"


def _absorb(result: dict, rows) -> None:
    """Fold the flat objective/candidate rows into per-assessment evidence."""
    seen: dict[str, set] = {}
    for row in rows:
        mid = str(row["mid"])
        evidence = result.get(mid)
        if evidence is None:
            continue
        objectives = evidence["objectives"]
        candidates = evidence["candidates"]
        objective_id = row["objective_id"]
        if objective_id is not None:
            key = str(objective_id)
            bucket = seen.setdefault(mid, set())
            if key not in bucket:
                bucket.add(key)
                objectives["total"] += 1
                if row["verified"]:
                    objectives["verified"] += 1
                    stamp = row["objective_created_at"]
                    if stamp is not None and (objectives["completed_at"] is None
                                              or stamp < objectives["completed_at"]):
                        objectives["completed_at"] = stamp
        if row["version_id"] is not None:
            candidates["current"] += 1
            if row["selection_confirmed"]:
                candidates["confirmed"] += 1
            decision = row["review_decision"]
            if decision == "APPROVE_FOR_REVIEW":
                candidates["approved"] += 1
                stamp = row["review_recorded_at"]
                if stamp is not None and (candidates.get("completed_at") is None
                                          or stamp > candidates["completed_at"]):
                    candidates["completed_at"] = stamp
            elif decision == "REJECT":
                candidates["rejected"] += 1
            else:
                candidates["pending"] += 1


def _sql(statement: str):
    from sqlalchemy import text
    return text(statement)
