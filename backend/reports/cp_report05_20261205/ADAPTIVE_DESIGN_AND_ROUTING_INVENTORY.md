# Adaptive design and routing implementation inventory

Audit date: 2026-12-05. Scope: current working tree `merge_jed_branch_2` / `c71e53c9`, with existing uncommitted changes preserved. This is a source and read-only runtime inventory, not a new implementation.

## 1. Active call path, confirmed question to respondent decision

```text
Confirmed question pool
  services/confirmed_question_pool.py::build
  project1/qg_v7_input.py::load_confirmed_context
        ↓
Whole-pool routing packet
  services/routing_pool_integration.py::prepare
  project1/routing_design_context.py::build_confirmed_pool_context
  project1/routing_design_prompt.py::build_prompt
  project1/routing_design_contract.py::BoundResponseSchema
        ↓
Consent and bounded dispatch
  services/routing_pool_integration.py::{execution_preview,grant_execution,execute}
  project1/routing_design_cloud.py::RoutingDesignDispatcher
        ↓
Candidate validation and persistence
  project1/routing_design_contract.py::{validate_design_candidate,inspect_candidate}
  project1/routing_design_store.py::record_admitted
  project1.routing_design_candidates
        ↓
Owner review / adoption
  api/v1/project1_routing_design.py::{begin_review,adopt}
  project1/routing_design_store.py::adopt
  project1.routing_design_rules
  project1.routing_design_events
        ↓
Whole-pool design assembly
  services/confirmed_routing_policy.py::assemble
  project1/routing_design_engine.py::compile_confirmed_pool_design
        ↓
EGD-CS catalogue / execution policy
  api/v1/project1_routing_design.py::{prepare_execution_policy,adopt_execution_policy}
  services/confirmed_routing_policy.py::{prepare_execution_policy,adopt_execution_policy}
  project1/routing_design_engine.py::{ReadySetPolicy,bind_ready_set_policy,evidence_catalogue_digest}
  project1.routing_design_events (append-only approval records)
        ↓
Composition and release
  services/dynamic_cq_release.py::{build,verify}
  services/dynamic_cq_publication.py::{preview,publish}
        ↓
Respondent runtime
  services/customer_questionnaire_service.py::{_view,_transition_route,_ready_set_route,present,answer,submit}
  project1/routing_design_engine.py::{_execute_ready_set,execute_release_transitions}
```

The deterministic respondent-time engine is not replaced by EGD-CS. EGD-CS selects which question is ready; the same transition framework records eligibility, evidence state, exposure, answers and terminal status.

CP15 correction: the maximum of 15 questions is enforced on the confirmed pool before this call path begins. It is not a respondent-time presentation budget, and no per-respondent counter was added.

## 2. Backend source inventory

### 2.1 Confirmed pool and routing input

| File / function | Responsibility | Status |
| --- | --- | --- |
| `backend/src/sitewise/services/confirmed_question_pool.py::build` | Authoritative confirmed-plus-excluded pool; fixed items are projection only, not substitutes | Active |
| `backend/src/sitewise/project1/qg_v7_input.py::load_confirmed_context` | Owner/assessment/revision/confirmation/BCB binding | Active |
| `backend/src/sitewise/services/routing_pool_integration.py::prepare` | Whole pool, prompt, charts, O06 linkage, registration/blockers | Active |
| `backend/src/sitewise/project1/routing_design_context.py::build_confirmed_pool_context` | Exact question version, objective, option-code facts and context digest | Active |
| `backend/src/sitewise/project1/chart_question_source.py::source_from_confirmed_question` | Chart metadata from confirmed questions only | Active |

### 2.2 Prompt, schema and candidate generation

| File / function | Responsibility | Status |
| --- | --- | --- |
| `backend/src/sitewise/project1/routing_design_prompt.py::{build_prompt,is_registered,registration_state}` | Current pool prompt `AR-LT-PROMPT-4-POOL-2`, bound response schema, registration check | Active |
| `backend/src/sitewise/project1/prompts.py::PROMPTS['ROUTING_DESIGN_POOL']` | Dispatch authorization for the pool prompt | Active |
| `backend/src/sitewise/project1/routing_design_contract.py::{BoundResponseSchema,read_candidate,inspect_candidate,validate_design_candidate,evaluate_candidates}` | Structured output and candidate validation | Active |
| `backend/src/sitewise/services/routing_pool_integration.py::{execution_preview,grant_execution,execute,execution_readback}` | Exact consent, one bounded dispatch, file-backed readback | Active |
| `backend/src/sitewise/project1/routing_design_cloud.py` | Existing provider transport and evidence logging | Active |
| `backend/src/sitewise/project1/routing_design_fixtures.py` | Historical/test fixtures | Test-only |

`HISTORICAL_POOL_PROMPT_VERSION = AR-LT-PROMPT-4-POOL-1` is retained for exact historical replay. It is a legacy compatibility version, not the active prompt.

### 2.3 Candidate persistence and lifecycle

| File / function | Responsibility | Status |
| --- | --- | --- |
| `backend/migrations/proposed/20261129_02_routing_design_candidates.sql` | Three-table schema, constraints, append-only event trigger, retirement links, grants | Installed in current DB; source file still present |
| `backend/src/sitewise/project1/routing_design_store.py::{record_admitted,begin_review,adopt,reject,withdraw,supersede,mark_stale,active_rules,events_for}` | Review lifecycle and operational rules | Active |
| `backend/src/sitewise/project1/routing_design_binding.py` | Resolves exact assessment, revision, question and version for adoption | Active |
| `backend/src/sitewise/api/v1/project1_routing_design.py` | Owner-scoped HTTP review/adoption API and new whole-pool endpoints | Active |
| `backend/src/sitewise/db/routing_session.py` | Restricted `sitewise_e2e` role, actor GUC, no privileged login fallback | Active |

Current read-only counts for target revision 14: candidates 0, rules 0, events 0. Tables exist and are readable through the restricted principal.

### 2.4 Transition compilation and EGD-CS

| File / function | Responsibility | Status |
| --- | --- | --- |
| `backend/src/sitewise/project1/routing_design_engine.py::{TransitionDesign,ReadySetTransitionDesign,compile_confirmed_pool_design,bind_ready_set_policy,validate_transition_design}` | One compiled graph for legacy or EGD mode | Active |
| `routing_design_engine.py::{EvidenceRequirement,EvidenceMapping,ReadyQuestionRule,ReadySetPolicy}` | EGD-CS catalogue/policy data contract | Active |
| `routing_design_engine.py::{evidence_catalogue_digest,_validate_ready_set_policy,ready_set_dependencies,ready_set_answer_context}` | Fingerprint, integrity, dependency and context rules | Active |
| `routing_design_engine.py::_execute_ready_set` | Deterministic ready-set selection, ranking, evidence and terminal decisions | Active |
| `routing_design_engine.py::{execute_test_transitions,execute_release_transitions}` | Same interpreter behind test and release authorities | Active |
| `backend/src/sitewise/services/confirmed_routing_policy.py::{assemble,prepare_execution_policy,adopt_execution_policy,execution_contract_readiness}` | Whole-pool assembly and explicit policy adoption | Active |
| `backend/src/sitewise/api/v1/project1_routing_design.py::{confirmed_pool_policy,execution_contract,prepare_execution_policy,adopt_execution_policy}` | Owner-scoped read/adopt surface | Active |

### 2.5 Composition, release and respondent service

| File / function | Responsibility | Status |
| --- | --- | --- |
| `backend/src/sitewise/services/dynamic_cq_release.py::{build,verify,seed_route}` | Dynamic manifest binds exact design/question versions; seed rows are replaced by adopted routing | Active |
| `backend/src/sitewise/services/dynamic_cq_publication.py::{require_publishable_pool,_source,preview,publish}` | Chooses dynamic vs legacy, checks EGD adoption for synthetic release, freezes release/assignments | Active |
| `backend/src/sitewise/services/customer_questionnaire_service.py::{_release,_view,_transition_route,_ready_set_route,present,answer,submit,history}` | Respondent session, display/answer events, replay and receipt integrity | Active |
| `backend/src/sitewise/services/cq_release_builder.py` | Release/bank/assignment rows and hashes | Active |
| `backend/src/sitewise/services/cq_publication_service.py` | Legacy fixed-core publication path | Active compatibility fallback |

### 2.6 Frontend source inventory

| File | Current responsibility | Notes |
| --- | --- | --- |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart` | Question generation, review, selection, confirmation and confirmed-pool verification | No adaptive design generation control; no Stage 4 change made by this audit |
| `fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart::_verifyConfirmedPool` | Restores/validates selected questions against the authoritative pool | Active |
| `fyp_jaspr_web/lib/features/assessment/data/routing_design_api.dart` | Reads candidates, rules, designs, execution contract; posts independent confirmation and execution-policy adoption | Active API client; some adoption methods are not mounted in current Stage 5 tree |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart` | Review & Publish Questionnaire, read-only flow/publication readiness, linear respondent preview | `_designSection` and `_executionPolicyReview` controls were intentionally removed; `_loadExecutionContract` still runs but the result is not rendered |
| `adaptive_design_cards.dart`, `adaptive_routing_card.dart` | Report-style display of design origins and adopted rules | Active display components |

## 3. Persistence inventory

| Store | File / schema | Responsibility | Current target state |
| --- | --- | --- | --- |
| `project1.routing_design_candidates` | migration proposal | Model proposal, binding, validation findings, review lifecycle | 0 rows |
| `project1.routing_design_rules` | migration proposal | Adopted operational rule, fingerprint, ACTIVE/SUPERSEDED history | 0 rows |
| `project1.routing_design_events` | migration proposal | Append-only review, independent confirmation, catalogue approval and policy adoption events | 0 rows |
| EGD-CS catalogue | `routing_design_events.detail` plus release `policy_json.confirmed_pool_transitions` | No separate table by design; exact digest and approval refs are ledger-bound | none for revision 14 |
| `m2_qg_v7_questions` / candidate stores | existing M2 schema | Generated question versions and review decisions | versions exist, confirmed pool still empty |
| CQ release/campaign/session tables | existing CQ store | Frozen manifest, assignments, sessions, answers, receipts | no current adaptive release |

No new table is justified. The existing three routing tables already cover candidate provenance, adopted rules and event history; the catalogue is a policy artifact bound through the event ledger.

## 4. Historical, current, deprecated and legacy classification

| Item | Classification | Evidence / interpretation |
| --- | --- | --- |
| `backend/var/egd_24_pool_20261204/*` | Historical execution evidence | Real 24-question EGD run on different assessment/revision/test DB; proves mechanism, not current authority |
| `AR-LT-PROMPT-4-POOL-1` | Legacy compatibility | Retained for exact historical replay only |
| `LEGACY_TRAVERSAL/1` | LEGACY_COMPATIBILITY | Active fallback when no adopted EGD policy; fixed-core/no dynamic pool path still works |
| `EGD_CS_READY_SET/1` | Current advanced mode | Implemented and historically executed; requires explicit adoption for current assessment |
| Current Stage 5 preparation handlers in Dart | LEGACY_COMPATIBILITY / currently unmounted | API methods remain but preparation controls are deliberately absent from active UI |
| `project1/routing_design_fixtures.py` and unit policies | Test-only | Never scientific adoption or persisted customer evidence |
| Q01–Q13 fixed core | Current compatibility fallback | Still available for legacy publication; not substituted into a confirmed dynamic pool |

## 5. Test inventory

| Test file | Coverage | Fresh result |
| --- | --- | --- |
| `backend/tests/project1/test_ic01_pool_subset.py` | Whole-pool facts, prompts, candidate validation, compiler, independent dispositions | Included in 52 passed |
| `backend/tests/project1/test_transition_execution.py` | Deterministic transitions, terminals, replay and refusal paths | Included in 52 passed |
| `backend/tests/project1/test_egd_ready_set.py` | R1–R7 mechanics, equivalence, priority, dependencies, nonresponse, sufficiency, adoption separation | Included in 40 passed |
| `backend/tests/project1/test_adaptive_customer_service_paths.py` | Five behaviours through `CustomerQuestionnaireService._transition_route` | Included in 40 passed |
| `backend/tests/test_adaptive_journey_plan.py` | Persisted-case plan validation and trace driver guard; not the owner quantity requirement | Included in 40 passed |
| `backend/tests/project1/test_cp15_questionnaire_quantity.py` | Confirmed-pool maximum, fixed+generated count, refresh recheck, AR context bound, release bound, exact conflict report | 9 passed |
| Checkpoint logs | `CP13_CP15_REGRESSION.log` 81; `CORE_TESTS.log` 49; `ROUTING_MEASUREMENT_TESTS.log` 99; `INDEPENDENT_CORRECTIONS_TESTS.log` 173 | Historical logs, not current live acceptance |

Test coverage is source-level except where historical evidence files show real synthetic execution. Keep those categories separate.
