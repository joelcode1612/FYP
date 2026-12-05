# Report redesign continuation — 5 December 2026

## Verified baseline

- Local checkout: `C:\Users\Lenovo\AndroidStudioProjects\FYP`.
- Branch: `merge_jed_branch_2`; HEAD: `c71e53c9c4a37de1a00a645b8b97a14eaca6a3a3`.
- Both extracted reference packages read from `report_redesign_reference/`.
- Seven report presentation sections already exist; the nine-section backend contract is not a reason to redesign or replace composition.
- Existing report CSS contains responsive and print rules. See the CP-REPORT continuation below for later browser checks.

## Restored pending changes

Applied only the three frontend/test file changes from the checkpoint patch, after `git apply --check` succeeded. No catalogue changes from that patch were applied.

- NOT_SHOWN with NO_RESULT now explains that no distribution was collected and that this is not zero demand.
- Technical summary describes per-question LLM, offline fixture and unavailable provenance accurately.
- Added the corresponding unshown-question regression test.

## Verification

| Criterion | Status | Evidence |
| --- | --- | --- |
| Checkpoint branch and commit | PASS | Current Git readback matches handoff |
| Seven section identities | PASS | overview, business, evidence, customer-research, questionnaire, summary, methodology |
| Explanation binding regression | PASS | 18 tests via cached Dart test runner |
| Static analysis of two production files | PASS | No issues found |
| Release build | PASS | URI-safe local temporary directory; 72-second release build; bundle SHA-256 63cf640f5d9d0c7d9ee1d04fc4bcb72ae68e6593a2b4004f2e78e8dc71cf166d |
| HTTP application availability | PASS in browser | 8090 health returns status ok; earlier shell failures were access denied, not proof of server absence |
| Handoff-specific deployment profile | NOT_APPLICABLE | Actual unified launcher serves fyp_jaspr_web/build/jaspr directly; do not import the other desktop profile |
| Signed-in report and 23 charts / 20 LLM explanations | NOT_TESTED | Historical checkpoint counts are not current local acceptance evidence |
| Desktop and tablet appearance | PASS for observed draft | Seven headings; desktop 1440px and tablet 1024px screenshots captured; no page overflow at those sizes |
| Mobile appearance | OUT_OF_SCOPE | Owner explicitly removed mobile report acceptance |
| Print appearance | BLOCKED | Print command attempted, but browser automation could not inspect native print preview; Escape returned to the report |

No new database migration, paid model execution, respondent write, publication or report admission was performed. Preserve historical synthetic provenance and legitimate O03/O05 evidence gaps.

## CP-REPORT continuation

Original compiler error reproduced with a standalone trivial Dart program: a normal multi-root path compiles, while an otherwise identical root containing `#` returns the exact org-dartlang-app unknown-scheme diagnostics. The execution host's default TEMP contains `#!sandbox`. SDK and lockfile changes are unnecessary.

Using the normal local temporary directory `LOCALAPPDATA/Temp/sitewise-release-build` produced a successful full build. A prior attempt to place scratch inputs under the project's `.dart_tool` hit a separate Windows access-denied error and is not the recommended build path. `fyp_jaspr_web/tool/build_release.ps1` scopes TEMP/TMP to the tested location and restores them afterward; `-Clean` invalidates a previously cached failure.

Detailed current environment, acceptance register and remaining blockers: `cp_report_20261205/CP_REPORT_RESULTS.md`. Verbose failure, successful build and standalone probe logs are retained beside it. A socket-level served-bundle hash remains unverified because the execution host denies local socket access and the browser asset exporter excludes JavaScript.
