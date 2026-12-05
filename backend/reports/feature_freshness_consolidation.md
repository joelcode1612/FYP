# Feature Freshness Consolidation — Option A

**Date:** 2026-12-04
**Branch:** `merge_jed_branch_2` @ `c71e53c9` ("final_stage_V1")
**Database:** `Final_Location_Analysis` @ `127.0.0.1:5432`
**Status:** CP-01 and CP-02 complete. CP-03/CP-04 prepared. **Gate 1 — awaiting approval.**

---

## CP-01 — Environment and dependency verification

### Environment

| Item | Verified value |
|---|---|
| Branch | `merge_jed_branch_2` |
| HEAD | `c71e53c9c4a37de1a00a645b8b97a14eaca6a3a3` (2026-12-04 19:12) |
| Working tree | 6 unrelated modified files (QG v7). Not touched. |
| `DATABASE_URL` | `Final_Location_Analysis`, port 5432 |
| `ANALYTICS_DATABASE_URL` | `Final_Location_Analysis`, port 5432 |
| Live connection identity | `current_database() = Final_Location_Analysis`, `inet_server_port() = 5432` |

### Active runtime dependencies on `fyp.property_feature_freshness`

| Layer | Location | Nature |
|---|---|---|
| Read/write helper | `src/sitewise/ingestion/state.py` — `RefreshState.set_freshness`, `.freshness`, `.freshness_payload` | Raw SQL: INSERT … ON CONFLICT, SELECT, payload shaping |
| Refresh service | `src/sitewise/services/feature_refresh_service.py` | Stale scan (L228-230), pending upsert (L240-246), stats join (L296-304), failure marking (L450-452) |
| Property deletion | `src/sitewise/repositories/fyp_property_repository.py` — `_DELETE_CASCADES` | Child-count probe before delete |
| Service consumers | `dependencies.py` (GeospatialService, ExploreService), `api/v1/properties.py`, `api/v1/geospatial.py`, `services/geospatial_service.py`, `services/location_analysis_service.py`, `services/explore_service.py` | Consume `RefreshState` only |
| Tests | `tests/test_geo_refresh.py` | INSERT/DELETE fixtures |
| Migrations | `alembic/versions/20261111_0003_geo_refresh_state.py`, `20261116_0001_canonical_property_master.py`, `migrations/pg18/20261123_05_fyp_sitewise_schema.sql` | Historical — retained |
| Documentation | `database_standardization/*` | Historical — retained |

**No ORM model exists for the freshness table.** `FypPropertyGeospatialFeature`
(`db/models/fyp_research.py:131`) is the model for the target table.

### Database-object dependencies

| Object type | Result |
|---|---|
| Views | none |
| Materialised views | none |
| Functions | none |
| Triggers | none (the `cp12_barrier` trigger present in the PG18 dump is absent from the live database) |

Historical migrations and documentation are retained; they are not runtime dependencies.

---

## CP-02 — Schema and data integrity audit

### Row counts

| Table | Rows |
|---|---|
| `fyp.rental_properties` | 857 |
| `fyp.property_geospatial_features` | 826 |
| `fyp.property_feature_freshness` | **1** |
| `fyp.property_enrichment_category` | 8,234 |
| `fyp.property_inference_features` | view |

### Integrity results

| Check | Result |
|---|---|
| Duplicate `property_id` in geospatial | **0** |
| Freshness rows without geospatial row | **0** |
| Geospatial rows without freshness row | **825** |
| Geospatial orphans (no rental property) | **0** |
| Freshness orphans (no rental property) | **0** |
| Category orphans | **0** |

### Uniqueness discrepancy — resolved

Documentation conflicted on whether `property_geospatial_features.property_id`
is unique. The live constraint is authoritative:

```
property_geospatial_features_property_id_key UNIQUE (property_id)
```

It **is unique**. No reconciliation of duplicates is required (0 duplicates exist).

### Constraints and keys

| Table | Key structure |
|---|---|
| `property_geospatial_features` | PK `id` bigint (identity via `property_geospatial_features_id_seq`); UNIQUE `property_id`; FK `property_id → fyp.rental_properties(id) ON DELETE CASCADE`; `last_calculated_at` NOT NULL |
| `property_feature_freshness` | PK `property_id`; FK `property_id → fyp.rental_properties(id) ON DELETE CASCADE`; CHECK status ∈ {current, stale, pending, failed, unavailable}; `competitor_source` NOT NULL |
| `property_enrichment_category` | PK `(property_id, category)`; CHECK on category (15 values), status (6), phase (2); three indexes |

### Permissions

Only `postgres` holds privileges on both tables. No RLS policy is defined on either.

### Preserved freshness record

| property_id | status | version | features_calculated_at | competitor_source |
|---|---|---|---|---|
| 1270 | current | geo-refresh-v1 | 2026-11-22 05:23:40+08 | osm |

---

## CP-03 — Consolidated table design

### Attributes added to `property_geospatial_features`

| Attribute | Type | Nullable | Rationale |
|---|---|---|---|
| `refresh_status` | TEXT | yes | NULL = no freshness record ever written |
| `calculation_version` | TEXT | yes | calculation provenance |
| `features_calculated_at` | TIMESTAMPTZ | yes | last successful full calculation |
| `last_refresh_attempt_at` | TIMESTAMPTZ | yes | last attempt, success or failure |
| `last_successful_refresh_at` | TIMESTAMPTZ | yes | last success |
| `source_release` | TEXT | yes | dataset release |
| `competitor_source` | TEXT | yes | competitor dataset |
| `last_error` | TEXT | yes | latest failure reason |
| `refresh_updated_at` | TIMESTAMPTZ | yes | replaces `updated_at` |

CHECK constraint `ck_pgf_refresh_status` enforces the five-value domain when not NULL.

### Attribute reconciliation decisions

| Candidate merge | Decision | Evidence |
|---|---|---|
| `last_calculated_at` ↔ `features_calculated_at` | **Keep both** | On property 1270 they differ (2026-11-26 vs 2026-11-22): one records any calculation, the other only a successful full refresh |
| `enrichment_status` ↔ `refresh_status` | **Keep both** | `enrichment_status` is NULL on all 826 rows and is feature-level; it cannot represent overall refresh state |
| `enrichment_provenance` ↔ `source_release`/`competitor_source` | **Keep both** | JSON provenance blob vs discrete queryable columns |

### Metadata-only rows

`last_calculated_at` becomes nullable so a pending/failed refresh can exist
without a measurement. No numerical column is defaulted; a pending or failed
calculation writes NULL measurements, never zero.

---

## CP-04 — Migration preparation

| Artefact | Path |
|---|---|
| Forward migration | `backend/migrations/proposed/20261204_02_consolidate_feature_freshness.sql` |
| Rollback | `backend/migrations/proposed/20261204_02_consolidate_feature_freshness_rollback.sql` |
| Validator | `backend/scripts/validate_freshness_consolidation.py` |
| Baseline snapshot | `backend/scripts/.freshness_measurement_snapshot.json` (826 rows, digest `5df9e9…`) |

Properties of the migration:

1. Additive only — no `DROP`, no column removal, no data replacement.
2. Idempotent — `ADD COLUMN IF NOT EXISTS`, guarded `UPDATE … WHERE refresh_status IS NULL`, `ON CONFLICT (property_id) DO NOTHING`.
3. Backfills all nine metadata attributes from the single source row.
4. Creates metadata-only rows only where freshness exists without a feature row (currently zero).
5. Adds `idx_pgf_refresh_status` for the stale scan.
6. Validates inside the transaction and raises (rolling back) on any mismatch.
7. Does **not** drop `property_feature_freshness`.

Rollback restores the exact pre-migration schema, removes only rows it created
(identified by `last_calculated_at IS NULL`), and refuses to run if the source
table is missing.

### Backup procedure (to execute before approval-gated apply)

```
pg_dump -Fc -d Final_Location_Analysis \
  -t fyp.property_geospatial_features -t fyp.property_feature_freshness \
  -f backup_pre_freshness_consolidation.dump
```

---

## Code changes

### Applied (non-destructive, verified)

`backend/src/sitewise/repositories/fyp_property_repository.py` — `_DELETE_CASCADES`
corrected. Five of twelve entries referenced tables that do not exist, so
`admin_delete_listing` raised `UndefinedTable` before deleting anything:

| Previous | Corrected | Reason |
|---|---|---|
| `fyp.favourite_properties` | removed | Catalogue text id, not a rental-property child |
| `fyp.recommendation_results` | removed | Catalogue text id; table does not exist |
| `fyp.virtual_tours` | `fyp.virtual_tour` | Singular table name |
| `agent_listing_assignment` | `fyp.agent_listing_assignment` | Unqualified name resolved to `public` |
| `property_enquiry` | `fyp.property_enquiry` | Unqualified name resolved to `public` |

Verified: all ten cascade counts execute successfully for property 1270.

### Prepared, not applied (requires the migration first)

`RefreshState` and `feature_refresh_service` must switch to the consolidated
columns only after the migration is applied; switching earlier would target
columns that do not yet exist.

---

## Checkpoint status

| CP | Status | Evidence |
|---|---|---|
| CP-01 | **PASS** | Branch, connection, dependency inventory above |
| CP-02 | **PASS** | Live constraints, counts, integrity, uniqueness resolved |
| CP-03 | **PASS** (design) | Attribute table and reconciliation decisions |
| CP-04 | **PREPARED — APPROVAL REQUIRED** | Migration, rollback, validator, baseline snapshot |
| CP-05 | **PENDING** | Blocked on CP-04 approval |
| CP-06 | **PENDING** | No changes made to category architecture |
| CP-07 | **PENDING** | API contracts unchanged so far |
| CP-08 | **BLOCKED** | Requires an isolated rehearsal database |
| CP-09 | **PENDING** | Requires explicit approval to drop |
| CP-10 | **PARTIAL** | This report; final deliverables after cutover |

## Risks

1. **Metadata-only rows require nullable `last_calculated_at`.** No client or API serialises this column, so the risk is confined to SQL writers.
2. **Rollback after cutover loses post-cutover freshness writes.** The source table is intact, but writes made only to the consolidated table after cutover would need re-export before rollback.
3. **Rehearsal is blocked** until an isolated database is authorised (5544 is offline).

## Approval requested

1. Approve the migration and rollback for rehearsal on an isolated database.
2. Confirm creation of a disposable rehearsal database on port 5432 (template copy), or provide a backup to restore.
