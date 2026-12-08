# LI-AUDIT-01 — Environment Audit

## Repository state

- Branch: `merge_jed_branch_2`, tracking `origin/merge_jed_branch_2`.
- `git fetch --all --prune` completed successfully.
- Current HEAD: `0baec68d4d57dd144553a492ddf5338172518c24` (`fix:adaptive_questionnaire`, 2026-12-06 02:01:45 +08:00).
- Baseline commit named in the task: `4def1978732244f93a5ac0700f6c2b719dbc6ef3`.
- Commits after the baseline visible in this checkout: `0baec68d`.
- Working tree contains substantial pre-existing modified and untracked files from prior work. No application source was modified by this audit.

### Model naming standardisation

The current runtime contract uses the standardised name `Expanded64_v2`:

- `GENERAL_MODEL_NAME = "Expanded64_v2"`
- `GENERAL_MODEL_VERSION = "Expanded64_v2_candidate"`
- artifact: `Expanded64_v2.joblib`, present, 14,142 bytes
- validated SHA-256: `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4`
- calculation version: `expanded64-coordinate-v2-persisted-2`

## Running application

- Backend: FastAPI/Uvicorn on `127.0.0.1:8090`.
- `/health` returned HTTP 200 at audit time.
- Running process started 2026-12-06 11:31:00 +08:00 (local launcher process tree).
- Served frontend build is the existing `fyp_jaspr_web/build/jaspr` bundle.

## Database and extensions

Credentials and DSN passwords are deliberately omitted.

- Application database: `postgresql://localhost:5432/Final_Location_Analysis`.
- Analytics database setting resolves to the same local database when not separately configured.
- Runtime PostgreSQL: `PostgreSQL 18.4 on x86_64-windows`.
- Current database: `Final_Location_Analysis`.
- PostGIS: `3.6.2`.
- pgRouting: `4.0.1`.

## Geographical source table availability

Confirmed present: `public.worldpop_2025_constrained`, `public.planet_osm_polygon`, `public.planet_osm_point`, `public.planet_osm_line`, `public.psense_edges`, `public.psense_parking`, `public.psense_outlets`, `public.ur_facility`, `public.ur_road`, `public.ur_walk_iso`, `public.ur_car_iso`, `public.pf_gtfs`, `public.uf_gtfs`, `fyp.dosm_flood_impact`, plus related `ur_*`, `psense_*`, `pz_*` and `pf_*` tables.

The residential extractor uses `public.planet_osm_polygon (OpenStreetMap building/landuse, ODbL)`.

## WorldPop rasters

- `SITEWISE_AGE_RASTER_DIR` is configured to the external age-sex raster directory.
- 42 `.tif` files are present.
- Availability check: `(True, "ok")`.

## Worker status

- Service-level status from a fresh Python process reports `running: false`, `ready: false`, `pending_jobs: 0`, `raster_configured: true`. This is expected for a process that did not run application startup; it is not authoritative for the running API process.
- The authenticated worker endpoint could not be read because the browser session returned `{"detail":"Sign in to continue."}`.
- No pending enrichment jobs were observed in the queue table at audit time, so no current measurement blockage was established from worker state.

## APIs inspected

- `GET /api/v1/staff/properties/{property_id}/location-intelligence`
- `GET /api/v1/staff/properties/location-intelligence/worker`
- `GET /api/v1/360/properties/{property_id}/panorama-state` (used only as a read-only lifecycle API reference)

No write endpoint was called during this audit.
