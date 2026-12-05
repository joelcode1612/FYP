# Provisioning verification — 5 December 2026

Verified the owner-terminal result in PROVISIONING_RESULT.json. Only the two approved connector logins and their specified existing-group memberships were created. No table, RLS policy, historical evidence or assessment record was changed. No provider request or production fielding occurred.

| Login | Assumed runtime role | Superuser / bypass RLS | Createdb / createrole / replication / inherit |
| --- | --- | --- | --- |
| sitewise_ee01_reader | p1_ee01_runtime | false / false | all false |
| sitewise_explanation_reader | p1ai_runtime | false / false | all false |

Both connect to localhost:5432/Final_Location_Analysis, authenticate under their own login and use explicit transaction-local role assumption. Each has only its approved transitive membership. Existing code factories accept these connector usernames; live reader operations successfully establish their effective roles. Commit and rollback return the pooled connection to its login identity and clear the local actor. The commit check verifies reuse of the same physical connection.

Generated credentials are present only in ignored local configuration. A check against the sanitized result found neither password in it. Connection options default transactions to read-only; execution remains disabled (EE01_EXPLANATION_ENABLED=false). Existing backend processes have not been restarted, so active-service configuration adoption is not verified.

## Permission limitation — least privilege is not fully satisfied

The new logins have no direct table write privileges through their ordinary NOINHERIT identity. After SET ROLE, existing group ACLs expose write privileges on **21 tables for p1_ee01_runtime** and **15 tables for p1ai_runtime**. In particular p1ai_runtime can INSERT explanation results, validations, execution ledger and other AI workflow records, and UPDATE m2_objective_autogeneration. The group is not a read-only principal. Existing executable security-definer functions also require review (14 visible to the EE-01 group, 7 to the explanation group; schema USAGE still governs accessibility).

Read-only transaction defaults prevent ordinary accidental writes in these configured connections but are not an ACL guarantee against a caller deliberately changing transaction mode. No existing privilege was revoked or additional privilege granted to hide this limitation. Therefore the strict no-unnecessary-privileges condition remains **open**, despite successful provisioning and non-superuser checks. Narrowing groups or introducing dedicated read-only privilege groups would need separately reviewed authorization and is not applied here.

## Actual target readback

Latest binding was re-read: marketplace assessment 25f6e217-4b00-476c-85ef-69ac2eb5c523, M2 assessment 5d961aa4-a1af-4425-b21e-7c7b7cbdf60a, current and confirmed revision **14**. Active association and persisted BCB remain intact.

| Evidence under current restricted owner scope | Observed count |
| --- | --- |
| Campaign/release pairs | 0 |
| Questions in visible released manifests | 0 visible; no manifest retrieved |
| Historical EE-01 snapshots | 0 |
| Historical persisted explanation results | 0 |
| Distributions actually read and verified | 0 |
| Matching validated explanation service results verified | 0 |

These are visible scoped results, not a privileged physical inventory or proof of missing historical data. No-actor and wrong-owner queries returned zero for both evidence tables, but the owner query also returned zero. The positive control is absent, so populated owner isolation remains **unproved**. Actual Q/S/A/V, exposure states, chart eligibility and exact explanation-context matching could not be checked. No chart count is inferred from historical handoff data.

Next priority is core routing readiness and evidence sufficiency, using cp_core_readonly_state.py to read the actual confirmed pool, adopted execution contract and policy metadata. It does not adopt a design, generate evidence or modify grants. The updated core checkpoint register records 148 passing code-level tests and separates those from live release acceptance.
