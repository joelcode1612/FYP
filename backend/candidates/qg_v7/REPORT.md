# QG V7 draft 02 — implementation checkpoint, 1 December 2026

**Candidate source implemented and tested. Actual V7 generation, production persistence,
live model acceptance and application cutover are NOT complete.** No activation is
implied by registration or by passing synthetic tests.

## Actual environment and upstream coordination

Authoritative checkout: `C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP`.
Branch observed: `merge_main_jed`. Substantial prior uncommitted work was already
present, including Stage 3, Stage 4, AR and API edits. One sequential agent performed
this work; no subagents, shared-service restart, commit, merge or push.

Port 8093 was listening; `GET http://127.0.0.1:8093/` returned HTTP 200 (8,289
characters). This proves landing-page availability only, not authenticated Stage 4
or delivery of the new code. No application screenshot or authenticated V7 readback
was captured. No frontend rebuild/release was performed against the shared service.

`runtime_census.json` was collected in an explicit READ ONLY transaction, rolled
back. It confirms PostgreSQL 18.6, port 5544, database
`project1_pg18_migrated_tests`. The configured account saw one authorized M2
instrument: `M2V2-20261122-1`, code M2V2. No CQ banks/releases were visible to this
account. Visibility is scoped to its privileges/RLS; this is not proof that no other
principal has records. No shared database data, schema or grants were changed.

The exact supplied `SiteWise_Adaptive_Assessment_V3_Restored(2).html` was recovered
from the referenced chat attachment. SHA-256:
`06c074e10dc63ebceb2fe33a9920bc97eccde1a20f49a57a488f3b2f342a4a81`.
It matches `../restored_v3/SOURCE_MAP.json`. The existing reference engine contains
the extracted fixed/rules/diag/buildBCB/findings/evaluate/justification definitions.
Its `IMPLEMENTATION_CHECKPOINT.md` explicitly records that the exact Restored V3
instrument, production BCB adapter and immutable justification-decision contract
have not been integrated. Its BCB schema remains `SITEWISE-BCB-DEMO-1`; the V7 offer
extractor refuses that schema. No prototype property dataset was copied into V7.

Current `services/stage3_completion.py` still binds M2V2 research-intention answers
and legacy O1–O6. The existing Stage 3 evidence projection is not evidence of an
adopted Restored V3 confirmation/decision API. V7 therefore does not reinterpret
legacy proposal approval as restored objective authorization or rewrite Stage 1–3.

## Implemented source and concrete contract

Paths below are relative to the repository root:

| Path | Change |
|---|---|
| `backend/src/sitewise/project1/qg_v7.py` | Strict typed input/output, bindings, exact-offer extraction, governance eligibility, whole-bank/per-question separation, deterministic validator and offline CandidateService |
| `backend/src/sitewise/project1/qg_prompt_v7.py` | Role, input authority, Tasks A/B/C, measurement/options/applicability/obligations, governance, abstention and JSON-only format |
| `backend/src/sitewise/project1/prompts.py` | Additive `QG_V7_DRAFT_02_CANDIDATE` registration; no selectable/default key change |
| `backend/src/sitewise/project1/qg_v7_transition_adapter.py` | Approved-key/server-ID/codebook/obligation/applicability compatibility against existing TransitionDesign validator; no graph construction or AR edits |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/qg_v7_review_panel.dart` | Candidate receipt rendering grouped by objective; fixed assessments view-only; rationale/options/obligations/unresolved needs; no fake progress or local approvals |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_review.dart` | Mount honest V7 integration-hold panel in existing Stage 4; preserve existing legacy review actions |
| `backend/candidates/qg_v7/receipt_store.py` | Isolated SQLite rehearsal for append-only receipts, digest/binding readback and immutable approve/reject decisions; not a production repository |

`input.schema.json` and `output.schema.json` are the concrete typed schemas.
`synthetic.input.json`, `synthetic.output.json`, `synthetic.receipt.json` are complete
executable synthetic examples, **not LLM results**. The example has two complementary
questions under one objective, without forcing a minimum total count.
`QG_V7_DRAFT_02.txt` is the exact registered role/instruction text;
`prompt.manifest.json` records its fingerprint and export-process selector.

Input includes assessment/confirmation/revision/BCB/bank/instrument bindings,
confirmed facts with exact permitted source refs, five distinct exact-offer facts,
versioned named objectives and constructs, relevance/readiness/authorization/
applicability flags, justification decisions and BP findings, immutable question
stems/options/codes/bounds/applicability/measurement requirements, and explicit policy.
This is a server-internal DTO, not a client-supplied authorization API. The caller
must verify ownership, persisted BCB fingerprint and confirmation before building it.
Those production checks are not replaced by trusting fields from a browser.

Output has exactly `contract_version`, `question_evaluations`, `objective_coverage`,
`measurement_gaps`, `generated_questions`, `unresolved_requirements`. Generated items
carry temporary keys, distinct purpose, rationale, response format/options, selection
bounds, measurement population/reference period/denominator/interpretation,
non-substantive codes, prerequisites, obligation, limitations and source refs.
Persistent identities, approval and navigation/termination fields are forbidden.

Stage 3 justification approval may be provisional without coverage. V7 evaluates
all fixed questions and coverage of eligible objectives; generation additionally
requires readiness, authorized/revalidated relevance and PARTIAL/ABSENT coverage.
ADEQUATE retains existing; UNCERTAIN requires an unresolved hold. Additional
objectives require a decision reference; backlog AO04–07 additionally needs separate
authorization. No rejection/hold/backlog inference becomes generation permission.
No approval history is deleted or changed by the candidate service.

Structural checks cover schema, every-existing-question evaluation, exact objective
scope, source-ref membership, bank hash, bindings, requirement partitions, duplicate
stems/purposes, numeric grounding, exact offer terms, codebook/denominator integrity,
selection bounds, prerequisite references/order, policy obligations, caps and explicit
stimulus abstention. Numeric grounding is token based; source membership does not
prove semantic support. Human review must assess nonnumeric facts, coverage claims,
construct quality, applicability, bias and semantic duplication. Prompt injection
testing verifies source/instruction separation and schema refusal, not real-model
resistance. Required AR resolution/termination policies are supplied by AR authority.

## Real fixed bank and historical controls

`fixed_catalogue_evidence.json` preserves the exact local Q01–Q13 preview stems,
codes, gate dependencies, source originals and measurement/approval dispositions.
It is copied for evidence without modification. Its authority is explicitly
`PREVIEW_ONLY_NON_AUTHORITATIVE`, `not_a_qg_bank=true`; every item is NOT_APPROVED.
It lacks a complete approved response-label/applicability/measurement authority
envelope. No active instrument/version can honestly be inferred from this preview.
The requested synthetic-BCB test against a real authorized fixed bank is therefore
BLOCKED, rather than passing a fabricated bank as real. The actual candidate schema
tests use an explicitly SYNTHETIC instrument and question.

Default prompt key remains `QG_FIXED_OPTION_V6_2_2`. Historical selectable keys remain
V4, V5, V6.2.2 and V6.2.3_PROD. V7 is deliberately not selectable. The export process
resolved the default; the already-running backend's effective environment/key was
not independently observed. No production prompt cutover occurred.

`qg_iteration.MAX_ATTEMPTS=3` is the per-operation retry default.
`qg_authorization.MAX_ATTEMPTS_PER_OBJECTIVE=5` is the historical additional-objective
authorization ceiling. `qg_dispatch_outcome.py` describes nine historically spent
attempts, not nine questions or a new ceiling. These were not changed. The actual
database still has `m2_qg_candidates_one_unresolved_additional`, limiting unresolved
additional candidates per objective/current confirmation/revision. Historical active
selection also has its own policy. A multi-question V7 batch cannot be written to
those legacy rows without an adopted new version/storage/selection contract.
Candidate caps are explicit input policy; sample caps are synthetic, not new adopted
production limits. The 10–20 total preference is not a minimum. Respondent exposure
is separate; the adapter uses a conservative whole-pool upper bound and holds a pool
above that limit for routing review.

Existing authenticated API surfaces remain unchanged, including candidate generation,
batch generation, eligibility, list/detail, review, expected-answer and selection
in `api/v1/qg_candidate*.py`. They still implement historical contracts. No V7 route
is falsely exposed without the Restored V3 ownership/persistence composition. Existing
Jaspr local State and API readback remain in use; no parallel Riverpod store was added.
The V7 panel has no server receipt wired yet; approve/reject and expected-option edits
for V7 are consequently not exposed. Its held banner is a source change, not evidence
of a released working V7 UI. No second right status rail was added.

## Verification evidence

All Python test commands set `PYTHONPATH=src` and excluded the parent shared-database
conftest with `--confcutdir`, so they did not provision or seed a shared database.

| Check | Result |
|---|---|
| `pytest candidates/qg_v7/test_qg_v7.py --confcutdir=candidates/qg_v7 -q` | 33 passed |
| Selected legacy `test_qg_prompt_registration.py`, `test_qg_contract_v2.py`, `test_qg_fixed_options.py` with `--confcutdir=tests/project1` | 109 passed |
| Current `test_transition_execution.py --confcutdir=tests/project1 -q` | 35 passed |
| `dart analyze` both touched Stage 4 components | No issues |
| Tracked touched-file whitespace check | Passed |
| Landing-page HTTP check | 200; no authenticated flow tested |
| Isolated persistence/reopen/readback | Passed within candidate test suite; no shared persistence claim |

Total: 177 passing Python tests across these three scoped runs. This is not a full
repository suite, real provider evaluation, real fixed-bank acceptance, native build
or authenticated application acceptance. The initial adapter test fixture used an
invalid terminal kind; it was corrected to NORMAL_COMPLETE, without changing AR.

## CP01–12 reconciliation

| CP | State and remaining work |
|---|---|
| 01 Inspection | Source/branch/ports/database/reference inspected; live prompt key and active fixed bank unresolved |
| 02 Responsibilities | Candidate boundary implemented: deterministic Restored findings/authorization upstream, QG coverage/drafts, server IDs/review, AR graph authority |
| 03 Input | Typed candidate schema/export complete; production Restored BCB/decision/fixed-bank adapter blocked |
| 04 Output | Typed candidate schema/export complete; no production adoption |
| 05 Reuse | Adequate reuse and immutable fixed assessment checks implemented; actual bank/model evidence pending |
| 06 Versioned prompt | V7 draft 02 registered, fingerprinted; deliberately not active/selectable |
| 07 Validator/fixture/evaluation | 33 offline candidate tests, examples and independent model plan; real-bank fixture blocked |
| 08 Stage 4 UI | Held-state mount and candidate renderer implemented; V7 API-backed decisions/options/receipt reload not integrated or runtime verified |
| 09 Persistence | Isolated SQLite rehearsal passes; shared V7 batch/decision storage contract and migration not adopted/applied |
| 10 Integration | Legacy regressions pass; Restored V3 upstream binding and authenticated V7 end-to-end integration blocked |
| 11 Real model acceptance | Not run; explicit provider/cost approval and independent semantic evaluation required |
| 12 AR adapter | Existing TransitionDesign validator adapter and current 35 routing tests pass; no AR activation or respondent round trip |

## Remaining concrete decisions and rollback

1. Finish/adopt the separately coordinated Restored V3 instrument, confirmed BCB and
   persisted BP justification/decision projection; supply actual approved fixed-bank
   configuration with full labels/codes/applicability and measurement mappings. Do
   not approve V7 by renaming legacy O1–O6 or loading the DEMO packet.
2. Review a new versioned multi-question batch storage/selection contract compatible
   with the current legacy uniqueness index. No proposed shared migration was
   executed. A precise migration/grant/write rehearsal must be prepared before
   asking for specific shared-database approval.
3. Approve a concrete provider/model/case-count/token/currency/retry budget after
   the input bindings are available, then execute `MODEL_EVALUATION_PLAN.md` and
   independent semantic review. Approval has not been presumed.
4. Only after those checks, review actual API/frontend release and approve prompt
   activation and any necessary shared service restart. These operations are not
   covered by implementation authorization alone.

Rollback currently needs no database or service action: V7 is not selected or
dispatched. To withdraw the source candidate, remove only the V7 registration/import,
the two V7 Stage 4 mount additions/import and newly added candidate files after
review. Do not reset the shared dirty files or remove prior Stage 1–3/AR work.
Historical prompts, contracts, attempts, candidate records and approvals remain intact.

---

## Integration update — 2026-12-01 (supersedes CP01–12 above)

Production binding now exists. `src/sitewise/project1/qg_v7_input.py` builds the
typed envelope from the real records; it is imported by `tools/qg_v7_build_input.py`
and `tools/qg_v7_live_evaluation.py`, and by nothing on an HTTP route.

| CP | Status | Evidence / remaining |
|----|--------|----------------------|
| 01 Inspection | RESOLVED | DB `project1_pg18_migrated_tests` @5544 (PG 18.6); app `:8093` is the static explore site, **no Stage 4 instance running** |
| 02 Responsibilities | RESOLVED | Builder is server-internal; no browser payload accepted |
| 03 Input | RESOLVED for permanent objectives | BCB `business-context-package/1.2` bound; AO identity not persisted |
| 04 Output | RESOLVED | Typed output unchanged |
| 05 Reuse | RESOLVED | Real bank M2V2 (19 items) bound; charges term absent from BCB |
| 06 Versioned prompt | UNCHANGED | Registered, still not selectable; production key V6.2.2 |
| 07 Validator/evaluation | 48 offline tests | 33 candidate + 15 integration |
| 08 Stage 4 UI | NOT INTEGRATED | Panel exists; no route; no running app |
| 09 Persistence | PROPOSED | `migrations/deferred/20261201_01_qg_v7_multi_question.sql`, rehearsed, **not applied** |
| 10 Integration | PARTIAL | Upstream bound; end-to-end blocked on C04/C05 |
| 11 Real model acceptance | NOT RUN | Preflight only: tokenharbor / deepseek-v4.1-flash-1017 |
| 12 AR adapter | RESOLVED (contract) | Two-question single-objective pool validated against TransitionDesign |

Contract change (additive): `QuestionBody.open_ended` allows the real composite
items to be carried as existing questions; `GeneratedQuestion` refuses it, and
`bank_digest()` keeps a fingerprint taken before the field existed verifiable.

### Integration update 2 — 2026-12-01 (C04 applied, C05 attempted, C06 data layer)

- **C04 applied** (owner-approved): `m2_qg_v7_runs` + `m2_qg_v7_questions`, two
  guards, owner RLS (enabled + forced), 7 grants. 8/8 post-conditions PASS.
  Backup `database_backups/20261201T065014Z` sha `79ad3cb8…`. Legacy index and
  its 19 candidate rows untouched.
- **C05 attempted once and FAILED**: tokenharbor / `deepseek-v4.1-flash-1017`,
  HTTP 200, identity verified, `finish_reason=length`, 12 000 completion tokens
  for 994 characters of JSON → `PROVIDER_INCOMPLETE_RESPONSE`. No model output
  exists to evaluate. A remedy (raise the ceiling / other model / smaller
  contract) needs an owner decision.
- **C06 data layer PROVEN**: 2 questions for O01 persisted, 1 APPROVED and 1
  REJECTED, second decision refused, RLS other-owner 0 / owner 2. The APPROVED
  pool was transformed into a real `TransitionDesign` and validated (C07).
- **Still open**: Stage 4 HTTP route + authenticated readback (no app running),
  and the LLM quality gate.
