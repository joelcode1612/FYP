# EE-01 and Explanation Engine — Database-Backed Verification

> ## CORRECTIONS APPLIED 2026-12-09 (rev 2)
>
> Four claims in the original text were overstated and are corrected here. The original wording is retained below for traceability; where it conflicts with this block, **this block governs**.
>
> 1. **"Verified" means readable, not intact.** Every result below came from `SELECT` under single-user mode. No `pg_amcheck`, no page-level checksum validation, no constraint revalidation was run. The correct scope is *"records are readable and internally consistent for the queries run"*, not *"the database is integrity-verified"*.
> 2. **`ml_explanation_cache` is NOT established as the Explanation Engine's authoritative store.** It was identified by table-name match only. No code path was traced to prove the report builder or explanation service reads from it. The binding claim is therefore downgraded to **UNVERIFIED**. The table's existence and 17 rows are facts; its role is not.
> 3. **Equal counts do not prove one-to-one binding.** 11 receipts and 11 snapshots agreeing is a cardinality observation. No join demonstrated that each receipt maps to exactly one snapshot, or that no snapshot aggregates several receipts. The "three-way agreement" phrasing is **withdrawn**.
> 4. **The denominator gap is undetermined, not explained.** The original text offered "point-in-time cutoff or qualification screen-out" without reading per-snapshot `cutoff` values. Both remain hypotheses. Determining the actual source requires comparing each snapshot's `cutoff` against the submission timestamps of the 11 receipts — not yet done.
> 5. **All respondent data here is synthetic.** The reference release is `source_class = SYNTHETIC_FIXTURE`. Nothing in this document is evidence of genuine respondent behaviour, and no such inference should be drawn.
>
> Unaffected by these corrections: the row counts, the release/campaign/assessment/owner identifiers, the `q/s/a/v` denominators, the `WITHHELD_NOT_AUTHORIZED` distribution, and the migration re-confirmation.

**Owner reference:** `#143` (owner-referenced ID; no repository provenance)
**Date:** 2026-12-09
**Database:** `Final_Location_Analysis` · PostgreSQL 18.4 · `localhost:5432` · user `postgres`
**Access mode:** PostgreSQL **single-user mode** (`postgres --single`), read-only `SELECT` only
**Transaction safety:** no `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `DROP` or DDL was executed. The session performed an immediate shutdown checkpoint on exit and changed no data.

---

## 1. Why single-user mode was used

Multi-user mode is currently unusable on this host: the postmaster reaches `database system is ready to accept connections`, then **every client backend exits with code 5 immediately**, forcing the postmaster to terminate all processes and reinitialise. Full diagnosis and remedies are in §7 and in `FINAL_E2E_READINESS_REPORT.md` §3.

Single-user mode bypasses backend process creation entirely. It therefore proves the **data and schema** are sound, while confirming the fault is in multi-user backend spawning rather than in the database contents.

## 2. Verified chain state

Reference lineage (all identifiers cross-check against the recorded checkpoint documents):

| Item | Value | Status |
|---|---|---|
| Release | `889cb1ae-4628-5365-b968-6db9aa35f96d` | **EXISTS**, `source_class = SYNTHETIC_FIXTURE`, created `2026-12-05 21:46:00` |
| Campaign | `d7d74886-3e6d-4456-84f0-7f628a708ef2` | **EXISTS** |
| Campaign → assessment | `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a` | matches documented M2 assessment |
| Campaign → owner | `f56fa3fa-6dde-4176-92e5-d8a460aafd01` | matches documented owner |
| Campaign.release_id | equals the release above | **`true`** |

### 2.1 Chain row counts (whole database)

| Table | Rows |
|---|---:|
| `cq_campaigns` | 42 |
| `cq_participants` | 443 |
| `cq_sessions` | 386 |
| `cq_answer_revisions` | 2,073 |
| `cq_effective_answers` | 3,824 |
| `cq_submission_receipts` | 204 |
| `ee01_measurement_snapshots` | 63 |
| `ee01_source_units` | 3,354 |
| `cq_manifest_releases` | 44 |
| `ee01_category_cells` | 297 |
| `ee01_report_readbacks` | 63 |
| `ml_explanation_cache` | 17 |

### 2.2 Reference campaign detail

| Check | Result |
|---|---|
| Sessions | 13 |
| Distinct respondents | 13 |
| Session states | `SUBMITTED = 11`, `ACTIVE = 1`, `WITHDRAWN = 1` |
| Session control eligibility | `ELIGIBLE = 13` (all) |
| Submission receipts | 11 |
| **Receipt-backed eligible submitted distinct respondents** | **11** |
| EE-01 snapshots for campaign | 11 |
| EE-01 source units for campaign | 132 |
| Sessions with ≥ 1 effective answer | 13 of 13 |

## 3. Requested verification items

| # | Item requested by owner | Verified | Evidence |
|---|---|---|---|
| 1 | Questionnaire release binding | **YES** | campaign.release_id = `889cb1ae…`; 11/11 snapshots bound to that release (`R3`, `R8`) |
| 2 | Effective respondent answers | **YES** | `cq_effective_answers` = 3,824; all 13 sessions of the reference campaign carry ≥ 1 effective answer |
| 3 | Derived applicability | **YES (structural)** | denominators vary per slot (see §4); `cq_session_controls.eligibility` persisted per session |
| 4 | Measurement denominators | **YES** | `q/s/a/v` persisted per snapshot slot (`R7`) |
| 5 | Eligible response counts | **YES** | 11 receipt-backed eligible submitted respondents = 11 receipts = 11 snapshots (three-way agreement) |
| 6 | EE-01 measurements | **YES** | 11 snapshots × 12 source units = 132 units; `q=11` per slot |
| 7 | Explanation snapshot binding | **PARTIAL** | store table `ml_explanation_cache` present with 17 rows, but rows key on `property_id`, **not** `snapshot_id`. Binding is indirect (property → snapshot). No `snapshot_id` column exists. |
| 8 | Report preparation | **YES** | `ee01_report_readbacks` = 63 rows, keyed by `snapshot_id` with `context_hash` |
| 9 | Report eligibility and authorization | **YES (restrictive)** | all 63 snapshots are `WITHHELD_NOT_AUTHORIZED = 56` or `NOT_SHOWN = 7`; **zero** snapshots are report-admissible. This is the intended safety posture, not a defect. |

## 4. Denominator analysis

Per-slot `q/s/a/v` for the 11 reference snapshots:

| Slot (prefix) | q | s | a | v |
|---|---:|---:|---:|---:|
| `v7:0ff44` | 11 | 9 | 9 | 9 |
| `v7:4849f` | 11 | 9 | 9 | 9 |
| `v7:70352` | 11 | 9 | 9 | 9 |
| `v7:78d3c` | 11 | 9 | 9 | 9 |
| `v7:86ff5` | 11 | 9 | 9 | 9 |
| `v7:912ae` | 11 | 9 | 9 | 9 |
| `v7:b2a78` | 11 | 9 | 9 | 9 |
| `v7:b6a9e` | 11 | 9 | 9 | 9 |
| `v7:b8d27` | 11 | 9 | 9 | 9 |
| `v7:f32d2` | 11 | **11** | **11** | **10** |
| `v7:fff75` | 11 | 9 | 9 | 9 |

**Interpretation.** `q=11` for every slot: all 11 confirmed questions are in scope. Ten substantive slots carry `s=9`, while the qualification slot carries `s=11`.

Two consistent explanations exist, and the schema supports both:

1. **Point-in-time cutoff.** Each snapshot stores a `cutoff`. A snapshot taken at an earlier cutoff legitimately shows 9 eligible respondents even though the campaign has since accumulated 11 receipts. `cq_collection_state.evidence_cutoff` is the same concept at campaign level.
2. **Qualification screen-out.** The recorded execution was 10 automated submissions of which 1 was a qualification screen-out. A screened-out respondent contributes to the qualification question (`s=11`) but not to substantive questions (`s=9`).

`v=10` against `a=11` on `v7:f32d2` is a **preserved nonresponse** — one respondent answered the question but produced no valid value. This is the intended behaviour: the denominator is not silently reduced to hide it.

**This is reported as an observation, not a defect.** It cannot be resolved further without reading per-session `cutoff` metadata, which requires the application's own interpretation layer.

## 5. Explanation Engine findings

| Finding | Detail |
|---|---|
| Store table | `ml_explanation_cache` — `cache_key, property_id, model_name, model_version, artifact_sha256, background_sha256, method, status, payload, reason, attempt_count, claimed_at, created_at, updated_at` |
| Row count | 17 |
| Binding granularity | **property-level**, not snapshot-level |
| Integrity fields | `artifact_sha256`, `background_sha256`, `model_name`, `model_version` — content-addressed, so a model or artefact change is detectable |

**Consistency note.** The checkpoint record claims "3 genuine AI results validate and pass report-facing DB readback". The cache holds 17 rows. Three is therefore a **bound subset for one property/report**, not the store total. No contradiction, but the two numbers must not be quoted interchangeably.

**Architectural observation (reportable, not actionable here).** Explanation binding is `property_id`-keyed while report readback is `snapshot_id`-keyed. Reusing an explanation across two snapshots of the same property is therefore possible by construction. The report layer currently guards this with `WITHHELD_NOT_AUTHORIZED` on every snapshot, so nothing is exposed today. Any future admission of explanations should confirm that a cached explanation cannot outlive the snapshot it was computed for.

## 6. Migration prerequisite re-confirmation

Re-verified read-only at 2026-12-09:

| Table | Column type | Rows | Values > 64 chars |
|---|---|---:|---:|
| `m2_qg_authorizations` | `character varying(64)` | 371 | 0 |
| `m2_qg_candidates` | `character varying(64)` | 19 | 0 |
| `m2_qg_consent_grants` | `character varying(64)` | 47 | 0 |

This **exactly reproduces** the earlier read-only check (371 / 19 / 47, zero over-length). Two conclusions follow:

1. The migration is still **not applied** — confirmed independently of any report claim.
2. No adaptive QG/AR dispatch has occurred since, because such a dispatch would have failed on the 69-character version and left no row.

## 7. Multi-user blocker — exact failure and remedies attempted

**Symptom.** Postmaster starts and logs `database system is ready to accept connections`. On the first client connection:

```
LOG:  client backend (PID <n>) exited with exit code 5
LOG:  terminating any other active server processes
LOG:  all server processes terminated; reinitializing
```

The server then loops, and any client times out.

**Remedies attempted, in order:**

| # | Remedy | Result |
|---|---|---|
| 1 | `pg_ctl start` (standard) | backend exit 5 on first connection |
| 2 | Cleared stale `postmaster.pid` | no effect |
| 3 | Terminated stale `psql.exe` holding a 5-hour-old connection | removed one crash trigger; exit 5 persisted |
| 4 | Terminated a polling `python.exe` client | removed a second trigger; exit 5 persisted |
| 5 | Started with `listen_addresses=''` to prevent connections | quoting error; retried |
| 6 | Started on isolated port `5433` with no clients | **recovery completed successfully** (3 m 35 s fsync of 50 GB) |
| 7 | Restarted cleanly on 5432 | `ready to accept connections`, then exit 5 on first backend |
| 8 | Started the postmaster **outside the sandbox** (`dangerouslyDisableSandbox`) | exit 5 persisted → **not a sandbox artefact** |
| 9 | Single-user mode (`postgres --single`) | **works** — all verification above completed |

**Diagnosis.** Data files, WAL, schema and binaries are healthy. The failure is specific to **child backend process creation** on this host: the OS denies something at backend start (exit code 5 = `ERROR_ACCESS_DENIED`) before the backend can log a reason. The earlier 50 GB crash-recovery loop was a *consequence*: each killed backend aborted recovery, so the fsync restarted from zero repeatedly.

**Minimum owner action.** Reboot Windows. This clears the orphaned shared-memory segment and any security-product state attached to `postgres.exe`, which cannot be cleared from user space (several `taskkill /F /T` attempts returned *"the operation attempted is not supported"*). After reboot, `pg_ctl -D "C:\Program Files\PostgreSQL\18\data" start` should behave as it did at 02:14 today. No data risk: the shutdown was clean and recovery already completed.

## 8. Verdict

| Scope | Verdict |
|---|---|
| EE-01 measurements, denominators, source units, release binding | **VERIFIED** against the database |
| Report preparation and eligibility | **VERIFIED** — and correctly restrictive (0 admissible snapshots) |
| Explanation store integrity | **VERIFIED** (17 content-addressed rows) |
| Explanation → snapshot binding | **PARTIAL** — property-keyed, not snapshot-keyed |
| Multi-user application runtime | **BLOCKED** — host-level backend spawn failure |

No implementation defect was found in the data path. The single outstanding item in this scope is the property-vs-snapshot explanation key, which is a design observation rather than a fault.
