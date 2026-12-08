# Database compatibility verification — read-only

Target: `Final_Location_Analysis` on `localhost:5432`
Mode: read-only catalog and count queries only. No schema, row, role, grant, release or snapshot was modified.

## Verified identity

 PostgreSQL reported:

- `current_database()` = `Final_Location_Analysis`
- `inet_server_port()` = `5432`
- `current_user` used for this check = `postgres`

This is the authoritative application database named in the owner direction. No isolated cluster and no `pgdata` fallback was used.

## Current prompt-version schema

| Schema | Table | Column | Type | Maximum length |
|---|---|---|---|---:|
| public | m2_qg_authorizations | prompt_version | character varying | 64 |
| public | m2_qg_candidates | prompt_version | character varying | 64 |
| public | m2_qg_consent_grants | prompt_version | character varying | 64 |

The three values above are the only `varchar(64)` prompt-version columns written by the adaptive QG consent/authorization/candidate path.

Other `prompt_version` columns already use `text` and need no change:

- `project1.routing_design_candidates`
- `project1_ai.attempts`
- `project1_ai.bdj_results`
- `project1_ai.explanation_results`
- `project1_ai.finding_provenance`
- `project1_ai.qg_dispatch_outcomes`
- `project1_ai.qg_explanation_audit`
- `public.m2_qg_v7_execution_consents`
- `public.m2_qg_v7_runs`

`public.m2_bdj_objective_proposals.prompt_version` is also `varchar(64)`, but the adaptive QG/AR path does not write the adaptive prompt version to that BDJ table. No change is proposed for it.

## Stored-data safety check

| Table | Rows | Current maximum `length(prompt_version)` | Rows over 64 |
|---|---:|---:|---:|
| public.m2_qg_authorizations | 371 | 64 | 0 |
| public.m2_qg_candidates | 19 | 26 | 0 |
| public.m2_qg_consent_grants | 47 | 26 | 0 |

Widening the three columns is therefore non-destructive for current data.

## Prompt fingerprints that require the change

| Prompt | Version | Length | Fits varchar(64) |
|---|---|---:|---|
| adaptive-aware QG | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2` | 69 | No |
| strict full-pool AR | `AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-1` | 54 | Yes |
| current active QG | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1` | 64 | Yes |
| current active AR | `AR-LT-PROMPT-4-POOL-2` | 21 | Yes |

## Required migration

Prepared but not applied:

- `backend/migrations/sql/20261208_01_adaptive_prompt_version_length.sql`
- `backend/migrations/sql/20261208_01_adaptive_prompt_version_length_rollback.sql`

Exact change:

```sql
ALTER TABLE public.m2_qg_authorizations ALTER COLUMN prompt_version TYPE text;
ALTER TABLE public.m2_qg_candidates   ALTER COLUMN prompt_version TYPE text;
ALTER TABLE public.m2_qg_consent_grants ALTER COLUMN prompt_version TYPE text;
```

No new table, no new adaptive column, no row rewrite, no grant change and no data deletion is required for P02 conditional branching or P03 skip logic. The adaptive state is carried in the existing questionnaire/routing artifacts and JSON-backed context.

The isolated `20261208_02_fyp_assessment_schema_reconciliation.sql` is explicitly excluded. The authoritative database already has `fyp.assessment` and `fyp.favorite_property`; it is also a historical isolated-cluster repair that copies rows and must never be applied to the maintained database.

## Current decision

The schema is compatible after the single type-widening migration above. No database change has been applied in this phase. Applying it still requires owner authorization and a verified backup of `Final_Location_Analysis`.
