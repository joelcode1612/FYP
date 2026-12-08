# Naming Dependency Audit (CP-01)

Branch: `merge_jed_branch_2`
Commit: `0baec68d4d57dd144553a492ddf5338172518c24`
Scope: all text/code files in the repository excluding `.git`, build output, `.dart_tool`, `node_modules`, `__pycache__`, `.venv` and generated `backend/var` copies (the live OpenAPI snapshot is retained).

## Summary

- **97 files** contain at least one legacy identifier.
- **460 total legacy references** across the three searched families.
- **Zero user-facing Flutter/Jaspr source files** reference `Expanded64`, `Five-Question`, `Final 54` or `Four Category`; the frontend already uses descriptive labels.
- The highest concentrations are the enrichment service, the PU model package and the research scripts. These are internal or persistence-bound and were deliberately **not** globally renamed.

Classification counts (path-based, then reviewed):

| Classification | Files |
|---|---:|
| Internal implementation identifier | 28 |
| Historical research reference | 26 |
| Automated test identifier | 13 |
| Serialization dependency | 7 |
| Test/screenshot tooling identifier | 7 |
| API compatibility dependency | 6 |
| Persistence identifier | 5 |
| Generated/test artifact | 3 |
| Canonical naming source (new) | 1 |
| Presentation identifier | 1 |

## Classification key

- **Canonical naming source (new):** the additive `model_naming.py` module.
- **Internal implementation identifier:** Python/Dart module, class or function names; safe to alias, unsafe to rename without import updates.
- **Serialization dependency:** names that appear in `.joblib` pickles, feature manifests or loader pins.
- **Persistence identifier:** SQL tables/columns, Alembic revisions, queue categories or stored JSON keys.
- **API compatibility dependency:** request/response fields or OpenAPI-visible strings.
- **Presentation identifier:** CSS/JS/tooling names; not ordinary user copy.
- **Historical research reference:** documentation, training scripts, evaluation notebooks or archived reports.
- **Automated test identifier:** test names and fixtures that encode the legacy contract.
- **Generated/test artifact:** snapshots and captured fixtures.

## Inventory

| File | Expanded64 | Five-Question/recommender_v3 | CLSM/Final 54 | Classification |
|---|---:|---:|---:|---|
| `backend/src/sitewise/services/expanded64_enrichment.py` | 36 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/model_naming.py` | 17 | 8 | 6 | Canonical naming source (new) |
| `backend/src/sitewise/ml/pu_expanded.py` | 28 | 0 | 0 | Serialization dependency |
| `docs/expanded64-operational-parity.csv` | 16 | 0 | 0 | Historical research reference |
| `backend/scripts/backfill_expanded64_predictions.py` | 15 | 0 | 0 | Historical research reference |
| `backend/src/sitewise/services/recommendation_search_service.py` | 15 | 0 | 0 | Internal implementation identifier |
| `backend/scripts/recalculate_expanded64_measurements.py` | 14 | 0 | 0 | Historical research reference |
| `backend/tests/api/test_pu47_experimental_and_v3.py` | 10 | 2 | 0 | Automated test identifier |
| `backend/src/sitewise/ml/expanded64_feature_definitions.py` | 11 | 0 | 0 | Serialization dependency |
| `backend/src/sitewise/services/recommendation_generation_service.py` | 8 | 1 | 0 | Internal implementation identifier |
| `docs/location_intelligence_cleanup_report.md` | 9 | 0 | 0 | Historical research reference |
| `backend/alembic/versions/20261125_0003_operational25_category.py` | 8 | 0 | 0 | Persistence identifier |
| `test/.data/recommendation_facets_captured.json` | 8 | 0 | 0 | Generated/test artifact |
| `var/tmp_catalog_fail.txt` | 8 | 0 | 0 | Generated/test artifact |
| `backend/scripts/recalculate_lspm_catalogue_scores.py` | 7 | 0 | 0 | Historical research reference |
| `backend/src/sitewise/api/v1/property_verification.py` | 7 | 0 | 0 | API compatibility dependency |
| `backend/tests/test_expanded64_recovery.py` | 7 | 0 | 0 | Automated test identifier |
| `docs/HANDOFF_CLEANUP_AND_MERGE_PLAN_20261126.md` | 7 | 0 | 0 | Historical research reference |
| `docs/location_intelligence_measurement_matrix.md` | 7 | 0 | 0 | Historical research reference |
| `backend/src/sitewise.egg-info/SOURCES.txt` | 5 | 1 | 0 | Internal implementation identifier |
| `backend/src/sitewise/api/v1/properties.py` | 6 | 0 | 0 | API compatibility dependency |
| `backend/src/sitewise/ml/model_loader.py` | 5 | 1 | 0 | Serialization dependency |
| `docs/sitewise-remediation-status.md` | 6 | 0 | 0 | Historical research reference |
| `fyp_jaspr_web/tool/shot_assessment_workspace.js` | 6 | 0 | 0 | Test/screenshot tooling identifier |
| `backend/ml_reference/recommender_eval/SHAP_PERFORMANCE_REPORT.md` | 5 | 0 | 0 | Historical research reference |
| `backend/src/sitewise/main.py` | 5 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/sitewise_recommender_v3.py` | 0 | 5 | 0 | Internal implementation identifier |
| `backend/src/sitewise/services/property_insights_service.py` | 5 | 0 | 0 | Internal implementation identifier |
| `backend/tests/test_expanded64_v2_consolidation.py` | 5 | 0 | 0 | Automated test identifier |
| `docs/expanded64-operational-enrichment.md` | 5 | 0 | 0 | Historical research reference |
| `fyp_jaspr_web/tool/shot_entry_page.js` | 5 | 0 | 0 | Test/screenshot tooling identifier |
| `fyp_jaspr_web/tool/shot_step5_report.js` | 5 | 0 | 0 | Test/screenshot tooling identifier |
| `backend/alembic/versions/20261125_0001_expanded64_enrichment.py` | 4 | 0 | 0 | Persistence identifier |
| `backend/ml_reference/expanded_pu_64_2026_11_15/INTEGRATION.md` | 4 | 0 | 0 | Historical research reference |
| `backend/scripts/train_final_clsm_54.py` | 0 | 0 | 4 | Historical research reference |
| `backend/src/sitewise/domain/recommendation_scoring.py` | 0 | 4 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/category_clsm.py` | 0 | 0 | 4 | Internal implementation identifier |
| `backend/src/sitewise/repositories/fyp_property_repository.py` | 4 | 0 | 0 | Internal implementation identifier |
| `backend/tests/test_property_insights_service.py` | 4 | 0 | 0 | Automated test identifier |
| `backend/tools/collect_expanded64_features.py` | 4 | 0 | 0 | Historical research reference |
| `ui_review/scripts/review_fixtures.js` | 4 | 0 | 0 | Test/screenshot tooling identifier |
| `backend/alembic/versions/20261125_0002_merge_migration_heads.py` | 3 | 0 | 0 | Persistence identifier |
| `backend/scripts/backfill_location_intelligence.py` | 3 | 0 | 0 | Historical research reference |
| `backend/scripts/benchmarks/bench_shap_baseline.py` | 3 | 0 | 0 | Historical research reference |
| `backend/scripts/drain_location_intelligence.py` | 3 | 0 | 0 | Historical research reference |
| `backend/scripts/verify_model_naming_refactor.py` | 1 | 2 | 0 | Historical research reference |
| `backend/src/sitewise/ml/coordinate_features.py` | 3 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/expanded64_display.py` | 3 | 0 | 0 | Serialization dependency |
| `backend/src/sitewise/ml/expanded64_network.py` | 3 | 0 | 0 | Serialization dependency |
| `backend/src/sitewise/services/expanded64_worker.py` | 3 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/services/explanation_service.py` | 3 | 0 | 0 | Internal implementation identifier |
| `backend/tests/api/test_personalised_recommendations.py` | 3 | 0 | 0 | Automated test identifier |
| `backend/tests/api/test_recommendation_search_pu_gate.py` | 3 | 0 | 0 | Automated test identifier |
| `backend/tests/test_explanation_cache.py` | 3 | 0 | 0 | Automated test identifier |
| `var/openapi_live.json` | 3 | 0 | 0 | Generated/test artifact |
| `backend/docs/10_THREE_LAYER_RECOMMENDATION_SYSTEM.md` | 0 | 2 | 0 | Historical research reference |
| `backend/scripts/ml/precompute_shap_explanations.py` | 2 | 0 | 0 | Historical research reference |
| `backend/src/sitewise/api/v1/catalog.py` | 2 | 0 | 0 | API compatibility dependency |
| `backend/src/sitewise/api/v1/explore.py` | 2 | 0 | 0 | API compatibility dependency |
| `backend/src/sitewise/ml/pu_variant.py` | 2 | 0 | 0 | Serialization dependency |
| `backend/src/sitewise/services/business_concept_service.py` | 2 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/services/location_analysis_service.py` | 2 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/services/property_location_service.py` | 2 | 0 | 0 | Internal implementation identifier |
| `backend/tests/api/test_selected_pu_model.py` | 2 | 0 | 0 | Automated test identifier |
| `backend/tools/audit_expanded64_residential.py` | 2 | 0 | 0 | Historical research reference |
| `fyp_jaspr_web/tool/probe_step3_bdj.js` | 2 | 0 | 0 | Test/screenshot tooling identifier |
| `fyp_jaspr_web/tool/shot_step3_empty.js` | 2 | 0 | 0 | Test/screenshot tooling identifier |
| `fyp_jaspr_web/tool/shot_step4_review.js` | 2 | 0 | 0 | Test/screenshot tooling identifier |
| `shared_logic/lib/src/domain/entities/property_verification.dart` | 2 | 0 | 0 | Internal implementation identifier |
| `shared_logic/lib/src/domain/services/location_analysis_rules.dart` | 2 | 0 | 0 | Internal implementation identifier |
| `backend/candidates/qg_v7_offline_v03/integration_backup/served_main.client.dart.js` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/migrations/pg18/20261123_07_sitewise_analytics_schema.sql` | 1 | 0 | 0 | Persistence identifier |
| `backend/migrations/pg18/20261123_08_fyp_features_population_spatial.sql` | 1 | 0 | 0 | Persistence identifier |
| `backend/ml_reference/four_category_pu_2026_12/README.md` | 0 | 0 | 1 | Historical research reference |
| `backend/ml_reference/four_category_pu_2026_12/package_results.py` | 0 | 0 | 1 | Historical research reference |
| `backend/scripts/benchmarks/bench_shap_after.py` | 1 | 0 | 0 | Historical research reference |
| `backend/scripts/validate_freshness_consolidation.py` | 1 | 0 | 0 | Historical research reference |
| `backend/src/sitewise/api/v1/ml_predictions.py` | 1 | 0 | 0 | API compatibility dependency |
| `backend/src/sitewise/api/v1/recommendations.py` | 1 | 0 | 0 | API compatibility dependency |
| `backend/src/sitewise/domain/suitability_engine.py` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/cli.py` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/feature_bridge.py` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/ml/fnb_category.py` | 0 | 0 | 1 | Internal implementation identifier |
| `backend/src/sitewise/ml/pu_learning.py` | 1 | 0 | 0 | Serialization dependency |
| `backend/src/sitewise/ml/shap_explainer.py` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/repositories/recommendation_candidate_repository.py` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/src/sitewise/services/property_compare_service.py` | 1 | 0 | 0 | Internal implementation identifier |
| `backend/tests/api/test_expanded_property_mapping.py` | 1 | 0 | 0 | Automated test identifier |
| `backend/tests/api/test_layer2_reuse_and_gate.py` | 0 | 1 | 0 | Automated test identifier |
| `backend/tests/test_expanded_property_scores.py` | 1 | 0 | 0 | Automated test identifier |
| `backend/tests/test_fnb_category_model.py` | 0 | 0 | 1 | Automated test identifier |
| `backend/tools/pg18_copy_feature_rows.py` | 1 | 0 | 0 | Historical research reference |
| `docs/phase2-model-inventory.csv` | 0 | 1 | 0 | Historical research reference |
| `fyp_jaspr_web/test/stage_four_five_test.dart` | 0 | 1 | 0 | Automated test identifier |
| `fyp_jaspr_web/web/styles.css` | 1 | 0 | 0 | Presentation identifier |
| `shared_logic/lib/src/data/mappers/catalog_property_mapper.dart` | 1 | 0 | 0 | Internal implementation identifier |
| `shared_logic/lib/src/domain/entities/recommendation_search.dart` | 1 | 0 | 0 | Internal implementation identifier |

Total files: 97; total references: 460

## Decisions

1. `Expanded64_v2`, `expanded64_*` module names, `expanded64_measurements`, queue categories and `source: "expanded64_v2"` are **preserved**.
2. `Five-Question Recommender V3`, `recommender_v3` and the version string are **preserved** as compatibility aliases.
3. New descriptive constants were added in `backend/src/sitewise/ml/model_naming.py` and used by the loader/CLSM/PPRE descriptions.
4. No file was renamed. No global find-and-replace was performed.
5. The four per-category artifact hashes disagree with `SHA256_MANIFEST.json`; this is recorded as a provenance discrepancy, not fixed by editing the manifest.
