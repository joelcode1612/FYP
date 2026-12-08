# Final E2E Readiness Report — Revision 2

**Owner reference:** `#145` · **Date:** 2026-12-09 (rev 2, supersedes rev 1)
**Branch:** `merge_jed_branch_2` · **HEAD:** `09054088`
**Supersedes:** revision 1 of this file, which classified the application `BLOCKED_BY_HOST_ENVIRONMENT`. That classification is **withdrawn** — the host fault cleared.

---

## 1. Classification

```
READY_FOR_OWNER_E2E_TEST — NON-ADAPTIVE PATH
```

All runtime technical prerequisites now pass. One authorised change remains outstanding — the prompt-version migration — which blocks **only** adaptive QG/AR dispatch, not the rest of the workflow.

`READY_FOR_OWNER_AUTHORIZATION` is not the correct label, because the remaining items are execution decisions (paid calls, publication), not blockers to testing.

## 2. CP01 — Database recovery: PASS

No reboot occurred (uptime 17.35 h). The instance was already running and healthy; the earlier backend-spawn fault cleared after the clean shutdown.

| Check | Result |
|---|---|
| Process state | postmaster PID 2496, pidfile status `ready`, 24 processes |
| Server log | clean start 04:00:26; **0 reinitialisations, 0 exit-code-5 events** |
| Connectivity | `Final_Location_Analysis \| postgres \| 18.4 \| UTF8` |
| Repeated connections | 3 sequential, distinct backend PIDs 9220 / 13316 / 29340 |
| Extensions | postgis 3.6.2, postgis_raster 3.6.2, postgis_topology 3.6.2, pgrouting 4.0.1, hstore 1.8, pgcrypto 1.4, fuzzystrmatch 1.2 |

Recovery was **not** declared on the basis of port 5432 listening; every item above is a measured result.

## 3. CP02 — Backend startup: PASS

| Check | Result |
|---|---|
| `validate_manifest()` | passes; 11 artifacts, 0 non-OK, no missing dependency |
| Backend start | `run-sitewise.ps1` → uvicorn on 127.0.0.1:8090 |
| `/health` | **200**, `status: ok`, generation status `QG-RECONCILIATION-UNKNOWN-OUTCOME/6` |
| `/api/v1/health` | **200**, `database: ok`, `panorama_worker: running`, `explanation_worker: running`, `queue_missing: {}` |
| Frontend bundle | served SHA-256 `e0dfab30018e9b84` **=** build SHA-256, 11,262 bytes, byte-identical |

Readiness is `ok`, not `DEGRADED` — better than the state recorded in `SITEWISE_STARTUP_GUIDE.md` §10.

## 4. CP03 — Migration review: prepared, not applied

| Finding | Detail |
|---|---|
| Adopted adaptive prompt | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2` — **69 characters** (`prompts.py:1379`) |
| Base prompt | `…-P05-QUALITY-1` — **64 characters** (`prompts.py:1353`), a **distinct registration, not a truncation** |
| Binding constraint | exactly three columns: `m2_qg_authorizations`, `m2_qg_candidates`, `m2_qg_consent_grants` `.prompt_version` = `varchar(64)` |
| ORM / schema / validator limits | **none** — no `String(64)` on `prompt_version`, no `max_length=64`, no `len(prompt_version)` guard, no `[:64]` slice anywhere |
| Write path | parameterised SQL (`:prompt_version`), no application-side truncation |
| Current data | `max(length(prompt_version)) = 64` — the column is **at its ceiling** |

**New finding — a second, tighter bound.** `measurement_version` is `varchar(32)` in both `m2_qg_authorizations` and `m2_qg_candidates`. Current maximum stored length is 9 (`1.0-SIMQG`), and the registered constant `SECTION_A_MEASUREMENT_VERSION` is 28 characters. There is **4 characters of headroom**. If an adaptive measurement version exceeds 32, dispatch will fail *after* the prompt-version migration is applied. The approved migration does not address this. It should be confirmed before the migration is treated as sufficient.

## 5. CP05 — Browser verification: substantial PASS

Live, authenticated Chrome session at `http://localhost:8090`.

| Surface | Result |
|---|---|
| Stage 4 adaptive preparation panel | **VERIFIED** — "Adaptive Questionnaire / Preparing", readiness panel, question counters, `Continue to Stage 5` correctly disabled until questions are ticked |
| QG consent gate | **VERIFIED** — modal lists objectives O01–O06, 10 requested questions, provider `tokenharbor.ai`, model `deepseek-v4.1-flash-1017`, 27 calls, explicit approval checkbox |
| Assessment List | **VERIFIED** — "Assessments (10)", rows with ID, status, `3/5 stages · 2 remaining`, progress 60%, current stage "Question Development" |
| Assessment List → View report | **VERIFIED** — action present and functional |
| Assessment Report rendering | **VERIFIED** — renders "Business Demand Suitability Report", sections 01–04, `Draft report · evidence withheld`, `Assessment in progress`, `Preferences confirmed · r14`, `Report assembled 2026-12-08 20:18`, Print/Save PDF |
| Stage labels | `Property Selection → Business Description → Research Objectives → Question Development → Questionnaire Publication`, 5/5 = 100% |

**The report correctly withholds evidence.** "Draft report · evidence withheld" matches the database finding that 0 of 63 EE-01 snapshots are report-admissible (56 `WITHHELD_NOT_AUTHORIZED`, 7 `NOT_SHOWN`). UI and database agree — a genuine cross-layer confirmation, not a claim.

**Defect confirmed (reproducible).** Deep-linking to the report is broken:

- `?stage=assessment_report&id=MD-01755` → renders **Questionnaire Publication**
- `/entrepreneur/assessment-report?id=MD-01755` → renders the **Assessment List**

Only the List's **View report** action reaches the report. This is a routing defect, not a report-generation defect. It is the same discrepancy previously recorded in the checkpoint documents — now reproduced independently.

**Observation.** A live QG generation campaign entered "Approving…" / "Generation activity is running…" during this session, with 27 executable calls against `deepseek-v4.1-flash-1017`. **I did not initiate, approve or cancel it**, and I did not click the approval control. No database write resulted at the time of checking (`m2_qg_authorizations` remained at 371 rows).

## 6. CP04 — Corrections to the previous six reports

Each correction is applied in the report it affects; recorded here for traceability.

| # | Correction | Effect |
|---|---|---|
| 1 | **Readable ≠ intact.** Prior reports used "verified" for what were readable `SELECT` results under single-user mode. No `pg_amcheck`, no page-level integrity check, no constraint validation was run. | Scope narrowed to "readable records" everywhere |
| 2 | **`ml_explanation_cache` is not established as the Explanation Engine's authoritative store.** It was assumed from a table-name match. No code path was traced to prove the report builder reads from it. | Explanation binding downgraded from VERIFIED to **UNVERIFIED** |
| 3 | **Equal counts ≠ one-to-one binding.** 11 receipts and 11 snapshots agreeing is a cardinality coincidence; no join proved each receipt maps to exactly one snapshot. | "Three-way agreement" claim **withdrawn** |
| 4 | **Denominator source was inferred, not proven.** I offered "cutoff or screen-out" without reading per-snapshot `cutoff` values. | Restated as **undetermined** with the two candidate hypotheses |
| 5 | **Stage 1 is "Property Selection".** Not "intake/objectives". | Terminology corrected in the handoff inventory |
| 6 | **No unique constraint proposed.** I recommended adding `cq_campaigns.assessment_id UNIQUE` without establishing the business rule. Actual schema enforces `release_id` UNIQUE; whether one-campaign-per-assessment is required was never established. | Recommendation **withdrawn**; recorded as an open question for the owner |
| 7 | **Synthetic ≠ genuine.** The reference release is `source_class = SYNTHETIC_FIXTURE`. All verified respondent data is synthetic technical evidence. | Labelled throughout; no genuine-respondent inference |
| 8 | **ERD totals were internally inconsistent.** Header said "4 confirmed, 3 stale, 1 unverifiable"; the table showed 5 confirmed, 2 stale, 1 stale-by-topology. | Recomputed: **5 confirmed, 2 stale, 1 stale-by-topology, 8 checked** |
| 9 | **Capability ≠ adopted policy.** The adaptive prompt is *registered* and the flag *can* be true, but the live dispatch used the **64-character base prompt**. Registration is not adoption. | Distinction stated explicitly |

## 7. CP06 — Checkpoint reconciliation

| Document | Change |
|---|---|
| `FINAL_E2E_READINESS_REPORT.md` | this revision — classification changed |
| `EE01_EXPLANATION_DB_VERIFICATION.md` | corrections 1, 2, 3, 4, 7 applied |
| `ERD_CONSISTENCY_VERIFICATION.md` | corrections 6, 8 applied |
| `FRONTEND_HANDOFF_INVENTORY.md` | correction 5 applied; report-rendering gap closed |
| `MIGRATION_APPROVAL_REQUEST.md` | CP03 findings added, incl. `measurement_version varchar(32)` |
| `RECONSTRUCTED_TASK_REGISTER.md` | `EX-02`, `UI-05`, `PL-02`, `PL-01` moved to verified |
| `FRESH_ASSESSMENT_E2E_PLAN.md` | unchanged scope; A1–A6 now demonstrably passable |

## 8. Remaining blockers and owner actions

| # | Item | Type |
|---|---|---|
| 1 | Apply `20261208_01_adaptive_prompt_version_length.sql` after backup | owner authorisation — blocks adaptive QG/AR only |
| 2 | Confirm `measurement_version varchar(32)` headroom before relying on the migration | decision |
| 3 | Authorise paid QG / AR / explanation calls | owner authorisation |
| 4 | Authorise questionnaire publication | owner authorisation |
| 5 | Report deep-link routing defect | implementation defect — not owner acceptance |
| 6 | Explanation store authority unproven | verification gap |
| 7 | Review the 4 unreviewed working-tree changes from the legacy-retirement run | owner review |
| 8 | Assessment performance optimisation, physical DB retirement | deferred by owner |

## 9. Honest summary

The application **runs**, is authenticated, mounts Stage 4 and Stage 5, lists assessments, and renders a report that correctly withholds inadmissible evidence. That is materially stronger evidence than revision 1 could produce.

What is still not true: no fresh assessment has been driven end-to-end by me, so **no E2E pass is claimed**. Adaptive dispatch remains blocked by the unapplied migration. Two verification gaps remain open (explanation store authority, denominator provenance), and one reproducible UI defect (report deep-link) is now documented rather than inferred.
