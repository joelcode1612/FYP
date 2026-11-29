# SiteWise environment reference audit

Source files scanned: 1485

| Field | Env key | Files | Mentions | Top files |
|---|---|---:|---:|---|
| `database_url` | `DATABASE_URL` | 61 | 134 | backend\scripts\serve_project1.py(9), backend\scripts\data\sitewise_demand_generator\generate_demand_generators.py(7), backend\scripts\cp04a_live_dispatch_probe.py(6), backend\scripts\import_mock_to_dss.py(6) |
| `supabase_url` | `SUPABASE_URL` | 19 | 42 | backend\src\sitewise\services\photo_storage.py(6), backend\database_standardization\scripts\_supabase_rest.py(4), fyp_jaspr_web\tool\gen_auth_config.js(4), fyp_mobile_app\tool\ensure_sitewise_dev_config.js(4) |
| `m2_database_url` | `M2_DATABASE_URL` | 25 | 36 | backend\scripts\serve_project1.py(6), backend\src\sitewise\db\m2_session.py(3), backend\scripts\cp03f_history_http_verify.py(2), backend\scripts\cp03f_history_screenshots.py(2) |
| `supabase_secret_key` | `SUPABASE_SECRET_KEY` | 10 | 22 | backend\src\sitewise\core\supabase_admin.py(5), backend\database_standardization\scripts\_supabase_rest.py(5), backend\src\sitewise\services\capture_storage.py(2), backend\src\sitewise\services\photo_storage.py(2) |
| `tokenharbor_api_key` | `TOKENHARBOR_API_KEY` | 15 | 22 | backend\scripts\cp04a_live_dispatch_probe.py(3), backend\scripts\project1_ee01_explanation_live_test.py(3), backend\src\sitewise\api\v1\project1_objective_proposals.py(2), backend\scripts\r01_free_tier_bdj_call.py(2) |
| `m2_expected_database` | `M2_EXPECTED_DATABASE` | 13 | 19 | backend\scripts\serve_project1.py(4), backend\src\sitewise\core\db_identity.py(2), backend\src\sitewise\repositories\cq_repository.py(2), backend\scripts\principal_counts.py(2) |
| `project1_runtime_database_url` | `PROJECT1_RUNTIME_DATABASE_URL` | 13 | 18 | backend\scripts\cp04a_live_dispatch_probe.py(3), backend\src\sitewise\dependencies.py(2), backend\scripts\provision_execution_principal.py(2), backend\scripts\verify_ledger_execution_principal.py(2) |
| `supabase_publishable_key` | `SUPABASE_PUBLISHABLE_KEY` | 9 | 16 | fyp_mobile_app\tool\ensure_sitewise_dev_config.js(4), fyp_jaspr_web\tool\gen_auth_config.js(3), backend\src\sitewise\dependencies.py(2), fyp_mobile_app\lib\core\config\mobile_config.dart(2) |
| `tokenharbor_enabled` | `TOKENHARBOR_ENABLED` | 8 | 15 | backend\src\sitewise\api\v1\qg_candidate_live.py(3), backend\scripts\cp04a_live_dispatch_probe.py(3), backend\src\sitewise\project1\routing_design_cloud.py(2), backend\src\sitewise\api\v1\project1_workflow.py(2) |
| `ee01_database_url` | `EE01_DATABASE_URL` | 6 | 12 | backend\src\sitewise\repositories\cq_repository.py(3), backend\src\sitewise\api\v1\customer_questionnaire.py(3), backend\scripts\import_mock_to_dss.py(2), backend\scripts\p0_runtime_state.py(2) |
| `project1_audit_database_url` | `PROJECT1_AUDIT_DATABASE_URL` | 8 | 11 | backend\scripts\cp03d_bdj_execution.py(2), backend\scripts\cp03d_bdj_uncertainty.py(2), backend\scripts\provision_execution_principal.py(2), backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_rules_version` | `PROJECT1_RULES_VERSION` | 6 | 11 | backend\src\sitewise\project1\runs.py(3), backend\scripts\cp04a_live_dispatch_probe.py(3), backend\src\sitewise\api\v1\project1_workflow.py(2), backend\src\sitewise\project1\model_assisted.py(1) |
| `m2_upstream_enabled` | `M2_UPSTREAM_ENABLED` | 9 | 10 | backend\scripts\run_project1_offline.py(2), backend\src\sitewise\dependencies.py(1), backend\src\sitewise\api\v1\assessments.py(1), backend\src\sitewise\api\v1\m2.py(1) |
| `secret_key` | `SECRET_KEY` | 7 | 10 | backend\src\sitewise\services\address_preview_service.py(3), backend\database_standardization\scripts\_supabase_rest.py(2), backend\src\sitewise\core\supabase_admin.py(1), backend\src\sitewise\services\security_audit_service.py(1) |
| `tokenharbor_structured_mode` | `TOKENHARBOR_STRUCTURED_MODE` | 10 | 10 | backend\src\sitewise\project1\provider.py(1), backend\src\sitewise\project1\qg_live.py(1), backend\src\sitewise\project1\routing_design_cloud.py(1), backend\src\sitewise\api\v1\project1_objective_proposals.py(1) |
| `tokenharbor_timeout_seconds` | `TOKENHARBOR_TIMEOUT_SECONDS` | 6 | 10 | backend\src\sitewise\core\config.py(3), backend\src\sitewise\project1\routing_design_cloud.py(2), backend\src\sitewise\project1\runs.py(2), backend\scripts\r01_free_tier_bdj_call.py(1) |
| `tokenharbor_cost_ceiling_usd` | `TOKENHARBOR_COST_CEILING_USD` | 4 | 9 | backend\src\sitewise\api\v1\qg_candidate_live.py(4), backend\src\sitewise\core\config.py(3), backend\src\sitewise\project1\budget.py(1), backend\scripts\qg_explanation_pilot_preflight.py(1) |
| `ee01_expected_database` | `EE01_EXPECTED_DATABASE` | 3 | 7 | backend\src\sitewise\api\v1\customer_questionnaire.py(3), backend\src\sitewise\repositories\cq_repository.py(2), backend\src\sitewise\api\v1\synthetic_inspection.py(2) |
| `project1_workflow_enabled` | `PROJECT1_WORKFLOW_ENABLED` | 5 | 7 | backend\scripts\cp04a_live_dispatch_probe.py(3), backend\src\sitewise\api\v1\project1_workflow.py(1), backend\src\sitewise\api\v1\router.py(1), backend\scripts\run_project1_offline.py(1) |
| `sitewise_age_raster_dir` | `SITEWISE_AGE_RASTER_DIR` | 4 | 7 | backend\src\sitewise\services\age_band_raster_service.py(3), backend\scripts\data\fetch_worldpop_agesex.py(2), backend\src\sitewise\core\config.py(1), backend\src\sitewise\services\property_enrichment_service.py(1) |
| `project1_rules_sha256` | `PROJECT1_RULES_SHA256` | 4 | 6 | backend\scripts\cp04a_live_dispatch_probe.py(3), backend\src\sitewise\project1\bdj.py(1), backend\src\sitewise\project1\model_assisted.py(1), backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `tokenharbor_max_tokens` | `TOKENHARBOR_MAX_TOKENS` | 3 | 6 | backend\src\sitewise\core\config.py(4), backend\src\sitewise\project1\spending.py(1), backend\scripts\qg_explanation_pilot_preflight.py(1) |
| `tokenharbor_model_identity_exception` | `TOKENHARBOR_MODEL_IDENTITY_EXCEPTION` | 5 | 6 | backend\src\sitewise\project1\provider.py(2), backend\src\sitewise\project1\qg_live.py(1), backend\src\sitewise\project1\routing_design_cloud.py(1), backend\src\sitewise\api\v1\project1_objective_proposals.py(1) |
| `analytics_database_url` | `ANALYTICS_DATABASE_URL` | 5 | 5 | backend\src\sitewise\db\analytics_session.py(1), backend\src\sitewise\ingestion\sources\gtfs_importer.py(1), backend\scripts\run_project1_offline.py(1), backend\scripts\cp04b\verify.py(1) |
| `cq_runtime_enabled` | `CQ_RUNTIME_ENABLED` | 3 | 5 | backend\src\sitewise\api\v1\customer_questionnaire.py(3), backend\src\sitewise\services\cq_publication_metadata.py(1), fyp_jaspr_web\lib\features\assessment\data\stage5_publication_api.dart(1) |
| `m2_pool_mode` | `M2_POOL_MODE` | 3 | 5 | backend\src\sitewise\db\pooling.py(3), backend\src\sitewise\db\m2_session.py(1), backend\src\sitewise\repositories\cq_repository.py(1) |
| `m2_protected_identity_enabled` | `M2_PROTECTED_IDENTITY_ENABLED` | 5 | 5 | backend\src\sitewise\db\m2_session.py(1), backend\src\sitewise\repositories\cq_repository.py(1), backend\src\sitewise\repositories\m2_repository.py(1), backend\src\sitewise\services\bdj_synthetic_execution.py(1) |
| `project1_cp07_enabled` | `PROJECT1_CP07_ENABLED` | 4 | 4 | backend\src\sitewise\api\v1\project1_cp07.py(1), backend\src\sitewise\api\v1\router.py(1), backend\scripts\run_project1_offline.py(1), backend\scripts\cp04b\verify.py(1) |
| `project1_objective_pass_budget` | `PROJECT1_OBJECTIVE_PASS_BUDGET` | 1 | 4 | backend\src\sitewise\core\config.py(4) |
| `project1_rules_adoption_receipt` | `PROJECT1_RULES_ADOPTION_RECEIPT` | 2 | 4 | backend\scripts\cp04a_live_dispatch_probe.py(3), backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `supabase_jwks_url` | `SUPABASE_JWKS_URL` | 3 | 4 | backend\src\sitewise\dependencies.py(2), backend\src\sitewise\core\security.py(1), backend\scripts\cp03f_e2e_browser.py(1) |
| `tokenharbor_fallback_model` | `TOKENHARBOR_FALLBACK_MODEL` | 4 | 4 | backend\src\sitewise\project1\provider.py(1), backend\src\sitewise\project1\qg_live.py(1), backend\src\sitewise\api\v1\project1_objective_proposals.py(1), backend\scripts\qg_explanation_pilot_preflight.py(1) |
| `cq_synthetic_preview_enabled` | `CQ_SYNTHETIC_PREVIEW_ENABLED` | 2 | 3 | backend\src\sitewise\api\v1\customer_questionnaire.py(2), backend\src\sitewise\api\v1\synthetic_inspection.py(1) |
| `ee01_explanation_enabled` | `EE01_EXPLANATION_ENABLED` | 1 | 3 | backend\src\sitewise\api\v1\ee01_explanation.py(3) |
| `explanation_store_database_url` | `EXPLANATION_STORE_DATABASE_URL` | 3 | 3 | backend\src\sitewise\api\v1\ee01_explanation.py(1), backend\scripts\p1_1_api_readback_v10.py(1), backend\scripts\v10_governed_persistence.py(1) |
| `google_maps_api_key` | `GOOGLE_MAPS_API_KEY` | 1 | 3 | backend\src\sitewise\services\address_validation_service.py(3) |
| `m2_bcb_persistence_enabled` | `M2_BCB_PERSISTENCE_ENABLED` | 3 | 3 | backend\src\sitewise\api\v1\m2_business_context.py(1), backend\src\sitewise\api\v1\project1_objective_proposals.py(1), backend\scripts\run_project1_offline.py(1) |
| `project1_synthetic_bdj_trial_enabled` | `PROJECT1_SYNTHETIC_BDJ_TRIAL_ENABLED` | 2 | 3 | backend\src\sitewise\api\v1\project1_workflow.py(2), backend\src\sitewise\services\bdj_synthetic_execution.py(1) |
| `sitewise_pu_model_variant` | `SITEWISE_PU_MODEL_VARIANT` | 3 | 3 | backend\src\sitewise\core\config.py(1), backend\src\sitewise\ml\pu_variant.py(1), fyp_jaspr_web\lib\features\recommendations\presentation\pages\ai_recommendations_page.dart(1) |
| `tokenharbor_fallback_enabled` | `TOKENHARBOR_FALLBACK_ENABLED` | 3 | 3 | backend\src\sitewise\project1\provider.py(1), backend\src\sitewise\api\v1\project1_objective_proposals.py(1), backend\scripts\qg_explanation_pilot_preflight.py(1) |
| `db_auto_create` | `DB_AUTO_CREATE` | 1 | 2 | backend\src\sitewise\main.py(2) |
| `explanation_store_expected_database` | `EXPLANATION_STORE_EXPECTED_DATABASE` | 1 | 2 | backend\src\sitewise\api\v1\ee01_explanation.py(2) |
| `explanation_store_expected_port` | `EXPLANATION_STORE_EXPECTED_PORT` | 1 | 2 | backend\src\sitewise\api\v1\ee01_explanation.py(2) |
| `m2_default_instrument_code` | `M2_DEFAULT_INSTRUMENT_CODE` | 2 | 2 | backend\src\sitewise\core\config.py(1), backend\src\sitewise\services\assessment_link_service.py(1) |
| `m2_identity_assertion_key` | `M2_IDENTITY_ASSERTION_KEY` | 2 | 2 | backend\src\sitewise\db\m2_session.py(1), backend\src\sitewise\services\bdj_finding_admission.py(1) |
| `project1_bdj_contract` | `PROJECT1_BDJ_CONTRACT` | 1 | 2 | backend\src\sitewise\core\config.py(2) |
| `project1_issue_policy_adoption_receipt` | `PROJECT1_ISSUE_POLICY_ADOPTION_RECEIPT` | 1 | 2 | backend\src\sitewise\project1\artifact_adoption.py(2) |
| `project1_issue_policy_sha256` | `PROJECT1_ISSUE_POLICY_SHA256` | 1 | 2 | backend\src\sitewise\project1\artifact_adoption.py(2) |
| `project1_issue_policy_version` | `PROJECT1_ISSUE_POLICY_VERSION` | 1 | 2 | backend\src\sitewise\project1\artifact_adoption.py(2) |
| `project1_key_custody_dir` | `PROJECT1_KEY_CUSTODY_DIR` | 1 | 2 | backend\src\sitewise\project1\key_custody.py(2) |
| `sitewise_panorama_enhancement_enabled` | `SITEWISE_PANORAMA_ENHANCEMENT_ENABLED` | 1 | 2 | backend\src\sitewise\services\capture_session_service.py(2) |
| `verification_max_upload_mb` | `VERIFICATION_MAX_UPLOAD_MB` | 1 | 2 | backend\src\sitewise\services\verification_storage.py(2) |
| `cors_origins` | `CORS_ORIGINS` | 1 | 1 | backend\src\sitewise\main.py(1) |
| `cq_publication_database_url` | `CQ_PUBLICATION_DATABASE_URL` | 1 | 1 | backend\src\sitewise\repositories\cq_repository.py(1) |
| `cq_publication_enabled` | `CQ_PUBLICATION_ENABLED` | 1 | 1 | backend\src\sitewise\services\cq_publication_service.py(1) |
| `cq_publication_expected_database` | `CQ_PUBLICATION_EXPECTED_DATABASE` | 1 | 1 | backend\src\sitewise\repositories\cq_repository.py(1) |
| `cq_synthetic_interactive_enabled` | `CQ_SYNTHETIC_INTERACTIVE_ENABLED` | 1 | 1 | backend\src\sitewise\api\v1\synthetic_execution.py(1) |
| `google_maps_timeout_seconds` | `GOOGLE_MAPS_TIMEOUT_SECONDS` | 1 | 1 | backend\src\sitewise\services\address_validation_service.py(1) |
| `log_level` | `LOG_LEVEL` | 1 | 1 | backend\src\sitewise\core\logging.py(1) |
| `m2_pool_max_overflow` | `M2_POOL_MAX_OVERFLOW` | 1 | 1 | backend\src\sitewise\db\pooling.py(1) |
| `m2_pool_recycle_seconds` | `M2_POOL_RECYCLE_SECONDS` | 1 | 1 | backend\src\sitewise\db\pooling.py(1) |
| `m2_pool_size` | `M2_POOL_SIZE` | 1 | 1 | backend\src\sitewise\db\pooling.py(1) |
| `m2_synthetic_instrument_scope` | `M2_SYNTHETIC_INSTRUMENT_SCOPE` | 1 | 1 | backend\src\sitewise\services\instrument_authorization.py(1) |
| `project1_bcb_confirmation_validity_days` | `PROJECT1_BCB_CONFIRMATION_VALIDITY_DAYS` | 1 | 1 | backend\src\sitewise\dependencies.py(1) |
| `project1_cp07_uc_database_url` | `PROJECT1_CP07_UC_DATABASE_URL` | 1 | 1 | backend\src\sitewise\api\v1\project1_cp07.py(1) |
| `project1_findings_prompt_adoption_receipt` | `PROJECT1_FINDINGS_PROMPT_ADOPTION_RECEIPT` | 1 | 1 | backend\src\sitewise\project1\artifact_adoption.py(1) |
| `project1_findings_prompt_sha256` | `PROJECT1_FINDINGS_PROMPT_SHA256` | 1 | 1 | backend\src\sitewise\project1\artifact_adoption.py(1) |
| `project1_findings_prompt_version` | `PROJECT1_FINDINGS_PROMPT_VERSION` | 1 | 1 | backend\src\sitewise\project1\artifact_adoption.py(1) |
| `project1_isolated_database_name` | `PROJECT1_ISOLATED_DATABASE_NAME` | 1 | 1 | backend\src\sitewise\project1\database_identity.py(1) |
| `project1_isolated_database_port` | `PROJECT1_ISOLATED_DATABASE_PORT` | 1 | 1 | backend\src\sitewise\project1\database_identity.py(1) |
| `project1_objective_construct_duplicates_enabled` | `PROJECT1_OBJECTIVE_CONSTRUCT_DUPLICATES_ENABLED` | 1 | 1 | backend\src\sitewise\api\v1\project1_objective_proposals.py(1) |
| `project1_objective_prompt_adoption_receipt` | `PROJECT1_OBJECTIVE_PROMPT_ADOPTION_RECEIPT` | 1 | 1 | backend\src\sitewise\project1\artifact_adoption.py(1) |
| `project1_objective_prompt_sha256` | `PROJECT1_OBJECTIVE_PROMPT_SHA256` | 1 | 1 | backend\src\sitewise\project1\artifact_adoption.py(1) |
| `project1_objective_prompt_version` | `PROJECT1_OBJECTIVE_PROMPT_VERSION` | 1 | 1 | backend\src\sitewise\project1\artifact_adoption.py(1) |
| `project1_retention_receipt_path` | `PROJECT1_RETENTION_RECEIPT_PATH` | 1 | 1 | backend\src\sitewise\project1\retention.py(1) |
| `project1_rules_m2v1_adoption_receipt` | `PROJECT1_RULES_M2V1_ADOPTION_RECEIPT` | 1 | 1 | backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_rules_m2v1_sha256` | `PROJECT1_RULES_M2V1_SHA256` | 1 | 1 | backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_rules_m2v1_version` | `PROJECT1_RULES_M2V1_VERSION` | 1 | 1 | backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_rules_m2v2_adoption_receipt` | `PROJECT1_RULES_M2V2_ADOPTION_RECEIPT` | 1 | 1 | backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_rules_m2v2_sha256` | `PROJECT1_RULES_M2V2_SHA256` | 1 | 1 | backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_rules_m2v2_version` | `PROJECT1_RULES_M2V2_VERSION` | 1 | 1 | backend\src\sitewise\api\v1\project1_workflow.py(1) |
| `project1_synthetic_bdj_prompt_path` | `PROJECT1_SYNTHETIC_BDJ_PROMPT_PATH` | 1 | 1 | backend\src\sitewise\services\bdj_synthetic_execution.py(1) |
| `project1_synthetic_bdj_prompt_sha256` | `PROJECT1_SYNTHETIC_BDJ_PROMPT_SHA256` | 1 | 1 | backend\src\sitewise\services\bdj_synthetic_execution.py(1) |
| `public_registration_autoconfirm` | `PUBLIC_REGISTRATION_AUTOCONFIRM` | 1 | 1 | backend\src\sitewise\api\v1\auth.py(1) |
| `sitewise_expanded64_v2_model_name` | `SITEWISE_EXPANDED64_V2_MODEL_NAME` | 1 | 1 | backend\src\sitewise\ml\pu_expanded.py(1) |
| `sitewise_public_panorama_bucket` | `SITEWISE_PUBLIC_PANORAMA_BUCKET` | 1 | 1 | backend\src\sitewise\services\public_panorama_bridge.py(1) |
| `staff_invitation_claim_seconds` | `STAFF_INVITATION_CLAIM_SECONDS` | 1 | 1 | backend\src\sitewise\api\v1\staff.py(1) |
| `staff_invitation_expiry_minutes` | `STAFF_INVITATION_EXPIRY_MINUTES` | 1 | 1 | backend\src\sitewise\api\v1\staff.py(1) |
| `supabase_admin_timeout_seconds` | `SUPABASE_ADMIN_TIMEOUT_SECONDS` | 1 | 1 | backend\src\sitewise\core\supabase_admin.py(1) |
| `supabase_jwks_cache_seconds` | `SUPABASE_JWKS_CACHE_SECONDS` | 1 | 1 | backend\src\sitewise\dependencies.py(1) |
| `supabase_jwt_leeway` | `SUPABASE_JWT_LEEWAY` | 1 | 1 | backend\src\sitewise\dependencies.py(1) |
| `tokenharbor_qg_fallback_enabled` | `TOKENHARBOR_QG_FALLBACK_ENABLED` | 1 | 1 | backend\src\sitewise\project1\qg_live.py(1) |
| `verification_storage_dir` | `VERIFICATION_STORAGE_DIR` | 1 | 1 | backend\src\sitewise\services\verification_storage.py(1) |
| `project1_bdj_policy` | `PROJECT1_BDJ_POLICY` | 0 | 0 |  |
| `project1_rules_m2v2_a_adoption_receipt` | `PROJECT1_RULES_M2V2_A_ADOPTION_RECEIPT` | 0 | 0 |  |
| `project1_rules_m2v2_a_sha256` | `PROJECT1_RULES_M2V2_A_SHA256` | 0 | 0 |  |
| `project1_rules_m2v2_a_version` | `PROJECT1_RULES_M2V2_A_VERSION` | 0 | 0 |  |
| `sitewise_capture_frame_retention_days` | `SITEWISE_CAPTURE_FRAME_RETENTION_DAYS` | 0 | 0 |  |
| `supabase_jwt_audiences` | `SUPABASE_JWT_AUDIENCES` | 0 | 0 |  |
| `supabase_staff_invite_redirect_url` | `SUPABASE_STAFF_INVITE_REDIRECT_URL` | 0 | 0 |  |

## Zero source references

- `sitewise_capture_frame_retention_days` → `SITEWISE_CAPTURE_FRAME_RETENTION_DAYS`
- `project1_rules_m2v2_a_version` → `PROJECT1_RULES_M2V2_A_VERSION`
- `project1_rules_m2v2_a_sha256` → `PROJECT1_RULES_M2V2_A_SHA256`
- `project1_rules_m2v2_a_adoption_receipt` → `PROJECT1_RULES_M2V2_A_ADOPTION_RECEIPT`
- `project1_bdj_policy` → `PROJECT1_BDJ_POLICY`
- `supabase_jwt_audiences` → `SUPABASE_JWT_AUDIENCES`
- `supabase_staff_invite_redirect_url` → `SUPABASE_STAFF_INVITE_REDIRECT_URL`
