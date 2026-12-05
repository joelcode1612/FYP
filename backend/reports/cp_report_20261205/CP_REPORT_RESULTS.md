# CP-REPORT results — 5 December 2026

## Compiler root cause

The original error is reproducible without any application imports. `build_web_compilers 4.8.0`, `lib/src/dart2js_bootstrap.dart:104–109`, passes the scratch directory to Dart 3.12.2 as `--multi-root=<path>`, together with the virtual URIs `org-dartlang-app:///.dart_tool/package_config.json` and `org-dartlang-app:///web/main.client.dart`.

The execution host's default Windows temporary path contains `#!sandbox`. An independent identical-program comparison passed with a plain root and failed with a root containing `#`, returning the exact original unknown-scheme errors. The failure therefore precedes application source analysis; the missing-main message is secondary. Cache cleanup alone did not resolve it. The compiler emitted handled diagnostics, not an uncaught stack trace; none is invented here.

The smallest persistent correction is `fyp_jaspr_web/tool/build_release.ps1`: use `LOCALAPPDATA/Temp/sitewise-release-build` only during compilation and restore TEMP/TMP in finally. Run with `-Clean` once to discard cached failure results. No package versions, SDK, dependency constraints, report components or backend database settings were changed in this continuation.

The successful diagnostic build used the existing cached build_runner entrypoint, release mode, the same temporary-directory override and `dart2js_args=["--minify","--verbose"]`. The wrapper uses the ordinary `dart run build_runner` entrypoint; its PowerShell syntax was checked. The complete wrapper command was not separately rerun after the successful equivalent build.

## Actual environment

| Item | Verified value |
| --- | --- |
| Repository | C:\Users\Lenovo\AndroidStudioProjects\FYP |
| Branch / HEAD | merge_jed_branch_2 / c71e53c9c4a37de1a00a645b8b97a14eaca6a3a3 |
| Flutter / Dart | 3.44.6 / 3.12.2; installed Flutter matches .fvmrc |
| Jaspr CLI / Jaspr | 0.23.5 / 0.23.5 |
| build_runner / build | 2.15.1 / 4.0.7 |
| build_web_compilers / analyzer | 4.8.0 / 12.1.0 |
| frontend_server_client / scratch_space | 4.1.0 / 1.2.2 |
| Compiler SDK constraint | >=3.7.0 <3.13.0-z; includes installed Dart |
| Workspace | Root pubspec.yaml, pubspec.lock, shared package resolution |
| Unified launcher | run-sitewise.cmd invokes run-sitewise.ps1; default port 8090 |
| Other launcher | Start-SiteWise-All.ps1 still refers to 8093; not the observed running origin |
| Frontend directory | fyp_jaspr_web/build/jaspr, also backend frontend.py default |
| Primary and resolved analytics database | localhost:5432 / Final_Location_Analysis |
| EE-01 / explanation-store / publication DSNs | Unconfigured in locally loaded settings |
| Startup schema creation | False |

Do not import the handoff desktop's PostgreSQL 5544 profile or generated deployment directories. The configured analytics URL resolves to the primary target when unset; this is existing settings behavior, not a change made here.

## Release evidence

- Full release build: PASS; build_runner reported 72 seconds and three written outputs.
- Compiler: 19,303,191 input bytes to 1,968,773 JavaScript characters in 34.5 seconds.
- Bundle: `fyp_jaspr_web/build/jaspr/main.client.dart.js`, 1,968,773 bytes.
- SHA-256: `63cf640f5d9d0c7d9ee1d04fc4bcb72ae68e6593a2b4004f2e78e8dc71cf166d`.
- Both restored label strings found in the resulting bundle.
- pubspec.yaml, member pubspec.yaml and pubspec.lock remain unchanged.
- Earlier targeted regression evidence: 18 passing explanation-binding tests and no static-analysis issues in the two report production files.

Logs: `release_verbose.log` (original failure and exact invocation), `release_safe_clean.log` (separate project-scratch permission failure), `release_local_temp.log` (successful full release), `uri_safe.log` and `uri_fragment.log` (standalone comparison). `BUILD_AND_RUNTIME_RECEIPT.json` records the bundle digest and current scope.

## Runtime and browser acceptance

| Criterion | Status | Actual evidence |
| --- | --- | --- |
| Backend health | PASS | Browser navigation to 127.0.0.1:8090/health returned {"status":"ok"} |
| API registration | PASS | Browser-read OpenAPI contains 342 paths and report, report-composition and question-charts endpoints |
| Frontend serving | PASS | Existing signed-in app reloaded after successful build and opened a report |
| Served bundle equals build byte for byte | BLOCKED | Local socket requests return Windows 10013; browser asset bundling rejects JavaScript assets. Only local build hash is verified |
| Seven-section structure | PASS | Exactly seven numbered section headings read from the actual report DOM |
| Approved presentation reference | PASS for observed draft | Existing rail, cover, numbered sections, cards and unavailable states retained; no redesign |
| Desktop layout | PASS for observed draft | 1440px viewport; document width 1425px; screenshot displayed in the task |
| Tablet layout | PASS for observed draft | 1024px viewport; document width 1009px on initial read; screenshot displayed again after reload |
| Mobile | OUT_OF_SCOPE | Owner removed the requirement; no mobile changes made |
| Print preview | BLOCKED | Click attempted; automation timed out during native print interaction. Screenshot did not expose preview; Escape returned to the app. CSS print rules are present, but print acceptance is not claimed |
| Both label fixes, source/test and built bundle | PASS | Existing regression tests and literal strings in compiled bundle |
| Both label fixes, populated live report | BLOCKED | No eligible current question/measurement data could be read to exercise those branches |
| Questionnaire charts / persisted LLM readback | BLOCKED | Evidence-reader configuration missing; no historical counts substituted |
| NOT_SHOWN / insufficient-evidence distributions | BLOCKED for current live record | No current measurement set available; unshown regression is tested but not a live respondent-path demonstration |

Current report assessment: `8a1b24f8-68fd-4113-aca2-7fc5542c52d2`, property `EP-01875`. Initial browser read showed revision 23 and an unreadable questionnaire store. After reload, the report returned `NO_M2_LINK` / no current M2 confirmation. This changed readback is recorded, not interpreted as deletion or repaired by inventing a link. Actual current database row counts and historical snapshot identities remain unverified.

Read-path trace: `AssessmentService._load_m2_confirmations` queries owner-bound links, current confirmed revision and matching confirmation snapshots through `m2_session_for`. It degrades read failures to absent confirmation. `ReportBusinessDescriptionService.for_assessment` uses `AssessmentLinkService.resolve(create_if_missing=False)`. An absent or unreadable link must be distinguished using an authorized database read before any data repair.

Independent configuration blocker: `customer_questionnaire.build_ee01_service` refuses an empty EE01_DATABASE_URL with `EE01_DATABASE_TARGET_UNVERIFIED`; it requires the existing `p1_ee01_runtime` principal. Explanation-store configuration is also empty. No primary/admin credential fallback, role provisioning or privilege changes were introduced.

## Remaining boundaries

Continue by verifying the existing authorized evidence-reader configuration and exact owner-bound M2 link on this database. Direct database and socket-level verification are blocked in the execution host; browser health confirms the app itself is reachable. Do not treat unknown counts as zero. Existing role credentials must be provisioned through the normal local configuration, not guessed or copied from another desktop.

No new migration, paid model execution, publication, synthetic respondent write, admission or report redesign was performed. No broad CP-REPORT completion claim is justified until the outstanding data-binding, served-byte and print checks pass.
