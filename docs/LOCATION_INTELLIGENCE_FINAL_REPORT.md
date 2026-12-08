# Location Intelligence — Final Targeted Recovery and Verification Report

## 1. Completion status

The targeted recovery and verification checkpoint is complete. The work proceeded directly without an intermediate approval gate, as requested.

- No destructive operation was performed.
- No model artifact, feature definition, scoring formula, or 70%/30% recommendation weighting was changed.
- No unrelated module was modified.
- No new geographical dataset, environmental source, or Google Maps integration was introduced.
- No global recalculation or retry operation was triggered.
- No database record was manually rewritten.

## 2. Implemented fix

The only source change made in this checkpoint was in:

- `fyp_jaspr_web/lib/shared/presentation/components/ui.dart`

Two Jaspr static-analysis findings in the `UiLoading` component were corrected by replacing null-check spreads with null-aware elements:

- `if (classes != null) classes!` → `?classes`
- `if (attributes != null) ...attributes!` → `...?attributes`

`ui.dart` is a direct dependency of `location_intelligence_panel.dart`, which imports `package:sitewise_jaspr_web/shared/presentation/components/ui.dart`.

Targeted analysis after the fix:

```text
Analyzing location_intelligence_panel.dart, verification_detail_view.dart, ui.dart...
No issues found!

Analyzing property_verification.dart, location_analysis_rules.dart...
No issues found!
```

A full `dart analyze lib` still reports pre-existing warnings and lints in unrelated assessment modules. They were deliberately left untouched under the scope restriction.

## 3. Data-flow verification

The database → backend → API → frontend chain was verified for the four requested properties.

| Property | Condition | Coverage | Stored values exposed by API | Hidden valid values | Score | SHAP contributions |
|---|---|---:|---:|---|---:|---:|
| 316 | research-linked / complete | 69/69 | 64/64 | 0 | 0.6457396629670605 | 64 |
| 11992 | complete reference | 69/69 | 64/64 | 0 | 0.08741093050482532 | 64 |
| 598 | incomplete residential | 61/69 | 56/56 | 0 | 0.06891931483012456 | 64 |
| 464 | incomplete residential | 61/69 | 56/56 | 0 | 0.02174156651117425 | 64 |

Result: no valid stored measurement was hidden by the API projection, and no measurement was shown unavailable while a validated value existed.

### Recovery decision

No additional measurement recovery was implemented because none was justified:

- Properties 316 and 11992 already expose all valid measurements.
- Properties 598 and 464 have 8 residential measurements with no persisted value. Their source probe shows `res_count = 0` with only 5 and 7 total buildings in the 500 m ring, below the locked validation rule's `any_building >= 10` zero-confidence gate.
- These residential gaps are genuine source/validation exclusions. Fabricating zero values would violate the model's missing-value contract.

## 4. Category verification

| Category | Result |
|---|---|
| Population | 4/4 current for all four properties; 500 m and 1 km verified in UI for 11992. |
| Age distribution | 12/12 current; genuine values rendered for 500 m and 1 km. |
| Competition | 10/10 current; F&B counts verified in database/API and UI. |
| Demand generators | 14/14 current; nearby facilities rendered in detailed location data. |
| Accessibility | 8/8 network and 5/5 transit categories current for complete properties. Unavailable individual fallback fields such as “Bus stops · 500 m walk” remain explicit unavailable, not zero. |
| Transportation | Current transit and walk-network features exposed; walk distance and transit features verified in UI. |
| Residential | Current for 316/11992; explicitly unavailable for 598/464 under the locked validation gate. |
| Socioeconomic | District household income/expenditure/Gini/poverty fields rendered from DOSM `district_context`; display-only, not model inputs. |
| Environmental information | Remains explicitly unsupported/unavailable; deferred by instruction. |

## 5. LSPM / SHAP verification

For all four target properties:

- The persisted score exactly matched a fresh targeted inference using the authoritative `Expanded64_v2` artifact.
- `model_sha256` matched the runtime model checksum.
- `feature_digest` matched the validated vector digest.
- 64 SHAP contributions reconstructed the persisted score within floating-point tolerance.
- Properties 598 and 464 used the existing imputable-missing-value path for residential features; no required input was missing and no fabricated measurement was introduced.

Verified scores:

```text
316   : 0.6457396629670605
11992 : 0.08741093050482532
598   : 0.06891931483012456
464   : 0.02174156651117425
```

## 6. Regression testing and build

| Check | Result |
|---|---|
| Focused backend suite (age raster, enrichment, Expanded64 consolidation, recovery) | 44 passed |
| Targeted Jaspr/static analysis | No issues |
| Shared logic analysis | No issues |
| Jaspr build | Succeeded; output written to `fyp_jaspr_web/build/jaspr` |
| Backend health | HTTP 200 on `127.0.0.1:8090` |
| Authenticated admin UI | Verified in browser |

## 7. Actual frontend verification

The served Jaspr interface was opened with an authenticated administrator session for property 11992.

Confirmed on screen:

- The Measurement Recovery panel and its three buttons are absent.
- “Location suitability” displays the genuine score **8.7 out of 100**.
- “What influences this score” displays positive and negative SHAP contributions, including:

  - Age 35–49 · 500 m: `-0.231`
  - Age 25–34 · 500 m: `-0.221`
  - Age 0–14 · 1 km: `+0.204`
  - Age 0–14 · 500 m: `+0.197`

- “Household and income” displays DOSM district information, including median monthly household income.
- Detailed location data renders population, competition, demand, transport and parking values, including explicit measured zeros where applicable.
- The 500 m / 1 km selectors are present.
- Selecting 1 km updated radius-dependent values immediately:

  - Population: `34163.60`
  - F&B businesses: `18`
  - Residential buildings: `2407`
  - Parking facilities: `24`
  - Age distribution values for 1 km changed accordingly.

- The suitability score remained **8.7** after the radius change, confirming that the score and SHAP explanation are not incorrectly treated as radius-dependent.
- No full application reload was required.

Properties 598 and 464 were verified through database, service projection and API mapping. Their 8 residential rows remain explicitly unavailable; no valid value was hidden.

## 8. Remaining limitations

1. Individual rendered UI screenshots for properties 598 and 464 were not captured; their absence is not a data-flow finding.
2. The authenticated worker-endpoint response was not captured in this checkpoint. Queue inspection showed no pending Expanded64 jobs, so no current measurement blockage was established.
3. Environmental/flood information remains unsupported by design and was deferred.
4. Pre-existing analyzer warnings in unrelated assessment modules remain unchanged under the scope restriction.
5. No new residential dataset was provisioned; genuinely sparse residential areas remain unavailable.

## 9. Files modified in this checkpoint

- `fyp_jaspr_web/lib/shared/presentation/components/ui.dart`

No backend source, model artifact, schema, dataset, recommendation weighting or unrelated frontend module was modified in this checkpoint.

## 10. Final conclusion

The requested targeted recovery and verification is complete. The frontend dependency analysis issue was fixed, the data flow was verified end to end, genuine model predictions and explanations were confirmed, valid measurements are displayed, and genuinely unavailable residential/environmental measurements were preserved without fabrication. The remaining items are explicit limitations or deferred work, not unresolved defects in the targeted Location Intelligence flow.
