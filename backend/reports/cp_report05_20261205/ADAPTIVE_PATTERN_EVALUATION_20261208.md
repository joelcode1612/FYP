# Adaptive Design Pattern Evaluation — P01–P05

**Date:** 2026-12-08
**Questionnaire evaluated:** EP-02341 — assessment `362eacd4-ff42-4215-b551-e1242535ed7e`, confirmed revision 17, adopted release `4bf40ae2-6d4a-5995-a964-c164b1f8f710`, manifest `2e45559c484fa98b6c5e1f7b6dd533d326652465b169343d27fd8b6ac5189606`.
**Broader confirmed pool:** `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a` revision 14, 11 questions.
**Cloud evidence reused (no new calls):** three genuine provider executions — EP-02341 (2 q), Pool A (11 q), Pool B (2 q) — 15 questions total, `PROPOSE = 0`, `INDEPENDENT_QUESTION = 15`, structural validation 15/15 accepted.

> No cloud call was issued for this evaluation. Repeating identical prompts on unchanged pools would add cost without adding evidence, which the amendment forbids.

---

## 1. Implementation inspection

| Component | File | What it actually owns |
|---|---|---|
| AR system prompt | `project1/routing_design_prompt.py` (`AR-LT-PROMPT-4-POOL-2`) | Question-level dispositions only: `PROPOSE` with `IS_TRUE` cause conditions over supplied `condition_fact_ids`, or `INDEPENDENT_QUESTION`. Explicitly forbids `ANSWERED`, `IS_FALSE`, `EQ/NE/IN/NOT_IN/ANY/WITHHOLD`, and OR approximated as ALL. **No terminal-policy output.** |
| Input construction | `project1/routing_design_context.py` → `build_confirmed_pool_context()` | Confirmed questions with wording, codes, construct, population, objective ids, and a fixed `condition_fact_ids` set. Digest-pinned. |
| Output schema | prompt `response_schema` | `proposals[]` (`related_questions`, `cause_conditions`, `routing_effects`, `justification`) and `abstentions[]` (`related_questions`, `abstention_code`, `abstention_reason`). |
| Routing validator | `project1/routing_design_engine.py` → `validate_transition_design()` | Node/edge integrity, condition operator whitelist, terminal kinds `{SCREEN_OUT, EARLY_COMPLETE, NORMAL_COMPLETE}`, exactly one `NORMAL_COMPLETE`. |
| Question-level candidates | `services/confirmed_routing_policy.py` + `routing_pool_integration.py` | Candidate review, independent confirmation, whole-pool assembly, `RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED`. |
| EGD-CS evidence catalogue | `confirmed_routing_policy.py` → `ReadySetPolicy`, `EvidenceRequirement`, `EvidenceMapping`, `ReadyQuestionRule` | Requirement roles (`RESPONDENT_QUALIFICATION` etc.), item obligations, applicability rules, denominator/substantive code bindings. |
| Execution-policy preparation | `derive_default_execution_policy()`, `prepare_execution_policy()`, `adopt_execution_policy()` | Draft → prepared manifest → explicit owner adoption. Adoption ids bind the release. |
| `AuthorizedTerminalPolicy` | `routing_design_engine.py` | `policy_id`, `kind ∈ {SCREEN_OUT, EARLY_COMPLETE}`, conditions. Screen-out conditions must reference **only** `RESPONDENT_QUALIFICATION`-mapped questions, otherwise `AR_INDEPENDENT_QUALIFICATION_AUTHORITY_REQUIRED`. |
| Runtime transition engine | `_execute_ready_set()`, `execute_release_transitions()` | Ordering by readiness/priority, applicability evaluation, screen-out, early completion, evidence-insufficient, normal completion; `scope` now reports the admitted grant (CP-01). |

**Contract boundary, stated explicitly:** the AR LLM does **not** generate screen-out or early-completion policies, and the current contract has no field for them. Those are prepared and adopted through EGD-CS. Any claim that the cloud model "produced" them would be false.

---

## 2. Suitability against the actual questionnaire

### Q1 — `v7:de303846-ffff-50fb-bfb3-0ae24f09ab69` (objective O04)

- **Wording:** "Thinking about a breakfast visit to the proposed restaurant with your family, which service format would you mainly choose?"
- **Options:** `DINE_IN` Dine-in at the restaurant · `TAKEAWAY` Takeaway, eaten elsewhere · `EITHER_EQUALLY` No preference, either format equally · `NEITHER` Neither of these formats · `CANNOT_JUDGE` Cannot judge or not sure
- **Construct:** stated preference among confirmed service fulfilment formats for a breakfast visit by families.
- **Population:** families who are potential customers of the planned restaurant in Johor Bahru.
- **Measurement note:** `required_for_answer = false`; `CANNOT_JUDGE` is a non-substantive code inside the item.

### Q2 — `v7:cbcabc8b-b20b-5778-ae62-934da9136bc0` (objective O02)

- **Wording:** "For the proposed restaurant for families in Johor Bahru, which one of these product categories would your household most prefer? Select one."
- **Options:** `OTHER_BEVERAGES` Other beverages · `COFFEE_TEA` Coffee and tea · `BREAD_PASTRIES` Bread and pastries · `CAKES_DESSERTS` Cakes and desserts · `NO_PREFERENCE` No preference / none of these
- **Construct:** household preference among confirmed product categories for the planned restaurant.
- **Population:** same confirmed target segment.
- **Measurement note:** `required_for_answer = false`; `NO_PREFERENCE` is a substantive code inside the item.

**Dependency analysis.** The two items measure different constructs (service format vs product category). Neither stem presupposes the other's answer, and no option code in one is an applicability precondition for the other. Choosing `NEITHER` on Q1 does not make a product preference unanswerable, and choosing `NO_PREFERENCE` on Q2 does not invalidate a service-format answer. No `IS_TRUE` fact exists that could legitimately gate either question, so no executable dependency can be expressed without inventing one.

---

## 3. Pattern comparison

### P01 — Screen-out

| Field | Result |
|---|---|
| Supported by implementation | Yes — `AuthorizedTerminalPolicy(kind='SCREEN_OUT')`, restricted to `RESPONDENT_QUALIFICATION`-mapped questions |
| Applicability to EP-02341 | **Not applicable** |
| Expected legitimate behaviour | Terminate with `SCREEN_OUT` when a qualification answer proves the respondent is outside the target population |
| Actual cloud-generated design | None — AR contract does not emit terminal policies |
| Actual system-prepared policy | None adopted; the adopted ready-set policy contains no qualification requirement for either question |
| Generated conditions / effects | None |
| Validation result | `validate_terminal_policies()` would accept a screen-out only over qualification-mapped questions; no such mapping exists here |
| Adoption status | Not adopted |
| Runtime verification | Path exists and is enforced: an unauthorized screen-out is refused with `AR_INDEPENDENT_QUALIFICATION_AUTHORITY_REQUIRED`. A genuine `SCREEN_OUT` run was previously verified on a controlled fixture, not on EP-02341 |
| Reason for non-selection | Neither question is an eligibility gate; both are demand/preference items inside the confirmed segment |
| Remaining limitation | Screen-out cannot be demonstrated on this questionnaire without fabricating a qualification requirement |

### P02 — Conditional branching

| Field | Result |
|---|---|
| Supported by implementation | Yes — AR `PROPOSE` → transitions → runtime ordering |
| Applicability to EP-02341 | **Not applicable** |
| Expected legitimate behaviour | Ask Q2 only when Q1 satisfies a stated condition, with a provider justification |
| Actual cloud-generated design | 0 `PROPOSE`; both questions returned as `INDEPENDENT_QUESTION` |
| Provider justification | Each abstention states the item is answerable from its own stem and no supplied fact is an applicability precondition |
| Validation result | 15/15 dispositions structurally `ACCEPTED`; independent reference agrees 15/15 |
| Adoption status | Independent design adopted; no conditional edges exist to adopt |
| Runtime verification | Not applicable — no condition exists to match or not match |
| Reason for non-selection | No scientifically valid, schema-expressible dependency in the confirmed pool |
| Remaining limitation | Branching can only be demonstrated on a pool that genuinely contains a dependent item |

### P03 — Question skipping

| Field | Result |
|---|---|
| Supported by implementation | Yes — `_ready_condition_state()` returns `INAPPLICABLE`, the row becomes `NOT_SHOWN`, and no answer event is created |
| Applicability to EP-02341 | **Not applicable** (no applicability condition exists) |
| Expected legitimate behaviour | A question that does not apply is not shown and is not recorded as a negative response |
| Actual cloud-generated design | None — no applicability conditions proposed |
| Validation result | Skip semantics are structural, not model-dependent |
| Adoption status | N/A |
| Runtime verification | Semantics verified indirectly and importantly: in session `26123356` two questions were skipped and the collection became `EVIDENCE_INSUFFICIENT` rather than registering negative answers, confirming `routing_exclusion_is_negative_response = false` |
| Reason for non-selection | No legitimate inapplicability condition |
| Remaining limitation | Conditional skipping (skipped *because inapplicable*) is not exercised by any real rule |

### P04 — Early completion

| Field | Result |
|---|---|
| Supported by implementation | Yes — `evidence_completion_policy_id` + `AuthorizedTerminalPolicy(kind='EARLY_COMPLETE')`, gated by `allow_supplementary_omission` |
| Applicability to EP-02341 | **Not applicable** |
| Expected legitimate behaviour | Complete once all mandatory evidence is resolved and remaining items are explicitly optional |
| Actual cloud-generated design | None — not an AR output |
| Actual system-prepared policy | Not adopted; the adopted policy has no early-completion policy id |
| Validation result | `validate_terminal_policies()` accepts an empty-condition `EARLY_COMPLETE` only when it equals the ready-set `evidence_completion_policy_id` |
| Adoption status | Not adopted |
| Runtime verification | Engine branch exists and is guarded; not exercised on this questionnaire |
| Reason for non-selection | With two questions and no supplementary items, there is nothing to omit early; adopting it would be a fabricated policy |
| Remaining limitation | Cannot be claimed as a verified behaviour for this release |

### P05 — Normal completion

| Field | Result |
|---|---|
| Supported by implementation | Yes — single `NORMAL_COMPLETE` terminal required by the validator |
| Applicability to EP-02341 | **Applicable, and used** |
| Expected legitimate behaviour | Complete when every applicable question is answered and all mandatory evidence is resolved |
| Actual cloud-generated design | Two independent questions, both requiring answers |
| Validation result | `VALID`; transition design compiled and adopted |
| Adoption status | Adopted (`4bf40ae2` release, published) |
| Runtime verification | **Verified on the real device.** Session `28d168c1-832d-4d02-97d7-3b45db38b1a9`: `SUBMITTED` / `COMPLETED` / `NORMAL_COMPLETE`, `unresolved_mandatory = []`, `EV_O02` and `EV_O04` both `RESOLVED`, both answers `ANSWERED_SUBSTANTIVE` (`DINE_IN`, `OTHER_BEVERAGES`), `execution_scope = PRODUCTION`, `production_fielding_authorized = true`, receipt `disposition = ELIGIBLE` |
| Reason for non-selection | N/A |
| Remaining limitation | None for this release |

### Independent-question routing

Available, selected, and verified. This is the correct outcome for a pool with no legitimate dependency, and it is not a degraded fallback.

---

## 4. Denominator and coverage impact

- `measurement_policy` sets `Q = CONSENTED_INVITED_ELIGIBLE_RESPONDENT_SESSIONS`, `S = Q_WITH_ACKNOWLEDGED_EXPOSURE`, `V = S_WITH_EFFECTIVE_ACCEPTED_SUBSTANTIVE_RESPONSE`, with `denominator = PER_QUESTION_SUBSTANTIVE_CODES_NO_CROSS_QUESTION_POOLING`.
- Because no question is conditionally inapplicable, both questions share the same denominator for this release. That is a property of the questionnaire, not a routing defect.
- `routing_exclusion_is_negative_response = false` is enforced: a skipped or not-shown item never enters the denominator as a negative answer.

---

## 5. Final recommendation

1. **The AR prompt and validator are sufficient** for question-level conditional design. They correctly produced `INDEPENDENT_QUESTION` on every evaluated question, and the independent reference agrees. There is no evidence of prompt failure, input-construction failure, or validator over-rejection.
2. **The confirmed questionnaire genuinely contains only independent questions.** P02 and P03 are therefore not applicable to EP-02341, and forcing them would require fabricating a dependency.
3. **Screen-out and early completion are EGD-CS responsibilities, not AR outputs.** The current contract has no cloud-generated terminal-policy channel; this is reported rather than redesigned. Neither is applicable to this questionnaire.
4. **P05 normal completion is fully verified** on a genuine production respondent session.
5. **Candidate C remains unchanged.** No upstream QG limitation is established by this evaluation: the pool is small and deliberately narrow, but nothing in the evidence shows QG failing to produce a dependent item where one was scientifically required.
6. **The only path to demonstrating P02/P03/P04** is an upstream questionnaire that legitimately contains a stem-dependent item and, for P04, supplementary optional items. That is a questionnaire-design task, not a routing or prompt fix.

**Not claimed:** that the application has demonstrated a cloud-generated conditional branch, a matching/non-matching branch pair, or an adopted terminal policy for this release. Those remain open and require the upstream condition described above.
