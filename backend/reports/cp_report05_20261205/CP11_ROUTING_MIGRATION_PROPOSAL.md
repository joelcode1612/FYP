# CP11 routing persistence — exact proposal, not applied

Target: existing localhost:5432/Final_Location_Analysis. No new database or duplicate table design. Latest core audit confirms these three relations are absent:

| Table | Definition and responsibility |
| --- | --- |
| project1.routing_design_candidates | UUID primary key; provider/call/prompt/context provenance; nullable evaluation bindings; decision/payload/conditions/effects; fingerprints and validation findings; review/adoption principals, timestamps and receipts; lifecycle and permanently disabled publication/fielding columns. UNIQUE(call_id,candidate_id). Stores proposals, not automatic approval. |
| project1.routing_design_rules | UUID primary key; required candidate FK; assessment/revision/BCB/objective/question/version/stimulus binding; conditions/operator/effect; binding fingerprint; adoption evidence; active/stale/superseded/withdrawn state; test-only marker and self-reference to successor. Partial unique index permits only one ACTIVE rule per assessment/question. |
| project1.routing_design_events | UUID primary key; required candidate FK; from/to states, actor, receipt, JSON detail and creation time. Append-only lifecycle and evidence-catalogue/execution-policy events; UPDATE/DELETE trigger refuses history mutation. |

## Exact repository migration

`backend/migrations/proposed/20261129_02_routing_design_candidates.sql`

SHA256 (raw repository bytes):

```text
259f1bc7a1ce27b087a8a4748ae8039d92c899481ae3177f64e207281cc664f4
```

This existing SQL is the complete proposed definition. One CHECK was corrected before approval: retired candidates may retain complete adoption evidence; partial evidence and adopted rows without evidence remain forbidden. No deployed constraint was altered. Approval must identify this file/hash and the target, and must explicitly include its stated grants/policies. A changed hash requires review again. No migration runner or SQL from this document has been applied.

The file additionally creates project1 schema if absent, project1.rd_schema_migrations, project1.rd_immutable_record(), indexes, comments and the append-only trigger. It records migration version 20261129_02 with hash and receipt. These supporting objects are part of the proposal, not additional routing domain tables.

## Dependencies, foreign keys and controls

- PostgreSQL JSONB, PL/pgSQL, transactional DDL and gen_random_uuid() availability. Do not install an extension implicitly if the function is absent.
- Administrative DDL authority on the existing target and project1 schema. Migration role is administrative only, never a reader runtime substitute.
- Rules.candidate_id and events.candidate_id reference candidates.id. Rules.superseded_by references rules.id. No cascading delete is declared.
- Assessment, objective, BCB, question and version columns are service-validated bindings, **not foreign keys to M2/QG tables**. The migration alone cannot prove owner/current-revision equivalence.
- Candidate checks reject unknown states, adoptable abstentions, unresolved/invalid semantics at adoption, incomplete adoption binding and missing named review/adoption evidence. Fingerprints must be 64 lowercase hex characters.
- Rule checks constrain effects to ADMIT/WITHHOLD, enforce test-only receipt consistency, a nonempty adoption receipt and successor/state consistency. SQL validity of WITHHOLD is not proof the current compiler supports it; current confirmed-pool compiler validation is narrower.
- Events enforce status vocabulary and append-only UPDATE/DELETE behavior. SQL constraints do not independently prove scientific validity or authorization of every transition; services retain those responsibilities.
- Guard GUCs: project1.rd_migration_target must equal current_database(); a nonempty rd_migration_receipt and 64-hex rd_migration_sha256 are required. Existing ledger hash mismatch aborts. Hash syntax alone does not compute/verify the file: the applying operator must independently verify bytes before running.

## Exact permission and RLS implications

The SQL enables RLS and revokes PUBLIC table privileges on all three tables. It does **not FORCE RLS**. Owners and superusers retain normal PostgreSQL bypass behavior; this is not a new owner-isolation guarantee.

If the pre-existing role sitewise_e2e exists, the migration grants:

| Object | Grant |
| --- | --- |
| project1 schema | USAGE |
| candidates, rules | SELECT, INSERT, UPDATE |
| events | SELECT, INSERT |
| migration ledger | SELECT |

It creates rd_candidates_app, rd_rules_app and rd_events_app policies for sitewise_e2e using USING(true)/WITH CHECK(true). Per-assessment ownership is enforced by the authenticated API's restricted M2 ownership/currentness checks and binding resolver, not those policies. If sitewise_e2e is absent, the conditional grant/policy block does nothing; the migration does not create a login or silently substitute another application role. The metadata preflight must establish the deployed role and actual application-session compatibility before claiming deployment readiness.

No grant is proposed for sitewise_ee01_reader, sitewise_explanation_reader, p1_ee01_runtime or p1ai_runtime. No new runtime role is introduced. Existing RLS policies on other tables remain untouched. Deferred broad security acceptance remains deferred, not PASS; these migration-specific implications are necessary approval information.

## Existing-data impact and preflight

The SQL has no backfill or INSERT into existing assessment, questionnaire, evidence or explanation tables. Fresh routing tables start empty; it does not manufacture cloud calls, adopted rules or policy authority. It writes only its migration ledger record.

Before application: recheck database/port and latest confirmation; verify all three routing tables are still absent; inspect project1 schema, ledger/version/hash, function and any pre-existing policy/trigger names; capture prior schema ACLs and function definition if present; verify gen_random_uuid() and sitewise_e2e role/application configuration. IF NOT EXISTS is not a schema reconciliation strategy: unexpected partial objects must stop application for review. CREATE OR REPLACE FUNCTION and named DROP/CREATE POLICY/TRIGGER statements can affect pre-existing same-name objects; absence/conflict verification is required.

Capture a normal existing-database backup/checkpoint before the separately approved DDL. Apply in the file's transaction with lock_timeout=5s and a bounded operational window. Do not append ad hoc grants or apply other deferred migrations.

## Rollback

Before COMMIT: ROLLBACK restores transactional changes.

After COMMIT, if no routing records have ever been written: stop routing writers, open a transaction, take exclusive locks on the three new tables, and verify candidates/rules/events are all empty. Abort rollback if any is populated or an external dependency exists. Drop events, then rules, then candidates using RESTRICT, never CASCADE. Their indexes, policies, grants and triggers disappear with them. Remove only ledger version 20261129_02 matching the approved hash. Drop the trigger function only if it was newly introduced and has no other dependency; otherwise restore its captured prior definition. Drop the ledger table only if newly introduced and otherwise empty. Restore schema USAGE ACL only if this migration added it and no subsequent consumer relies on it. Preserve project1 schema and all unrelated objects.

If routing/evidence-policy history exists: do not drop or delete it. Disable the affected feature path and preserve history; prepare a separately reviewed forward correction. This rollback proposal grants no authority to erase historical records.

## Compatibility with both execution modes

LEGACY_TRAVERSAL/1 retains its existing interpreter and saved release shape. This migration does not rewrite releases or impose EGD policy on them.

EGD_CS_READY_SET/1 reuses these candidate/rule rows and the same event ledger. The existing service stores EGD_EXECUTION_POLICY_PREPARED, EVIDENCE_CATALOGUE_ADOPTED and EGD_EXECUTION_POLICY_ADOPTED in events.detail. Versioned JSON carries exact question versions, catalogue/manifest/design digests and routing adoption IDs; no extra EGD table is necessary. The existing reader validates these bindings and refuses stale/malformed adoption. Migration installation is neither policy adoption nor publication.

## Separate approval requested

Approve only the reviewed file/hash above on Final_Location_Analysis at port 5432, including its conditional sitewise_e2e grants/policies and supporting objects, after the stated preflight. Paid execution, routing adoption, synthetic persistence, fielding and report admission remain separate and unauthorized by a migration approval.

Status: PREPARED_FOR_OWNER_REVIEW — NOT_APPLIED.

## Verified local preflight and regression milestone

The owner-run CP12 audit verifies project1 schema, ledger and trigger function are absent; gen_random_uuid() exists; sitewise_e2e does not exist. Therefore the migration conditional application grants/policies would be skipped on this desktop. DDL installation alone must not be declared restricted-runtime readiness, and routing must not be switched to an administrative principal as a workaround. A runtime-principal/grant decision remains separate; no role is created here.

The adoption-history CHECK correction passes 12 isolated in-memory SQL constraint cases, including all three retired states, incomplete receipts and pre-adoption evidence rejection. This is not PostgreSQL migration execution evidence. Whole-pool/compiler/EGD/transition regression: 81 passed. The prior proposal hash db32c57e62ab4a42f854d7933c7869e7b318bf10cdbec65b8a029b82ae29be78 is superseded by the reviewed hash above.
