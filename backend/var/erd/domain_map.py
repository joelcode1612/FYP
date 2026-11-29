"""CP-ERD-02: verified functional-domain assignment for every relation.

Assignment is made from evidence, in this order of weight:

  1. Schema provenance recorded in `migrations/pg18/*.sql` headers (which
     generation of the application each schema came from, and how it arrived).
  2. Qualified-name references in `backend/src` -- which repository or service
     actually issues SQL against the relation.
  3. Physical shape: primary key, foreign-key fan-in, row count in this
     instance, RLS state.
  4. Name and comment, used only to break ties.

A relation is never placed in a domain because its name sounds like it belongs
there. Where evidence conflicts, the conflict is recorded in the `basis` text
rather than resolved silently.
"""
from __future__ import annotations

# role vocabulary -- what the relation is for, not how full it is
ACTIVE_RUNTIME = 'ACTIVE_RUNTIME'          # written and read by current service code
ACTIVE_READ = 'ACTIVE_READ'                # read by current code, not written here
REFERENCE = 'REFERENCE_DATA'               # loaded dimension/reference data
DERIVED_VIEW = 'DERIVED_VIEW'              # a view; no storage of its own
RESTORED = 'RESTORED_BASE'                 # restored schema object, base of a view
LEGACY = 'LEGACY_RETAINED'                 # previous generation, still referenced
GOVERNANCE = 'GOVERNANCE_CONTROL'          # execution ledger, authorization, barrier
MIGRATION = 'MIGRATION_CONTROL'            # schema-version bookkeeping
SYNTHETIC = 'SYNTHETIC_BOUNDARY'           # synthetic-data disclosure pathway

DOMAINS = [
    ('ERD-01', 'Identity and Access Control',
     'Who a request is, and what proves it. Public identity records plus the '
     'restored Supabase profile surface.'),
    ('ERD-02', 'Property Catalogue and Listing',
     'The current property catalogue the recommendation and assessment-selector '
     'paths read, its enrichment columns, provenance and freshness tracking.'),
    ('ERD-03', 'Geographic, Demographic and Demand Reference',
     'Reference geography (population, income, age) and the demand-generator / '
     'point-of-interest feature store used to score locations.'),
    ('ERD-04', 'Legacy Sitewise Core',
     'The first-generation public.property model: normalised property, features, '
     'photos, verification workflow, tours, favourites, recommendations.'),
    ('ERD-05', 'M2 Assessment and Questionnaire Workflow',
     'The M2 instrument: assessment header and revisions, instrument and item '
     'versions, confirmation snapshots, business context, review events.'),
    ('ERD-06', 'M2 Question Generation, Consent and Attempt Control',
     'Bounded QG authorization: who may generate which question for which '
     'objective, under which consent, for how many attempts.'),
    ('ERD-07', 'M2 Business-Discovery Findings, Objectives and Research',
     'BDJ findings, objective proposals and their owner decisions, and the '
     'research objectives admitted from them.'),
    ('ERD-08', 'CQ Instrument Delivery and EE-01 Measurement',
     'Respondent-facing instrument delivery: campaigns, sessions, presentations, '
     'answers, routing decisions, and the EE-01 funnel snapshots computed from them.'),
    ('ERD-09', 'AI Execution Ledger and Change Governance',
     'Every model attempt and its receipts, plus the CP-12 barrier and handoff '
     'control that gates cross-database stage movement.'),
]

# (schema, relation) -> (domain, role, basis)
MAP = {
    # ---------------- ERD-01 Identity and Access -------------------------
    ('public', 'users'): ('ERD-01', ACTIVE_RUNTIME,
        'PK user_id; 146 rows. `/auth/me` upserts here; referenced by qualified name '
        'in supabase_admin.py, staff.py, property_verification.py (41 hits).'),
    ('public', 'user_tokens'): ('ERD-01', ACTIVE_RUNTIME,
        'Token table keyed by user_id (token_type, token_hash, expires_at, is_revoked). '
        'No rows in this instance; no qualified reference in src, so treat as the '
        'authentication token store that is unused on the Supabase path.'),
    ('sitewise_app', 'profiles'): ('ERD-01', RESTORED,
        'Restored schema-only from Final_Location_Analysis (migration 20261123_05, '
        'comment: "empty here, required by the schema"). Mirrors Supabase auth profiles.'),
    ('fyp', 'users'): ('ERD-01', LEGACY,
        'Legacy local-auth table: carries password_hash, which public.users does not. '
        '0 rows; 4 qualified references, all in fyp_research.py.'),

    # ---------------- ERD-02 Property Catalogue and Listing ---------------
    ('fyp', 'rental_properties'): ('ERD-02', ACTIVE_RUNTIME,
        'The catalogue itself: 42 columns, PK id, 8 rows. 159 qualified references, '
        'led by fyp_property_repository.py -- the single hottest relation in src.'),
    ('fyp', 'property_photos'): ('ERD-02', ACTIVE_RUNTIME,
        '95 rows for 8 properties; 23 qualified references (fyp_property_repository.py, '
        'fyp_research.py, catalog.py).'),
    ('fyp', 'property_features'): ('ERD-02', ACTIVE_RUNTIME,
        'Suitable_for / nearby_landmarks / amenities narrative features per property. '
        '0 rows here; 4 qualified references.'),
    ('fyp', 'property_geospatial_features'): ('ERD-02', ACTIVE_RUNTIME,
        '46 precomputed scoring columns per property (population, competitor and '
        'demand-generator counts at 500 m / 1 km). 42 qualified references.'),
    ('fyp', 'property_enrichment_category'): ('ERD-02', ACTIVE_RUNTIME,
        'Per-property, per-category enrichment state machine (phase, status, '
        'provenance, attempt_count). 50 qualified references -- the enrichment runner.'),
    ('fyp', 'property_feature_freshness'): ('ERD-02', ACTIVE_RUNTIME,
        'Refresh bookkeeping for the feature columns above; 13 qualified references.'),
    ('fyp', 'property_listing_sources'): ('ERD-02', ACTIVE_RUNTIME,
        'Source platform / listing id / URL provenance per property, 8 rows.'),
    ('fyp', 'property_listing_verification'): ('ERD-02', ACTIVE_RUNTIME,
        'Reviewer decision on a listing; 7 qualified references '
        '(listing_verification_repository.py, supabase_admin.py, staff.py).'),
    ('fyp', 'property_subject_links'): ('ERD-02', ACTIVE_RUNTIME,
        'Binds a catalogue property to a demand_gen subject; 8 rows, 29 qualified '
        'references. FK target of demand_gen.subjects, restored for exactly this reason.'),
    ('fyp', 'virtual_tours'): ('ERD-02', ACTIVE_RUNTIME,
        'Panorama tour per property (15 columns, status lifecycle). 0 rows.'),
    ('fyp', 'favourite_properties'): ('ERD-02', ACTIVE_RUNTIME,
        'user_id x property_id favourite pair; 0 rows.'),
    ('fyp', 'recommendation_results'): ('ERD-02', ACTIVE_RUNTIME,
        'Persisted recommendation batch with suitability_score, ranking and the '
        'preference/feature snapshots used to produce it. 0 rows in this instance.'),
    ('fyp', 'ml_models'): ('ERD-02', ACTIVE_RUNTIME,
        'Model registry (version, algorithm, feature_count, metrics, model_path).'),
    ('fyp', 'ai_explanations'): ('ERD-02', ACTIVE_RUNTIME,
        'Per-recommendation explanation keyed by recommendation_id. Distinct from '
        'public.ai_explanation (different generation, different key).'),
    ('fyp', 'entrepreneur_preferences'): ('ERD-02', ACTIVE_RUNTIME,
        'Structured search preferences (budget, states, size, service_model). '
        'Coexists with public.entrepreneur_preferences, which stores an opaque JSON blob.'),
    ('fyp', 'activity_log'): ('ERD-02', ACTIVE_RUNTIME,
        'Audit trail (action, entity_type, entity_id, details) for catalogue actions.'),
    ('fyp', 'catalogue_properties'): ('ERD-02', DERIVED_VIEW,
        'View: `SELECT ... FROM sitewise_app.properties` (pg_get_viewdef). 20 columns, '
        '8 rows. 29 qualified references -- the recommendation search reads the view, '
        'not the base table.'),
    ('sitewise_app', 'properties'): ('ERD-02', RESTORED,
        'Base table of fyp.catalogue_properties, restored schema-only from '
        'Final_Location_Analysis. Migration comment records 955 rows at source; '
        '8 rows in this instance after the approved data copy.'),

    # ---------------- ERD-03 Geographic / Demand Reference ----------------
    ('public', 'district_population'): ('ERD-03', REFERENCE,
        'DOSM district population by year, 175 rows, comment states unit=persons.'),
    ('public', 'district_age_population'): ('ERD-03', REFERENCE,
        'DOSM district x age-group population, 3150 rows.'),
    ('public', 'hh_income_district'): ('ERD-03', REFERENCE,
        'DOSM household income / expenditure / gini / poverty by district, 74 rows.'),
    ('public', 'district_demographic'): ('ERD-03', LEGACY,
        'Older single-table district demographic (population, avg_income). 0 rows; '
        'superseded by the three DOSM tables above, which carry the same measures '
        'with a date dimension.'),
    ('demand_gen', 'states'): ('ERD-03', REFERENCE,
        'Single-column state list, 0 rows; FK target of demand_gen.subjects.'),
    ('demand_gen', 'subjects'): ('ERD-03', ACTIVE_RUNTIME,
        'Demand-generator subjects (businesses that create footfall), 8 rows, '
        '12 columns. 9 qualified references.'),
    ('demand_gen', 'features'): ('ERD-03', ACTIVE_RUNTIME,
        '38-column subject feature vector (location, category, operating status, '
        'POI context). 8 rows; read by pu_expanded.py and property_features.py.'),
    ('demand_gen', 'pois_raw'): ('ERD-03', RESTORED,
        'Raw point-of-interest ingest, 25 columns, 0 rows.'),
    ('demand_gen', 'pois_master'): ('ERD-03', RESTORED,
        'Deduplicated POI master, 31 columns, 0 rows. 11 qualified references '
        '(coordinate_features.py, nearby_places_service.py, property_enrichment_service.py).'),
    ('demand_gen', 'subject_poi_pairs'): ('ERD-03', RESTORED,
        'Subject-to-POI proximity pairs with distance and verification status, 0 rows.'),
    ('demand_gen', 'dedup_audit'): ('ERD-03', RESTORED,
        'Record of merged POI identities (canonical_pk, merged_pk, rule, distance_m).'),
    ('fyp_features', 'property_population_spatial'): ('ERD-03', ACTIVE_READ,
        'WorldPop ring table, 56 columns, 8 rows. Read by sitewise.ml.pu_expanded as '
        '`SELECT ... FROM fyp_features.property_population_spatial WHERE source_record_id = ANY(:ids)` '
        '(migration 20261123_08 header); a missing table silently removes population features.'),
    ('sitewise_analytics', 'subject_features'): ('ERD-03', ACTIVE_READ,
        '28-column subject feature table read by the expanded64 feature loader; '
        'migration 20261123_07 records that its absence breaks '
        'GET /api/v1/recommendations/facets and POST /api/v1/recommendations/search.'),
    ('sitewise_analytics', 'transit_stop_reconciliation'): ('ERD-03', REFERENCE,
        'GTFS vs OSM stop reconciliation, 13 columns, 0 rows.'),

    # ---------------- ERD-04 Legacy Sitewise Core -------------------------
    ('public', 'property'): ('ERD-04', LEGACY,
        '23-column normalised property with address_id and district_id. 0 rows. '
        '12 qualified references remain (suitability_service.py, '
        'public_panorama_bridge.py, property_verification_service.py), so the code '
        'path is live even though this instance holds no rows.'),
    ('public', 'property_feature'): ('ERD-04', LEGACY,
        'Name/value feature pairs per property. 0 rows.'),
    ('public', 'property_photo'): ('ERD-04', LEGACY,
        'Singular-named photo table, 0 rows. Coexists with fyp.property_photos.'),
    ('public', 'property_foot_traffic'): ('ERD-04', LEGACY,
        'Observed foot-traffic level and peak hours per property. 0 rows.'),
    ('public', 'property_geospatial_feature'): ('ERD-04', LEGACY,
        'Singular-named geospatial feature table with composite scores '
        '(accessibility_score, competitor_score, ...). 0 rows.'),
    ('public', 'property_verification'): ('ERD-04', LEGACY,
        'Verification workflow header (listing_status, ownership_status, '
        'publication_eligible, version). 0 rows; 30 bare references in src.'),
    ('public', 'address'): ('ERD-04', LEGACY,
        'Normalised address, FK target of public.property.address_id. 0 rows.'),
    ('public', 'nearby_competitor'): ('ERD-04', LEGACY,
        'Per-property competitor rows with distance and price_range. 0 rows.'),
    ('public', 'recommendation_result'): ('ERD-04', LEGACY,
        'Legacy recommendation rows (score, ranking). 0 rows; superseded by '
        'fyp.recommendation_results.'),
    ('public', 'virtual_tour'): ('ERD-04', LEGACY,
        'Legacy tour row (url, status). 0 rows; superseded by fyp.virtual_tours.'),
    ('public', 'favorite_property'): ('ERD-04', LEGACY,
        'Legacy favourite pair, 4 rows -- the only populated legacy-core table. '
        'Migration 20261123_09 altered its property_id to text.'),
    ('public', 'entrepreneur_preferences'): ('ERD-04', LEGACY,
        'Opaque `preferences` JSON per user. 0 rows; superseded by the typed '
        'fyp.entrepreneur_preferences.'),
    ('public', 'ai_explanation'): ('ERD-04', LEGACY,
        'Free-text explanation per property/user. 0 rows. Not to be confused with '
        'the absent fyp.ai_explanation that the ORM names.'),
    ('public', 'verification_audit'): ('ERD-04', LEGACY,
        'Status-transition audit for verification (previous_status, new_status, reason).'),
    ('public', 'verification_document'): ('ERD-04', LEGACY,
        'Uploaded evidence documents (storage_key, mime_type, size). 0 rows.'),

    # ---------------- ERD-05 M2 Assessment Workflow -----------------------
    ('public', 'assessment'): ('ERD-05', ACTIVE_RUNTIME,
        'Marketplace assessment header: status timestamps plus a `requirements` JSON '
        'blob. 5 rows, 12 columns. 11 qualified references including m2_repository.py '
        'and stage3_completion.py. The M2 record is a separate table linked through '
        'm2_assessment_links, not a column here.'),
    ('public', 'assessment_workflow_projection'): ('ERD-05', ACTIVE_RUNTIME,
        'Append-only projection of assessment state: 242 rows, projection_sequence, '
        'schema_version, source_fingerprint, projection_data. 4 qualified references '
        '(m2_repository.py).'),
    ('public', 'm2_assessments'): ('ERD-05', ACTIVE_RUNTIME,
        'M2 assessment identity: owner_user_id, instrument_id, revision, '
        'confirmed_revision. 13 rows. 34 qualified references -- the hub of the '
        'workflow domain.'),
    ('public', 'm2_assessment_links'): ('ERD-05', ACTIVE_RUNTIME,
        'Bridge between the marketplace assessment and the M2 assessment, with '
        'revocation columns. 4 rows, 9 qualified references.'),
    ('public', 'm2_answer_revisions'): ('ERD-05', ACTIVE_RUNTIME,
        'One row per answer state transition, keyed by assessment_revision and '
        'item_version_id. 191 rows.'),
    ('public', 'm2_instrument_versions'): ('ERD-05', ACTIVE_RUNTIME,
        'Instrument version header (code, version_tag, approval_state, schema_digest). '
        '1 row.'),
    ('public', 'm2_item_versions'): ('ERD-05', ACTIVE_RUNTIME,
        'Question items within an instrument: item_key, answer_kind, option_values, '
        'allowed_states, lifecycle. 19 rows.'),
    ('public', 'm2_desired_options'): ('ERD-05', ACTIVE_RUNTIME,
        'Per-actor desired option codes per question_version. 0 rows.'),
    ('public', 'm2_confirmation_snapshots'): ('ERD-05', ACTIVE_RUNTIME,
        'Immutable confirmation of an assessment revision: snapshot_json plus '
        'snapshot_digest and acknowledged_issue_ids. 22 rows; the digest is what '
        'downstream authorizations bind to.'),
    ('public', 'm2_business_contexts'): ('ERD-05', ACTIVE_RUNTIME,
        'Built business-context packet bound to a confirmation_id and revision; '
        'carries builder_version, purpose, concept_version. 19 rows.'),
    ('public', 'm2_business_context_builds'): ('ERD-05', ACTIVE_RUNTIME,
        'Build attempt log for the context above (status, last_code, attempt_count). '
        '22 rows.'),
    ('public', 'm2_review_events'): ('ERD-05', ACTIVE_RUNTIME,
        'Owner review events per assessment revision. 20 rows.'),
    ('public', 'm2_review_question_versions'): ('ERD-05', ACTIVE_RUNTIME,
        'Review-generated question versions with supersedes chain. 0 rows.'),
    ('public', 'm2_candidate_owner_reviews'): ('ERD-05', ACTIVE_RUNTIME,
        'Owner decision on a generated candidate (decision, rationale). 0 rows.'),
    ('public', 'm2_candidate_review_assignments'): ('ERD-05', ACTIVE_RUNTIME,
        'Which reviewer is assigned to which candidate, with authority_reference.'),
    ('public', 'm2_measurement_specs'): ('ERD-05', ACTIVE_RUNTIME,
        'Versioned measurement specification (construct, population, response_format, '
        'spec_json, content_digest). 1 row.'),
    ('public', 'm2_measurement_decisions'): ('ERD-05', ACTIVE_RUNTIME,
        'Append-only measurement lifecycle decision (decision, authority, '
        'content_digest). 2 rows.'),
    ('public', 'm2_workflow_summary'): ('ERD-05', DERIVED_VIEW,
        'View over m2_assessments joined to instrument versions, review events, '
        'clarification events, confirmation snapshots and business contexts; '
        'emits one jsonb summary per assessment. 13 rows.'),
    ('public', 'm2_workflow_campaigns'): ('ERD-05', DERIVED_VIEW,
        'View aggregating cq_campaigns with release manifest hash, source_class and '
        'session / receipt counts. 3 rows.'),

    # ---------------- ERD-06 QG, consent and attempts ---------------------
    ('public', 'm2_qg_authorizations'): ('ERD-06', ACTIVE_RUNTIME,
        '26-column exact-bound QG authorization per assessment and objective. '
        '80 rows; the widest authorization surface in the schema.'),
    ('public', 'm2_qg_candidates'): ('ERD-06', ACTIVE_RUNTIME,
        '35-column persisted generated candidate with separate status columns. '
        '11 rows.'),
    ('public', 'm2_qg_candidate_reviews'): ('ERD-06', ACTIVE_RUNTIME,
        'Review decision per candidate with expected_option_codes. 8 rows.'),
    ('public', 'm2_qg_consent_grants'): ('ERD-06', ACTIVE_RUNTIME,
        '28-column append-only consent bound to a confirmed revision and BCB digest. '
        '16 rows.'),
    ('public', 'm2_qg_consent_consumptions'): ('ERD-06', ACTIVE_RUNTIME,
        'The single attempt a grant authorises: consent_id x authorization_id x '
        'candidate_id. 9 rows. Enforces one generation per consent.'),
    ('public', 'm2_qg_recovery_exceptions'): ('ERD-06', GOVERNANCE,
        'Owner-authorised exception to the one-recovery rule, with '
        'max_additional_attempts and revocation. 1 row.'),

    # ---------------- ERD-07 BDJ findings / objectives / research ---------
    ('public', 'm2_bdj_evaluations'): ('ERD-07', ACTIVE_RUNTIME,
        'One evaluation run header per assessment revision (evaluator_version). '
        '0 rows here; 60 bare references in tests.'),
    ('public', 'm2_bdj_findings'): ('ERD-07', ACTIVE_RUNTIME,
        'Deterministic finding rows (rule_id, issue_type, explanation, not_proven, '
        'next_action) with source_answer_ids. 0 rows.'),
    ('public', 'm2_bdj_objective_proposals'): ('ERD-07', ACTIVE_RUNTIME,
        '25-column proposal derived from an evaluation, bound to confirmation, '
        'source fingerprint and context packet hash. 20 rows; 25 qualified references.'),
    ('public', 'm2_bdj_objective_decisions'): ('ERD-07', ACTIVE_RUNTIME,
        'Append-only owner decision on a proposal. 13 rows.'),
    ('public', 'm2_bdj_objective_admissions'): ('ERD-07', ACTIVE_RUNTIME,
        'Append-only admission of the information gap cited by an approved proposal; '
        '17 columns. 3 rows.'),
    ('public', 'm2_confirmed_uncertainties'): ('ERD-07', ACTIVE_RUNTIME,
        'Owner-confirmed uncertainty text bound to a confirmation_id. 1 row. This is '
        'the store the research workspace reads, which is why the workspace is empty '
        'for an assessment whose uncertainty was never confirmed.'),
    ('public', 'm2_research_objective_sources'): ('ERD-07', ACTIVE_RUNTIME,
        'Provenance per research objective (objective_id, provenance). 1 row.'),
    ('public', 'm2_research_clarifications'): ('ERD-07', ACTIVE_RUNTIME,
        'Recorded limitation and broader objective per objective_id. 0 rows.'),
    ('public', 'm2_research_revisions'): ('ERD-07', ACTIVE_RUNTIME,
        'Parent/child objective revision edges with action. 0 rows.'),
    ('public', 'm2_clarification_events'): ('ERD-07', ACTIVE_RUNTIME,
        'Clarification decision stream per finding, sequenced per revision. 0 rows.'),

    # ---------------- ERD-08 CQ delivery and EE-01 measurement ------------
    ('public', 'cq_campaigns'): ('ERD-08', ACTIVE_RUNTIME,
        'Campaign binds an assessment to a manifest release. 3 rows.'),
    ('public', 'cq_manifest_releases'): ('ERD-08', ACTIVE_RUNTIME,
        'Immutable release: manifest_hash, policy_hash, manifest_json, policy_json, '
        'source_class. 3 rows.'),
    ('public', 'cq_bank_versions'): ('ERD-08', ACTIVE_RUNTIME,
        'Question bank version with content_hash and questions_json. 3 rows.'),
    ('public', 'cq_question_assignments'): ('ERD-08', ACTIVE_RUNTIME,
        'Which question version a slot resolves to within a release. 41 rows.'),
    ('public', 'cq_participants'): ('ERD-08', ACTIVE_RUNTIME,
        'campaign_id x respondent_user_id enrolment. 146 rows.'),
    ('public', 'cq_sessions'): ('ERD-08', ACTIVE_RUNTIME,
        'One respondent session: revision, state, consented, consent_version. '
        '146 rows. The hub of the delivery domain.'),
    ('public', 'cq_session_controls'): ('ERD-08', ACTIVE_RUNTIME,
        'Per-session research mode, eligibility and qualification source. 146 rows '
        '(one per session).'),
    ('public', 'cq_collection_state'): ('ERD-08', ACTIVE_RUNTIME,
        'Per-campaign respondent target and lifecycle state. 2 rows.'),
    ('public', 'cq_consent_events'): ('ERD-08', ACTIVE_RUNTIME,
        'Consent decision stream per session revision. 302 rows.'),
    ('public', 'cq_lifecycle_events'): ('ERD-08', ACTIVE_RUNTIME,
        'Session lifecycle action stream. 0 rows.'),
    ('public', 'cq_presentations'): ('ERD-08', ACTIVE_RUNTIME,
        'Which slot was shown to which session at which revision, with context_digest '
        'and decision_id. 917 rows.'),
    ('public', 'cq_render_events'): ('ERD-08', ACTIVE_RUNTIME,
        'Render telemetry per display_id. 866 rows.'),
    ('public', 'cq_routing_decisions'): ('ERD-08', ACTIVE_RUNTIME,
        'Routing decision blob plus hash per session revision. 1352 rows.'),
    ('public', 'cq_answer_revisions'): ('ERD-08', ACTIVE_RUNTIME,
        'Every answer state transition per slot and revision. 811 rows.'),
    ('public', 'cq_effective_answers'): ('ERD-08', ACTIVE_RUNTIME,
        'The resolved answer per session x slot after revision folding. 1846 rows -- '
        'the largest application table in this instance.'),
    ('public', 'cq_rejected_answer_events'): ('ERD-08', ACTIVE_RUNTIME,
        'Rejected submissions with reason and raw_value. 0 rows.'),
    ('public', 'cq_stimulus_deliveries'): ('ERD-08', ACTIVE_RUNTIME,
        'Stimulus delivery record per session revision with stimulus_hash. 270 rows.'),
    ('public', 'cq_submission_receipts'): ('ERD-08', ACTIVE_RUNTIME,
        'Idempotency receipt per request_id with receipt_hash and payload_json. '
        '129 rows.'),
    ('public', 'cq_synthetic_cases'): ('ERD-08', SYNTHETIC,
        'Synthetic case registry: origin, real_reportable, source_sha256. 145 rows. '
        'Part of the synthetic-disclosure pathway, not test scaffolding.'),
    ('public', 'cq_synthetic_execution_events'): ('ERD-08', SYNTHETIC,
        'Snapshot stream for synthetic execution, 6361 rows -- the largest relation '
        'in the database.'),
    ('public', 'cq_synthetic_execution_grants'): ('ERD-08', SYNTHETIC,
        'Operator receipt permitting synthetic execution by a developer. 1 row.'),
    ('public', 'cq_synthetic_import_records'): ('ERD-08', SYNTHETIC,
        'Per-record import ledger with source and imported hashes. 1 row.'),
    ('public', 'cq_synthetic_import_runs'): ('ERD-08', SYNTHETIC,
        'Import run header: package_sha256, plan_sha256, origin, effective_mode, '
        'consent_semantics, real_reportable. 1 row.'),
    ('public', 'cq_synthetic_import_retirements'): ('ERD-08', SYNTHETIC,
        'Retirement record for an import run. 0 rows.'),
    ('public', 'cq_synthetic_preview_grants'): ('ERD-08', SYNTHETIC,
        'Preview grant scoped to a developer with profile anchor hash. 1 row.'),
    ('public', 'cq_schema_migrations'): ('ERD-08', MIGRATION,
        'CQ migration ledger (version, migration_sha256, receipt). 12 rows.'),
    ('public', 'ee01_measurement_snapshots'): ('ERD-08', ACTIVE_RUNTIME,
        '20-column funnel snapshot bound to assessment, campaign, release, slot and '
        'question version, with cutoff, fingerprint and rules_hash. 18 rows.'),
    ('public', 'ee01_category_cells'): ('ERD-08', ACTIVE_RUNTIME,
        'Per-code category cell of a snapshot (x, v, percentage, status). 98 rows.'),
    ('public', 'ee01_source_units'): ('ERD-08', ACTIVE_RUNTIME,
        'The render / answer / rejected unit rows a snapshot was computed from, with '
        'source_hash. 2003 rows.'),
    ('public', 'ee01_report_readbacks'): ('ERD-08', ACTIVE_RUNTIME,
        'Report readback per snapshot with context_hash and status. 18 rows.'),

    # ---------------- ERD-09 AI ledger and change governance --------------
    ('project1_ai', 'runs'): ('ERD-09', GOVERNANCE,
        'One row per model run identity: assessment, revision, source_fingerprint, '
        'policy_fingerprint, work_identity. 22 rows. RLS-scoped.'),
    ('project1_ai', 'attempts'): ('ERD-09', GOVERNANCE,
        'Reserved attempt slot per run: stage, prompt_version, prompt_hash, '
        'request_hash, attempt_slot. 18 rows. A unique constraint on '
        '(run_id, attempt_slot) is what makes a retry refuse rather than duplicate.'),
    ('project1_ai', 'attempt_receipts'): ('ERD-09', GOVERNANCE,
        'Outcome receipt per attempt: outcome, output_digest, model_returned, '
        'provider_response_status. 18 rows.'),
    ('project1_ai', 'bdj_results'): ('ERD-09', GOVERNANCE,
        '24-column validated result per attempt, carrying the ruleset and prompt '
        'identities it was produced under. 0 rows.'),
    ('project1_ai', 'bdj_result_findings'): ('ERD-09', GOVERNANCE,
        'Which finding ids a result produced, with an authority column.'),
    ('project1_ai', 'bdj_result_sources'): ('ERD-09', GOVERNANCE,
        'Source ranking and locator per result (source_rank, source_id, '
        'source_version, source_fingerprint, locator).'),
    ('project1_ai', 'bdj_result_validations'): ('ERD-09', GOVERNANCE,
        'Per-check validation outcome of a result (check_no, check_code, severity, '
        'passed, detail).'),
    ('project1_ai', 'bdj_raw_responses'): ('ERD-09', GOVERNANCE,
        'Model output encrypted at rest (encryption_alg, key_id, ciphertext, '
        'plaintext_digest, retention_until). 0 rows.'),
    ('project1_ai', 'bdj_real_data_authorizations'): ('ERD-09', GOVERNANCE,
        'Single-use authorization binding fingerprint, ruleset hash and prompt hash '
        'with an expiry. 8 rows.'),
    ('project1_ai', 'bdj_authorization_consumptions'): ('ERD-09', GOVERNANCE,
        'Append-only record that one authorization was spent by one attempt. 2 rows.'),
    ('project1_ai', 'finding_provenance'): ('ERD-09', GOVERNANCE,
        'Provenance assertion for a persisted finding: execution_mode, run_id, '
        'output_digest, ruleset and prompt versions. 0 rows.'),
    ('project1_ai', 'schema_versions'): ('ERD-09', MIGRATION,
        'Schema version ledger for the project1_ai schema. 2 rows.'),
    ('cp12', 'guarded_relations'): ('ERD-09', GOVERNANCE,
        'The relation set the CP-12 barrier inspects (relation_oid only). 0 rows.'),
    ('cp12', 'policy'): ('ERD-09', GOVERNANCE,
        'Singleton approval record for the CP-12 barrier (approved, receipt, '
        'external_references_verified). 0 rows -- the barrier is installed but '
        'not yet approved on this database.'),
    ('cp12', 'operations'): ('ERD-09', GOVERNANCE,
        'Discard operation state machine per assessment: PREPARED / DSS_REMOVED / '
        'COMPLETE, with policy_receipt and cleanup_xid. 0 rows. 4 qualified '
        'references in assessment_discard_service.py.'),
    ('cp12', 'target_reviews'): ('ERD-09', GOVERNANCE,
        'Retention and external-inventory receipts per assessment under review.'),
    ('cp12', 'handoff_key'): ('ERD-09', GOVERNANCE,
        'Singleton 32-byte HMAC key for cross-database stage handoff. No default; '
        'missing key refuses every mutation.'),
    ('cp12', 'original_definition'): ('ERD-09', GOVERNANCE,
        'Snapshot of the function definition the barrier replaced, kept as the '
        'rollback reference.'),
}
