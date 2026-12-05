# Remaining execution dependencies

Audit date: 2026-12-05. This document lists what must happen before an actual adaptive customer questionnaire can be delivered for Kota Damansara MD-01755. It distinguishes an implementation gap from an existing mechanism awaiting real input or authority.

## 1. Current verified state

| Fact | Verified value |
| --- | --- |
| M2 assessment | `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a` |
| Marketplace assessment | `25f6e217-4b00-476c-85ef-69ac2eb5c523` |
| Owner | `f56fa3fa-6dde-4176-92e5-d8a460aafd01` |
| Revision | 14 |
| Confirmation | `233b6055-9713-4ba2-b39c-4103fe4a9776` |
| Context | `e734416b-728f-565b-a487-4012a1303bfc` |
| Confirmed question count | 0 |
| V7 rows excluded from pool | 20 |
| Routing candidates / rules / events | 0 / 0 / 0 |
| EGD readiness mode | `LEGACY_TRAVERSAL/1` |
| Current blockers | `RD_CONFIRMED_POOL_EMPTY`, `AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED`, `AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED` |
| Current adaptive release | none |
| Current respondent sessions | none for this adaptive instrument |

The six development-approved versions named in `REVISED_45_DELIVERY_STATUS.md` are real and retained, but they are not yet a confirmed pool. Live pool construction still reports `NO_CONFIRMED_SELECTION` for them.

## 2. Dependency chain

### D1 — Resolve the five outstanding measurement slots

**Blocks:** complete confirmed pool; every downstream adaptive step.

Current facts from `REVISED_45_DELIVERY_STATUS.md`:

- cumulative QG consumption: 43 of 45;
- at most two provider dispatches remain;
- five slots remain unresolved: O03 EXPLORATION, O05 VALIDATION, AO01 EXPLORATION, AO01 VALIDATION, AO03 EXPLORATION;
- O05 and AO01 have new local unknown outcomes not covered by the earlier named acknowledgement;
- the AO01 content was recovered exactly from captured bytes, but no eligible admission path can revalidate it against an immutable failed receipt;
- the append-only live-question revision guard permits interpretation changes only, not denominator/codebook corrections.

**Existing mechanism:** the existing guarded append-only correction/revalidation contract, provider reconciliation, or a new explicit owner decision on execution limits.

**Not allowed by this audit:** rewriting history, claiming failed runs were valid, resetting unknown receipts, or spending the remaining two calls as if they could fill five slots.

**Classification:** external decision / existing mechanism, not a missing routing implementation.

### D2 — Make the pool complete and confirmed

**Blocks:** whole-pool routing input, design selection, EGD-CS catalogue binding, release.

Required act: review the legitimate completed versions through the existing Stage 4 confirmation/selection mechanism so `confirmed_question_pool.build` returns all intended versions with `selection_confirmed=true` and no current exclusion reasons.

**Existing mechanism:** `confirmed_question_pool.py::build`, `qg_v7_input.py::load_confirmed_context`, Stage 4 review/selection/confirmation.

**Classification:** BLOCKED_BY_CONFIRMED_POOL; no new code required.

### D3 — Run Adaptive Design Selection

**Blocks:** operational routing rules and whole-pool design.

Required acts:

1. `GET .../confirmed-pool-input` and check prompt registration, context and blockers.
2. `GET .../confirmed-pool-execution` and inspect the exact one-call manifest.
3. `POST .../confirmed-pool-execution/consent` with explicit owner grant.
4. `POST .../confirmed-pool-execution/{authorization_id}` to dispatch.
5. Review candidates; adopt exactly one current disposition per question, or explicitly confirm independent questions.

**Existing mechanism:** `routing_pool_integration.py`, `routing_design_cloud.py`, `routing_design_store.py`, routing API.

**Classification:** IMPLEMENTED_PENDING_LIVE_EXECUTION; awaiting valid input and consent.

### D4 — Prepare, review and adopt the EGD-CS catalogue / execution policy

**Blocks:** EGD ready-set compilation and synthetic release.

Required act: supply a scientifically reviewed `ReadySetPolicy` manifest bound to the actual confirmed questions, with exact requirement IDs, mandatory flags, applicability, substantive codes, mappings, approval refs, question rules, dependencies, terminal policies and digest. Call:

- `POST /api/v1/routing-design/assessments/{id}/execution-policy/prepare`
- `POST /api/v1/routing-design/assessments/{id}/execution-policy/adopt` with `approve_evidence_catalogue=true`, exact manifest hash and receipt.

**Existing mechanism:** `confirmed_routing_policy.py::{prepare_execution_policy,adopt_execution_policy}` and event ledger.

**Important:** no generic automatic scientific catalogue generator exists. This is not a defect to fix by adding one; it is a review artifact. The historical helper `tools/prepare_egd_24_policy.py` is assessment-specific and must not be copied as a new architecture.

**Classification:** IMPLEMENTED_PENDING_INTEGRATION for preparation/adoption; PARTIALLY_IMPLEMENTED only for automatic derivation, which is intentionally outside the engine.

### D5 — Publish a synthetic development release

**Blocks:** actual respondent journeys and screenshots.

Required act: call the existing publication service with a synthetic run ID after D2–D4. The service requires exact EGD mode, adoption IDs and catalogue adoption IDs for synthetic release. It writes freeze/bank/assignment/campaign rows through the existing publication principal.

**Existing mechanism:** `dynamic_cq_publication.py::{preview,publish}`, `dynamic_cq_release.py::{build,verify}`, `cq_release_builder.py`.

**Classification:** IMPLEMENTED_PENDING_LIVE_EXECUTION.

### D6 — Create and authorize synthetic cases

**Blocks:** persisted five-behaviour demonstration.

Required act: use the existing synthetic case setup to create distinct cases for screen-out, conditional branch, skip, early completion and normal completion, all bound to the same exact release and run.

**Existing mechanism:** `services/synthetic_case_setup.py`, `services/synthetic_execution_service.py`.

**Classification:** IMPLEMENTED_PENDING_LIVE_EXECUTION; no new fixture architecture.

### D7 — Execute the integrated journeys

**Blocks:** OR-05 / OR-06 actual evidence.

Required act: run `backend/tools/adaptive_integrated_journeys.py` with a reviewed plan after D5–D6. It verifies exact release/manifest, one independent case per behaviour, presentation/answer/history persistence, replay stability and provenance.

**Existing mechanism:** the prepared driver; no new test runner needed.

**Classification:** IMPLEMENTED_PENDING_LIVE_EXECUTION.

### D8 — CP15 confirmed-pool quantity control (corrected requirement)

**Blocks:** none after CP15 implementation; it is no longer a respondent-time dependency.

The owner maximum of 15 applies to the authoritative confirmed questionnaire pool, not to a respondent presentation budget. The earlier runtime-guard recommendation was incorrect and is withdrawn. CP15 added `MAX_CONFIRMED_QUESTIONS = 15`, a fixed-plus-generated count check, and a `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED` refusal at selection, pool build, Adaptive Routing context build and release verification. No `CustomerQuestionnaireService` counter was added.

**Classification:** IMPLEMENTED_AND_VERIFIED hermetically; full live claim remains BLOCKED_BY_CP12_CP14 because the current confirmed pool is still empty. See `CP15_QUESTIONNAIRE_QUANTITY_CONTROL.md`.

### D9 — UI preparation controls

**Status:** intentionally absent after the owner-requested Stage 5 replacement. The API client still has execution-contract and adoption methods, and the page still reads routing/design/execution status, but no preparation/adoption controls are mounted.

**Decision:** do not re-add them unless the owner explicitly reverses the Stage 5 replacement. The delivery workflow can proceed through the existing owner-scoped APIs.

**Classification:** deliberate current state, not a blocker to backend execution.

## 3. What can be done independently now

Without cloud spend or database writes:

- verify revisions, bindings and readiness;
- prepare a proposed EGD-CS catalogue manifest from the six approved versions and the exact outstanding requirements, clearly marked incomplete until D1/D2;
- run source tests and dry-run the journey plan validator;
- verify the CP15 confirmed-pool maximum hermetically (implemented);
- review the exact owner decision needed for captured AO01 content and denominator corrections.

Nothing in this list requires another routing engine or schema change.

## 4. What must not be inferred

- Development approval is not pool confirmation.
- Two remaining dispatches cannot fill five slots.
- A recovered provider response is not an admitted question without the governed revalidation decision.
- Historical EGD execution is not current adoption.
- Legacy fallback is not EGD adoption.
- Passing unit tests are not a persisted respondent journey.
