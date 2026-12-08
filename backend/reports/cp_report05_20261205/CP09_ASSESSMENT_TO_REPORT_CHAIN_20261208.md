# CP-09 — One continuous assessment-to-report workflow

Observed: 2026-12-08 01:37 GMT+8.
Authoritative machine readback: `CP09_ASSESSMENT_TO_REPORT_CHAIN_20261208.json`
(produced by `backend/tools/cp09_assessment_to_report_chain_20261208.py`).

## Single assessment identity (no stitched history)

Every station below is read back from persisted records bound to one identity:

- assessment `362eacd4-ff42-4215-b551-e1242535ed7e` (owner `f56fa3fa…` = jedthj-wm23, revision 17 / confirmed 17)
- campaign `bf18c599-578e-4e33-8d5d-800ad04adc07`
- release `4bf40ae2-6d4a-5995-a964-c164b1f8f710` (read from the campaign binding; guard `release_matches_expected=true`)
- session `28d168c1-832d-4d02-97d7-3b45db38b1a9`
- snapshot `488bc3e8-bdae-438c-993f-833372752b70`

Guard result: `campaign_binds_assessment=true`, `release_matches_expected=true`. No unrelated historical assessment is mixed into this chain.

## The six stations

| # | Station | Authoritative readback | State |
|---|---|---|---|
| 1 | Release | `source_class=ADOPTED`, `manifest_hash=2e45559c…`, `policy_hash=090df873…` | Bound and integrity-frozen |
| 2 | Authority ledger | Three AUTHORIZE events in order: FIELDING `239e72fb…`, MEASUREMENT `a3d5f778…`, REPORT_MAPPING `5bb30688…` | Scopes authorized; `report_admission_granted=false` throughout |
| 3 | Session + receipt | session `state=SUBMITTED`, `consented=true`; receipt `disposition=ELIGIBLE`, `production_admission=ELIGIBLE`, `evidence_disposition=NORMAL_COMPLETE`, `execution_scope=PRODUCTION` | Production submission, normal completion |
| 4 | Measurement | snapshot `q=1, s=1, a=1, v=1`, `scope=PRODUCTION`, `status=WITHHELD_NOT_AUTHORIZED`, fingerprint `c48e0336…` | Substantive answer measured; findings withheld |
| 5 | Explanation candidate | `result_id=c11b995d…`, `execution_kind=DETERMINISTIC_ONLY`, `validation_status=valid`, `authority=CANDIDATE_UNVERIFIED`, `admitted=false`, `report_sections=[R03]`, `model_requested=null`, `run_id=null` | Deterministic candidate only; not a cloud result |
| 6 | Report readback | `status=REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE`, `context_hash=f19398a4…`, findings empty | Context integrity verified; findings withheld |

## Determination

The workflow **runs end to end on a single assessment identity** from adopted release → three scoped authorizations → production fielding and submission → authoritative measurement → explanation candidate → report readback. Each hop is bound by a hash/fingerprint to the next, and the guard proves no cross-assessment stitching.

The chain **deliberately stops at the report-admission gate**:

- `report_admission_granted` is `false` by governed design in `cq_production_authority.py`; there is no API that flips it, and the script does not attempt to.
- Both the measurement snapshot (`WITHHELD_NOT_AUTHORIZED`) and the report readback (`REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE`) are consistent: the measured Q/S/A/V are real, but no finding is emitted because report admission is closed and the explanation candidate is deterministic/candidate-only, not an admitted cloud result.
- The respondent evidence is a **controlled human development pretest** (tabhello1612), not a genuine customer-demand finding. The chain proves technical application execution, not population demand.

This is an honest end-to-end boundary, not a failed workflow and not a fabricated admission. See the CP-02 report (`CP02_PRODUCTION_MEASUREMENT_AND_EXPLANATION_20261208.json`) for the explanation-cloud determination and the CP-05/CP-07 matrix (`CP05_CP07_ADAPTIVE_CAPABILITY_ACCEPTANCE_MATRIX_20261208.md`) for capability statuses.
