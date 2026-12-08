# Current ERD (as audited, 2026-11-22)

## Entity-relationship state — Local PostgreSQL `Final_Location_Analysis`

```mermaid
erDiagram
    public_users ||--o{ fyp_rental_properties : "owner_user_id FK"
    fyp_users ||--o{ fyp_rental_properties : "owner_id (LEGACY FK)"
    fyp_rental_properties ||--o{ fyp_property_photos : "FK cascade"
    fyp_rental_properties ||--o{ fyp_property_features : "FK cascade"
    fyp_rental_properties ||--o{ fyp_property_geospatial_features : "FK"
    fyp_rental_properties ||--o{ fyp_property_enrichment_category : "FK cascade"
    fyp_rental_properties ||--o{ fyp_property_feature_freshness : "FK cascade"
    fyp_rental_properties ||--o{ fyp_property_listing_sources : "FK"
    fyp_rental_properties ||--o{ fyp_property_listing_verification : "FK"
    fyp_property_subject_links }o--|| fyp_rental_properties : "property_id + catalogue_id"
    fyp_property_subject_links }o--|| demand_gen_subjects : "subject_id (research)"

    fyp_users ||--o{ fyp_recommendation_results : "LEGACY empty"
    fyp_rental_properties ||--o{ fyp_recommendation_results : "LEGACY empty"
    fyp_recommendation_results ||--o{ fyp_ai_explanations : "LEGACY empty"
    fyp_users ||--o{ fyp_favourite_properties : "LEGACY empty"
    fyp_users ||--o{ fyp_virtual_tours : "LEGACY empty"

    public_users ||--o{ public_assessment : "user_id (soft, uuid)"
    public_users ||--o{ public_favorite_property : "user_id (soft, uuid)"
    public_users ||--o{ public_recommendation_result : "user_id (soft, uuid)"
    public_users ||--o{ public_entrepreneur_preferences : "user_id (soft, uuid)"
    public_users ||--o{ public_virtual_tour : "implicit"
    public_users ||--o{ public_agent_listing_assignment : "assigned_by_user_id"

    public_assessment }o..o| fyp_rental_properties : "property_id varchar SOFT (numeric or MD-/EP-)"
    public_favorite_property }o..o| fyp_rental_properties : "property_id text SOFT"
    public_recommendation_result }o..o| fyp_rental_properties : "property_id text SOFT"
    public_virtual_tour }o..o| fyp_rental_properties : "property_id int (no FK)"
    public_property_verification }o--|| fyp_rental_properties : "property_id bigint (no FK constraint)"
    public_verification_document }o..o|| public_property_verification : "verification_id (no FK)"
    public_verification_audit }o..o| fyp_rental_properties : "property_id bigint (no FK)"
    public_listing_change_request }o..o| fyp_rental_properties : "listing_id int SOFT"
    public_listing_change_audit }o..o|| public_listing_change_request : "change_request_id (no FK)"
    public_agent_listing_assignment }o..o| fyp_rental_properties : "listing_id bigint SOFT"
    public_property_enquiry }o..o| fyp_rental_properties : "property_ref (SOFT)"

    fyp_capture_sessions ||--o{ fyp_capture_frames : "FK"
    fyp_capture_sessions ||--o{ fyp_panorama_jobs : "FK"
    fyp_capture_sessions ||--o{ fyp_panoramas : "FK"
```

Key defects of the current state:

1. **Duplicate entity copies in one database** — `fyp.*` legacy clones
   (`users`, `favourite_properties`, `recommendation_results`,
   `ai_explanations`, `virtual_tours`, `activity_log`, `ml_models`) carry real
   FKs but 0 rows; the live SQLModel tables sit in `public.*`. The entity
   schema is split by historical accident, not by design.
2. **Missing referential enforcement** — verification, listing-change,
   enquiry and assignment workflows reference listings through soft columns
   with no FK (deliberate for catalogue refs, but the numeric-only columns
   could safely be enforced).
3. **Identity split** — `public.users` is canonical, but `fyp.users` still
   exists with a pre-auth demo row and a legacy `owner_id` FK from the master.
4. **Mirror infrastructure half-installed** — `sitewise_sync` outbox SQL
   staged but unapplied; `assignment_sync_worker` running code targets
   `public.agent_listing_assignment` (to be repointed at `fyp`).

## Supabase side

```mermaid
erDiagram
    auth_users ||--o| public_users : "auth provisioning trigger"
    public_users ||--o{ public_property : "user_id (all NULL, legacy mirror)"
    public_property ||--o{ public_property_photo : "property_id FK"
    public_property ||--o{ public_addresses : "source_property_id"
    public_property ||--o{ public_verification_audit : "property_id"
    public_property ||--o{ public_property_features : "empty"
    public_property ||--o{ public_property_geospatial_features : "empty (local-only research)"
    public_property ||--o{ public_favorite_property : "empty"
    public_property ||--o{ public_agent_listing_assignment : "empty mirror target"
    public_property ||--o{ public_pano_listing_links : "listing link (admin-verified)"
    public_pano_listing_links }o--|| public_pano_jobs : "legacy AR bridge"
    public_users ||--o{ public_agent : "staff identity"
    public_users ||--o{ public_company : "staff identity"
    public_users ||--o{ public_staff_invitations : "invites"
    public_users ||--o{ public_role_change_audit : "MFA audit"
```

`public.property` (30 cols, different names) duplicates
`fyp.rental_properties`; the local→Supabase writer is an out-of-repo process.
`public.verification_audit` carries 916 catalogue-import rows that have no
local counterpart (different lifecycle, documented).

## Adaptive questionnaire / P02-P03 state (verified 2026-12-08)

Authoritative target checked: `Final_Location_Analysis` at `localhost:5432`,
application port `8090`. Development reference:
`project1_pg18_migrated_tests` at `127.0.0.1:5544`. Read-only inspection
confirmed that the active database already contains the adaptive questionnaire
persistence surface; no new table is required for P02 conditional branching or
P03 skip logic.

```mermaid
erDiagram
    public_users ||--o{ public_m2_qg_authorizations : "owner/issued authorization"
    public_users ||--o{ public_m2_qg_consent_grants : "fresh execution consent"
    public_m2_qg_authorizations ||--o{ public_m2_qg_candidates : "authorization"
    public_m2_qg_candidates ||--o| public_m2_qg_active_question : "active candidate"
    public_m2_qg_v7_runs ||--o{ public_m2_qg_v7_questions : "generated candidates"
    public_m2_qg_v7_questions ||--o| public_m2_qg_v7_pool_decisions : "owner selection"
    public_users ||--o{ project1_routing_design_candidates : "adoption evidence"
    project1_routing_design_candidates ||--o{ project1_routing_design_rules : "adaptive rule"
    project1_routing_design_candidates ||--o{ project1_routing_design_events : "lifecycle event"
    public_cq_manifest_releases ||--o{ public_cq_campaigns : "immutable release"
    public_cq_campaigns ||--o{ public_cq_sessions : "respondent session"
    public_cq_sessions ||--o{ public_cq_routing_decisions : "adaptive traversal"
    public_cq_routing_decisions ||--o{ public_cq_presentations : "same session/revision"
    public_cq_presentations ||--o{ public_cq_answer_revisions : "bound display slot"
    public_cq_answer_revisions ||--o| public_cq_effective_answers : "current pointer"
    public_cq_sessions ||--o| public_cq_submission_receipts : "one per session"
    public_cq_sessions ||--o{ public_ee01_measurement_snapshots : "EE-01 readout"
```

Current active-schema facts:

- `public.m2_qg_authorizations`, `public.m2_qg_candidates`, and
  `public.m2_qg_consent_grants` exist with 28, 35, and 28 columns respectively.
  Their `prompt_version` columns are `varchar(64)`. The verified adaptive-aware
  QG prompt version is 69 characters, so it cannot be stored unless those three
  columns are widened to `text`.
- `project1.routing_design_candidates` (42 columns),
  `project1.routing_design_events` (8 columns), and
  `project1.routing_design_rules` (21 columns) already hold Adaptive Design
  candidates, lifecycle evidence and conditional rules. No dedicated
  `adaptive_design` or `derived_fact` table exists, and none is required by the
  current application.
- P02/P03 runtime state is already represented by
  `public.cq_routing_decisions`, `public.cq_presentations`,
  `public.cq_answer_revisions`, `public.cq_effective_answers`, and
  `public.cq_submission_receipts`. Existing sessions, answers, releases and
  EE-01 snapshots are preserved by additive changes only.
- Governed derived Boolean facts are server-owned, internal routing inputs in
  the development implementation. They are not respondent questions, answers,
  next-question targets, progress items, or EE-01 denominator rows. The active
  schema has no separate derived-fact table.
- The active application is backed by `Final_Location_Analysis`; all
  entrepreneur, assessment, CQ and EE-01 records remain present.
