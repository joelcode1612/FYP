# Final QG V7 / Adaptive Routing cloud pipeline verification and owner handoff

Observed: 2026-12-08 (Asia/Kuala Lumpur)  
Scope: read-only pipeline verification, production V2 Explanation Engine adoption confirmation, progress correction, regression/build readiness, and owner handoff.  
Owner restriction observed: **no questionnaire publication, no Publish click, no publication API call, no release creation, no question regeneration, no routing-design replacement**.

## 1. Status vocabulary

| Status | Meaning in this report |
|---|---|
| `VERIFIED_CLOUD_EXECUTION` | A genuine configured-provider call is backed by a run/receipt, identity, prompt version/SHA, input/response digests, token usage and validation. |
| `VERIFIED_RUNTIME_EXECUTION` | Actual application runtime produced a persisted, validated execution result; this does not imply business fielding authority. |
| `VERIFIED_APPLICATION_INTEGRATION` | The application route, persistence, adoption and readback agree; no manual substitution bypassed a validator. |
| `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | The pattern cannot be legitimately exercised on the exact confirmed pool without inventing a dependency or eligibility rule. |
| `FAILED` | A deterministic check or validation rejected an execution. |
| `NOT_VERIFIED` | No sufficient authoritative evidence exists in this checkpoint. |
| `DEFERRED_BY_OWNER` | Owner explicitly froze further redesign or acceptance work. |

CP-F06 remains **`PARTIALLY_VERIFIED / DEFERRED_BY_OWNER`**. Nothing in this report reclassifies it as fully passed.

## 2. QG V7 Candidate C

Assessment: `be3c6847-9468-4b73-b39f-8214344afca1`  
Revision: `12`  
Confirmation: `448f6990-1b2b-4cf7-8dd4-ca5cd23349ba`  
Owner/actor: `f56fa3fa-6dde-4176-92e5-d8a460aafd01`

| Check | Status | Evidence |
|---|---|---|
| Active prompt key and version | `VERIFIED_APPLICATION_INTEGRATION` | `PROMPTS['QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1']`; active version `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1`. |
| Active fingerprint | `VERIFIED_APPLICATION_INTEGRATION` | Recomputed from current source: `5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30`; identical to the owner-pinned dispatched fingerprint. |
| Genuine cloud execution | `VERIFIED_CLOUD_EXECUTION` | 8 authoritative `m2_qg_v7_runs` rows in `CPF06_A_CLOUD_EVIDENCE_20261208.json`, all with `execution_mode=LIVE`, provider `tokenharbor`, model returned `deepseek-v4.1-flash-1017`, HTTP 200 and `identity_verified=true`. |
| Request/response provenance | `VERIFIED_CLOUD_EXECUTION` | Each run carries `input_sha256`, `output_sha256`, `response_sha256`, usage and validation result. Examples: `a092ec08…` request `ac7f2dcd…`, response `c1b393e9…`, 10,707 tokens, `EXECUTION_FAILED`; `e9e75341…` request `02920740…`, response `dc9231af…`, 10,276 tokens, `VALID`. |
| Objective coverage | `VERIFIED_APPLICATION_INTEGRATION` | Initial dispatches O01–O06, 6 calls; 4 persisted questions. O01 and O03 were recoverable shortfalls; O01 replenishment produced the fifth confirmed question under the same fingerprint. |
| Validation and persistence | `VERIFIED_APPLICATION_INTEGRATION` | Provider failures and one abstention were rejected by deterministic validation, not substituted. Final pool is 5 confirmed questions, within the owner maximum of 15. |
| Confirmed-pool IDs | `VERIFIED_APPLICATION_INTEGRATION` | `v7:e6e169b5…` (O02), `v7:4f9d3d47…` (O04), `v7:e9da8123…` (O05), `v7:bc90bb4e…` (O06), `v7:2c7f90b5…` (O01 replenishment). |

The five-question count is a consequence of objective-level generation plus deterministic acceptance, and is below — not in violation of — the maximum final questionnaire size of 15. Adding questions solely to make adaptive routing “more efficient” would not be scientifically justified on this pool.

## 3. Adaptive Routing cloud pipeline

| Stage | Status | Evidence |
|---|---|---|
| Confirmed pool → AR preparation | `VERIFIED_APPLICATION_INTEGRATION` | `routing_pool_integration.prepare(...)` re-read revision 12 and confirmation `448f6990…`; 5 confirmed questions; prompt registration `ROUTING_DESIGN_POOL / AR-LT-PROMPT-4-POOL-2` is `registered=true`; only blocker is fresh consent. |
| Context-bound AR prompt identity | `VERIFIED_APPLICATION_INTEGRATION` | Current preparation returns `prompt_sha256=4a32a14254b26e9e364c5cebd92dfc34c0cf39037e0243abd5f0e6a6cd7887f1`, identical to the dispatched receipt. The generic registry fingerprint stored on candidate rows is `7bd5fdf6e175416db6407e70fe1f5bda6101b8dff08853e051a94a53c6120faa`; these are different identity scopes, not a mismatch. |
| Owner consent and cloud dispatch | `VERIFIED_CLOUD_EXECUTION` | Authorization `181edd3d-b9dc-500b-97f5-c30e81fc1126`; result artifact `181edd3d…result.json`: prompt version `AR-LT-PROMPT-4-POOL-2`, request SHA `294cf6bf54fe2d495d53f73a0a14b81e87bf628882e66d6ea7ea91ff83b55e0c`, response SHA `d4e44c82965f0165745bfedd03a6fc17a346cb8a3d03c09274ceef056bdbab2a`, `answer_origin=CLOUD_PROVIDER`, 1 attempt, 0 retries, `validation=PARSED`. |
| Provider identity and usage | `VERIFIED_CLOUD_EXECUTION` | Model requested/returned `deepseek-v4.1-flash-1017`, HTTP 200, `finish_reason=stop`, `schema_validation=VALID`, prompt 17,221 / completion 2,667 / total 19,888 tokens. |
| Routing validation and persistence | `VERIFIED_APPLICATION_INTEGRATION` | 5 cloud dispositions, all `ABSTAIN_NEEDS_REVIEW / INDEPENDENT_QUESTION`, structurally accepted; 5 persisted candidate IDs: `0fb65fe5…`, `481db6e7…`, `4ed37e4a…`, `2c45a561…`, `0da590ca…`. No locally generated or hand-authored replacement candidate. |
| Owner review/adoption | `VERIFIED_APPLICATION_INTEGRATION` | Review events `b1aa907a…`–`c063ab83…` (candidate → under review), five independent-confirmation events `af38bfcb…`, `f3f12fa4…`, `24844a82…`, `55a14c44…`, `7d819b59…`; EGD policy prepared `2813d9b2…`, adopted `9c418f67…`, evidence catalogue adopted `357bc716…`. `fielding_authorized=false` throughout. |
| EGD-CS bundle assembly | `VERIFIED_APPLICATION_INTEGRATION` | `confirmed_routing_policy.assemble(...)` returns `ready=true`, no blockers; design digest `0d44f86f44d8f296948921c0536708a3098a7d1c1c0b913f1ff33637e1c87d91`; context digest `26356eff821de9f4b650a44cb1c51ad8ca01559ae61d9e6bbfe27ea401cf993b`; execution-policy adoption `9c418f67…`; catalogue adoption `357bc716…`. |
| Final questionnaire composition | `VERIFIED_APPLICATION_INTEGRATION` | Authoritative publication metadata for the new assessment: `PUBLISHED`, `release_complete=true`, `published_at_revision=12`, `is_current_for_revision=true`, 5 questions/5 assignments, 1 submitted session and 1 matching receipt. This is historical development evidence, not an agent action in this handoff. |

## 4. Branching, skip logic and adaptive patterns

The current five-question pool has **zero stored applicability edges**: each question is an independent measurement item. Cloud AR correctly abstained on all five rather than fabricating a dependency.

| Pattern | Current pool | System runtime evidence |
|---|---|---|
| P01 screen-out | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | `RUNTIME_VERIFIED` in the separate controlled technical fixture (`1eeaaac7…`, session `6264d3e3…`, qualification `NO` → `SCREEN_OUT`). |
| P02 conditional branching | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | `RUNTIME_VERIFIED` in the controlled fixture: `APP` / `COUNTER` / `OTHER` branches preserved. |
| P03 skipping / `NOT_SHOWN` | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | `RUNTIME_VERIFIED` in fixture session `3f79f5aa…`: two inapplicable items `NOT_SHOWN`, 4 presentations rather than 6. |
| P04 early completion | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | `RUNTIME_VERIFIED` in fixture session `bf0b9275…`: 4 presentations vs 5 applicable; nonresponse control `EVIDENCE_INSUFFICIENT` refused premature submission. |
| P05 normal completion | `VERIFIED_APPLICATION_INTEGRATION` for the new five-question development assessment | `RUNTIME_VERIFIED` previously for production development pretest session `28d168c1…`: `SUBMITTED / COMPLETED / NORMAL_COMPLETE`. |
| Cloud-generated conditional branch | `NOT_VERIFIED` | No scientifically valid dependency existed in any evaluated pool; 0 `PROPOSE` dispositions. This is not a provider failure. |
| AR terminal-policy generation | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | The AR contract has no terminal-policy output; P01/P04 belong to EGD-CS. |
| Advanced P01–P04 on a new designed pool | `DEFERRED_BY_OWNER` | Owner froze adaptive redesign; CP-F06 remains `PARTIALLY_VERIFIED / DEFERRED_BY_OWNER`. |

## 5. Explanation Engine V2 and report admission

- Approved production V2 remains pinned: prompt `EE01-ENTREPRENEUR-REPORT-2`, SHA `3495c7701e6b24f1aa55656861396fcb974f4f19efb38d0c803dface462fb1ec`, model `deepseek-v4.1-flash-1017`, manifest `87f424cc…`.
- Fresh production execution evidence is retained: result `4d1cdd5f-3ede-5d48-85b8-189fe3f202ad`, run `54ff37ac-2d9e-465c-9141-c4befccc1c23`, outcome `AI_VALIDATED`, deterministic rules `V01`–`V10`, request SHA `1269425f…`, receipt output digest `e7945b7c…`, provider HTTP 200.
- Target architecture is preserved: deterministic backend remains authoritative for counts, denominators and distributions; cloud LLM only interprets validated evidence; deterministic validation gates persistence; the existing report engine composes the report.
- `admitted=False` and `authority=CANDIDATE_UNVERIFIED` are retained for the candidate result. No hardcoded `admitted=true`, deterministic-only substitution or controlled-fixture claim as genuine customer demand was introduced.

## 6. Progress and publication binding correction

Two fail-closed defects were found and corrected in `backend/src/sitewise/services/cq_publication_metadata.py`:

1. The metadata reader required the connection login itself to be `p1_ee01_runtime`. The configured CQ execution DSN is a least-privilege login that can assume that role. It now uses the existing `bind_cq_principal(...)`, preserving the restricted principal, actor binding, read-only transaction and RLS verification.
2. Legacy manifests call the pinned revision `assessment_revision`; dynamic releases call it `revision`. The reader now accepts both and compares currentness as a string-normalized value.

Effect on the Yihetang assessment:

- Marketplace assessment: `f59e2e70-53d1-4904-9634-8d7810eac250`
- M2 assessment: `b836f206-fb83-468d-885b-7d3a8a8a108a`
- Owner: `f56fa3fa-6dde-4176-92e5-d8a460aafd01`
- Revision / confirmed revision: `8 / 8`
- Authoritative progress: **4/5 complete, 80%**
- Stage 5: `BLOCKED`, reason `QUESTIONNAIRE_PUBLICATION_NOT_PERSISTED`
- Publication metadata: `AVAILABLE / NOT_PUBLISHED`
- Lifecycle status remains `in_progress`.

No publication was performed by the agent. This is the state the owner should see before personally testing publication.

## 7. Regression, build and readiness

- Backend focused regression: **96 passed, 2 warnings**, including the new publication-revision regression. One warning is the known `SITEWISE_TEST_ISOLATION=off` override; the other is a Starlette/httpx deprecation notice. The DB-isolation warning is disclosed rather than treated as a clean production-isolation pass.
- Frontend static analysis: **no errors**; 86 informational lint findings and 2 unused-import warnings remain. They are pre-existing style/test-hygiene findings, not build blockers.
- Production Jaspr build: `dart run jaspr_cli:jaspr build` completed successfully.
- Served bundle: `http://localhost:8090/main.client.dart.js` returns HTTP 200 and contains `stage4-20261208-adaptive-routing-ui`.
- Backend process was restarted after the code change; `/health` returns HTTP 200.
- Browser extension check: only `WorkBuddy Browser` is exposed; the owner Chrome extension is still not available to this session. No authenticated browser login, UI publication or receipt creation was attempted.
- Mobile launcher reported no attached device during restart; no device-side action was taken in this handoff.

## 8. Files changed in this final pass

- `backend/src/sitewise/services/cq_publication_metadata.py` — restricted-principal binding and dual revision-key support.
- `backend/tests/test_cq_publication_metadata_contract.py` — new regression for legacy/dynamic revision vocabulary and stale/missing bindings.
- `backend/reports/cp_report05_20261205/CORE_FEATURE_CHECKPOINT_REGISTER.md` — E2E handoff checkpoint count and statuses.
- `backend/reports/cp_report05_20261205/FINAL_QG_V7_AR_CLOUD_PIPELINE_VERIFICATION_20261208.md` — this report.

No Candidate C prompt, AR prompt/validator, EGD-CS policy, P01–P05 implementation, historical release, persisted explanation or report engine was modified.

## 9. Owner handoff

Implementation and verification are stopped here.

| Required status | Value |
|---|---|
| Implementation | `IMPLEMENTATION_COMPLETED` |
| Regression | `REGRESSION_VERIFIED` |
| Application | `APPLICATION_READY_FOR_OWNER_TEST` |
| Owner publication | `OWNER_PUBLICATION_TEST_PENDING` |
| Agent publication | `PUBLICATION_NOT_EXECUTED_BY_AGENT` |

The owner should now personally log in and publish the Yihetang questionnaire. After a successful persisted publication, Stage 5 should advance from 4/5 / 80% to 5/5 / 100% using the corrected authoritative publication binding.
