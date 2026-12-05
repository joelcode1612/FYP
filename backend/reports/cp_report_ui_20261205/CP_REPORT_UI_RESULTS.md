# Questionnaire-based report implementation — 5 December 2026

## Result and acceptance boundary

Report presentation and report-inventory projection are implemented and release-compiled. Live evidence acceptance is **not complete**. The selected target is the existing Kota Damansara assessment `25f6e217-4b00-476c-85ef-69ac2eb5c523`, property `MD-01755`. Its confirmed BCB was last verified in the signed-in application at revision 14; that number is not assumed to remain current for any mutation.

No replacement assessment, association, evidence row, migration, LLM request or report-admission decision was created. The corrected build wrapper and dependency versions are retained.

## Reference versus implementation

| Area | Approved reference / owner correction | Implementation |
| --- | --- | --- |
| Document | Seven sections, navy cover, sticky contents rail | Existing structure retained |
| Section 04 | Research objectives and questionnaire scope | Release-derived objective references, inventory count, formats and release identity; existing participation measurements remain separate |
| Section 05 | Questionnaire-based results | One numbered card per published question, in persisted manifest order; no objective headings or objective narrative wrappers |
| Question content | Stem, response format, measured distribution, valid denominator, finding, interpretation, implications, limits and provenance | Shared card for permanent/additional items; existing ChartSpec renderer and explanation bindings reused |
| Objective metadata | Keep canonical design/measurement purpose | Per-question objective ID, construct, explicit measurement-intent ID when supplied, published version and question purpose retained |
| Unknown/held question | Must not disappear or become zero demand | Explicit states retained; a released unsupported contract gets an unavailable card |
| Missing inventory | Must not invent a released questionnaire | Unverified registry catalogue no longer substitutes for the published inventory |
| Print and responsive styling | Retain existing support | Existing styles retained; question cards use a single ordered column |

The reference `index.html`, `report.css` and `IMPLEMENTATION.md` were inspected. Fresh reference-versus-implementation screenshots could not be captured: the browser rejected the local file protocol and subsequent SiteWise browser-control attempts were disconnected/timed out. No alternate server or browser workaround was used to circumvent that refusal. Earlier screenshots of the same assessment establish its prior BCB readback, not acceptance of this new implementation.

## Implementation details

1. `services/report_question_inventory.py` projects the verified immutable release. It preserves interleaved fixed/generated order, refuses duplicate identities and retains unsupported released items explicitly. It grants no measurement authority.
2. `api/v1/customer_questionnaire.py` applies that projection after existing manifest/assignment checks and per-question measurement/explanation reads. Failed release resolution exposes no invented baseline inventory. The existing `question-charts/1` envelope is retained with additive metadata.
3. `question_charts.dart` retains release identity and question metadata. Incomplete/duplicate inventories and declared-count mismatches are refused instead of silently shortened.
4. `assessment_report_view.dart` renders the register once. An admitted single-chart fallback no longer duplicates a question already represented by the register. Objective references are displayed in Section 04. Section 05 iterates the supplied canonical array directly.
5. Question cards retain charts independently of explanation availability. The key measured finding describes stored per-question option counts/shares, never an objective score or inferred demand. Missing implications are stated explicitly.
6. Preview charts must match question, campaign and available version bindings. Narratives require a validated persisted result and the exact chart context hash. Offline synthetic prose additionally requires the selected snapshot identity; it remains clearly separate from genuine LLM readback.

Research-objective approval, O01–O06/AO01–AO07 definitions, QG, applicability, coverage policies, EE-01 numerical contracts and adaptive-routing execution were not changed. There is no new objective composite, weighting, pooled percentage or objective-level explanation requirement.

`chart_spec_view.dart`, `report_page.dart`, `report_composition.dart` and `report_composition.py` were inspected and retained: the shared chart renderer already owns chart formats/denominators; ReportPage is a separate property-evaluation route; composition owns backend availability, evidence and R01–R12 identities rather than the presentation grouping. No second composition contract was added.

## Modified implementation and tests

- `backend/src/sitewise/services/report_question_inventory.py` — new pure release projection.
- `backend/src/sitewise/api/v1/customer_questionnaire.py` — report inventory order/metadata and verified-release handling only.
- `fyp_jaspr_web/lib/features/assessment/data/question_charts.dart` — metadata, inventory validation and persisted explanation checks.
- `fyp_jaspr_web/lib/features/assessment/presentation/pages/assessment_report_view.dart` — Section 04 scope and Section 05 independent cards.
- `fyp_jaspr_web/web/sitewise_assessment_report.css` — ordered card column, scoped to the report.
- `backend/tools/tests/test_report_question_inventory.py` — six hermetic projection tests.
- `fyp_jaspr_web/test/question_charts_register_test.dart` and `question_chart_explanation_binding_test.dart` — ordering, cardinality, held narratives and binding regressions. Borrowed Q05 specs in old Q01 fixtures were made internally consistent; production identity guards were not weakened.

The parallel readback investigation added `backend/tools/cp_report05_readonly_audit.py`. It uses existing settings, enforces read-only database transactions, inspects schema/role metadata through the primary administrative connection and checks research data only through restricted principals. It never provisions credentials or substitutes admin credentials for EE-01/explanation runtime reads.

## Validation and build

| Check | Result |
| --- | --- |
| Frontend question/binding and report regression suites | **68 passed** across five files |
| Backend release inventory suite | **6 passed**, `--noconftest`; no database setup |
| Dart analysis, changed production model/view | **No issues found** |
| Python compilation, changed report projection/API and audit script | PASS |
| Diff whitespace check | PASS |
| Release build | PASS, **81 seconds**, three outputs |
| Bundle | 1,974,772 bytes, `fyp_jaspr_web/build/jaspr/main.client.dart.js` |
| Bundle SHA-256 | `29d27913e68f80cdabcc1606e149d3805c3f23ed71be3c97f04bf1d108f4b246` |

The Windows execution host redirected LOCALAPPDATA back under a path containing `#!sandbox` on the first new build attempt. The successful attempt used the already verified ordinary local temporary path explicitly, without changing SDKs, packages or the preserved build wrapper. Full logs and the build receipt are stored beside this report.

## Checkpoint register

| Checkpoint | Status | Evidence / remaining work |
| --- | --- | --- |
| CP01 visual-reference adoption | PARTIAL | Reference/source mapping retained; fresh screenshot comparison blocked |
| CP02 question cards and canonical order | PASS in code/tests; live NOT_TESTED | Tests prove interleaved order, single cards, duplication refusal and unavailable states; actual release unavailable |
| CP03 objective architecture | PASS for scoped change | Registry/approval/QG/coverage unchanged; objectives are Section 04 scope and card metadata |
| CP04 routing and EE-01 | BLOCKED for live acceptance | No engine change; actual exposure/Q/S/A/V cannot be read in this host. All five routing behaviors still need actual adopted-release evidence |
| CP05 question-level explanation | PASS in binding tests; live BLOCKED | Matching validated persisted results accepted; wrong campaign/version/context and invalid prose withheld. Readers unconfigured; no generation attempted |
| CP06 composition and integrated acceptance | PARTIAL | Existing R01–R12 composition retained; release build passes. Backend reload, served-byte comparison, real card counts and screenshots not verified |

## Actual local readback blockers

- Effective primary and resolved analytics target: `localhost:5432/Final_Location_Analysis`.
- Effective EE01_DATABASE_URL and EE01_EXPECTED_DATABASE: empty.
- EE01_EXPLANATION_ENABLED: false; explanation-store URL/database empty and expected port zero.
- Configuration guard probes return `EE01_DATABASE_TARGET_UNVERIFIED`, `EXPLANATION_MODULE_HOLD` and `EXPLANATION_STORE_TARGET_UNVERIFIED`. These are local function probes, not captured HTTP responses.
- A direct database connection from this execution host returns Windows **10013 / permission denied**. The database's schema, roles, grants, current assessment link and row counts therefore remain unverified; no migration requirement is invented.
- Same-account browser readback confirmed a valid existing BCB at revision 14 for the chosen Kota Damansara assessment. Pelangi's NO_M2_LINK result is a different assessment and was not repaired by linking it to Kota Damansara or the old handoff record.
- A fresh backend reload and cryptographic HTTP comparison of the served bundle have not been verified. A successful build alone is not integrated acceptance.

Actual current question, chart, snapshot and explanation counts are **unknown**, not zero and not the handoff's historical numbers. Synthetic evidence remains synthetic and report admission remains governed.

## Required next read-only evidence

Run from the FYP root in an ordinary PowerShell terminal (outside the restricted execution host):

```powershell
.\backend\.venv\Scripts\python.exe backend\tools\cp_report05_readonly_audit.py --assessment-id 25f6e217-4b00-476c-85ef-69ac2eb5c523 --output backend\reports\cp_report05_20261205\LOCAL_AUDIT.json
```

Existing restricted reader credentials must be provisioned through normal local configuration before runtime readback can be restored. Do not put passwords in chat. If the diagnostic establishes missing objects or grants, review the exact migration requirement separately before applying anything. Do not regenerate historical explanations.

Mobile customer questionnaire and adaptive-routing acceptance remain **in FYP scope**. Only mobile report-layout testing is excluded by the owner.
