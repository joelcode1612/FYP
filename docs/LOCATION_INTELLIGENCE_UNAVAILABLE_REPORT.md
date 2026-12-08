# LI-AUDIT-03/04/05 — Unavailable Measurement Report

## Scope

The current Location Intelligence contract exposes 64 model/display features plus 5 district socioeconomic display fields, 69 displayed measurement rows in total. Representative properties: 316 and 11992 (complete), 598 and 464 (residential unavailable), 11981 (no coordinates).

All 64 backend measurement keys are present in `LocationAnalysisRules.measurementRows`; no frontend/backend key mismatch was found. The five additional Dart keys are district socioeconomic fields sourced from `district_context`, not model measurements.

## Confirmed issue inventory

| Issue ID | Measurement | Radius | Database value | API value | UI value | Root cause | Evidence | Proposed recovery | Priority |
|---|---|---|---|---|---|---|---|---|---|
| LI-U01 | 8 residential features | 500 m and 1 km | absent for 8 properties; queue status `unavailable` | absent | expected `Unavailable`; UI screenshot not captured | RC-02 + RC-18 | `expanded64_residential` status `unavailable`, `last_error="residential polygon data missing or sparse under training coverage rules"`; sampled 598/464 have `res_count=0`, `any_building=5/7` | R11; R09 only with approved authoritative dataset | Low |
| LI-U02 | all Expanded64 measurements | all | null / no queue rows for properties with NULL coordinates | unavailable | not captured | RC-03 + RC-10 | properties 11981, 11910, 11905, 11904, 11903, 11902, 11900, 9235, 9234 have NULL coordinates and no queue rows | R11 until valid coordinates are supplied through normal workflow | Medium |
| LI-U03 | Environmental information | n/a | no source table or calculation path | not part of measurement payload | fixed unavailable statement | RC-20 | `location_intelligence_panel.dart` renders fixed unavailable text | R11 | Low |
| LI-U04 | Worker readiness | n/a | `pending_jobs=0` | authenticated response not captured | not displayed in normal review UI | RC-21 | browser API response: `Sign in to continue`; fresh process status not authoritative | R12 | Low |
| LI-U05 | Rendered UI values | all | captured | service-level projection captured | not captured | RC-21 | no administrator session available for listing review screenshots | R12 | Medium |

## Confirmed defects

No confirmed application defect was established for a measurement that has valid source data and valid persistence but is hidden by retrieval or frontend mapping.

Specifically:

- No key mismatch: all 64 backend contract keys exist in the Dart `measurementRows` map.
- No stale fallback was confirmed for the affected residential keys; `location_intelligence_panel.dart::_fallbackMeasurements` does not contain residential fallback values.
- Properties 316 and 11992 have 69/69 displayed rows measured and genuine scores/explanations in the service-level projection.
- No `failed`, `stale`, or indefinitely `pending` enrichment queue rows were found.

## Suspected defects / unresolved investigations

1. Worker readiness in the running application could not be authenticated. Current evidence shows `pending_jobs=0`, so no current measurement impact is established.
2. Actual rendered UI values could not be captured; UI expectations are inferred from source mapping only.

## Measurement semantics

- Missing value: `value: null`, state `unavailable` / `not_calculated`; never displayed as zero.
- Genuine measured zero: numeric `0`, state `validated` or `calculated_unvalidated`.
- District socioeconomic rows are display-only and not model inputs.
- Environmental information is unsupported, not a failed calculation.
