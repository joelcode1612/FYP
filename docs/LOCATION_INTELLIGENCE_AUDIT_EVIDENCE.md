# LI-AUDIT — Evidence Log (Read-Only)

## Git

Command: `git fetch --all --prune && git status -sb && git rev-parse HEAD && git log -1 ...`

Result: branch `merge_jed_branch_2`, HEAD `0baec68d4d57dd144553a492ddf5338172518c24`, subject `fix:adaptive_questionnaire`. Working tree had pre-existing modifications; audit did not modify application source.

## Runtime

- `curl http://127.0.0.1:8090/health` -> HTTP 200.
- Running Uvicorn process tree started 2026-12-06 11:31:00 +08:00.
- Application database: `Final_Location_Analysis` on localhost:5432.
- PostgreSQL 18.4; PostGIS 3.6.2; pgRouting 4.0.1.

## Source tables

Present tables include `public.worldpop_2025_constrained`, `public.planet_osm_polygon`, `public.psense_edges`, `public.psense_parking`, `public.psense_outlets`, `public.ur_facility`, `public.ur_road`, `public.ur_walk_iso`, `public.pf_gtfs`, `public.uf_gtfs`, `fyp.dosm_flood_impact`, and related `ur_*`/`psense_*` tables.

## Raster and model

- Age raster directory configured; 42 `.tif` files available; availability `(True, "ok")`.
- Calculation version: `expanded64-coordinate-v2-persisted-2`.
- Model: `Expanded64_v2` / `Expanded64_v2_candidate`; artifact present; SHA-256 `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4`.

## Queue state

Category status counts (Expanded64):

- All 8 categories `current` for 815 properties except `expanded64_residential`, which is `unavailable` for 8 properties.
- No `failed`, `stale`, or `pending` Expanded64 rows were present.
- `expanded64_residential` failure reason: `residential polygon data missing or sparse under training coverage rules`.

Affected residential properties: 345, 464, 598, 945, 1129, 1212, 1227, 1234.

## Residential source probe

`CoordinateFeatureExtractor._residential_radius(lat, lon, 500)`:

| Property | res_count | any_building | footprint_area_m2 | landuse_area_m2 | buffer_area_m2 |
|---|---:|---:|---:|---:|---:|
| 598 | 0 | 5 | null | 192145.96 | 785376.53 |
| 464 | 0 | 7 | null | 151894.81 | 785226.23 |
| 11992 | 750 | 904 | 94993.32 | 235784.53 | 783925.16 |
| 316 | 340 | 470 | 42464.11 | 81677.96 | 784196.25 |

The validator requires `any_building >= 10` before a zero residential building count is trusted. No measurement was modified.

## Property states

| Property | Condition | Coverage | Score | Notes |
|---|---|---:|---|---|
| 316 | research-linked / complete | 69/69 | 0.6457396629670605 | no unavailable rows |
| 11992 | complete | 69/69 | 0.08741093050482532 | no unavailable rows |
| 598 | incomplete residential | 61/69 | 0.06891931483012456 | 8 residential rows unavailable |
| 464 | incomplete residential | 61/69 | 0.02174156651117425 | 8 residential rows unavailable |
| 11981 | new / no coordinates | 0/69 | none | coordinates NULL; no queue rows |

## Contract comparison

Frontend `LocationAnalysisRules.measurementRows` contains all 64 backend catalogue keys; five additional keys are district socioeconomic fields (`income_median`, `income_mean`, `expenditure_mean`, `gini`, `poverty`). No RC-15 or RC-16 defect was confirmed.

## Authentication limitation

The authenticated worker endpoint returned `{"detail":"Sign in to continue."}` in the built-in browser on three attempts. Actual rendered UI values were therefore not captured. Database and service-level API projection values were captured instead; UI values are recorded as `not captured`, not inferred as displayed.

## Read-only statement

No database record, schema, source file, model, dataset, API write operation, recalculation or retry was executed by this audit. The seven report files in `docs/` are the only files created.
