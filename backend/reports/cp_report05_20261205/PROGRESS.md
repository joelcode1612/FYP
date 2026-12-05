# CP-REPORT-05 progress — 5 December 2026

## Verified local association

The owner-run `LOCAL_AUDIT.json` confirms the configured database is `localhost:5432/Final_Location_Analysis`. This is the current local target; no historical desktop profile was imported.

| Identity | Verified value |
| --- | --- |
| Marketplace assessment | `25f6e217-4b00-476c-85ef-69ac2eb5c523` — MD-01755 |
| Stored owner | `f56fa3fa-6dde-4176-92e5-d8a460aafd01` |
| Active M2 assessment | `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a` |
| Current / confirmed revision | 14 / 14 |
| Confirmation | `233b6055-9713-4ba2-b39c-4103fe4a9776` |
| Persisted BCB | `e734416b-728f-565b-a487-4012a1303bfc` |

The active link is not revoked and its owner matches the M2 owner. No association repair is justified for this assessment. The audit verifies the stored owner, not a fresh signed-in JWT. Pelangi Avenue's earlier NO_M2_LINK belongs to another assessment.

## Reader correction and verification

The audited research runtime roles exist as restricted NOLOGIN roles. The application previously required a direct EE-01 login bearing the group-role name. The correction permits an explicitly configured existing connector to assume the fixed restricted group role inside its transaction. PostgreSQL must authorize that role switch. Both the session login and effective reader must be non-superuser and NOBYPASSRLS. Actor scope remains mandatory. No primary-database credential fallback was added.

Modified implementation: `db/research_reader_scope.py`, `services/ee01_service.py`, `api/v1/customer_questionnaire.py`, `project1/explanation_store.py`. The read-only audit now reports existing login memberships without passwords. No roles, grants, tables, records or configuration were changed.

Targeted reader-scope and released-question inventory tests: **20 passed**. Python compilation and `git diff --check` passed. Separate existing API guard tests did not yield a result during this run and are not counted as passing. These checks do not establish live database connectivity or deployed behavior.

## Remaining evidence boundary

EE01_DATABASE_URL and EE01_EXPECTED_DATABASE are empty. Explanation execution is disabled and the explanation-store URL/database/port are unconfigured. Existing connector memberships have not yet been supplied in the updated owner-run audit. The execution host still cannot make the local database connection (Windows 10013).

Next read-only command, from an ordinary PowerShell terminal at the repository root:

```powershell
.\backend\.venv\Scripts\python.exe backend\tools\cp_report05_readonly_audit.py --assessment-id 25f6e217-4b00-476c-85ef-69ac2eb5c523 --expected-owner-id f56fa3fa-6dde-4176-92e5-d8a460aafd01 --output backend\reports\cp_report05_20261205\LOGIN_MEMBERSHIP_AUDIT.json
```

Do not share passwords. Existing authorized connector credentials are required before restoring runtime readback. A missing membership or schema requirement must be presented precisely before any migration is applied.

Actual current released-question, chart, measurement and matching persisted-explanation counts remain **unknown**, not zero. No paid requests, historical evidence edits, admission changes or report redesign were performed. The successful frontend bundle is preserved; backend reload, served-bundle comparison, fresh screenshots and integrated acceptance remain unverified. Mobile questionnaire and routing acceptance remain in scope; only mobile report-layout acceptance is excluded.

## Completed membership audit
LOGIN_MEMBERSHIP_AUDIT.json confirms postgres is the only LOGIN role and has SUPERUSER/BYPASSRLS. No suitable existing connector exists. Exact proposed provisioning is documented in READER_PROVISIONING_PROPOSAL.md; it has not been applied. Runtime settings and current evidence counts remain unresolved pending separate approval and connector setup.

## Approved provisioning verified
The owner-terminal provisioning succeeded. See PROVISIONING_VERIFICATION.md and CORE_FEATURE_CHECKPOINT_REGISTER.md for current results. Both connector identities and pooled identity resets passed. Scoped release, measurement and explanation inventories are empty; populated RLS isolation and least privilege remain open because the existing assumed groups retain write ACLs. No extra grants, migrations, paid execution or evidence edits were performed.

## C03-C12 core priority update
Latest owner-run CORE_READONLY_STATE.json verifies BCB reproduction and currentness after the read-only locking correction. Actual confirmed pool: 0 questions. No prepared/adopted EGD-CS policy; the three routing persistence tables are absent. See updated core register and CORE_SYNTHETIC_DEMONSTRATION_PLAN.md. Security refinements remain DEFERRED_BY_OWNER / OUTSTANDING_SECURITY_ACCEPTANCE. No migration, extra grant, policy adoption, synthetic evidence write, paid call or UI refinement was performed.
