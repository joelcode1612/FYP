# Stage 4 Adaptive Preparation — Validator Inventory and Execution Map

Branch `merge_jed_branch_2`, HEAD `9c6c329d` + this report. Evidence gathered from the
running application on 8090, `Final_Location_Analysis@5432`, and source at the listed
files. Every classification below preserves the validator; nothing is removed or
weakened by this report.

## 1. Execution sequence (generation initiation → questionnaire readiness)

```
Owner selects objectives + quantity (1–20, clamped frontend, pydantic ge/le backend)
  └─ V1 Request shape .......... BatchGenerationRequest / ExecutionPreviewRequest
  └─ V2 Provider gate .......... tokenharbor_available() + cost-ceiling adoption gate
  └─ V3 Per-objective eligibility  evaluate_eligibility()      (G-01..G-07 checks)
  └─ V4 Cardinality gates ...... _cardinality_gate() x2        (live selection + unresolved)
  └─ V5 Schema adoption ........ _decision_authority_adopted() (ledger columns)
  └─ V6 Authority derivation ... derive_objective_authority() + resolve_authorized()
  └─ V7 Consent block .......... qg_authorization.consent_block() / v7 slot grant
  └─ V8 Single-use authorization  permissions.issue()          (exact slot match)
  └─ V9 Budget reservation ..... Budget.reserve()              (calls + tokens only)
  └─ V10 Attempt reservation ... qg_attempt.reserve()          (durable, pre-dispatch)
  └─ V11 Context revalidation .. build_input() re-run + authority match (pre-dispatch)
  └─ V12 Provider dispatch ..... TokenHarbor.complete()        (the only paid step)
  └─ V13 Structure validation .. validate_fixed_candidate()    (formats, options)
  └─ V14 Semantic validation ... verdict classification        (classify() codes)
  └─ V15 Duplicate persistence .. DB unique/partial indexes    (one live, one unresolved)
  └─ V16 Automatic recovery .... next_round()/recovery_targets() (max 2 rounds, budget-gated)
  └─ V17 Owner review .......... candidate review routes        (stale candidate refused)
  └─ V18 Pool confirmation ..... confirmed-pool build           (max 15, CP15 policy)
  └─ V19 Adaptive routing ...... routing-design candidates/events (per-disposition adoption)
  └─ V20 Derived facts ......... DERIVED: isolation in CQ service
  └─ V21 EGD-CS policy ......... derive/prepare/adopt policy    (owner acknowledgement)
  └─ V22 Stage 5 readiness ..... execution_contract_readiness()
```

## 2. Inventory

| # | Validator | Source | Caller | Phase | Failure codes | Blocks? | Recoverable | Triggers dispatch | Redundant? | Reachable | Classification |
|---|---|---|---|---|---|---|---|---|---|---|---|
| V1 | Request shape | `qg_candidate_live.py` pydantic models; `qg_v7_execution.prepare` | FastAPI | request | 422; `QG_V7_INVALID_EXECUTION_REQUEST` | blocks | yes (re-submit) | no | no | yes | ESSENTIAL |
| V2 | Provider/cost gate | `tokenharbor_available`, `provider_cost_ceiling_usd` | generate routes | pre-init | `PROVIDER_NOT_CONFIGURED`, `PROVIDER_COST_CEILING_NOT_ADOPTED` | blocks | config fix | no | no | yes | ESSENTIAL |
| V3 | Objective eligibility | `qg_v7_generation.evaluate_eligibility` | `_attempt_one_objective` | per-objective | `QG_GENERATION_CHECK_FAILED`, G-01..G-07 reasons | blocks | per validator reason | no | no | yes | ESSENTIAL |
| V4 | Cardinality (×2) | `_cardinality_gate` | `_attempt_one_objective` | pre-authz | `QG_*_CARDINALITY` codes | blocks | resolve existing candidate | no | no (two different acts: selection vs unresolved) | yes | ESSENTIAL |
| V5 | Ledger schema adoption | `_decision_authority_adopted` | `_attempt_one_objective` | pre-authz | `QG_AUTHORITY_SCHEMA_NOT_ADOPTED` | blocks | migration | no | no | yes | ESSENTIAL |
| V6 | Authority + binding | `derive_objective_authority`, `resolve_authorized`, `load_confirmed_context` | attempt; routing `_pool` | pre-authz | `QG_V7_CONFIRMATION_NOT_CURRENT`, `RD_CURRENT_REVISION_REQUIRED` | blocks | re-confirm | no | no | yes | ESSENTIAL |
| V7 | Consent | `consent_block` (legacy); v7 per-slot grant + `issue()` resolution | attempt; executor | pre-dispatch | `AI_PROCESSING_QG_CONSENT_ABSENT`, `QG_V7_CONSENT_MANIFEST_CHANGED` | blocks | grant consent | no | **partial**: v7 `issue()` auto-resolves unspent slots; the frontend re-prompts anyway (see §3) | yes | ESSENTIAL — presentation redundancy only |
| V8 | Single-use authorization | `permissions.issue` | executor | pre-dispatch | spent/borrow refusals | blocks | no (one per dispatch) | no | no | yes | ESSENTIAL |
| V9 | Budget (calls+tokens) | `qg_recovery.Budget.reserve` | executor | pre-dispatch | `QG_EXECUTION_BUDGET_EXHAUSTED` | blocks | new pass | no | no | yes | ESSENTIAL. **Monetary cost is NOT metered** — `maximum_cost: None` is truthful; USD ceiling is a config gate recorded as provenance only |
| V10 | Attempt reservation | `qg_attempt.reserve` | executor | pre-dispatch | already-spent codes | blocks | no | no | no | yes | ESSENTIAL |
| V11 | Pre-dispatch revalidation | `build_input` + authority match | `execute_one` | immediately pre-POST | `LEGACY_QG_CONTEXT_MISMATCH`, `QG_V7_ADDITIONAL_APPROVAL_NOT_CURRENT` | blocks | reload | no | no (deliberate TOCTOU guard) | yes | ESSENTIAL |
| V12 | Provider dispatch | TokenHarbor adapter | executor | dispatch | timeout/decode unknown-outcome codes | blocks round; reconciliation flow | yes (acknowledgement path) | **yes (paid)** | no | yes | ESSENTIAL |
| V13 | Structure validation | `validate_fixed_candidate` | executor | post-response | format/option codes | blocks persistence | no (abstain/refuse) | no | no | yes | ESSENTIAL |
| V14 | Semantic classification | `qg_recovery.classify` | executor | post-response | category/reason codes | verdict-level | automatic recovery if RECOVERABLE | recovery rounds only | no | yes | ESSENTIAL |
| V15 | Duplicate persistence | DB triggers/indexes (`m2_qg_active_question_one_live`, partial unique) | PostgreSQL | persistence | constraint violations | blocks | resolve existing | no | complements V4 (different acts) | yes | ESSENTIAL |
| V16 | Automatic recovery | `next_round`, `recovery_targets` | executor loop | post-round | `NO_RECOVERABLE_FAILURE`, `NO_MEASUREMENT_CAPACITY`, `RECOVERY_PLAN_REFUSED` | stops campaign honestly | yes | only within granted slots | no | yes | ESSENTIAL |
| V17 | Owner review | candidate review routes | owner action | review | stale-candidate refusals | blocks decision | reload | no | no | yes | ESSENTIAL |
| V18 | Pool confirmation | `confirmed_question_pool.build`, CP15 quantity policy | confirmation; readiness | confirm | `confirmed-pool-maximum/15` refusals | blocks | reduce selection | no | no | yes | ESSENTIAL |
| V19 | Routing adoption | `routing_design_*` routes, `confirm_independent`, `validate_design_candidate` | routing panel | routing | `RD_*` codes | blocks | per-disposition acts | no | no | yes | ESSENTIAL |
| V20 | Derived facts | `DERIVED:` isolation in `customer_questionnaire_service` | CQ adapter | routing input | derived-node refusals | blocks | n/a (server-derived) | no | no | yes | ESSENTIAL |
| V21 | EGD-CS policy | `derive/prepare/adopt_execution_policy`, `_adopted_execution_policy` | routing panel | policy | `AR_EGD_*` codes | blocks | re-derive + re-adopt | no | no | yes | ESSENTIAL (binding check is the anti-downgrade guard) |
| V22 | Stage 5 readiness | `execution_contract_readiness`, `assemble` | workspace + routing | stage 5 | `AR_EGD_ADOPTED_POLICY_BINDING_INVALID`, blockers list | blocks | re-adoption | no | no | yes | ESSENTIAL |

## 3. Repeated-consent root cause and bounded-recovery determination (CP08 / item 5)

**Why manual retry re-prompts.** The v7 consent contract is *one consent row per
dispatch slot* (`qg_v7_execution.grant`), each bound to an exact call descriptor and
to the manifest digest it was granted under. `prepare()` recomputes the manifest for
whatever scope is requested, so a retry subset produces a different
`manifest_sha256` — the original grant cannot authorize the new manifest, and the
frontend's `retryShortfall` unconditionally routes preview → consent UI → a fresh
`grant()` of new slots. **The re-prompt is frontend-driven presentation, not a
backend requirement.**

**Can unused slots be resumed safely? Yes — the backend already does it.**
`permissions.issue()` resolves "a previously granted, exact input/prompt/model
permission" (`QG_V7 execution-consent` row with `consumed_at IS NULL AND revoked_at
IS NULL AND expires_at > now()`) whenever the client does not name a consent id, and
the executor's recovery dispatches rely on exactly this resolution
(`legacy_qg_generation.prepare_round`: "A recovery dispatch resolves its own
pre-granted slot and can never borrow that id"). Slots are single-use, owner-bound,
call-exact, expire after one hour, and cannot borrow V6 proposal grants.

**Minimum correction (proposed, requires owner approval before implementation).**
Expose, in `execution_preview`, whether each planned call is already covered by an
unspent slot (e.g. `covered_by_existing_consent: N`), and let `retryShortfall` skip
the consent UI and dispatch directly when coverage is complete. This adds a read-only
field; it creates no consent, spends only pre-granted slots, and never widens scope.
Without it, the current behaviour is safe but redundant: the owner re-acknowledges a
disclosure whose slots already exist, and the duplicate grant simply leaves the old
slots to expire unspent.

## 4. Recovery plan consumption (item 6)

The automatic recovery plan is **executed, not merely returned**: `legacy_qg_generation.generate`
runs a bounded `while` loop — `next_round()` gate, `recovery_targets()` scope,
`prepare_requests()` re-plan with per-objective validator feedback, `prepare_round()`
slot resolution, real dispatch, `classify()` verdicts — for at most
`MAX_RECOVERY_ROUNDS` (2) rounds, each stopped honestly (`stopped_because`) when
budget, progress or binding checks fail. Recovery dispatches consume pre-granted
slots and cannot borrow the round-0 explicit consent id.

## 5. Multiple batches preserve candidates (item 8)

`superseded_by_question_id` is written **only** by explicit manual question-revision
lineage (`m2_qg_live_question_revisions`, `live_question_revision.annotate`). A new
generation run inserts new rows into `m2_qg_v7_questions` and never updates or
deletes prior rows; confirmed selections and `confirmed_revision` are untouched by
pending candidates. Duplicate prevention stays with V4 + V15. Multi-batch
preservation therefore holds by construction (verified in source; frontend
visibility now matches — CP01).

## 6. Validator redundancy findings

None removed. Two presentation-level redundancies identified for owner review:
1. The consent re-prompt described in §3 (frontend-driven; backend already supports slot resumption).
2. `QG_REFERENCE_PERIOD_REQUIRED`-class structural checks appear in both `validate_fixed_candidate`
   and the semantic classifier; they guard different stages (structure vs verdict) and are
   **not** duplicates — retained.
