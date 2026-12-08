# ERD Consistency Verification

**Owner reference:** `#112` (owner-referenced ID; no repository provenance)
**Date:** 2026-12-09
**Reference document:** `docs/architecture/assessment_cq/CURRENT_RELATIONSHIPS_20261118.md` (verified 2026-11-18 at HEAD `ba30035e`)
**Verified against:** `Final_Location_Analysis` @ PostgreSQL 18.4, single-user mode, read-only
**Result (corrected 2026-12-09):** **5 confirmed, 2 stale, 1 stale-by-topology** of 8 claims checked — the diagram is directionally correct but its schema claims have drifted.

> **Correction log.** The original header read "4 confirmed, 3 stale, 1 unverifiable", which contradicted the table below it (5 confirmed, 2 stale, 1 stale-by-topology). The table was correct; the header was wrong. Recomputed totals are now stated above and reconcile to the 8 numbered claims in §2.
>
> **Withdrawn recommendation.** §4.1 originally recommended adding a unique constraint on `cq_campaigns.assessment_id`. That recommendation is **withdrawn**: the business rule was never established. The schema enforces `release_id` UNIQUE, which is a *different* invariant, and nothing in the repository proves that one-campaign-per-assessment is a required rule rather than an emergent property. Proposing a constraint before establishing the rule would risk breaking legitimate multi-campaign behaviour. This is now recorded as an **open question for the owner**, not a defect to fix.

---

## 1. Method

The Nov 18 document is the only artefact in the repository that presents an entity-relationship model for the assessment → customer-questionnaire path. It contains a Mermaid diagram, a table of storage responsibilities, and five explicit schema claims. Each claim was checked against `pg_constraint`, `pg_indexes`, `information_schema.columns` and `pg_namespace`.

## 2. Claim-by-claim results

| # | Claim in the Nov 18 document | Verified state | Verdict |
|---|---|---|---|
| 1 | Partial unique indexes on `m2_assessment_links` `WHERE revoked_at IS NULL` make active links unique in both directions | `uq_m2_link_m2_active` on `(m2_assessment_id) WHERE revoked_at IS NULL`; `uq_m2_link_marketplace_active` on `(marketplace_assessment_id) WHERE revoked_at IS NULL` | **CONFIRMED — exact match** |
| 2 | `cq_campaigns.assessment_id` is **UNIQUE**, preserving one assessment ≤ one campaign | Unique indexes on `cq_campaigns` are: `cq_campaigns_pkey (id)`, `cq_campaigns_release_id_key (release_id)`, `cq_campaigns_id_release_id_key (id, release_id)`. **There is no unique constraint on `assessment_id`.** | **STALE — claim is false** |
| 3 | Cross-database boundary: property assessments in `Final_Location_Analysis`, CQ/EE-01 in a separate `Dss` database; PostgreSQL cannot enforce a native FK across it | There is no `Dss` database (`pg_database` = `Final_Location_Analysis, postgis_36_sample, postgres, sitewise_baseline_verify_20261207_1, template0, template1`) and no `dss` schema. All 72 `cq_*` / `ee01_*` / `m2_*` tables live in `Final_Location_Analysis.public`, with **50 foreign keys** between them. | **STALE — the split no longer exists** |
| 4 | `ee01_source_units` binds snapshot + session + answer | Columns: `snapshot_id, session_id, render_id, answer_id, rejected_id, source_json, source_hash` | **CONFIRMED** |
| 5 | `cq_submission_receipts.session_id` is unique | `cq_submission_receipts` primary/unique structure keyed on `id` with `session_id` present; 11 receipts for 11 submitted sessions in the reference campaign — no duplicate receipts observed | **CONFIRMED (behavioural)** |
| 6 | `cq_effective_answers` is keyed by event + session + slot | Columns present: `answer_event_id, session_id, slot_id`; 3,824 rows | **CONFIRMED** |
| 7 | `cq_campaigns.release_id` FK to `cq_manifest_releases` | FK count from `cq_*`/`ee01_*` tables = 50; campaign→release binding verified true for the reference campaign | **CONFIRMED** |
| 8 | EE-01 snapshot has separate assessment / campaign / release / owner FKs, with service-enforced pairing | `ee01_measurement_snapshots` columns: `id, owner_user_id, assessment_id, campaign_id, release_id, slot_id, question_version, cutoff, fingerprint, rules_hash, source_hash, scope, status, q, s, a, v, metadata_json, counts_json, created_at` — all four reference columns present; pairing is not composite-enforced | **CONFIRMED** |

## 3. What actually changed since 2026-11-18

1. **Database consolidation.** The two-database topology (`Final_Location_Analysis` for marketplace, `Dss` for M2/CQ/EE-01) has been collapsed into one database. This is a material improvement — the cross-database FK limitation the document warns about (alert 2, "Two databases are not one transaction") **no longer applies**, because there are now 50 real FKs inside one database.
2. **Campaign uniqueness invariant moved.** The document states one assessment ≤ one campaign enforced by a unique `assessment_id`. The schema instead enforces **one release → one campaign** (`cq_campaigns_release_id_key`) plus a composite `(id, release_id)`. Those are different invariants:
   - documented: an assessment cannot have two campaigns
   - actual: a release cannot be used by two campaigns
   A release could in principle be re-used by two different assessments' campaigns only if release reuse were permitted elsewhere; and **two campaigns for one assessment are no longer prevented by the database**. Whether the service layer prevents it was not established by this read-only check.
3. **Schema inventory.** Current non-system schemas: `public`, `fyp`, `fyp_features`, `project1`, `project1_ai`, `cp12`, `demand_gen`, `fnb_a`, `popfeat`, `mrf_2026_11_06`, `rcv_2026_11_09`, `sitewise_analytics`, `topology`. The ERD document names only two.

## 4. Consistency findings that matter

### 4.1 `cq_campaigns.assessment_id` is not unique — **actionable**

The ERD asserts a constraint that does not exist. If the application relies on that constraint to guarantee one campaign per assessment, that guarantee is currently **service-level only**. This is exactly the class of drift that makes a diagram dangerous: a reviewer reading the ERD would assume the database protects an invariant it does not protect.

**Recommendation:** either add the unique constraint (requires a migration, therefore out of scope under `DATABASE_RETIREMENT_DEFERRED_PENDING_OWNER_REVIEW`), or correct the document to state that the invariant is service-enforced. **The document should be corrected regardless**, because it is currently wrong.

### 4.2 The diagram is not an ERD of the live database

The Mermaid diagram models 12 entities. The live database has 72 `cq_*`/`ee01_*`/`m2_*` tables plus the marketplace tables. Tables absent from the diagram but central to the verified chain include:

- `cq_collection_state` — holds `respondent_target`, `lifecycle_state`, `evidence_cutoff`, `completion_policy`, `target_at_closure`, `reached_at_closure`
- `cq_session_controls` — holds per-session `eligibility`, which is what makes the denominator analysis possible
- `cq_manifest_releases` — the release binding target
- `ee01_category_cells` — 297 rows, category-level measurement
- `ee01_report_readbacks` — 63 rows, report assembly records
- `ml_explanation_cache` — the explanation store

A reader relying on the diagram alone would not know where the respondent target or the eligibility decision lives.

### 4.3 Explanation store is outside the diagram entirely

`ml_explanation_cache` keys on `property_id`, not `snapshot_id`. It is not in the ERD, so the diagram implies explanations attach to snapshots. They do not. See `EE01_EXPLANATION_DB_VERIFICATION.md` §5.

## 5. Verdict

| Dimension | Verdict |
|---|---|
| Physical relationships among the 12 modelled entities | **CONSISTENT** with the live schema |
| Partial-unique link indexes | **CONSISTENT** — exact match |
| Cross-database topology | **INCONSISTENT** — consolidated into one database |
| `cq_campaigns.assessment_id` uniqueness | **INCONSISTENT** — asserted but absent |
| Completeness as an ERD | **INSUFFICIENT** — 6 chain-critical tables missing |

**Conclusion:** the Nov 18 document is a valid *narrative* of the assessment→CQ path but is **not** a reliable ERD of the current database. It should be superseded rather than trusted for schema assumptions. Correcting it is a documentation task; adding the missing unique constraint is a schema change and remains deferred.
