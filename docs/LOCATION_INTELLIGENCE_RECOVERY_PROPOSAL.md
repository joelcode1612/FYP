# LI-AUDIT-08 — Recovery Proposal (Awaiting Owner Approval)

This proposal is not implemented. It is presented for selective authorisation at LI-GATE-01.

## Measurements requiring recovery

1. **LI-U01 — residential measurements for properties 345, 464, 598, 945, 1129, 1212, 1227, 1234**
   - Measurements: 8 residential rows at 500 m and 1 km.
   - R11 is the default: retain honest `unavailable` state because OSM residential buildings are absent/sparse under the locked validation rule.
   - R09 is optional only if the owner approves a new authoritative residential-building dataset, a revised feature definition, and a separately approved recalculation checkpoint.

2. **LI-U02 — coordinate-less properties**
   - Properties: 11981, 11910, 11905, 11904, 11903, 11902, 11900, 9235, 9234.
   - No measurement recovery is possible until valid coordinates enter through the normal property workflow.
   - R11 until coordinates exist; then normal enrichment, not a manual database rewrite.

3. **LI-U04 — worker readiness evidence**
   - R12: capture the authenticated read-only worker endpoint with an administrator session.
   - No code change is proposed until that evidence shows a real defect.

4. **LI-U05 — rendered UI evidence**
   - R12: capture authenticated UI values for properties 316, 11992, 598, 464 and 11981.
   - No code change is proposed until UI/API mismatches are observed.

## Measurements requiring no change

- Population, age, demand, competition, transit, network and parking for properties 316 and 11992: 69/69 rows measured.
- Residential measurements that already pass the locked validation gate.
- District socioeconomic rows: display-only, correctly outside the model contract.
- Location suitability score and SHAP contributions for properties with valid persisted predictions.
- Environmental information: remain explicitly unsupported/unavailable.
- Model artifacts, scoring formula, feature weights and 70/30 recommendation formula.

## Proposed implementation changes by recovery class

| Class | Change | Files expected to be modified | Dependencies | Risks |
|---|---|---|---|---|
| R09 | Add an approved residential-building source and new calculation path | `backend/src/sitewise/ml/coordinate_features.py`, enrichment service, source-table migration, display catalogue only if labels change | Authoritative dataset, schema migration, owner-approved feature revision | Model compatibility risk; do not mix new source with old artifact without validation |
| R11 | No implementation; retain unavailable state and accurate reason | None | None | None |
| R12 | Evidence capture only | Audit documentation | Administrator session | No application change |

No R01-R08 item is proposed from confirmed evidence in this checkpoint.

## External API requirements

None approved. Google Places/Routes/Geocoding are described only as feasibility options in `LOCATION_INTELLIGENCE_SOURCE_FEASIBILITY.md`.

## Verification and acceptance criteria for any later recovery checkpoint

- Property identity and coordinates unchanged except through normal workflows.
- Coordinate hash and calculation version match the current snapshot.
- Measured zero remains distinguishable from unavailable.
- District socioeconomic values remain display-only.
- Score and explanations remain tied to the same model, feature digest and prediction.
- Property 11992 and another complete property remain unchanged as regression references.
- No query or retry is triggered by opening a tab.
