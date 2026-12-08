# Stage 4 Adaptive Routing → Stage 5 Publication final evidence (EP-02341)

Date: 2026-12-07  
Assessment: EP-02341  
Marketplace assessment id: `0552c300-fc60-4961-93de-c78cceedce90`  
M2 assessment id: `362eacd4-ff42-4215-b551-e1242535ed7e`  
Owner: `f56fa3fa-6dde-4176-92e5-d8a460aafd01`  
Confirmed revision: `17`  
Current confirmation id: `538c5c9d-80bc-4991-ae76-b7b1ab0e2e93`

## 1. Actual UI execution location

The Adaptive Routing execution surface is mounted inside Stage 4, after the confirmed question pool:

- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart`
  - adds the `Jump to Adaptive Routing design` link
  - mounts `Stage4AdaptiveRoutingPanel(args: state.binding!, questionsConfirmed: state.confirmed)`
  - mount position is after `_questionsPanel(state)`, so question confirmation precedes routing preparation
- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart`
  - section anchor: `id="stage4-adaptive-routing"`
  - controls: prepare pool, review exact consent disclosure, record consent, execute one bounded cloud call, review candidates, confirm independent questions, review/adopt EGD-CS policy, inspect Stage 5 execution contract
  - uses shared `LoadingState(mode: LoadingMode.inline)` for all busy states
- `fyp_jaspr_web/web/index.html`
  - cache-busted bundle: `/main.client.dart.js?v=stage4-ar-20261208-v2`

Browser verification (Chrome `browser_id: 2`):

- tab 19: `http://localhost:8090/entrepreneur/assessments?id=EP-02341&stage=ai_explanation#stage4-adaptive-routing`
  - actual Stage 4 panel showed `4. Review EGD-CS execution policy` and `5. Stage 5 execution contract`
  - execution contract cards showed `EGD_CS_READY_SET/1`, `Policy adopted: Yes`, `Confirmed questions: 2`
  - server-reported requirement shown: `RD_FRESH_EXECUTION_CONSENT_REQUIRED` — this is the AR panel's fresh-consent precondition for another cloud execution, not a Stage 5 publication blocker
- tab 20: `http://localhost:8090/entrepreneur/assessments?id=EP-02341&stage=assessment_report`
  - before publish: `Publication Readiness — Ready to publish`, `Publish Questionnaire` button enabled
  - after publish, without reload: `Successfully published`, `This questionnaire version has already been published. Publishing again will not create a duplicate.`, publish button removed
- tab 18: controlled fixture `stage4_adaptive_routing_fixture.html` used earlier for no-cloud visual verification of the exact EP-02341 blockers before adoption

## 2. Source-code call chain

UI to backend:

```text
StageFourQuestionDevelopment
  → Stage4AdaptiveRoutingPanel
  → Stage4AdaptiveRoutingNotifier
  → ApiStage4AdaptiveRoutingRepository
  → /api/v1/routing-design/*
```

Relevant files:

- `fyp_jaspr_web/lib/features/assessment/application/stage4_adaptive_routing_notifier.dart`
  - `bind()`, `previewExecution()`, `grantConsent()`, `executeCloudDesign()`
  - `reviewCandidate()`, `adoptCandidate()`, `confirmIndependentCandidate()`
  - `previewPolicy()`, `preparePolicy()`, `adoptPolicy()`
  - explicit separate acknowledgements for consent, execution and policy adoption
- `fyp_jaspr_web/lib/features/assessment/data/stage4_adaptive_routing_api.dart`
  - transport port and live adapter for confirmed-pool, consent, execution, candidates, policy and contract endpoints
- `fyp_jaspr_web/web/sitewise_stage4_question_development.css`
  - scoped `.s4d-ar*` styles
- `backend/src/sitewise/api/v1/project1_routing_design.py`
  - confirmed-pool execution, consent, execute/readback, candidate review/adoption, independent confirmation, policy draft/prepare/adopt, execution contract
- `backend/src/sitewise/services/routing_pool_integration.py`
  - `prepare()`, `execution_preview()`, `grant_execution()`, `execute()`, `execution_readback()`
- `backend/src/sitewise/services/confirmed_routing_policy.py`
  - `assemble()`, `confirm_independent()`, `derive_default_execution_policy()`, `prepare_execution_policy()`, `adopt_execution_policy()`, `execution_contract_readiness()`
- `backend/src/sitewise/project1/routing_design_engine.py`
  - EGD-CS policy schema, `ready_set_policy_from_dict()`, `bind_ready_set_policy()`, compile/validate

## 3. Owner-consented Adaptive Routing execution

Exact disclosure was read before consent:

```json
{
  "manifest_sha256": "71193ccab023a6e7d6501cd461030dcf04dc1881f04fe6d912117203dcf1e092",
  "ready_for_consent": true,
  "provider": "tokenharbor",
  "endpoint": "https://tokenharbor.ai/v1/chat/completions",
  "model": "deepseek-v4.1-flash-1017",
  "question_count": 2,
  "maximum_calls": 1,
  "maximum_output_tokens": 8000,
  "timeout_seconds": 90,
  "automatic_retries": false,
  "budget_remaining": 45
}
```

Owner chose `授权并记录后执行`. Consent record:

```json
{
  "authorization_id": "5d911331-7c37-540f-8f00-cfbea35b02b1",
  "request_id": "08c96ad3-e78a-45cd-9765-26531bdb08a7",
  "already_recorded": false
}
```

One bounded execution only:

```json
{
  "transition_validation": "VALID",
  "persisted_candidate_ids": [
    "fc85b7ce-d812-4fbe-9069-82a99a8d34c7",
    "8dca00c5-6024-4ba8-8c30-321bca01e2e4"
  ]
}
```

Both persisted candidates were reviewed and confirmed as independent questions:

```text
e4cc44f1-d713-4fb6-a764-aa434eae96dc
39c36637-4c78-4230-b4a3-a68ebcb89783
```

Whole-pool readback after confirmation:

```json
{
  "ready": true,
  "blockers": []
}
```

## 4. EGD-CS policy defect and correction

Before the fix, `derive_default_execution_policy()` generated a draft that was rejected by `prepare_execution_policy()` with:

```text
WorkflowHeld: AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED
```

Root cause: the draft read `denominator_codes` / `substantive_codes` from the top level of `measurement_specification`, while `bind_ready_set_policy()` reads the versioned nested `measurement_specification.rules.denominator_codes` and `rules.non_substantive_codes`. The generated mappings therefore had empty/invalid `substantive_codes` and could not bind to the compiled ready-set design.

Fix applied in `backend/src/sitewise/services/confirmed_routing_policy.py`:

- read the exact nested `rules` codebook partition
- refuse with `AR_EGD_MEASUREMENT_BINDING_REQUIRED` if substantive/non-substantive codes are missing, overlapping or do not cover `question.codes`
- use the same nested `construct` and `population` for the evidence requirements
- keep the draft read-only; preparation/adoption still require separate explicit owner acts

Dry-run validation succeeded:

```text
draft_digest = 0426455a36fc0ae0c652be6bc5245a6132f819fb814b15a15786992c0707aeb3
prepared_manifest_sha256 (dry-run) = ea2c86be6e466ad231f2b7ab29d1ec5b760a13018f2d71b4383c571249a16b51
compiled_design_digest = 7294b53f8acc4cd61dbdf5b672b78ee0c6eba8b2f9581f20308346b360e751cc
```

Actual owner preparation/adoption:

```json
{
  "prepared_event_id": "19b58d40-4dfa-4717-abe4-25cbcd834b30",
  "manifest_sha256": "ea2c86be6e466ad231f2b7ab29d1ec5b760a13018f2d71b4383c571249a16b51",
  "adoption_event_id": "dc996269-1bb5-410e-b664-b9d7aec9e640",
  "evidence_catalogue_adoption_id": "0227e024-c2a8-4c4f-ada4-f24aae489ed6",
  "historical_releases_changed": false,
  "publication_authorized": false
}
```

Final contract readback:

```json
{
  "future_compilation_mode": "EGD_CS_READY_SET/1",
  "ready_set_policy_adopted": true,
  "blockers": []
}
```

Assembled design readback:

```json
{
  "ready": true,
  "execution_mode": "EGD_CS_READY_SET/1",
  "question_count": 2,
  "transitions_with_conditions": 0,
  "terminals": [{"terminal_id": "POOL_COMPLETE", "kind": "NORMAL_COMPLETE"}],
  "terminal_policies": [],
  "candidate_decisions": [
    {"decision": "ABSTAIN_NEEDS_REVIEW", "status": "UNDER_REVIEW", "count": 2}
  ]
}
```

## 5. Screen-out and conditional branch status

The engine supports:

- question applicability conditions
- conditional transition edges
- hard dependencies
- terminal policies including `SCREEN_OUT` and `EARLY_COMPLETE`

However, EP-02341's **actual adopted design does not use them**:

- both questions have `applicability: []`
- both transitions have `conditions: []`
- only terminal is `POOL_COMPLETE / NORMAL_COMPLETE`
- `terminal_policies: []`
- both candidates are `ABSTAIN_NEEDS_REVIEW / INDEPENDENT_QUESTION`

Therefore the generated questions in this assessment do **not** provide adaptive screen-out or conditional branching. They are asked in the confirmed whole-pool order under the adopted EGD-CS ready-set policy. This is a truthful readback, not a suppressed capability. Adding branching would require a separately reviewed/adopted design with `PROPOSE` conditions/rules and an explicit terminal policy.

## 6. Stage 5 publication

Pre-publication authoritative preview:

```json
{
  "state": "PREVIEW",
  "release_id": "4bf40ae2-6d4a-5995-a964-c164b1f8f710",
  "manifest_hash": "2e45559c484fa98b6c5e1f7b6dd533d326652465b169343d27fd8b6ac5189606",
  "question_count": 2,
  "authorized_count": 2,
  "publication_blockers": [],
  "publication_eligible": true,
  "already_published": false
}
```

After the UI `Publish Questionnaire` action:

```json
{
  "state": "ALREADY_PUBLISHED",
  "release_id": "4bf40ae2-6d4a-5995-a964-c164b1f8f710",
  "manifest_hash": "2e45559c484fa98b6c5e1f7b6dd533d326652465b169343d27fd8b6ac5189606",
  "assignments": 2,
  "publication_blockers": [],
  "source_class": "ADOPTED",
  "fielding_authorized": false
}
```

UI immediately showed `Successfully published` without a manual browser reload. Customer fielding remains unauthorized.


## 7. Exact “Questionnaire preparation requires action” requirements

The Stage 5 line is derived from the legacy `questionnaire-readiness/1` contract. The dynamic confirmed-pool composition response does not carry `questionnaire_readiness`, so its requirement list is empty and the UI reports `requires action`. Deriving the legacy report explicitly gives:

| Code    | Status                          | Missing                                                                                                                                                   |
| ------- | ------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `QR-01` | `BLOCKED`                       | `no governed core question is populated`                                                                                                                  |
| `QR-03` | `AWAITING_SCIENTIFIC_ADMISSION` | `2 of 2 included additional question(s) carry no authorising objective: v7:de303846-ffff-50fb-bfb3-0ae24f09ab69, v7:cbcabc8b-b20b-5778-ae62-934da9136bc0` |
| `QR-04` | `BLOCKED`                       | `release authorization is absent — nothing in this build is authorised for fielding`                                                                      |

These were **not suppressed or edited**. They are legacy-contract statements:

- `QR-01` assumes the 13-question governed fixed core; the dynamic lane intentionally has `fixed_core: 0`
- `QR-03` recognises `O1`–`O6`, `proposal:<uuid>` or manual admission; the confirmed pool has `O02` / `O04` with adopted routing authority
- `QR-04` reads `publication_authorized: false` from the composed document; the actual publication service uses its separate owner/test release authority and reported `publication_blockers: []`, `publication_eligible: true`

The authoritative publication surface is `Publication Readiness — Ready to publish` and the publication receipt above. No legitimate publication blocker was hidden.

## 8. Files changed in this task

Backend:

- `backend/src/sitewise/services/confirmed_routing_policy.py`
- `backend/src/sitewise/api/v1/project1_routing_design.py`
- `backend/tests/test_confirmed_routing_policy_draft.py`

Frontend / web:

- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart`
- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart`
- `fyp_jaspr_web/lib/features/assessment/application/stage4_adaptive_routing_notifier.dart`
- `fyp_jaspr_web/lib/features/assessment/data/stage4_adaptive_routing_api.dart`
- `fyp_jaspr_web/test/stage4_adaptive_routing_notifier_test.dart`
- `fyp_jaspr_web/web/sitewise_stage4_question_development.css`
- `fyp_jaspr_web/web/index.html`
- `fyp_jaspr_web/web/stage4_adaptive_routing_fixture.html`

## 9. Verification results

- `python -m compileall` on the modified backend service/test: passed
- targeted backend regression suite:
  - `tests/test_dynamic_publication_development_scope.py`
  - `tests/test_confirmed_routing_policy_draft.py`
  - `tests/project1/test_egd_ready_set.py`
  - `tests/project1/test_measurement_policy.py`
  - `tests/project1/test_transition_execution.py`
  - `tests/project1/test_publication_preview_explains_exclusions.py`
  - result: **154 passed**
- full backend suite is not clean in this workspace because of pre-existing import mismatches in unrelated `pu_expanded`, `pu_variant` and `recommendation_generation_service` test modules; those were not touched by this task
- Dart analysis: no errors; only existing info-level lint notices
- focused Stage 4 Adaptive Routing Dart test: **7 passed**
- browser verification: Chrome `browser_id: 2`, tabs 18/19/20 as described in section 1
