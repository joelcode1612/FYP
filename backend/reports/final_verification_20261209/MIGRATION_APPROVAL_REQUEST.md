# Consolidated Database Migration Approval Request

**Status:** `PREPARED — NOT APPLIED`
**Classification:** `DATABASE_RETIREMENT_DEFERRED_PENDING_OWNER_REVIEW`
**Date:** 2026-12-09
**Target:** `Final_Location_Analysis` on `localhost:5432`, PostgreSQL 18.4
**Script:** `backend/migrations/sql/20261208_01_adaptive_prompt_version_length.sql`
**Rollback:** `backend/migrations/sql/20261208_01_adaptive_prompt_version_length_rollback.sql`

> **This migration has not been applied and will not be applied without explicit owner approval.**
> Nothing in this document modifies the database.

---

## 1. Why the migration exists

The adaptive-aware QG prompt carries the governed version string:

```
QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2
```

That value is **69 characters**. Three maintained columns store it as `varchar(64)`, so a genuine adaptive QG or adaptive-routing dispatch fails **before** the provider call. The feature is therefore implemented and regression-tested but cannot execute live against this schema.

The migration is a **pure type widening**: `varchar(64)` → `text`. It adds no table, drops no column, deletes no row, and rewrites no questionnaire, respondent session, snapshot or report content.

## 2. Exact change

```sql
BEGIN;
ALTER TABLE public.m2_qg_authorizations  ALTER COLUMN prompt_version TYPE text;
ALTER TABLE public.m2_qg_candidates      ALTER COLUMN prompt_version TYPE text;
ALTER TABLE public.m2_qg_consent_grants  ALTER COLUMN prompt_version TYPE text;
COMMIT;
```

Three statements. No `USING` clause is required: widening from `varchar(n)` to `text` is a binary-coercible change in PostgreSQL and does not rewrite the table.

## 3. Prerequisite state (verified read-only on 2026-12-09, reused)

| Table | Column | Current type | Rows | Values > 64 chars |
|---|---|---|---:|---:|
| `m2_qg_authorizations` | `prompt_version` | `varchar(64)` | 371 | 0 |
| `m2_qg_candidates` | `prompt_version` | `varchar(64)` | 19 | 0 |
| `m2_qg_consent_grants` | `prompt_version` | `varchar(64)` | 47 | 0 |

Zero over-length values means the widening cannot fail on data, and the rollback cannot be forced to truncate.

**Re-confirm immediately before applying** (§6, Q1). The counts above are from the 2026-12-09 verification and must not be assumed current.

## 4. Pre-flight checks (all read-only)

| # | Check | Command | Pass condition |
|---|---|---|---|
| P1 | Server version | `SHOW server_version;` | `18.x` |
| P2 | Target database | `SELECT current_database();` | `Final_Location_Analysis` |
| P3 | Columns still `varchar(64)` | `information_schema.columns` query (§6 Q2) | three rows, `character varying`, length 64 |
| P4 | No over-length values | §6 Q3 | `0` for all three |
| P5 | No blocking lock | §6 Q4 | no `pg_stat_activity` row on the three tables outside this session |
| P6 | Disk headroom | `df` on the data volume | ≥ 5 GB free (type widening is metadata-only; headroom is for the backup, not the DDL) |
| P7 | Dependencies | `psql -f` dry parse (`BEGIN; … ROLLBACK;`) | no syntax or permission error |

## 5. Backup and restoration procedure

The database is **50 GB**. A logical dump of that size previously caused a `MemoryError` and produced a 10.95 GB artefact that the owner ordered deleted. **Do not repeat that approach.** Use one of the following, in order of preference.

### Option A — Filesystem-level copy (recommended, fastest, exact)

1. Stop the server cleanly: `pg_ctl -D "<datadir>" -m fast stop`
2. Copy the data directory with a block-level tool: `robocopy "<datadir>" "<backup>\pgdata_20261209" /E /COPYALL /R:1 /W:1`
3. Record a manifest: file count, total bytes, and a sampled SHA-256 over 20 files.
4. Restart: `pg_ctl -D "<datadir>" -l "<log>" start`
5. **Restore:** stop server, move the current data directory aside (do not delete), copy the backup back, start server, verify `SELECT current_database(), count(*) FROM m2_qg_authorizations;`

**Advantage:** exact physical state, no dump-size problem, restore is deterministic.
**Constraint:** requires the server to be stopped, so it needs a maintenance window.

### Option B — Per-table logical backup (narrow, sufficient for this change)

Only three tables change, and only their column type. A schema+data dump of those three tables is a few MB:

```
pg_dump -h localhost -p 5432 -U postgres -d Final_Location_Analysis \
  -t public.m2_qg_authorizations -t public.m2_qg_candidates \
  -t public.m2_qg_consent_grants \
  -Fc -f backup_qg_prompt_version_20261209.dump
```

**Restore:** `pg_restore --clean --if-exists -d Final_Location_Analysis backup_qg_prompt_version_20261209.dump`

This is adequate because no other object is touched. It does **not** protect against unrelated operator error, so Option A remains preferable if a maintenance window is available.

### Option C — Do nothing

Acceptable **only** if the owner confirms that the three tables contain no irreplaceable data (they hold QG authorizations, candidates and consent grants for development campaigns). If that is true, the rollback script plus the `text → varchar(64)` narrowing is a sufficient reversal, because zero values exceed 64 characters.

## 6. Verification queries

**Q1 — re-confirm row counts**

```sql
SELECT 'authorizations' AS t, count(*) FROM public.m2_qg_authorizations
UNION ALL SELECT 'candidates', count(*) FROM public.m2_qg_candidates
UNION ALL SELECT 'consent_grants', count(*) FROM public.m2_qg_consent_grants;
```

**Q2 — current column types**

```sql
SELECT table_name, data_type, character_maximum_length
FROM information_schema.columns
WHERE table_schema='public'
  AND column_name='prompt_version'
  AND table_name IN ('m2_qg_authorizations','m2_qg_candidates','m2_qg_consent_grants')
ORDER BY table_name;
```

**Q3 — over-length values (must be 0 before and after)**

```sql
SELECT 'authorizations' AS t, count(*) FROM public.m2_qg_authorizations WHERE length(prompt_version) > 64
UNION ALL SELECT 'candidates', count(*) FROM public.m2_qg_candidates WHERE length(prompt_version) > 64
UNION ALL SELECT 'consent_grants', count(*) FROM public.m2_qg_consent_grants WHERE length(prompt_version) > 64;
```

**Q4 — blocking activity**

```sql
SELECT pid, state, wait_event_type, left(query, 80)
FROM pg_stat_activity
WHERE datname = current_database() AND pid <> pg_backend_pid();
```

**Q5 — post-migration: all three must read `text`**

Re-run Q2. Expected: three rows, `data_type = 'text'`, `character_maximum_length = NULL`.

**Q6 — post-migration: data preserved**

Re-run Q1 and Q3. Row counts must equal the pre-migration values; over-length count must still be 0 until a genuine adaptive dispatch writes one.

**Q7 — post-migration: indexes still valid**

```sql
SELECT indexrelid::regclass AS index_name, indisvalid
FROM pg_index
WHERE indrelid IN ('public.m2_qg_authorizations'::regclass,
                   'public.m2_qg_candidates'::regclass,
                   'public.m2_qg_consent_grants'::regclass);
```

All rows must show `indisvalid = true`.

**Q8 — post-migration smoke check (optional, non-destructive)**

Inside an explicit transaction that is rolled back:

```sql
BEGIN;
UPDATE public.m2_qg_authorizations
   SET prompt_version = 'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2'
 WHERE false;          -- zero rows, proves the type accepts 69 chars
ROLLBACK;
```

## 7. Application procedure (one transaction)

1. Confirm §4 P1–P7.
2. Take the backup (§5).
3. Confirm no active application writes; stop the backend if it is running.
4. `psql -h localhost -p 5432 -U postgres -d Final_Location_Analysis -v ON_ERROR_STOP=1 -f backend/migrations/sql/20261208_01_adaptive_prompt_version_length.sql`
5. Run Q5, Q6, Q7.
6. Restart the backend.
7. Record the applied timestamp and the post-migration Q2 output in this file's change log.

The script contains its own `BEGIN; … COMMIT;`, so a mid-script failure leaves the schema untouched.

## 8. Rollback

`20261208_01_adaptive_prompt_version_length_rollback.sql` narrows the columns back to `varchar(64)`.

**Hard limitation:** it refuses to truncate. If any stored `prompt_version` is longer than 64 characters at rollback time, the narrowing **fails by design** rather than silently losing data. In that case:

- do **not** edit the rollback script to add `USING left(...)`
- restore from the §5 backup instead

## 9. Risk assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Lock held during `ALTER` blocks reads | Low — metadata-only change, brief `ACCESS EXCLUSIVE` | Short stall | Run during a quiet window; P5 |
| Rollback blocked by over-length values | Low — only if a genuine adaptive dispatch runs first | Cannot narrow | Restore from backup |
| Backup copy incomplete | Low | Data loss on restore | Verify manifest and sampled hashes (§5 A3) |
| Wrong database targeted | Low | Severe | P2 asserts `Final_Location_Analysis` |
| Migration run twice | None — `ALTER … TYPE text` on `text` is a no-op | None | Idempotent |

## 10. What this migration does **not** authorise

- It does not authorise any paid cloud QG / AR / explanation call.
- It does not authorise questionnaire publication.
- It does not authorise physical database retirement (`DATABASE_RETIREMENT_DEFERRED_PENDING_OWNER_REVIEW`).
- It does not change the frozen architecture, prompts, validators or adaptive execution semantics.

## 11. Change log

| Date | Action | By | Result |
|---|---|---|---|
| 2026-12-09 | Prepared and re-verified read-only | agent | `PREPARED — NOT APPLIED` |

## 12. Addendum 2026-12-09 — CP03 contract review

**Verified: no application-layer 64-character limit exists.** No `String(64)` on `prompt_version`, no `max_length=64` request schema, no `len(prompt_version)` guard, no `[:64]` slice. Writes use parameterised SQL (`:prompt_version`). The database column is the **only** constraint.

**Verified: the 64-character value in the table is not a truncated adaptive prompt.** Two prompts are registered independently:

| Source | Identifier | Length |
|---|---|---|
| `prompts.py:1353` | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1` | 64 |
| `prompts.py:1379` | `…-P05-QUALITY-1-AA-2` | 69 |

The stored `max(length(prompt_version)) = 64` reflects the **base** prompt being dispatched, not silent truncation. Registration of the adaptive prompt is **not** evidence that it has been adopted in any run.

### 12.1 New dependency this migration does not cover

`measurement_version` is `character varying(32)` in **both** `m2_qg_authorizations` and `m2_qg_candidates`.

| Evidence | Value |
|---|---|
| Current max stored length | 9 (`1.0-SIMQG`) |
| Registered constant `SECTION_A_MEASUREMENT_VERSION` | `P1-SECTION-A-MEASUREMENT-0.1` = 28 chars |
| Headroom | **4 characters** |

If an adaptive measurement version exceeds 32 characters, dispatch will fail **after** this migration is applied, with a different error on a different column. **Confirm the intended adaptive `measurement_version` before treating this migration as sufficient.** No migration for this column is proposed here — it would need its own approval.

