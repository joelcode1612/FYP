# Original individual QG restoration â€” ready for fresh consent

## Active execution

Existing authenticated Stage 4 POST /api/v1/m2/assessments/{id}/qg-v7/generate -> services.legacy_qg_generation.generate -> prepare_requests -> one FixedOptionCandidate schema and one original prompt per request -> TokenHarbor.complete -> validate_fixed_candidate -> existing multi-question store, committed separately after every request.

The URL/storage names retain V7 compatibility; no V7 Output, validate_output, coverage, objective_evaluations, requirement_partition or evidence_gaps is executed. No candidate array is requested. The former batch schema is removed from the active service and its prompt key is no longer selectable. Historical prompt artifacts and rows remain intact.

Prompt: QG_FIXED_OPTION / QG-FIXED-OPTION-4-CAND.
Exact demonstrated fingerprint: 7323e8e135fca989335f072d107ce5374c734358ca6d08223a1f32b7bbccc5c1.
The original role/instructions are unchanged. Current registry authority, BCB, purpose, distinct measurement intent and accepted abstention vocabulary are supplied in the user input, with no V7 coverage contract.

## Validation before and after

| Boundary/check | Before | After |
|---|---|---|
| Basic candidate schema and DRAFT/ABSTAIN separation | Required | Retained |
| Confirmed numbers, prices, package components and source citations | Required | Retained |
| Prohibited demand vocabulary | Literal word match rejected even denials | Negation-aware; explicit unsupported positive claims still rejected |
| Legitimate abstention | Accepted contract codes or historical missing-fact shape | Retained; prompt input now lists exact accepted codes; no invented conflict-code normalization |
| Abstention code SERVICE_MODEL_NOT_OFFERED | Invalid | Still invalid; future input instructs QG_OBJECTIVE_NOT_MEASURABLE + SERVICE_FORMAT |
| Fixed measurement construct/population/interpretation | Required | Retained |
| Response formats, code/label/order uniqueness, cardinality/exclusivity | Required | Retained |
| Numeric ranges, finite bounds, overlap and relevant period policy | Required | Retained |
| Approved measurement format/population controls when applicable | Required | Retained; current draft basis remains PROPOSED_NOT_CONFIRMED |
| Question vs measurement option consistency | Checked after measurement | Retained in existing fixed-candidate orchestration |
| Routing target consistency (END) | Checked after measurement | Retained as response-contract boundary |
| Marketing adjective heuristic (amazing/wonderful/etc.) | Separate content rejection | Removed from active candidate admission; owner review remains |
| Free-text wording/other-option/double-question regex heuristics | Separate content rejection | Removed from active candidate admission; closed response schema still required |
| Option-price grounding | Final content-layer check | Relocated to basic candidate factual-grounding checks |
| Prefix VALIDATION:/EXPLORATION: required | Batch content rejection | Removed; server-specified measurement intent supplies purpose metadata |
| BCB identity, ownership, objective authority, exact single-use consent | Backend guards | Retained and rechecked before each dispatch |
| Duplicate prevention | Within batch only | Exact stem comparison against persisted current-store questions; distinct per-objective intents reduce repetition without claiming semantic proof |
| Storage conversion | Batch candidate projection | Existing pool response contract; original legacy measurement kept losslessly. Binary/numeric option selections use single-choice UI representation; original format/bounds/units retained |
| Denominator mapping | Explicit option-code projection | Retained at storage/response-contract boundary; separate answers are not silently counted |
| Global batch coverage | Excluded | Still excluded; downstream responsibility |

No replacement content validator was introduced. validate_fixed_candidate still composes basic candidate and fixed-measurement validation, then essential option/routing consistency.

## Read-only current BCB preparation

Revision 37; fingerprint 41c19759c84713e8e78157fd669b096e81a87f612462c75daf3edae42435d537.
Ten proposed requests: two each O01/O02/O04/O05/O06. Eight executable: two each O01/O02/O05/O06, one VALIDATION and one EXPLORATION with distinct intents. O04 request numbers 5 and 6 held: SERVICE_MODEL_CONFLICT. O03 not scheduled: incomplete exact-offer pricing facts.

Current payload sizes: 21,676â€“21,759 bytes per request, including prompt and response schema. Actual cloud token counts will only be known after dispatch.

Per-call effective limits: one question, 64,000 input bytes, 4,000 output tokens, 90-second deadline, exact deepseek-v4.1-flash-1017 through Token Harbor, sequential, no retry, no substitution. The 4,000-token value is the existing legacy-compatible default, restored explicitly for this path; the historical successful request's exact wire limits were not recovered. The current 90-second timeout is preserved, not increased. Cost estimate unavailable; monetary cap is NOT enforced.

## Logging and performance

The production service saves request number, prompt/hash, BCB binding, UTC timestamps, provider metadata and exact local request/response artifacts without authorization headers. Each response is validated independently; a valid question is committed immediately before the next call. Failed/abstained attempts retain their own run receipt. The run id derives from its authorization, so repeated requests under one objective are independent and history is preserved.

Per-request results record HTTP/finish reason, input bytes, token usage, provider/validation/persistence/total durations, candidate/options/codes, purpose, status/reason and persisted identities. A progress file is written after every request. Aggregate performance includes counts, tokens/cost where available, fastest/slowest/mean/median, wall time, first persistence and per-persisted-question rates. Rates requiring a persisted question remain null when none exist.

No cloud call was made for this restoration. No fresh consent has been granted. Actual individual metrics and comparison cannot yet be reported. The previous batch baseline is measured: one call, maximum15, four drafts, one abstention, zero accepted/persisted,77.424 seconds,18,264 input+2,684 output=20,948 tokens. The owner-reported16.50-second historical average is not a new measurement or a guarantee; request counts, BCB size and validation configuration differ.

## Verification and limits

16 focused unit checks passed. Frontend build passed. Dart analysis had no errors and one pre-existing braces style notice. Existing PostgreSQL reads: three historical stored runs, two historical fixture question rows, zero valid unspent consents, zero confirmed-pool events. Stage 4 store and selection readers work. A direct production-service request without new consent refused QG_V7_EXECUTION_CONSENT_REQUIRED before dispatch.

The four saved LIVE drafts pass the corrected validator in offline replay; they were NOT persisted or approved. The old invalid abstention remains invalid. No simulated result is LIVE acceptance evidence.

Owner web/mobile verification remains pending by instruction; no browser/mobile testing was performed. No database migration, historical data edit, approval, selection, publication, Adaptive Routing or report component modification was made.

## Fresh consent requested

Authorize only eight sequential individual calls, maximum one question each, for O01/O02/O05/O06 (two each). O04 and O03 remain held. Maximum aggregate output is32,000 tokens; each call has the byte and timeout limits above. Source data sent consists of current confirmed BCB projections, conflicts/unknowns, one selected objective, source/provenance identifiers, the measurement intent, original instructions and candidate schema. Cost unknown and spending cap not enforced.


## Changed source files

- backend/src/sitewise/services/legacy_qg_generation.py — individual planner and sequential original candidate execution, independent persistence and performance logs.
- backend/src/sitewise/services/qg_v7_execution.py — existing single-use consent per individual intent, 4,000 output-token bound and multi-request manifest.
- backend/src/sitewise/project1/qg_contract.py — denial-aware claim check; basic option currency grounding.
- backend/src/sitewise/project1/qg_fixed_options.py — removed separate wording/content heuristics; retained basic/measurement orchestration and response consistency.
- backend/src/sitewise/project1/provider.py — opt-in local response/partial-response evidence; no request headers saved; unchanged transport, model identity and no-retry rules.
- backend/src/sitewise/project1/prompts.py — exact original key restored as default; batch key removed from selectable execution keys. Historical prompt retained unchanged.
- backend/src/sitewise/api/v1/qg_v7_generation.py — compatibility-route documentation updated; still dispatches the existing legacy service.
- fyp_jaspr_web/lib/features/assessment/data/qg_generation_api.dart — sequential request counts from response.
- fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart — independent dispatch/result presentation.
- fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart — individual request explanation.
- backend/tests/project1/test_legacy_qg_individual.py and test_legacy_qg_batch.py — 16 targeted checks, including batch deactivation.
