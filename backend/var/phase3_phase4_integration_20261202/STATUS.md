# SiteWise Phase 3 / Phase 4 checkpoint — 2 December 2026

Phase 3 and Phase 4 are PARTIAL. No new cloud call was dispatched. No migration, customer response change, routing adoption, questionnaire publication or report UI edit was performed.

## Implemented

- `src/sitewise/services/legacy_qg_generation.py`, `project1/qg_fixed_options.py`, `project1/prompts.py`: compact individual candidate wire contract, retaining the original prompt artifact and existing two-layer candidate validation. Redundant projections are reconstructed from supplied measurement fields, not invented. One question/request, independent persistence, no V7 global coverage. Capability remains bounded at ten concurrent calls; each consent manifest binds the actual request count and limits.
- `services/qg_v7_execution.py`, `api/v1/qg_v7_generation.py`: exact purpose targeting and consent-bound 4,000/8,000 output-token options. Default remains 4,000. Changing limits invalidates the consent binding.
- `project1/routing_design_context.py`, `routing_design_contract.py`, `routing_design_prompt.py`, `services/routing_pool_integration.py`, `api/v1/project1_routing_design.py`: owner-bound authoritative confirmed-pool preparation. Preserves multiple questions/objective, question versions, codes, measurement metadata and dynamic answer facts. No fallback promotion or silent pool truncation. Whole-pool schema and parser support separate independent-question abstentions; historical single-abstention envelope remains unchanged.
- `project1/routing_design_engine.py`: rejects contradictory conditions, forward dependencies, dependency cycles and reachable nonterminal dead ends, reusing TransitionDesign.
- `project1/chart_question_source.py`, `services/ee01_service.py`, `api/v1/customer_questionnaire.py`: dynamic five-format question metadata in existing chart inventory; shared existing Q/S/A/V aggregation. Eligibility and exposure remain distinct. Production measurement and ChartSpec authority holds remain intact.

## Actual evidence

- Three saved incomplete provider responses each report HTTP 200, `finish_reason=length`, exactly 4,000 output tokens. Reasoning text exists, but no separate reasoning-token count was supplied. See `truncation_diagnostics.json`.
- Existing LIVE records: five questions. Two O02 questions were already approved. Owner explicitly delegated approval of questions in the current conversation; the existing owner-scoped decision service approved the remaining O05 VALIDATION, O05 EXPLORATION and O06 VALIDATION records. Database readback confirms all five APPROVED. See `owner_delegated_question_approvals.json`. This is delegated service execution under normal RLS/current-confirmation guards, not authenticated HTTP/browser acceptance.
- Approval is separate from selection. Authoritative confirmed pool remains zero, so 10/15/20 configurations are unavailable. See `confirmed_pool_readiness.json`.
- Earlier readback found replacement characters compared with saved generation evidence. Current approval-time reads contain the original accented characters; this work did not rewrite question bodies. Historical comparison is retained in `concurrent_record_changes.json`; the intervening change was not attributed.
- API health 200; protected routing-pool and question-charts requests without credentials return 401; route registered in OpenAPI. This does not establish authenticated or manual UI acceptance. See `api_evidence.json`.
- Thirteen focused adapter/contract checks pass. Existing transition foundation cases passed after two expectations were updated for earlier rejection of invalid forward dependencies. These checks do not establish production fielding or scientific acceptance.

## Remaining integration work and gates

1. Whole-pool AR prompt is prepared as `AR-LT-PROMPT-4-POOL-1` but not registered for the existing cloud dispatch authorization path. Current legacy cloud adapter still uses the historical prompt/authority artifact. Do not dispatch it against the new pool implicitly.
2. Production adopted dynamic transition policy and actual customer-session execution remain to be connected; current TransitionDesign foundation is internal-test authority. Existing CUST03/static runtime must not be bypassed.
3. Dynamic production exposure/answer-version measurement snapshots and ChartSpec admission remain held by existing measurement authority controls. Metadata inventory is implemented; production quantitative charts and full source-to-report trace are not complete.
4. Report client accepts arbitrary question IDs. Existing report agent identified demo/preview labels requiring coordination before production chart display. No report files were changed here.
5. Only five LIVE questions exist and none is pool-confirmed. Even three successful targeted regenerations yield at most eight; ten-question AR execution needs further valid questions and explicit review/selection/confirmation. Do not inflate the count with fixtures.
6. O06 current question measures social-meeting interest. It does not identify or verify segment membership; segment-specific conclusions remain withheld. O03 exact-offer pricing remains withheld. O03/O04 exploration must be assessed by intended measurement without cloud dispatch outside consent.

## Proposed QG retest — NOT authorized or dispatched

Three requests only: O01 VALIDATION, O01 EXPLORATION, O06 EXPLORATION. Token Harbor, `deepseek-v4.1-flash-1017`; compact prompt `QG-FIXED-OPTION-4-CAND-COMPACT-1`; concurrency three; one question/request; input ceiling 64,000 bytes/request; proposed output ceiling 8,000 tokens/request (24,000 aggregate); timeout 90 seconds/request; no retries or model substitution. Shares objective-relevant confirmed BCB facts, uncertainties, source bindings and candidate measurement contract. No cost estimate or enforced monetary cap. Fresh explicit cloud consent is required. Exact manifest: `proposed_three_call_consent.json`.

Manual web/mobile verification remains the owner's responsibility.
