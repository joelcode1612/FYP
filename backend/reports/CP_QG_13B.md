# CP-QG-13B — implementation and migration approval package

Current-review note (5 December 2026): this document's revision-44 assessment and isolated results are historical. The current Kota Damansara revision-14 investigation and consent-v2 proposal changes are recorded in reports/cp_report05_20261205/CP13B_CURRENT_COMPATIBILITY_REVIEW.md. The existing migration/rollback were revised before approval to preserve v1 history and support current v2 recovery slots; neither was applied to the current database. Do not reuse historical isolated results as verification of the revised SQL.

Date: 4 December 2026 (Asia/Kuala_Lumpur).

Implementation supports canonical O01–O06 and AO01–AO07 through the governed generation path. The migration is proposed and has **not** been applied to the configured development database. No paid LLM call, questionnaire publication or fielding was performed.

## CP01 — deployed schema and migration requirements

The inspected target is `Final_Location_Analysis`, port 5432, effective role `p1_m2_runtime`. The catalogue census covers columns, inbound/outbound foreign keys, CHECK constraints, RLS enable/force flags, policies, grants and trigger function definitions for all three requested tables. Evidence: `backend/var/cp_qg_13b/deployed_schema.json`.

The deployed consent objective CHECK permits only O01–O06 and `registry_authority_id` is NOT NULL. The authorization authority CHECK permits registry objectives on the V7 consent path. Its existing `objective_decision_id` foreign key and decision guard belong to **BDJ**, so that column cannot correctly hold a Restored V3 approval. Restored V3's finding/objective CHECK additionally admits only AO01–AO03.

Review these exact SQL files before application:

- `backend/migrations/proposed/20261204_01_additional_qg_execution.sql`
- `backend/migrations/proposed/20261204_01_additional_qg_execution_rollback.sql`

The migration adds `restored_decision_id` foreign keys to the consent and authorization tables. Permanent consent retains a non-null registry authority and no Restored approval; additional consent requires its real approval, no registry authority, and a supported server intent ID. The consent JSON remains an exact binding to assessment, confirmation, revision, context, BCB hash, objective, input, prompt, model, endpoint and quantity; additional calls also bind the approval and intent. Existing permanent consent JSON remains valid without rewriting it.

AO04–AO07 approval storage is extended only for findings that actually map to that objective in the approval's confirmed BCB. This does not create findings, make an objective relevant, collect missing terms, make a backlog objective ready, or create an approval. Execution also revalidates the current catalogue, rules and justification against the current BCB. An earlier approval may be carried forward only by this existing applicability policy.

The new authority trigger validates the latest approval's owner, assessment and objective, requires APPROVED, checks consent/authorization agreement, and protects immutable bindings. Existing BDJ foreign keys, consent single-use index, owner RLS policies, grants, append-only triggers and permanent authority remain in place. No SECURITY DEFINER function or new runtime grant is introduced.

### Dependencies and deployment order

The three inspected tables and their current named constraints, confirmation snapshots, current assessments, persisted BCBs/builds, `project1_actor()`, and existing runtime grants must be present. Existing V7 authority/context guards remain dependencies. The script runs in a transaction with a five-second lock timeout and 30-second statement timeout. It performs no data backfill or approval/question updates.

Apply the reviewed SQL as the existing migration owner, then restart/reload the backend and Stage 4 build. Re-run the read-only AO03 preflight. Additional execution stays held by `objective_execution_blockers()` until the schema supports it. Permanent consent issuance/reservation is compatible with both the old and migrated schemas, verified separately.

### Rollback strategy

The rollback restores the inspected original CHECK definitions and registry NOT NULL requirement, then removes only the added columns/functions/triggers. It refuses to run once additional consents/authorizations or AO04–AO07 approval evidence exists. At that point use forward repair; never delete append-only evidence to make rollback possible. Migration, rollback and reapplication passed on an isolated clone with original ACLs and an existing permanent consent; its consent JSON remained unchanged. Neither SQL file was applied to the source database.

## CP02 — execution integration

Restored approval is re-read and revalidated in `_authority()` rather than trusted merely because an ID was carried by a caller. The real decision flows through input authority references, manifest, exact consent JSON, dedicated authorization FK, atomic attempt reservation, model request metadata, run receipt and question JSON. Registry authority is never fabricated for an additional objective, and BDJ admission/decision columns are never substituted for Restored approval.

Reservation compares owner, assessment, confirmation, revision, objective, context, BCB, prompt, consent digest and Restored decision while spending the exact consent once. The orchestrator re-resolves authority immediately before reservation/dispatch. Persistence checks the consumed authorization, objective, confirmation, revision, context, BCB, prompt, decision and intent. An existing run cannot acquire a different output under the same authorization.

The question pool and Stage 5 continue consuming the existing GeneratedQuestion representation, extended with optional `measurement_intent_id`, `measurement_role` and `restored_decision_id`. Historical JSON remains readable.

## CP03 — intent coverage matrix

Current assessment: `15ad0136-6b51-4ce7-aeb8-762f7db41119`, revision **44**; confirmation `617dbde4-dcde-46b4-b694-88efa6f0f5ed`; BCB `aca7ae52-8956-5904-9202-3bfa49d1acf0`. AO03 approval: `0df2bea0-5fa6-4fae-96b8-a1c79ae14a3a`.

AO01 has no approval in this environment and its confirmed readiness row marks it not relevant. It was tested with isolated synthetic fixtures, as authorized. No source assessment was edited to make it pass.

| Intent | Measurement | Purpose / role | Revision 44 status | Approved intent items |
|---|---|---|---|---|
| AO01-I01 | Alternative identification | Exploration / supporting classification | Held: not approved or relevant; synthetic planning passes | 0 |
| AO01-I02 | Comparative outlet choice | Validation / core switching intention | Held: not approved or relevant; synthetic planning passes | 0 |
| AO01-I03 | Switching motivators | Exploration | Held: not approved or relevant; synthetic planning passes | 0 |
| AO01-I04 | Switching barriers | Exploration | Held: not approved or relevant; synthetic planning passes | 0 |
| AO03-I01 | Perceived accessibility | Validation / core | Measurement-ready; execution awaits migration and fresh consent | 0 |
| AO03-I02 | Specific accessibility barriers | Exploration | Measurement-ready; execution awaits migration and fresh consent | 0 |
| AO03-I03 | Visit deterrence | Validation | Measurement-ready; execution awaits migration and fresh consent | 0 |
| AO03-I04 | Accessibility improvement preferences | Exploration | Measurement-ready; execution awaits migration and fresh consent | 0 |

Readiness depends on approved/applicable catalogue identity, confirmed engine readiness, and required occasion/location stimulus. Approval by itself is insufficient. The remaining additional objectives receive stable catalogue-validation intents AO02-I01 and AO04-I01–AO07-I01; their current missing business stimulus remains a blocker. They are not automatically made ready by this implementation.

Explicit purpose plans rotate through that purpose's distinct intents instead of repeatedly selecting the first one. Classification/support and exploratory roles never count as direct construct measurement. The coverage endpoint reports approved current-confirmation items separately from direct measurement counts; readiness and generation do not imply coverage.

Duplicate checking uses fixed-bank references and historical generated questions across objectives and runs, including rejected/superseded history as duplicate references. The persistence transaction serializes the final check across workers. It rejects filled server intent slots and equivalent normalized construct/population/period/response signatures, including tested paraphrases across objective identities. Wording changes or a changed prose interpretation cannot establish fresh coverage. This is conservative deterministic checking; owner semantic review remains necessary for arbitrary language equivalence and scientific quality. Requests exceeding distinct safe coverage may return a shortfall.

## CP04 — Stage 4

AO01/AO03 use the existing selection/quantity/purpose controls and are selectable only when backend eligibility and execution readiness both pass. An expandable intent list presents purpose, measurement role, readiness/blocker and approved-item count. Existing pool, review, intention and generation controls remain the governing controls; selecting an objective does not dispatch a provider.

## CP05 — verification

| Check | Result |
|---|---|
| Current authoritative assessment | Revision 44; AO03 approved; AO01 unavailable, correctly held |
| Both execution-schema blockers | Present on source pending approval; absent after migration in isolated schema |
| AO01/AO03 independent intent planning | Pass with synthetic fixtures; all four AO03 intents also planned against deployed BCB |
| Correct approval through consent and persistence | Pass for all seven additional identities in isolated database |
| Rejected, stale, wrong-owner, cross-assessment and wrong-objective authority | Refused |
| Changed model, intent, approval or input under an existing consent | Refused |
| Single-use consent | Second reservation refused |
| Actual generation orchestrator with mock provider | Pass; reservation observed consumed before mock execution; real validator and store persist AO03 |
| Source history | 11 question rows and 5 approval rows unchanged by before/after content checksums; source DML/DDL denied during preflight |
| Stage 5 | Approved synthetic questions for all seven pass the existing transition adapter; no activation/fielding |
| Permanent registry generation authority | Consent/authorization/reservation pass before migration and after migration |
| Migration/rollback/reapply | Pass on isolated deployed-schema clone; source unchanged |

Targeted backend verification: **118 passed**. This includes the new CP13B tests, Restored additional-objective tests, V7 contract tests and QG contract regression tests. Evidence: `backend/var/cp_qg_13b/targeted_backend_tests.xml`.

Broader fixed-option regression: **50 passed, 5 failed**. The same five failures reproduce using baseline `c71e53c9`'s unmodified fixed-option module: tests expect retired leading-wording, free-text and double-barrelled heuristic refusals. CP13B does not change those validator rules. Evidence: `backend/var/cp_qg_13b/baseline_fixed_options.xml`; broader combined run: 168 passed, the same five failed.

Frontend purpose/selector tests: **10 passed**. Analysis of the three changed Stage 4 Dart files reports no errors or warnings; existing style information remains. The separate historical intention test cannot run because `backend/var/phase3_phase4_integration_20261202/stage4_0f958d15_readback.json` is absent. Its fixture was not fabricated.

Read-only deployed evidence: `backend/var/cp_qg_13b/current_readback.json`. Migration rehearsal: `backend/var/cp_qg_13b/migration_rehearsal.json`. Paid calls: **0**. Source consents granted: **0**. Source migrations applied: **0**.

## Files changed for CP13B

- SQL: the proposed migration and rollback listed above.
- Backend execution: `services/qg_v7_execution.py`, `services/qg_v7_generation.py`, `services/legacy_qg_generation.py` under `backend/src/sitewise/`.
- Backend contracts/storage: `project1/qg_v7_input.py`, `project1/qg_authorization.py`, `project1/qg_attempt.py`, `project1/qg_v7.py`, `project1/qg_v7_store.py`, `project1/qg_fixed_options.py`, and new `project1/additional_measurement_intents.py` under `backend/src/sitewise/`.
- API: `backend/src/sitewise/api/v1/qg_v7_generation.py`.
- Frontend: `stage4_development_notifier.dart`, `stage4_question_development.dart`, `stage_four_question_development.dart` under the existing assessment application/data/presentation paths.
- Tests: `backend/tests/test_cp_qg_13b.py`, `backend/tests/test_cp_qg_13b_database.py`, updated `backend/tests/test_restored_additional_objectives.py`.
- Read-only/rehearsal tools: `backend/tools/cp_qg_13b_preflight.py`, `backend/tools/cp_qg_13b_readback.py`, `backend/tools/cp_qg_13b_isolated.py`.

Other concurrent workspace edits, including feature-freshness consolidation, database configuration cleanup and Step 5 CSS, are outside CP13B and were not reverted.

## Approval requested

Approve applying **only** `20261204_01_additional_qg_execution.sql` to the configured development database, followed by the read-only preflight. This does not authorize paid generation, grant execution consent, approve questions, publish a questionnaire or field it. AO03 will still require a fresh exact-manifest execution consent before any paid model request. AO01 and other additional objectives remain held unless their actual approval, applicability and stimulus requirements pass.
