# A/B/C conditional approval and application status

Owner conditionally approved A, B and C on 5 December 2026, including private connector password/LOGIN configuration. The fourth hash is the reviewed C rollback companion, not another forward migration:

| Scope | SHA-256 |
| --- | --- |
| A | 426c87417413f81f0bf26a274b8db3b5a3ff327591bf6ef880a5f983d66ba8f8 |
| B | 259f1bc7a1ce27b087a8a4748ae8039d92c899481ae3177f64e207281cc664f4 |
| C | 91c5a3d1b32c39a44f2802297a274f800d6984250dba06a40a2c10c3aad91093 |
| C rollback | 4b675eba94eefd6246971c7196eb7b91513aab42bf2088941ca3874e66ceea91 |

All four files were rehashed and match exactly. No reviewed SQL file was changed. See ABC_INFRASTRUCTURE_RESULT.json for the actual attempt: direct preflight failed with HOST_SOCKET_ACCESS_DENIED_10013 before authentication. No SQL applied, no private configuration changed, and no database backup created by that blocked attempt. This is execution-host access denial, not proof the database is offline.

The authorized application runner is backend/tools/cp_abc_infrastructure.py --apply, for normal owner PowerShell in the same repository. It checks database/port, missing routing objects/roles, reviewed CP13B constraints and the existing authority trigger against the reviewed rollback definition, dependencies, latest confirmed owner binding, and ignored private configuration. Unexpected partial installation or schema drift stops execution before migration. It requires a full pg_dump custom-format backup, successful pg_restore table-of-contents inspection, backup hash and private pre-change configuration copy before DDL. No new database or restore rehearsal is created. Backup TOC verification is not a proven full restore.

It applies unchanged A then B then C, supplying B's required target/operator receipt/hash settings. Each file retains its transaction boundary. It records committed scopes, configures only the approved connector privately, and verifies effective role/actor, table permissions/RLS, transaction rebinding, reused-connection reset and consent-v2 source readiness. Failure after a scope commits is recorded as partial application; do not blindly rerun or automatically roll back historical records.

Rollback readiness: A starts NOLOGIN and is enabled only after private password configuration; failed provisioning can leave it disabled rather than substitute an administrator runtime. B's empty-only, dependency-aware rollback procedure is CP11_ROUTING_MIGRATION_PROPOSAL.md; it is not authority to erase populated routing history. C's exact reviewed rollback refuses unsafe reversal after new v2/additional-objective evidence. The full pre-change database dump and configuration copy provide recovery material; no automatic destructive restore is authorized.

Pending after database checks: reload the existing unified backend on port 8090; verify health and authenticated read-only routing APIs, correct owner rejection, current confirmed binding and actual readiness. Database checks alone do not establish integrated HTTP acceptance. Do not create a new app environment or mint authentication to bypass sign-in.

The final genuine-cloud QG manifest waits for all three infrastructure scopes and integrated checks to pass. Paid execution, monetary budget, policy adoption, synthetic evidence persistence, publication and fielding remain separately unauthorized. RD-01-RD-14 remain PENDING_PREREQUISITES. Existing report and RLS controls remain preserved; deferred security acceptance is not promoted to PASS.
