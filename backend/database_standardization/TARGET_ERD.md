# Target ERD (post-standardization)

One contract, two databases. `fyp` = all business entities (identical both
sides), `public` = identity/security, `sitewise_sync` = outbox, `public.pano_*`
= read-only legacy bridge.

```mermaid
erDiagram
    public_users ||--o{ fyp_rental_properties : "owner_user_id FK ON DELETE SET NULL"
    fyp_rental_properties ||--o{ fyp_property_photos : "FK ON DELETE CASCADE"
    fyp_rental_properties ||--o{ fyp_property_features : "FK ON DELETE CASCADE"
    fyp_rental_properties ||--o| fyp_addresses : "address_id FK (provenance)"
    fyp_rental_properties ||--o{ fyp_property_verification : "property_id (workflow)"
    fyp_property_verification ||--o{ fyp_verification_document : "verification_id"
    fyp_property_verification ||--o{ fyp_verification_audit : "verification_id / property_id"
    fyp_rental_properties ||--o{ fyp_listing_change_request : "listing_id"
    fyp_listing_change_request ||--o{ fyp_listing_change_audit : "change_request_id"
    fyp_rental_properties ||--o{ fyp_agent_listing_assignment : "listing_id (mirror + workflow)"
    fyp_rental_properties ||--o{ fyp_virtual_tour : "property_id"
    fyp_rental_properties ||--o{ fyp_property_enquiry : "property ref"
    fyp_rental_properties ||--o{ fyp_ml_explanation_cache : "property_id (cache)"

    public_users ||--o{ fyp_assessment : "user_id"
    public_users ||--o{ fyp_favorite_property : "user_id"
    public_users ||--o{ fyp_recommendation_result : "user_id"
    public_users ||--o{ fyp_entrepreneur_preferences : "user_id"

    fyp_assessment }o..o| fyp_rental_properties : "property_id varchar SOFT (numeric | MD-/EP- via property_subject_links)"
    fyp_favorite_property }o..o| fyp_rental_properties : "property_id text SOFT"
    fyp_recommendation_result }o..o| fyp_rental_properties : "property_id text SOFT"
    fyp_entrepreneur_preferences }o..o| fyp_rental_properties : "preferences (no ref)"

    fyp_recommendation_result ||--o{ fyp_ai_explanation : "result_id"
    fyp_district_demographic }o..o| fyp_rental_properties : "district reference (read)"

    sitewise_sync_assignment_outbox }o..|| fyp_agent_listing_assignment : "outbox (local writes)"
    assignment_sync_receipts }o..|| fyp_agent_listing_assignment : "receipts (Supabase side)"

    public_pano_listing_links }o--|| fyp_rental_properties : "listing_id -> id (admin-verified, after rename FK follows)"
    public_pano_jobs ||--o{ public_pano_capture_sessions : "LEGACY bridge (read-only)"
```

Notes:

- `fyp_rental_properties` = 60-column contract (local 53 + 7 provenance).
  On Supabase the same table results from rename-in-place of `public.property`
  — no second writable copy exists anywhere.
- `fyp.capture_sessions/frames`, `fyp.panorama_jobs/panoramas` remain
  local-operational (documented intentional difference) and join the canonical
  contract at cutover via alembic.
- Research schemas (`fnb_a`, `demand_gen`, `fyp_features`, `popfeat`, geo
  staging) remain local-only and appear nowhere in the operational ERD except
  `demand_gen.subjects` referenced by `fyp.property_subject_links`
  (research linkage, local-only).
- All entrepreneur-facing relationships stay **soft** on `property_id`
  (varchar/text) to support both numeric ids and MD-/EP- catalogue refs;
  user identity relationships are hard FKs to `public.users`.

## Adaptive questionnaire target contract (P02 conditional branching, P03 skip logic)

The adaptive pattern design uses the existing operational tables below. It does
not introduce a second questionnaire bank, a separate Adaptive Design table, or
a respondent-facing derived-fact table.

```mermaid
erDiagram
    public_m2_qg_authorizations ||--o{ public_m2_qg_candidates : "governed authorization"
    public_m2_qg_consent_grants ||--o{ public_m2_qg_authorizations : "fresh bounded consent"
    project1_routing_design_candidates ||--o{ project1_routing_design_rules : "adopted conditional rule"
    project1_routing_design_candidates ||--o{ project1_routing_design_events : "adoption/supersession evidence"
    public_cq_manifest_releases ||--o{ public_cq_campaigns : "compiled adaptive instrument"
    public_cq_campaigns ||--o{ public_cq_sessions : "authorized respondent"
    public_cq_sessions ||--o{ public_cq_routing_decisions : "adaptive traversal"
    public_cq_sessions ||--o{ public_cq_routing_decisions : "skip logic"
    public_cq_routing_decisions ||--o{ public_cq_presentations : "rendered question"
    public_cq_presentations ||--o{ public_cq_answer_revisions : "immutable answer history"
    public_cq_answer_revisions ||--o| public_cq_effective_answers : "current pointer"
    public_cq_sessions ||--o| public_cq_submission_receipts : "receipt integrity"
    public_cq_sessions ||--o{ public_ee01_measurement_snapshots : "EE-01 compatibility"
```

Required target changes relative to the active `Final_Location_Analysis` schema:

| Area | Target | Change class | Status |
| --- | --- | --- | --- |
| Adaptive-aware QG authorization | `public.m2_qg_authorizations.prompt_version` | `varchar(64)` → `text` | Conditional: required only when the adaptive-aware QG prompt is promoted into the main application |
| Adaptive-aware QG candidate | `public.m2_qg_candidates.prompt_version` | `varchar(64)` → `text` | Conditional, same as above |
| Adaptive-aware QG consent | `public.m2_qg_consent_grants.prompt_version` | `varchar(64)` → `text` | Conditional, same as above |
| Adaptive Design candidate persistence | `project1.routing_design_candidates` | Existing 42-column contract | No new table/column |
| Adaptive rule persistence | `project1.routing_design_rules` | Existing 21-column contract | No new table/column |
| Automated measurement planning / derived Boolean facts | Application-owned computed context | No persisted respondent-facing entity | No new table/column |
| EGD-CS execution policy | Adopted design + execution contract from existing tables | No dedicated table | No new table/column |
| Questionnaire compilation / release binding | `public.cq_manifest_releases` + `public.cq_campaigns` | Existing contract | No new table/column |
| Conditional branching / skip logic | `public.cq_routing_decisions` + `public.cq_presentations` | Existing contract | No new table/column |
| EE-01 compatibility | `public.ee01_measurement_snapshots` and CQ answer history | Existing contract | No new table/column |

Explicitly excluded from the main target:

- `20261208_02_fyp_assessment_schema_reconciliation.sql` is an isolated
  `project1_pg18_migrated_tests` repair only. `Final_Location_Analysis` already
  has the canonical `fyp.assessment` and `fyp.favorite_property` tables and must
  not receive isolated rows or a wholesale schema copy.
- Simulated states, historical example selectors and prototype-only controls
  remain outside the maintained application and ERD.
- Incomplete P01 screen-out and P04 early-completion work remains isolated in
  `adaptive-aware-qg-prototype`.
