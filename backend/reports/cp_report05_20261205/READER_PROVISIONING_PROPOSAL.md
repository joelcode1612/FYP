# Restricted reader provisioning — proposed, not applied

The completed LOGIN_MEMBERSHIP_AUDIT.json verifies that `localhost:5432/Final_Location_Analysis` has only one LOGIN role: `postgres`, with SUPERUSER and BYPASSRLS. The existing `p1_ee01_runtime` and `p1ai_runtime` groups are restricted NOLOGIN roles. There is no existing nonprivileged connector to configure. The selected Kota Damansara assessment retains its valid active link and confirmed revision-14 BCB.

## Exact proposed administrative change

First verify current_database() is Final_Location_Analysis and inet_server_port() is 5432. Stop on mismatch or if either proposed connector name already exists; inspect rather than overwrite it.

```sql
BEGIN;
CREATE ROLE sitewise_ee01_reader NOLOGIN NOSUPERUSER NOCREATEDB
    NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE sitewise_explanation_reader NOLOGIN NOSUPERUSER NOCREATEDB
    NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT p1_ee01_runtime TO sitewise_ee01_reader;
GRANT p1ai_runtime TO sitewise_explanation_reader;
COMMIT;
```

Assign distinct strong passwords privately with interactive psql commands; never send them in chat or commit them:

```text
\password sitewise_ee01_reader
\password sitewise_explanation_reader
```

Then enable authentication:

```sql
ALTER ROLE sitewise_ee01_reader LOGIN;
ALTER ROLE sitewise_explanation_reader LOGIN;
```

No table, schema, evidence, RLS policy or historical association change is proposed. No existing group becomes LOGIN. NOINHERIT requires explicit role assumption. Existing group privileges are reused; any additional object grant requires a separately demonstrated and reviewed failure.

## Configuration and acceptance

After approval, configure existing backend reader DSNs with these connectors on the same target. Set EE01_EXPECTED_DATABASE and EXPLANATION_STORE_EXPECTED_DATABASE to Final_Location_Analysis and EXPLANATION_STORE_EXPECTED_PORT to 5432. Store URL-encoded passwords only in local secret configuration. No postgres fallback.

Keep EE01_EXPLANATION_ENABLED false until its readback and execution paths are checked to ensure acceptance cannot dispatch paid requests. No LLM execution is authorized.

Verify actual authenticated and effective role identities, lack of SUPERUSER/BYPASSRLS, owner-scoped evidence visibility and wrong-owner isolation. Retrieve actual questionnaire releases, measurements and matching persisted explanations. Counts remain unknown until readback succeeds. Reload the existing backend only after configuration is ready, then verify served-bundle identity and integrated report behavior. Windows 10013 in the execution host may still require owner-run verification.

Rollback: disable the two new logins and remove their local configuration. Inspect dependencies before dropping connectors; do not use DROP OWNED or CASCADE. Existing roles and historical evidence need no rollback changes.

Status: awaiting separate approval. No roles, memberships, configuration or database records changed.
