# Proposed CQ schema compatibility and physical ERD

> Historical proposal/initial test snapshot. The configured local Dss now contains
> the CQ tables and `m2_assessment_links`; do not interpret the old absence/PG18
> statements below as current deployment evidence. For the Nov 18 PostgreSQL 16
> readback, marketplace/M2 boundary, completed synthetic session and remaining gaps,
> see [current relationships](../../../docs/architecture/assessment_cq/CURRENT_RELATIONSHIPS_20261118.md).

Live Dss was inspected read-only before implementation. Its 28 public tables include nine M2 tables and no CQ tables. No source instrument/items were adopted or seeded. CQ uses the dedicated existing Dss target adapter; the backend-folder default DATABASE_URL names Final_Location_Analysis and is rejected by that adapter. No driver migration, .env change, live migration or record write was performed.

The proposed migration adds 13 tables, two indexes plus constraint indexes, and append-only triggers. It was applied only to new PostgreSQL 18 clusters restored from the read-only PostgreSQL 16.14 Dss schema. Exact physical constraints and private schema dumps are in the evidence. Production-version execution remains a separate gate; PG18 tests do not establish deployment-compatible PG16 acceptance. The migration requires explicit database-target and operator-receipt settings, which are safeguards and do not grant Owner approval.

```mermaid
erDiagram
 USERS ||--o{ CQ_CAMPAIGNS : owner
 M2_ASSESSMENTS ||--o| CQ_CAMPAIGNS : unique_assessment
 CQ_BANK_VERSIONS ||--o{ CQ_QUESTION_ASSIGNMENTS : version
 CQ_MANIFEST_RELEASES ||--o{ CQ_QUESTION_ASSIGNMENTS : immutable_release
 CQ_MANIFEST_RELEASES ||--o{ CQ_CAMPAIGNS : pinned_release
 CQ_CAMPAIGNS ||--o{ CQ_PARTICIPANTS : authorized_assignment
 USERS ||--o{ CQ_PARTICIPANTS : respondent
 CQ_PARTICIPANTS ||--o| CQ_SESSIONS : unique_campaign_respondent
 CQ_CAMPAIGNS ||--o{ CQ_SESSIONS : composite_release_binding
 CQ_SESSIONS ||--o{ CQ_CONSENT_EVENTS : append
 CQ_SESSIONS ||--o{ CQ_STIMULUS_DELIVERIES : append
 CQ_SESSIONS ||--o{ CQ_ROUTING_DECISIONS : revision_snapshot
 CQ_ROUTING_DECISIONS ||--o{ CQ_PRESENTATIONS : same_session_revision
 CQ_PRESENTATIONS ||--o{ CQ_ANSWER_REVISIONS : bound_display_slot
 CQ_SESSIONS ||--o{ CQ_ANSWER_REVISIONS : immutable_history
 CQ_ANSWER_REVISIONS ||--o| CQ_EFFECTIVE_ANSWERS : current_pointer_same_session_slot
 CQ_SESSIONS ||--o| CQ_SUBMISSION_RECEIPTS : unique_session
```

Physical names are the lowercase forms above. `cq_bank_versions.version` is a global immutable catalogue key; its content hash/questions must match the release. Assignments pin bank/question/content versions. No CQ_FORM_VERSION entity exists. Campaigns have `UNIQUE(assessment_id)`. Sessions have `UNIQUE(campaign_id,respondent_user_id)`, composite campaign/release and participant FKs. Answer display/session/slot and effective event/session/slot FKs prevent cross-session pointers. Root revision CAS and row locks serialize changes. Receipts have one row per session and bind session/receipt/hash in a DB check; application and Dart recompute the canonical hash.

Effective answer rows are mutable pointers, never a second observation. Invalidated answers remain in history and stop contributing to current effective answers. Withdrawal invalidates all current pointers and records an immutable consent event; receipt/history remain retained. Submission receipts are immutable even after withdrawal. Any future downstream reader must honor session WITHDRAWN/consent state and canonical pointers, never count raw history or a retained receipt as another observation.

All CQ tables enable default-deny RLS, revoke PUBLIC privileges, and have no permissive policy. Immutable releases, catalogues, assignments, campaigns, participants, consent, delivery, routing, presentation, answer and receipt rows reject updates/deletes. Only sessions and current pointers are mutable. Private acceptance runs as an explicitly test-only privileged operator. Restricted production service-role grants/policies, separate provisioning/revocation operations, audit retention, backup/migration review and deployment acceptance remain unimplemented production gates. No startup create_all/seed is introduced.

The ERD describes intended cardinalities plus enforced keys. Slot membership and exact version/policy authorization are checked by the application against the immutable catalogue/assignments; SQL alone does not establish scientific approval. Full bootstrap/startup was disabled in tests to avoid unrelated schema creation or seed side effects.

## Adaptive-aware P02/P03 database notes (2026-12-08)

The adaptive pattern design already in the main application branch
(`merge_jed_branch_2`) is persisted through the CQ and routing tables above;
it does not add a parallel questionnaire store. Read-only comparison of
`Final_Location_Analysis:5432` with `project1_pg18_migrated_tests:5544`
showed the same table surface and column counts for the QG, routing-design, CQ
and EE-01 tables used by conditional branching and skip logic. No new table,
foreign key, index, function, RLS policy or grant is required for those patterns
in the active database.

The one schema-level difference relevant to adaptive-aware QG is the
`prompt_version` column type in `public.m2_qg_authorizations`,
`public.m2_qg_candidates`, and `public.m2_qg_consent_grants`. The active schema
uses `varchar(64)`; the verified adaptive-aware QG prompt version is 69
characters, so those columns must be widened to `text` before that prompt can
be authorized in the main application. Until the adaptive-aware QG module is
promoted into `merge_jed_branch_2`, this is a conditional migration rather than
an active runtime blocker.

Governed derived Boolean facts remain application-owned server facts. They are
not questions, answer codes, routing targets, progress items, EE-01
denominator rows or respondent-visible output. No `derived_fact` table is
introduced. Adaptive Design candidates, evidence, rules and lifecycle events
remain in `project1.routing_design_*`; EGD-CS readiness is derived from those
persisted designs plus the confirmed question pool; and publication still binds
an immutable `cq_manifest_releases` row to a `cq_campaigns` row.

The isolated reconciliation migration
`20261208_02_fyp_assessment_schema_reconciliation.sql` must never be applied to
`Final_Location_Analysis`. The active database already has the canonical `fyp`
tables and real project data; the isolated migration only repaired a
regression-era `public.*` copy inside the development cluster.
