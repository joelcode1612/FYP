# Location Intelligence — 500 m / 1 km measurement mapping matrix

Baseline: `merge_jed_branch_2` at `4def1978732244f93a5ac0700f6c2b719dbc6ef3`.
Contract: 64 Expanded64 features, 8 measured categories, calculation version `expanded64-coordinate-v2-persisted-2`.

## Verified data flow

1. **UI** — `fyp_jaspr_web/lib/features/property_verification/presentation/components/location_intelligence_panel.dart` reads `location.featureValues[key]`, `featureStates[key]`, `measurementCategories`, `measurementCoverage` and `workerStatus`. Missing values render as `Unavailable`; a measured zero remains `0`.
2. **Dart transport** — `ApiPropertyVerificationRepository.locationIntelligence()` calls `GET /api/v1/staff/properties/{id}/location-intelligence`; `queueLocationIntelligence()` and `analyzeLocationIntelligence()` call the existing retry/analyze endpoints.
3. **Entity** — `LocationResearchAssociation.fromJson()` decodes values, states, category reasons, grouped measurement rows and worker readiness without changing a number.
4. **API** — `staff_router` in `backend/src/sitewise/api/v1/property_verification.py` serves the read, analyze, recalculate and retry endpoints under admin MFA. `GET .../location-intelligence/worker` exposes worker readiness independently from `/api/v1/health`.
5. **Service** — `informational_measurements()` projects `persisted_association()` and `measurement_report()`. It is informational only: no inference result is required to display a measurement.
6. **Persistence** — values live in `fyp.property_geospatial_features.expanded64_measurements` under `expanded64_<category>` with `values`, `sources`, `methods`, `validated`, `coordinate_hash`, `calculation_version` and `calculated_at`. Queue state lives in `fyp.property_enrichment_category`.
7. **Calculation** — `Expanded64CoordinateExtractor` computes the PostGIS/network categories; `PropertyEnrichmentService._age_population()` computes the six age bands from WorldPop age-sex rasters and is reused only through the compatibility gates in `_reusable_age_measurements()`.

All rows below use the same backend field name as the Dart UI key. The admin radius switch changes the suffix only; it never recalculates a value in the browser.

## Circular-buffer measurements (500 m and 1 km)

| UI label | Backend / Dart key | Radius | Category | Recovery category | Unit | Calculation source | Method |
|---|---|---:|---|---|---|---|---|
| Population · 500 m | `pop_500m` | 500 m | Nearby population | `population` | people | WorldPop 2025 constrained 100 m, whole pixels selected by centroid radius | Whole WorldPop pixels selected by centroid distance from the property |
| Population · 1 km | `pop_1000m` | 1 km | Nearby population | `population` | people | WorldPop 2025 constrained 100 m, whole pixels selected by centroid radius | Whole WorldPop pixels selected by centroid distance from the property |
| Age 0–14 · 500 m | `pop_age_0_14_500m` | 500 m | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 15–24 · 500 m | `pop_age_15_24_500m` | 500 m | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 25–34 · 500 m | `pop_age_25_34_500m` | 500 m | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 35–49 · 500 m | `pop_age_35_49_500m` | 500 m | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 50–64 · 500 m | `pop_age_50_64_500m` | 500 m | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 65+ · 500 m | `pop_age_65_plus_500m` | 500 m | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 0–14 · 1 km | `pop_age_0_14_1km` | 1 km | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 15–24 · 1 km | `pop_age_15_24_1km` | 1 km | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 25–34 · 1 km | `pop_age_25_34_1km` | 1 km | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 35–49 · 1 km | `pop_age_35_49_1km` | 1 km | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 50–64 · 1 km | `pop_age_50_64_1km` | 1 km | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Age 65+ · 1 km | `pop_age_65_plus_1km` | 1 km | Population by age | `age` | people | WorldPop Global 2015-2030 Age and Sex Structures, MYS 2025 constrained (CN) 100m R2025A v1 (m+f band sums, exact partial-pixel geodesic buffer weights) | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| Residential buildings · 500 m | `residential_building_count_500m` | 500 m | Residential surroundings | `residential` | count | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential buildings · 1 km | `residential_building_count_1000m` | 1 km | Residential surroundings | `residential` | count | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential building density · 500 m | `residential_building_density_500m_km2` | 500 m | Residential surroundings | `residential` | buildings/km² | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential building density · 1 km | `residential_building_density_1000m_km2` | 1 km | Residential surroundings | `residential` | buildings/km² | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential footprint coverage · 500 m | `residential_footprint_coverage_500m_pct` | 500 m | Residential surroundings | `residential` | % | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential footprint coverage · 1 km | `residential_footprint_coverage_1000m_pct` | 1 km | Residential surroundings | `residential` | % | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential land-use coverage · 500 m | `residential_landuse_coverage_500m_pct` | 500 m | Residential surroundings | `residential` | % | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Residential land-use coverage · 1 km | `residential_landuse_coverage_1000m_pct` | 1 km | Residential surroundings | `residential` | % | OSM residential footprints and land-use polygons in PostGIS | Count and clip OSM residential footprints and land use inside the radius |
| Offices · 500 m | `office_pois_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Offices · 1 km | `office_pois_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Schools · 500 m | `schools_count_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Schools · 1 km | `schools_count_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Universities and colleges · 500 m | `universities_colleges_count_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Universities and colleges · 1 km | `universities_colleges_count_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Retail outlets · 500 m | `retail_pois_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Retail outlets · 1 km | `retail_pois_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Malls · 500 m | `malls_count_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Malls · 1 km | `malls_count_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Hospitals · 500 m | `hospitals_count_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Hospitals · 1 km | `hospitals_count_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Supermarkets · 500 m | `supermarkets_count_500m` | 500 m | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| Supermarkets · 1 km | `supermarkets_count_1000m` | 1 km | Nearby demand generators | `demand` | count | Classified demand-generator POIs in the analytics database | Geodesic radius counts of active demand-generator POIs by class |
| F&B competitors · 500 m | `fnb_competitors_500m` | 500 m | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| F&B competitors · 1 km | `fnb_competitors_1000m` | 1 km | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Cafés · 500 m | `cafe_count_500m` | 500 m | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Cafés · 1 km | `cafe_count_1000m` | 1 km | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Restaurants · 500 m | `restaurant_count_500m` | 500 m | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Restaurants · 1 km | `restaurant_count_1000m` | 1 km | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Fast food · 500 m | `fast_food_count_500m` | 500 m | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Fast food · 1 km | `fast_food_count_1000m` | 1 km | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Bakeries, dessert and beverage · 500 m | `bakery_dessert_beverage_count_500m` | 500 m | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Bakeries, dessert and beverage · 1 km | `bakery_dessert_beverage_count_1000m` | 1 km | Food and beverage competition | `competition` | count | Classified food-and-drink outlet records in the analytics database | Geodesic radius counts of classified outlet records |
| Transit stops · 500 m walking | `transit_stops_500m_walk` | 500 m | Public transport | `transit` | count | OSM pedestrian network plus snapped GTFS facilities | OSM pedestrian network distance including access stubs; distinct GTFS facilities |
| Transit stops · 1 km walking | `transit_stops_1km_walk` | 1 km | Public transport | `transit` | count | OSM pedestrian network plus snapped GTFS facilities | OSM pedestrian network distance including access stubs; distinct GTFS facilities |
| Weekday transit routes · 1 km walking | `weekday_transit_routes_1km_walk` | 1 km | Public transport | `transit` | count | OSM pedestrian network plus snapped GTFS facilities | OSM pedestrian network distance including access stubs; distinct GTFS facilities |
| Weekday morning departures · 500 m walking | `weekday_departures_500m_walk_am` | 500 m | Public transport | `transit` | count | OSM pedestrian network plus snapped GTFS facilities | OSM pedestrian network distance including access stubs; distinct GTFS facilities |
| Road intersection density · 500 m | `road_intersection_density_500m_km2` | 500 m | Road, walking and driving access | `network` | intersections/km² | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels | PostGIS road and pedestrian geometry within distance buffers; 600-second pedestrian reach polygon; area-weighted WorldPop pixels; 600-second free-flow drive reach polygon; geodesic area |
| Road density · 500 m | `road_length_density_500m_km_km2` | 500 m | Road, walking and driving access | `network` | km/km² | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels | PostGIS road and pedestrian geometry within distance buffers; 600-second pedestrian reach polygon; area-weighted WorldPop pixels; 600-second free-flow drive reach polygon; geodesic area |
| Walkway density · 500 m | `osm_walkway_length_density_500m_km_km2` | 500 m | Road, walking and driving access | `network` | km/km² | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels | PostGIS road and pedestrian geometry within distance buffers; 600-second pedestrian reach polygon; area-weighted WorldPop pixels; 600-second free-flow drive reach polygon; geodesic area |
| Road density · 1 km | `road_length_density_1km_km_km2` | 1 km | Road, walking and driving access | `network` | km/km² | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels | PostGIS road and pedestrian geometry within distance buffers; 600-second pedestrian reach polygon; area-weighted WorldPop pixels; 600-second free-flow drive reach polygon; geodesic area |
| Parking facilities · 500 m | `parking_facilities_500m` | 500 m | Parking | `parking` | count | Kept parking-facility geometries from OSM and official park-and-ride inventories | Distance to distinct kept parking facility geometries |
| Parking facilities · 1 km | `parking_facilities_1km` | 1 km | Parking | `parking` | count | Kept parking-facility geometries from OSM and official park-and-ride inventories | Distance to distinct kept parking facility geometries |

## Non-radius measurements displayed beside the matrix

These values are not 500 m/1 km circular buffers. They are retained in the same 64-feature contract and are measured by the named service; they are listed so the matrix is complete rather than silently dropping them.

| UI label | Backend / Dart key | Category | Unit | Calculation source |
|---|---|---|---|---|
| Population · 2 km | `pop_2000m` | Nearby population | people | WorldPop 2025 constrained 100 m, whole pixels selected by centroid radius |
| Population · 3 km | `pop_3000m` | Nearby population | people | WorldPop 2025 constrained 100 m, whole pixels selected by centroid radius |
| Nearest transit stop (walking) | `nearest_transit_walk_m` | Public transport | m | OSM pedestrian network plus snapped GTFS facilities |
| Nearest major road | `nearest_major_road_m` | Road, walking and driving access | m | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels |
| Walkable area · 10 min | `walk_isochrone_area_10min_km2` | Road, walking and driving access | km² | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels |
| Population reachable on foot · 10 min | `worldpop_walk_reachable_10min` | Road, walking and driving access | people | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels |
| Drivable area · 10 min | `drive_isochrone_area_10min_km2` | Road, walking and driving access | km² | OSM road/walkway geometry, pgRouting reach polygons and WorldPop pixels |
| Nearest parking | `nearest_parking_distance_m` | Parking | m | Kept parking-facility geometries from OSM and official park-and-ride inventories |

## Recovery keys

| Category key | Display group | Feature count | Recalculation source |
|---|---|---:|---|
| `population` | Nearby population | 4 | Whole WorldPop pixels selected by centroid distance from the property |
| `age` | Population by age | 12 | Exact partial-pixel geodesic buffer weights over male+female WorldPop age bands; per-radius coverage flag controls availability |
| `residential` | Residential surroundings | 8 | Count and clip OSM residential footprints and land use inside the radius |
| `demand` | Nearby demand generators | 14 | Geodesic radius counts of active demand-generator POIs by class |
| `competition` | Food and beverage competition | 10 | Geodesic radius counts of classified outlet records |
| `transit` | Public transport | 5 | OSM pedestrian network distance including access stubs; distinct GTFS facilities |
| `network` | Road, walking and driving access | 8 | PostGIS road and pedestrian geometry within distance buffers; 600-second pedestrian reach polygon; area-weighted WorldPop pixels; 600-second free-flow drive reach polygon; geodesic area |
| `parking` | Parking | 3 | Distance to distinct kept parking facility geometries |

## Availability semantics

- `current`: the snapshot is fenced by the current coordinate hash and calculation version and the queue row reports success.
- `pending` / `running`: genuine backend queue states; the UI polls only the location endpoint and stops when they settle.
- `failed` / `stale` / `unavailable` / `not_calculated`: rendered with the category reason supplied by the backend. No value is invented and no failed radius becomes zero.
- `calculated_unvalidated`: a real measurement not admitted to the active model input vector; it is still displayed as a measurement.
- `PARTIAL_COVERAGE` / `LOW_COVERAGE`: real lower bounds, accepted only when the source taxonomy reports the radius as measured. `OUT_OF_RASTER` and `NO_VALUED_PIXELS` remain absent.

## Runtime recovery evidence

Affected property: **11991** (`3.2127569, 101.7279309`).

Before recovery: 57/69 displayed rows measured; `age` was `unavailable` with the unconfigured-raster reason; all seven other categories were `current`.

After `SITEWISE_AGE_RASTER_DIR` was pointed at the validated WorldPop age-sex tile set and the existing analyze endpoint queued only the missing category, the running backend worker settled `expanded64_age` as `current`:

- age: **12/12** measured and validated, reason `null`;
- displayed coverage: **69/69** measured, `display_gap: []`, `orphaned_display_entries: []`;
- examples: `pop_age_0_14_500m = 1511`, `pop_age_15_24_500m = 1126`, `pop_age_65_plus_1km = 2473`;
- Expanded64 prediction: `available = true`, `score = 0.08741093050482532`, `calculation_status = current`, no missing required inputs.

The first recovery attempt used a stale server process started before the raster path was configured; it correctly reported the old `SITEWISE_AGE_RASTER_DIR is not configured` reason. After the stale process was replaced, the same recovery action succeeded through the normal worker.

The authenticated API surface was exercised in the running application context with the admin dependency overridden for the probe:

- `GET /api/v1/staff/properties/location-intelligence/worker` → `200`, `ready: true`, `status: running`, `raster_configured: true`, `pending_jobs: 0`.
- `GET /api/v1/staff/properties/11991/location-intelligence` → `200`, same worker block, `age.current` with 12/12 values, and 69/69 displayed coverage.

Browser-level confirmation still requires an administrator login session; the local browser is at the staff sign-in form.
