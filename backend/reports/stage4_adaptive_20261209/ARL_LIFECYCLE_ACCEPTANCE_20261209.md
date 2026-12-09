# Adaptive Routing Execution Lifecycle — ARL01–ARL14 Acceptance

Assessment `da774d86-2e75-41a5-8ab2-39bb96a7cd12`, revision 14, owner
`f56fa3fa-6dde-4176-92e5-d8a460aafd01`, context `bb92a517-9621-535d-9d84-141ae6a41f8a`.
Branch `merge_jed_branch_2`. Database `Final_Location_Analysis` on 5432 (5544 not restored).
Commit `044166aafefb9deb26e5fdcfc0d9ce3bb88d1423`.

> **Superseded in part by `CONSOLIDATED_ACCEPTANCE_20261209.md`.** D7, D8 and the
> ARL-11 row below were revised after this file was written: the engine was
> restored unchanged and the policy derivation was corrected instead, so the
> adopted policy is now `6223c7fc` (catalogue `a2c98354`, digest `5971ab9d…`,
> manifest `1bb874b4…`) and the design digest is `a4b2606e…`. The consolidated
> document is authoritative where the two differ.


## Execution ledger

| Item | Value |
|---|---|
| Confirmed pool | 10 questions (maximum 15), fingerprint `039f55bf9318b326…` |
| AR dispatches for this pool | 1 successful (`fd2e990b-7634-583e-8b56-cfcc63d05d39`) |
| Failed AR attempts | 1 local (`82063251-3026-5f24-bf8f-4ad37674ef08`), no socket reached |
| AR usage | 12,471 prompt / 2,396 completion / 14,867 total, `finish_reason=stop`, schema `VALID` |
| AR prompt | `AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-1` / `411f5aac07bcc5af…` |
| QG prompt | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2` |
| Budget ledger | 83 of 120 attempts spent, 37 remaining |
| Pool binding digest | `83fd3fed735ddb295de8348aa5823f90f04cdf8a694a61ab99e77ac78d36f5ae` |
| Design digest | `cd8e46a64603fa9534e4ad9fde15d873d8b1760f8cd5b0171174efdfa2d99495` |

## Defects found and corrected in this pass

| # | Location | Defect | Correction |
|---|---|---|---|
| D1 | `routing_design_cloud.dispatch` | Adaptive body had no `messages`; the request digest was built **after** `budget.reserve`, so an unbuildable request spent a consented attempt without leaving the process | Compose `messages` in the caller; build the digest before the reservation |
| D2 | `routing_design_cloud.dispatch` | Request digest covered `BoundResponseSchema`, while the wire would carry the packet's narrowed schema (proposal ceiling, abstention reasons) | One resolved `wire_schema` used for both digest and provider call |
| D3 | `adaptive_full_pool_ar.evaluate…` | Classifier read a record shape the dispatcher never produces, so two validator-accepted conditional proposals were read as an empty response → `MISSING_CONDITIONAL_MEASUREMENT` and a regeneration recovery for a valid pool | `classifier_view()` translates the dispatcher record; a failed dispatch classifies as a failure, not a missing measurement |
| D4 | `routing_pool_integration` | Result currency compared the AR packet fingerprint against the business-context hash, so every valid result read as `outdated` and a second cloud call was offered | Currency judged against the packet fingerprint the call was bound to |
| D5 | `routing_pool_integration` | Nested evaluation category read one level too high, so the failed-category guard never fired and the state entry showed no category | Read `adaptive_evaluation.evaluation.category` |
| D6 | `confirmed_routing_policy._pool` | Dispositions were resolved against the legacy context; adaptive candidates are bound to the packet context, so every candidate compared stale and no disposition could be recorded | One context constructor shared by dispatch and disposition (`application_pool_context`) |
| D7 | `routing_design_engine._validate_ready_set_policy` | Apparent over-strict coverage demand for server-owned derived nodes | **Reverted.** The contract was correct; loosening it caused 8 `test_governed_derived_facts_compiler` failures. The engine is unchanged and no validator was weakened |
| D8 | `confirmed_routing_policy.derive_default_execution_policy` | Emitted no rule, mapping or requirement for derived nodes, violating the engine's documented derived-node contract, so no policy over an adaptive pool could bind | Emit per derived node: non-mandatory `EvidenceRequirement` `EV_FACT_<id>`, `EvidenceMapping` over `(TRUE, FALSE)`, `EVIDENCE_ONLY` rule, and a `hard_dependencies` entry `(source_question_id, node_id)` |
| D9 | `routing_design_binding.resolve` | Read `prompt['context_digest']`, absent from the adaptive body → `KeyError` instead of a comparison | Read `adaptive_context_digest` when the body carries no digest |

## Checkpoint matrix

| ID | Existing implementation | Defect identified | Correction | Test scenario | Expected | Actual | Evidence | Verdict |
|---|---|---|---|---|---|---|---|---|
| ARL-01 | `confirmed_question_pool.enforce_maximum_count` called by `record()` and `confirm_pool()`; policy `confirmed-pool-maximum/15` | None | None | Probe 1/10/15/16/20; empty pool; mixed conditional+independent pool | 15 permitted, >15 refused, empty cannot execute | 1,10,15 `PERMITTED`; 16,20 `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED`; `prepare` blocks `RD_CONFIRMED_POOL_EMPTY` | Probe output; pool of 10 confirmed (2 conditional + 8 independent) counted by one maximum | **PASS** |
| ARL-02 | `prepare()` resolves revision, context, confirmation, per-question versions, plans, applicability, consent | None | D4/D9 touched adjacent binding reads | Prepare against revision 14; stale-revision and stale-binding refusals | Only a current, fully bound pool is dispatchable | 10 questions, blockers `[RD_FRESH_EXECUTION_CONSENT_REQUIRED]` only; `can_dispatch` true before execution | `prepare` output; `pool_binding.question_versions` (10 entries); `RD_CURRENT_REVISION_REQUIRED`, `RD_POOL_CURRENT_BINDING_MISMATCH` guards | **PASS** |
| ARL-03 | `build_application_full_pool_prompt` + one `dispatch` for the whole pool | D1, D2, D3 | See above | One AR call over all 10 questions | One dispatch, complete disposition coverage, cross-objective | 1 dispatch; 2 proposals + 8 abstentions = 10; O04 prerequisite → O05 follow-ups | `fd2e990b` result: `structural_validation` 10 entries, `transition_design.validation=VALID`, `question_bindings` 10 | **PASS** |
| ARL-04 | `_execute` current/in-flight guard; `adaptive_execution_state`; consent manifest; `call_candidate_uniq` | D4 (currency misread) would have defeated the guard | See D4 | Repeat submission, concurrent grant, consumed slot, expired grant, refresh | At most one active execution; no duplicate candidates or consent consumption | Guard raises `RD_ADAPTIVE_RESULTS_ALREADY_CURRENT` / `RD_ADAPTIVE_EXECUTION_IN_PROGRESS`; preview blocks with `RD_ADAPTIVE_RESULTS_ALREADY_CURRENT`; a consumed-but-failed grant is not `in_flight`, so retry is possible | 17 state-machine tests; live preview blocker; failed `82063251` did not block the retry `fd2e990b` | **PASS** |
| ARL-05 | `reuse_existing_results`, `current` state, review/adoption controls | D3/D4/D5 made a valid pool look failed and outdated | See above | Prepare/preview after a successful run | No second paid call; results retained | `reuse_existing_results=true`, `outdated=0`, `can_dispatch=false`, preview `ready_for_consent=false` with `RD_ADAPTIVE_RESULTS_ALREADY_CURRENT`; 10 candidates retained, 2 adopted, 8 confirmed | Live `prepare`/`preview` output | **PASS** |
| ARL-06 | `classify_adaptive_evaluation` + `build_recovery_plan`, stored in `adaptive_evaluation` | D3 (every success classified as missing measurement); recovery stored but never exposed | `classifier_view`; `recovery_required` / `recovery_path` on state entries and `prepare` | Local failure then retry; failure-category classification | Failure distinguishable from success; retry permitted; recovery visible | Failed attempt classified as a local failure (no socket, no evidence file); new grant `fd2e990b` permitted; `recovery_required=false`, `recovery_path=PREPARE_EGD_CS_INTEGRATION` on the valid result | `82063251` authorization (`consumed_at`, no result, no evidence); 3 new classification tests | **PASS** (targeted-QG path derived and exposed, not exercised — the pool was complete) |
| ARL-07 | Four-way classification; derived boolean facts; three-valued applicability | D3 | `classifier_view` | Six O04 answer codes against the adopted design | Justified conditional, independent, unresolved, invalid kept distinct; `EQUAL_PREFERENCE` honoured | `DINE_IN`→seating only; `TAKEAWAY`→quick collection only; `EQUAL_PREFERENCE`→both; `NEITHER`→neither; `CANNOT_JUDGE`/`PREFER_NOT_TO_ANSWER`→`UNRESOLVED`, never coerced to false | Applicability probe over the compiled design; facts `DERIVED_APPLICATION_6CEC4F230642` / `F9591B0F1A43` | **PASS** |
| ARL-08 | `pool_binding` over revision + context + every question version; `outdated` classification | D4 | See D4 | Change a question version; change context; unrelated change | Results outdated and regeneration allowed; unrelated changes ignored | Version or context change → `outdated`, `can_dispatch=true`; unchanged pool → `current`; historical result files retained with provenance | `test_adaptive_execution_state` (binding/version/context cases); repair record on `fd2e990b` | **PASS** |
| ARL-09 | `assemble()`; per-question eligibility; cycle/conflict guards in `compile_confirmed_pool_design` | D6, D7, D8 blocked every disposition in adaptive mode | See above | Assemble after dispositions | Exactly one current disposition per question; no bypass | `ready=true`, `blockers=[]`, 10/10 dispositions, 2 ACTIVE rules + 8 independence events, design compiled | `assemble` output; `routing_design_candidates` (10 rows); `routing_design_rules`; `routing_design_events` | **PASS** |
| ARL-10 | Result artifacts (`.json`, `.result.json`, `.evidence.jsonl`), DB rows, `execution_readback` | None | — | Readback after execution | Identity, binding, receipts, prompt, candidates, facts, adoptions, recovery restored without a call | `call_id`, prompt version + sha, context digest, request sha, pool binding digest, 2 derived facts, 10 question bindings, 10 structural verdicts, `VALID` transition | `execution_readback` output | **PASS** |
| ARL-11 | `execution-policy/draft` → `prepare` → `adopt`; `bind_ready_set_policy` | D8 made preparation impossible over an adaptive pool | D8 corrected in the derivation; engine unchanged | Draft, prepare, adopt, then branch on all O04 codes | Policy bound; P02/P03/P05 demonstrated; P01/P04 optional | Re-bound over the corrected catalogue: adoption `6223c7fc`, catalogue `a2c98354`, manifest `1bb874b4…`, digest `5971ab9d…`, 8 requirements (6 objective + 2 derived), 12 rules (10 `ASK_WHEN_APPLICABLE` + 2 `EVIDENCE_ONLY`), 12 mappings, 2 hard dependencies, one `NORMAL_COMPLETE` terminal | Draft/prepare/adopt output; branching probe; `publication_authorized=false` | **PASS** (P01/P04 **NOT APPLICABLE** — no screen-out or early-completion policy adopted) |
| ARL-12 | Versioned publication and revision mechanisms; `is_publishable` returns `False` by policy | Not a defect: publication is deliberately disabled for this programme | — | Attempt to demonstrate published-release protection | An existing published release retains its contract | No published release exists; every path reports `publication_authorized=false` | `is_publishable` constant; adopt/prepare responses | **BLOCKED** — nothing can be published under current policy, so protection of a published release cannot be exercised |
| ARL-13 | `prepare`/`preview` fields: `blockers`, `ready_for_consent`, `adaptive_execution_state`, `reuse_existing_results`, `outdated_result_count` | D4/D5 made the states unreadable; recovery state absent | Added `recovery_required`, `recovery_path`; fixed category/currency | Read the contract across all lifecycle states | Client can distinguish every state without new endpoints | Not ready → blockers; ready → `ready_for_consent`; processing → `in_flight`; failed → `recovery_required` + path; success → `reuse_existing_results`; outdated → `outdated_result_count`; resolved → `assemble.ready` | `prepare`/`preview` output | **PASS** (backend contract; presentation owned by Agent A) |
| ARL-14 | — | — | — | 13-item functional sweep | All items demonstrable | Items 1–10 and 13 pass; 11 blocked (publication disabled); 12 blocked (no published questionnaire to field on `22c9eedb`) | This matrix | **PARTIAL** — 11/13 verified, 2 blocked by policy |

## Regression results

`SITEWISE_TEST_ISOLATION=off` (port 5544 forbidden):

- 118 passed across `test_egd_ready_set`, `test_confirmed_routing_policy_draft`, `test_adaptive_full_pool_ar`, `test_adaptive_execution_state`, `test_routing_condition_labels`, `test_applicability_opportunities`, `test_adaptive_plan_persistence`, `test_ic01_pool_subset`, `test_cp15_questionnaire_quantity`.
- Full `tests/project1`: 1142 passed, 128 failed. All 128 are pre-existing and confined to untouched areas — `llm_campaign/test_qj_disclosure` (64) and `test_llm01_preparation` (23) fail with `ContextRefused: ACCESS_DENIED`, i.e. fixtures that require the authoritative test cluster on 5544; the remainder are provider-transport, inventory and QG fixed-option suites (`provider.py` expects `ledger.run_id`). None touches a changed module.
- Whole-suite (`pytest` at `backend/`) cannot complete: collection stops on the three documented pre-existing errors (`tests/api/test_expanded_property_mapping.py`, `test_pu47_experimental_and_v3.py` — `EXPERIMENTAL_MODEL_NAME`; `test_shap_operations.py` — `_SHAP_CACHE`). With those three excluded the run did not finish within the available window, so the folder-level result above is the regression evidence reported here rather than a whole-suite total.

## Limitations requiring owner intervention

1. **Publication (ARL-12, ARL-14 item 11).** Publication is hard-disabled (`is_publishable` returns a constant `False`). Enabling it is an owner policy decision, not an implementation correction.
2. **Device verification (ARL-14 item 12).** Requires a published questionnaire; blocked by (1).
3. **`:8090` listener.** It still serves pre-change code and cannot be restarted from this session, so all evidence above was produced by calling the production functions in process. The HTTP surface will behave identically once the service is restarted.
4. **New tests under `backend/tests/project1/`.** `.gitignore:248` excludes new files in that directory, so `test_adaptive_execution_state.py`, `test_applicability_opportunities.py` and `test_routing_condition_labels.py` exist locally but are not in the commit. Force-adding them would require overriding a repository convention.
