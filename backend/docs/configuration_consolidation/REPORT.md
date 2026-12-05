# Configuration consolidation — checkpoint results

Reference: `merge_jed_branch_2`, `c71e53c9c4a3`. Stage 5 layout work was skipped
as requested; the later Stage 5 card request is recorded separately.

## CP-01 — PASS: retired BDJ configuration and execution

Before: mounted legacy BDJ execution endpoints selected findings/objective arms
and depended on deployment artifact pins. New assessments already use the exact
authorized Restored V3 policy and deterministic confirmation-bound evaluation.
After: the legacy BDJ generation, decision/admission/readmission and evaluation
POST routes are absent. Historical GET routes, result decryption, prompt/rule
definitions, proposal/decision/admission records and provenance remain.

Removed settings: `PROJECT1_BDJ_CONTRACT`, all declared `PROJECT1_RULES_M2V2_*`,
`PROJECT1_OBJECTIVE_PROMPT_*`, `PROJECT1_ISSUE_POLICY_*`. They were also removed
from local `.env` and `.env.example`. No active source or example requires them.
Historical contract readback now derives the arm from persisted attempts rather
than a deployment selector. No research record or schema was deleted.

Removed files:

- `backend/src/sitewise/project1/artifact_adoption.py`
- `backend/src/sitewise/project1/model_assisted.py`
- `backend/src/sitewise/project1/ruleset_resolver.py`
- `backend/src/sitewise/services/bdj_synthetic_execution.py`
- `backend/scripts/cp03d_bdj_execution.py`
- `backend/scripts/cp03d_bdj_uncertainty.py`
- `backend/scripts/serve_project1.py` (obsolete dedicated-target launcher)
- `backend/tests/project1/test_model_assisted_route.py`
- `backend/tests/project1/test_m2_bdj_execution_bridge.py`
- `backend/tests/m2_bcb/test_g1_bdj_connected.py`
- `backend/tests/m2_bcb/test_g2_bdj_output_connected.py`

Modified shared consumers: `backend/src/sitewise/api/v1/{m2.py,
project1_workflow.py,project1_objective_proposals.py}`, `core/config.py`,
`services/{m2_bdj_execution.py,stage3_completion.py,assessment_progress.py}`.
Only retired dispatch-specific tests were removed from the surviving
`tests/project1/test_result_store.py` and
`tests/project1/llm_campaign/test_llm01_preparation.py`; result encryption and
historical readback tests remain. Shared QG target guards were retained.

The complete tracked reference consumer inventory, including dated tools,
reports and historical records, is in `dependency_audit.json`. Dated reproduction
scripts and historical reports are evidence, not current deployment requirements.

## CP-02 — PASS: one M2/BCB connection target

Before: local M2, analytics and main URLs had identical endpoints and credentials;
the separate M2 setting could drift. The expected M2 name had a machine-specific
default and the instrument override could only restate the active instrument.
After: M2/BCB resolve only `DATABASE_URL`; `M2_DATABASE_URL` and
`M2_DEFAULT_INSTRUMENT_CODE` are removed. New assessment instruments resolve
through `active_m2_policy`. `M2_EXPECTED_DATABASE` is an optional independent
assertion: disagreement with the central URL fails startup, absence derives its
name from that URL. No machine-specific target was added.

`ANALYTICS_DATABASE_URL` remains a legitimate optional analytics source. The local
duplicate was cleared so it derives from the central URL. Separate restricted
role credentials for other research modules remain supported; shared URL
validation now rejects host, port and database drift before connecting.

Modified files: `backend/src/sitewise/core/config.py`,
`db/{m2_session.py,analytics_session.py,targets.py}`,
`project1/database_identity.py`, `api/v1/ai_execution_status_live.py`,
`api/v1/project1_workflow.py`, `repositories/m2_context_bindings.py`,
`services/assessment_link_service.py`, `backend/.env.example`, local
`backend/.env`, `backend/docs/m2_bcb/IMPLEMENTATION.md`, and surviving operator
tools listed in `modified_files.json`.

Owner transactions establish the restricted role before binding the verified
actor, on every transaction including after rollback. Existing RLS, protected
identity, transaction-local GUCs, isolation and ownership predicates remain.
Live read-only evidence: effective role `p1_m2_runtime`, superuser=false,
BYPASSRLS=false, actor bound, four checked research tables have RLS enabled,
and an unrelated random actor sees zero assessments. No database grants changed.

## CP-03 — PASS: artifact metadata separated from authority

Added `backend/src/sitewise/project1/research_artifacts.json` and
`research_artifacts.py`; startup validation is wired in `backend/src/sitewise/main.py`.
The manifest pins Restored V3 definitions/engines, QG and routing prompt content,
and historical ruleset identities. File fingerprints normalize CRLF; prompts
retain their existing canonical content fingerprint. Changed or missing bytes
fail integrity validation. Historical comparisons use the validated manifest.

The manifest is integrity metadata, not adoption evidence. Existing persisted
instrument approval, consent, evidence-catalogue adoption and publication gates
remain authoritative. No approval receipt was generated or inferred. EE-01 and
EGD-CS operational evidence retain their existing separate runtime contracts.

## CP-04 — PASS previously; skipped in this consolidation

The earlier single-view restoration was retained. The later target/publication
card changes preserve `_mainCard()` / `_listView()` and are reported separately.

## CP-05 — FAIL overall; focused checks PASS; full execution BLOCKED

- Hermetic focused suite: **74 passed** (`focused.xml`).
- Broader regression: **163 passed, 6 failed** (`regression.xml`).
- The identical six failures reproduce on the reference commit: five old QG
  wording expectations and EE-01's old 14-field assertion against a 17-field
  schema (`reference-tests.txt`). No scientific rule was changed to mask them.
- Browser: Stage 2 loads saved answers, Stage 3 loads six permanent objectives
  and deterministic research reasons, Stage 4 reads five saved QG questions.
  Existing legacy assessment additional selection remains unavailable.
- Historical activity: 50 records returned, historical BCB versions visible,
  pagination verified from page 1 to page 2 of 9. Historical BDJ/QG metadata
  sources report available. No history was rewritten.
- EGD-CS mechanics pass the focused suite. Live routing, publication and EE-01
  remain constrained by their deployment roles/authority; missing privileges or
  consent were not bypassed to claim end-to-end success. Paid generation,
  publication, fielding and consent writes were not performed for verification.
- Backend restarted successfully. This task did not run destructive database
  operations, migrations or record-cleanup fixtures. Unit checks used
  `--noconftest` to avoid the suite's database-provisioning fixtures.

Evidence directory: `backend/var/configuration_consolidation/` (local, ignored).
Includes JUnit, reference output, read-only security results, Stage 2/3/4/history
DOM snapshots and screenshots. All pre-existing QG, freshness and property-query
changes were retained and excluded from this task's modified-file inventory.
