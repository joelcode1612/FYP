# CP15 — Release readiness verification

Date: 2026-12-05. This report verifies that the confirmed-pool maximum is compatible with the existing release and adaptive runtime. It does **not** claim an actual current release exists.

## 1. Current target state carried from the independent audit

| Fact | Value |
| --- | --- |
| M2 assessment | `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a` |
| Owner | `f56fa3fa-6dde-4176-92e5-d8a460aafd01` |
| Revision | 14 |
| Confirmation | `233b6055-9713-4ba2-b39c-4103fe4a9776` |
| Context | `e734416b-728f-565b-a487-4012a1303bfc` |
| Confirmed pool count | 0 |
| V7 rows excluded | 20 |
| Routing candidates / rules / events | 0 / 0 / 0 |
| EGD mode | `LEGACY_TRAVERSAL/1`, no adopted policy |
| Current adaptive release | none |
| Current respondent sessions | none for this adaptive instrument |

No database write or provider call was made for CP15.

## 2. Release gate verification

| Required check | Existing mechanism reused | CP15 verification | Classification |
| --- | --- | --- | --- |
| Released questionnaire contains at most 15 distinct questions | `dynamic_cq_release.py::{build,verify}` | Explicit `enforce_maximum` before composition and `enforce_maximum_count` during verification | IMPLEMENTED_AND_VERIFIED |
| Released question versions match confirmed pool | `dynamic_cq_release.verify` compares `bundle['question_versions']` with manifest question versions; `build` requires live confirmed candidates | Unchanged; now reached only with a pool already capped at 15 | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| EGD-CS catalogue references same question versions | `confirmed_routing_policy._adopted_execution_policy` compares event `question_versions` to `context.questions`; catalogue events carry digest and approval ref | Context is the single source; oversized context cannot be built | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Adopted routing policy references same questionnaire | `confirmed_routing_policy.assemble` emits `question_versions` from `context.questions`; synthetic publication requires EGD adoption IDs | Unchanged; max applies before assembly | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Publication cannot add unconfirmed questions | `dynamic_cq_release.build` requires `v7_question`, `execution_mode == LIVE`, `selection_confirmed` and `accepted_for_questionnaire`; `verify` requires design IDs == manifest IDs | Unchanged; no bypass introduced | IMPLEMENTED_AND_VERIFIED at source |
| Existing release/session integrity remains intact | Manifest hash, revision, policy hash, display context, idempotency and receipt checks in `dynamic_cq_release` / `customer_questionnaire_service` | No runtime service file was modified | IMPLEMENTED_AND_VERIFIED at source |
| Different journeys may contain fewer questions | Existing `_transition_route` / `_ready_set_route` and EGD ready-set interpreter | No respondent-time cap added; existing hermetic behaviour tests pass | IMPLEMENTED_AND_VERIFIED at source |

## 3. Where the maximum is enforced

1. **Selection write** — `v7_question_selection.record` and `confirm_pool` compute the projected fixed-plus-generated count inside the same transaction and refuse before appending a 16th confirmation.
2. **Authoritative pool build** — `confirmed_question_pool.build` refuses any accepted pool above 15 and returns a `quantity_control` summary for accepted pools.
3. **Adaptive packet** — `build_confirmed_pool_context` refuses an oversized pool before prompt/fact generation, so the Adaptive Routing LLM cannot receive more than 15 questions.
4. **Release** — `dynamic_cq_release.build` and `verify` refuse an oversized pool or manifest with `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED`.
5. **Readiness disclosure** — `routing_pool_integration.prepare` and `confirmed_routing_policy.execution_contract_readiness` expose the owner maximum.

## 4. Exact conflict contract

An oversized pool raises `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED` with:

- `count`, `maximum`, `fixed_count`, `generated_count`;
- all `question_ids`;
- `stage` where detection occurred;
- `blocked_stages`: Adaptive Design Selection, EGD-CS catalogue, execution-policy adoption and dynamic release;
- `pool_truncated=False`;
- `required_measurements_dropped=False`;
- an actionable message requiring a revised selection within the maximum.

Nothing is removed automatically and no required measurement is silently dropped.

## 5. Verification performed

- 9 new CP15 hermetic tests passed.
- Combined adaptive/CP15 suite: **101 passed**.
- Python `py_compile` passed for all modified backend modules.
- No live database execution, provider call, publication, service restart or frontend rebuild.

## 6. Owner testing availability

**Not yet available.** No current confirmed pool exists, so there is no selectable 16-question set and no authored questionnaire to publish. Owner acceptance cannot be performed before CP12–CP14 supply a complete confirmed pool.

When Codex supplies that pool, owner testing steps will be:

1. Open the existing application and navigate to **Stage 4 — Question Development / Confirmation**.
2. Attempt a confirmed selection containing 15 questions: expected success, with the server reporting 15 confirmed questions.
3. Attempt a replacement selection containing 16 fixed-plus-generated questions: expected refusal `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED`, previous confirmed pool preserved.
4. Re-open the page and repeat the 16-question attempt: expected the same refusal, proving refresh does not bypass the maximum.
5. Continue to Stage 5 only after routing, EGD-CS catalogue and policy adoption: expected publication readiness with no more than 15 distinct questions.

Application URL/restart/rebuild details must be supplied by Codex, who owns the running environment. The device ID offered by the owner has not been used.

## 7. Status

| Item | Classification |
| --- | --- |
| Quantity control at release boundary | IMPLEMENTED_AND_VERIFIED |
| Compatibility with exact version/adoption bindings | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Current release readiness | BLOCKED_BY_CP12_CP14 |
| Owner testing | OWNER_ACCEPTANCE_PENDING |
| Overall CP15 | BLOCKED_BY_CP12_CP14 (quantity mechanism itself is verified) |
