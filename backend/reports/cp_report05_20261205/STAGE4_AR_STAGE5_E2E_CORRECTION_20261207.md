# SiteWise — Stage 4 / Adaptive Routing / Stage 5 / E2E correction evidence

Date: 7 December 2026 (MYT). Scope: resume the approved workflow corrections without changing QG V7 Candidate C prompt, provider limits, concurrency settings, automatic recovery design, saved questions or owner decisions.

## 1. Final working-tree integration

Candidate C remains active in the working tree and was not modified:

- Active prompt key: `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1`
- Version: `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1`
- Fingerprint/SHA-256: `5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30`
- Both `legacy_qg_generation.py` and `qg_v7_execution.py` reference the same active key; rollback keys are unchanged.
- Stale backend process was replaced. Current backend `/health` and `/api/v1/health` both return `ok`; generation implementation is `QG-RECONCILIATION-UNKNOWN-OUTCOME/5`, workers running, no queue missing.

## 2. Stage 4 verified corrections

The earlier approved Stage 4 fixes remain in the working tree and were verified in the actual application, not only in fixtures:

- Activity rows derive from each round's authoritative evidence; global `state.generating` no longer marks all rounds `Processing`.
- Only `activeExecution` names one genuinely active row and uses the shared `LoadingState`.
- Manual retry is a separate execution (`priorRecovery`, `priorCampaignId`, `Manual recovery` activity), preserving saved questions and decisions.
- `_pollEpoch` and old-campaign guards stop stale responses overwriting newer retry results.
- Backend status read preserves per-round `verdicts`, `stopped_because`, `outcome_counts` and `remaining_after`.

Actual MD-01755 Stage 4 observation: `Initial generation — Completed`, `Automatic recovery — Round 1 — Not started`, `Automatic recovery — Round 2 — Not started`. The three rows no longer show `Processing` simultaneously.

Focused regression rerun:

```text
dart test test/stage4_generation_report_test.dart -r expanded
16 tests passed
```

## 3. Adaptive Routing evidence and blocker interpretation

MD-01755 / M2 assessment `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a`, revision 14:

- `assemble()`: `ready=true`, `blockers=[]`
- context digest: `dd818827e3b03a5cf6ca469ac6035a68e0300f6b2041a72a6407ad0636d57733`
- `execution_contract_readiness()`: `ready_set_policy_adopted=true`, `future_compilation_mode=EGD_CS_READY_SET/1`, `blockers=[]`, 11 confirmed questions.
- 11 candidates, 25 events including `EGD_EXECUTION_POLICY_ADOPTED` and `EVIDENCE_CATALOGUE_ADOPTED`.

Publication authority was tested through `DynamicPublicationService.preview()`:

| Assessment | Result |
|---|---|
| `5d961aa4…` revision 14 | `publication_eligible=true`, no publication blockers, 11 questions, source `ADOPTED`; fielding blocked by `CQ_CONSENT_NOTICE_NOT_APPROVED` |
| `58c02b83…` revision 21 | `ALREADY_PUBLISHED`, 10 questions, `publication_eligible=true`; fielding still blocked |
| `362eacd4…` revision 17 | `CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED`, 2 × `RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED`, `available=0` |
| `55e36eb8…` revision 17 | Same refusal, 6 questions with zero available dispositions |
| `f0ed6264…` revision 40 | `CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED`, `QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED` |

Authoritative table inspection for the three blocker assessments found **0 candidates / 0 rules / 0 events** and no corresponding `backend/var/llm_campaign/confirmed_pool/*.result.json` artifact. Therefore these are not stale bindings or a UI defect: Adaptive Routing execution/adoption never completed for them. The refusals are correct fail-closed behavior. Restoring them would require new owner-consented provider execution plus review/adoption; no disposition was fabricated and no new provider call was issued.

## 4. Stage 5 defect found and corrected in real runtime

Observation in actual Chrome after clicking `Publish Questionnaire`:

- Backend logged `POST /api/v1/cq/publication/5d961aa4…` → `200 OK`.
- Authoritative preview became `ALREADY_PUBLISHED`, `already_published=true`, campaign `019777b1-148c-4013-a4fd-3fa6f5b48aea`, release `f1b3d8a4-6917-53d2-bae5-2d30c8544d86`, manifest hash `7b88646ebeb628e032758ca600e3ce71f30e20c6212a77a82ece6e44b78c9e08`, 11 questions.
- UI nevertheless showed `Questionnaire requirements unresolved` / `Publication could not be verified`.

Root cause: `DynamicPublicationService._report()` set `assignments=None` on the first `PUBLISHED` response because it used the pre-write `existing` value. The web `PublicationReport.receiptVerified` correctly requires `state=PUBLISHED`, release id, manifest hash and a positive committed assignment count, so a real write was presented as unverified.

Exact modified files:

1. `backend/src/sitewise/services/dynamic_cq_publication.py`
   - `_report()` now accepts explicit `assignments` and `already_published` values.
   - Preview derives `already_published=False/True` and assignment count from whether a release exists.
   - `publish()` passes the committed assignment count for both first publish and idempotent publish, and reports the actual already-published state.
2. `backend/tests/test_dynamic_publication_development_scope.py`
   - Added three regression cases: first publish receipt, unpublished preview, idempotent publish receipt.

Verification after restart and reload:

- UI reload shows `Successfully published`.
- `SITEWISE_TEST_ISOLATION=off pytest tests/test_dynamic_publication_development_scope.py tests/project1/test_publication_preview_explains_exclusions.py -q` → **25 passed**.
- `python -m py_compile` on both modified files → OK.
- Health endpoints still `ok`.

## 5. End-to-end assessment-to-report verification

Fresh operator readback (`tools/verify_final_fyp_readonly.py`) confirmed:

- `database`: `Final_Location_Analysis` port 5432; `cloud_calls=0`, `database_writes=0`.
- Historical business release `889cb1ae-4628-5365-b968-6db9aa35f96d`, manifest and policy hashes valid, 11 questions.
- Exactly one owner receipt with valid hash `05d8391e…b13ecd79`.
- Report context checks: `PASS_11_OF_11`.
- 11 measured report rows with `Q/S/A/V` denominators and expected-code comparisons.
- Served frontend SHA-256 equals build SHA-256.

Authenticated Chrome verification:

- Correct report URL `http://localhost:8090/entrepreneur/assessment-report?assessment=25f6e217-4b00-476c-85ef-69ac2eb5c523` rendered the report.
- `Customer Questionnaire Findings` shows `Measurement coverage: 11 of 11 questions carry a drawable distribution; 11 are simulated responses, not findings`.
- Report remains explicitly labelled draft/simulated; production fielding is not authorized.

Related targeted backend regression:

```text
SITEWISE_TEST_ISOLATION=off pytest \
  tests/project1/test_explanation_context.py \
  tests/project1/test_egd_ready_set.py \
  tests/cq_successor/test_successor.py -q
=> 67 passed, 11 subtests passed
```

## 6. Remaining blockers and limitations

- Owner acceptance: **PENDING**. No implementation or test result substitutes for explicit owner review.
- Production fielding: intentionally blocked by `CQ_CONSENT_NOTICE_NOT_APPROVED`; synthetic and human development-pretest evidence is not customer demand evidence.
- Three older assessments remain blocked by missing routing execution/adoption; one additionally requires research-context review. They need separately consented, governed execution—not fabricated dispositions.
- Known project-level limitations remain: concurrent writer barrier defect, selected-objective completeness gap, historical trace-scope issue, and report label `Assessment in progress` despite 5/5 workflow completion. These were not silently changed.
- Stage 5 page still shows `Questionnaire preparation requires action`, which is a document-readiness statement separate from publication eligibility; it was not masked.

No QG V7 prompt, candidate set, provider timeout/concurrency/token limit, automatic recovery design, saved question, or approved decision was changed in this continuation.
