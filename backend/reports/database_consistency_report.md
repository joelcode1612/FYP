# Database Schema Consistency Report

**Date:** 2026-12-04
**Branch:** `merge_jed_branch_2`
**Authoritative database:** `Final_Location_Analysis` @ `127.0.0.1:5432`
**Scope:** saved-properties 500, schema audit, system-wide consistency, verification

---

## 1. Root cause (verified)

`GET /api/v1/saved-properties/me` raised `UndefinedTable: public.favorite_property`.

The table exists **only** as `fyp.favorite_property` (10 rows, FK to `public.users`).
The SQLModel `FavouriteProperty` was pinned to `{"schema": "public"}` by commit
`5cee5c07` ("stage 1 to stage 3 updates"), whose comment justified the change by
citing a different cluster (`project1_pg18_migrated_tests` on 5544). That commit
also reverted three further models to `public`:

| Model | Canonical table | State before fix | Impact |
|---|---|---|---|
| `FavouriteProperty` | `fyp.favorite_property` | `public` | Hard 500 on every saved-property read |
| `Assessment` | `fyp.assessment` | `public` | Writes split into a duplicate `public.assessment` |
| `AiExplanation` | `fyp.ai_explanation` | `public` | Every read `UndefinedTable`, reported as "nothing stored" |
| `MlExplanationCache` | `fyp.ml_explanation_cache` | `public` | Cache silently split across two tables |

The canonical contract (`database_standardization/TABLE_MAPPING.csv`,
`CANONICAL_SCHEMA.md`) is explicit: these four tables are canonical in `fyp`;
only identity tables (`users`, `user_tokens`) remain in `public`.

The regression also left six Python raw-SQL readers on `public.assessment`
and the startup worker health check on `public.ml_explanation_cache`.

---

## 2. Connection inventory (before → after)

| Engine | Database | Port | Status |
|---|---|---|---|
| `sitewise.db.session.engine` (main) | `Final_Location_Analysis` | 5432 | unchanged, verified live |
| `sitewise.db.analytics_session.analytics_engine` | `Final_Location_Analysis` | 5432 | unchanged, verified live |
| `sitewise.db.m2_session.get_m2_engine()` | `Final_Location_Analysis` | 5432 | unchanged, verified live |
| `.env` `DATABASE_URL` / `ANALYTICS_DATABASE_URL` / `M2_DATABASE_URL` | `Final_Location_Analysis` | 5432 | unchanged |

Live verification used `current_database()` and `inet_server_port()` on real
connections, not env declarations.

**Isolated test database preserved.** `backend/tests/conftest.py` pins
`AUTHORITATIVE_PORT = 5544` and refuses to run against `Final_Location_Analysis`
(observed: `TEST ISOLATION REFUSED`). No test configuration was redirected.

**5544 references in `src/` are fail-closed guards, not connections:**
`proposal_target_policy.APPROVED_TARGETS` (allowlist) and
`PostgresExplanationStore.allowed_port=5544` (refusal default). The production
store is wired from settings, whose `explanation_store_expected_port` defaults
to `0`, so an unconfigured store answers `503 EXPLANATION_STORE_TARGET_UNVERIFIED`
instead of connecting anywhere.

**Supabase integration untouched.** `SUPABASE_*` configuration is used for
identity verification (JWKS) only; no saved-property or assessment read/write
was redirected to or from Supabase.

---

## 3. Schema discrepancy report

Automated audit: `backend/scripts/audit_schema_consistency.py`.

| Check | Result |
|---|---|
| ORM tables missing from the database | **none** |
| ORM columns missing from the database | **none** |
| Raw-SQL references that do not resolve | 3 (see below) |
| Canonical tables duplicated in `public` | `assessment` (fyp 11 / public 7), `ml_explanation_cache` (fyp 10 / public 10) |

Unresolved raw-SQL references, assessed individually:

1. `fyp_features.property_population_refresh` — created by
   `CREATE TABLE IF NOT EXISTS` inside the refresh service. Self-provisioning,
   **not a defect**.
2. `fyp_features.dosm_population_district` — same pattern, **not a defect**.
3. `public.m2_finding_reviews` — has a versioned migration
   (`migrations/m2/20261121_03_finding_reviews.sql`) explicitly marked
   **"STATUS: PROPOSED. NOT APPLIED"**, guarded by an operator receipt, and
   `approve_finding()` currently has **no callers**. Inert; left for the owner
   decision.

No database function references `public.assessment` or
`public.favorite_property` (verified with a strict boundary regex; earlier hits
were `public.assessment_workflow_projection`, a different table).

---

## 4. Applied source patches

| File | Change |
|---|---|
| `db/models/favourite_property.py` | `schema` `public` → `fyp`; comment corrected |
| `db/models/assessment.py` | `schema` `public` → `fyp`; comment corrected |
| `db/models/ai_explanation.py` | `schema` `public` → `fyp`; docstring corrected |
| `db/models/ml_explanation_cache.py` | `schema` `public` → `fyp`; comment corrected |
| `services/assessment_link_service.py` | ownership SQL `public.assessment` → `fyp.assessment` |
| `services/assessment_discard_service.py` | ownership SQL `public.assessment` → `fyp.assessment` |
| `services/restored_v3_evidence.py` | property SQL + `source` label → `fyp.assessment` |
| `services/stage3_completion.py` | fallback read + docstring → `fyp.assessment` |
| `api/v1/restored_v3_stage2.py` | ownership SQL → `fyp.assessment` |
| `main.py` | worker health probe → `fyp.ml_explanation_cache` |

New operational scripts (read-only by default):

- `scripts/verify_saved_properties.py` — CRUD/persistence/isolation verification.
- `scripts/audit_schema_consistency.py` — ORM + raw-SQL + split-brain audit.
- `scripts/reconcile_assessment_schema.py` — additive reconciliation, dry-run default.

---

## 5. Data reconciliation (applied with owner approval)

The regression wrote real user rows into `public.assessment` (7) and
`public.ml_explanation_cache` (10) after the canonical move. Reconciliation is
INSERT-only and idempotent:

- 6 assessments inserted into `fyp.assessment` → 5 → **11**
- 5 cache rows inserted into `fyp.ml_explanation_cache` → 5 → **10**
- 1 assessment skipped: `(8a31a206…, EP-01062)` already exists in `fyp` with an
  empty identical state; the canonical row wins.
- Re-run: `insertable=0` for both tables — idempotency proven.
- Nothing updated, deleted or truncated. `public.*` copies left intact.

---

## 6. Verification results

| Check | Result |
|---|---|
| `GET /api/v1/saved-properties/me` | **200**, 3 saved rows |
| `POST /api/v1/saved-properties/` | **201**, row created |
| Re-save same property | **200**, same `favorite_id` (idempotent) |
| Fresh session read after write | row found (persistence) |
| `DELETE /me/{ref}` | **204**, count restored 3 → 3 |
| Cross-account read | **403** |
| `GET /api/v1/assessments/me` | **200**, 2 rows incl. today's `MD-01259` |
| `GET /api/v1/assessments/{id}` | **200** |
| `GET /api/v1/assessments/by-property/{id}` | **200** |
| `POST /api/v1/assessments/` (resume) | **200**, `created=false` |
| Uvicorn startup on 8090 | clean; workers started; no schema errors |
| `/health` | **200** `{"status":"ok"}` |
| `/docs` | **200** |
| Route surface | 345 paths; saved-properties 5, assessments 119, 360 28, questionnaire 4 |
| Module table smoke tests | catalogue 813, rental 857, photos 5066, geospatial 826, M2 170, ledger 2 — all OK |
| `py_compile` (13 changed/new files) | **OK** |
| `pytest --collect-only` | 2125 collected, 4 pre-existing import errors (`CATEGORY_BACKGROUND_CSV`, unrelated) |
| DB-backed pytest | **BLOCKED** — 5544 cluster offline; isolation guard correctly refuses 5432 |

---

## 7. Checkpoint status

| CP | Description | Status |
|---|---|---|
| CP-01 | Connection standardisation | **PASS** |
| CP-02 | Schema audit | **PASS** |
| CP-03 | Saved-properties error resolved | **PASS** |
| CP-04 | System-wide consistency | **PASS** (one inert, owner-gated migration noted) |
| CP-05 | Migration governance | **PASS** — no schema migration required; data reconciliation applied with approval |
| CP-06 | Verification and validation | **PASS** (pytest BLOCKED by offline 5544, replaced by direct runtime verification) |

---

## 8. Remaining issues and risks

1. **`public.assessment` / `public.ml_explanation_cache` still exist** as
   historical duplicates. The application no longer reads or writes them. They
   were deliberately not dropped (no destructive operations). A future owner
   decision may retire them after a retention review.
2. **`public.m2_finding_reviews` is not provisioned.** Migration
   `20261121_03_finding_reviews.sql` is PROPOSED and requires an operator
   receipt; `approve_finding()` has no callers, so there is no runtime impact
   today. It must be applied before the S1 approval route is wired.
3. **DB-backed regression suite cannot run** while the PG18 test cluster on
   5544 is offline. Running it against `Final_Location_Analysis` is refused by
   design and was not attempted.
4. **`fyp_features` population tables** are created on first use by their
   service; they are absent until the refresh job runs.

## 9. Credentials

No database credentials are reproduced in this report, the scripts, or the
source patches. All connection parameters are read from `backend/.env`.
