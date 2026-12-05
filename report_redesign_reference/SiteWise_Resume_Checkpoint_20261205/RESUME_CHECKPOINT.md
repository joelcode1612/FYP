# SiteWise resume checkpoint — 5 December 2026

This document records the actual continuation point of the current Codex chat. It is a handover record, not new authority for a migration, paid call, publication, scientific adoption or production fielding. Current owner priority is the frozen existing architecture and functional integration. Read this before making changes; do not restart completed investigations.

## 1. Start here on the next desktop/session

1. Open the existing FYP checkout and verify its real absolute path. Source checkout in this session is `C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP`, NOT the environment's empty/non-Git `C:\Users\HP\OneDrive\Documents\ChatGPT\FYP` folder.
2. Branch: `merge_jed_branch_2`. Verified HEAD: `c71e53c9c4a37de1a00a645b8b97a14eaca6a3a3` (`final_stage_V1`). Do not substitute merge_main_jed.
3. Preserve all local edits. No commit, push, reset, staging, database clone or additional cloud execution was performed in this checkpoint.
4. Next concrete work: deploy the already-built report label fixes, verify the actual signed-in report, then continue the final-integration checkpoint register. Do not rerun QG, AR, respondent collection or previously applied migrations.
5. Conversation history alone does not transfer files/database. Copy this package and required evidence securely; use the existing backup only with a reviewed restore plan. Do not overwrite the teammate's database blindly.

## 2. Current owner directive and scope

Latest directive: "SiteWise — Final Integration, EDS, Adaptive Routing and Evidence Verification", pasted attachment `C:\Users\HP\.codex\attachments\9b67a670-7166-4026-aa43-beb517a0c3c5\Pasted text.txt`.

CP01 integrated baseline; CP02 M2V3/BCB and additional-objective QG readiness; CP03 actual deterministic routing and five routing behaviours; CP04 evidence sufficiency and reproducible 30/60/100 synthetic cohorts; CP05 EE-01; CP06 question-based Explanation LLM; CP07 frozen seven-section report; CP08 actual integrated acceptance with PASS/FAIL/BLOCKED/NOT_TESTED.

Preserve M2, deterministic BCB, objective registry, existing individual QG, TransitionDesign, EGD-CS, EE-01, ChartSpec, explanation validation/context builder and R01–R12 report admission. No duplicate routing/measurement engine, no invented thresholds, equivalence or dependencies, no objective-level explanation redesign. User separately authorizes migrations, paid model execution, scientific adoption, publication/test-data writes, fielding and production report admission. Prior single-use consents do not authorize new calls.

Frozen visual reference: `C:\Users\HP\Downloads\sitewise-report-design.zip`.
SHA256 `3a30d436687897baacac93b332b6c8f98eeae96abbd560e3dd7374de89cc4baa`.
Contains index.html, report.css and IMPLEMENTATION.md. Reference sample figures are fictional; do not insert them as actual report data. Existing scoped report CSS is an adaptation, not a byte-identical copy. Seven-section report is already implemented and observed in the normal app.

## 3. Existing application and authoritative identities

- Backend: http://127.0.0.1:8090, normal SiteWise FastAPI application.
- Database: PostgreSQL18 `project1_pg18_migrated_tests`, port5544. Preserve current configured connections.
- Listener readback at checkpoint:8090 PID14128,5544 PID3640. PIDs can change: verify before any action. Do not restart PostgreSQL merely to continue.
- Marketplace assessment: `bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2`.
- Linked M2 assessment: `15ad0136-6b51-4ce7-aeb8-762f7db41119`.
- Last confirmed revision verified through normal signed-in report:51. Dynamically resolve current revision before any future mutation; do not assume it remains51.
- Confirmation: `10aff961-7144-4f97-9a18-f71155eb507c`.
- Context: `bc2a6db4-e16f-5724-89fb-d3e8cc35d3ab`.
- BCB fingerprint: `59f76f0d7faec2da74bd90badb173adc76d1247ef4a8754d7086d92806a45729`.
- Selected property:MD-04816. Concept Café; products other beverages, bread/pastries, breakfast/light meals, other food/drink; Delivery/Takeaway; Advance ordering/Quick collection; Students; Social visit. Revision51 report travel mode Public transport; do not reuse revision44 Walking or infer walk-in service.
- Current technical release: `63268b5a-08c4-5215-b741-fc0ae5cfc72c`.
- Campaign: `738b43a1-4545-432e-9e32-a93c75748f3f`.
- Synthetic execution run: `1fc32813-4561-5fef-9b63-0ea92aaa811d`.
- Release manifest: `ca35b751782eb042d8d4270c5e692874e0fc1467cae377c24c636475546024fd`.
- Policy hash: `2b029ad186116ccf1f050e45d589c1104ff8dae3daf8d059505fdb292f1a5a26`.

## 4. Completed catalogue migration — DO NOT REAPPLY

Owner explicitly approved the finalized preservation-first package. It was applied to the existing database, and the backend restarted. Physical `fyp.catalogue_properties`:21 columns,819 unique identities,8 verified local rental associations,811 NULL,zero orphan non-NULL associations. Original view retained as `fyp.catalogue_properties_legacy_20261204` (12rows). `fyp.rental_properties`121rows and `sitewise_app.properties`12rows preserved. Original owner/runtime ACL preserved; no additional RLS/grant changes. Rental and verified-link fingerprints unchanged. Existing overlapping catalogue values preserved. Uploaded 813 foreign-database rental IDs were NOT blindly imported.

Approved package/evidence: `backend/var/cp_db_catalogue_20261204/team_schema/final/`:
- 01_CREATE_REVIEW_TABLE.sql,02_ATOMIC_CUTOVER.sql: applied.
- 03_ROLLBACK_BEFORE_NEW_WRITES.sql: NOT executed; only usable subject to its guards.
- BACKEND_COMPATIBILITY.patch: applied.
- STAGING_RECEIPT.json,CUTOVER_RECEIPT.json,REPOSITORY_READBACK.json,FINAL_READBACK.json,FINAL_MIGRATION_RESULTS.md.
- Frozen PACKAGE_MANIFEST.json retains preparation-time pending status; execution receipts supersede it. Do not reapply because of that old status.

Backup: `C:\Users\HP\Documents\SiteWise_Design_Deliverables\database_backups\20261204T155201-catalogue-team-schema\project1_pg18_migrated_tests.dump`.
SHA256 `ed5abd78bdb12b0af43a7d669a99d32fea72dad135d5ca9a1ebc1d6d655759e5`;15,246,921bytes. PG18 pg_dump archive and full pg_restore readability verified. No restore performed.

Changed backend files (still uncommitted):
- backend/src/sitewise/repositories/catalog_repository.py: tolerate optional absent rental catalogue metadata via JSON extraction, remove missing catalogue_id dependency, retain approved/published filters and prevent duplicate catalogue/rental representation.
- backend/src/sitewise/repositories/fyp_property_repository.py: batch catalogue photo fallback joins authoritative catalogue.rental_property_id; does not invent associations.

Read-only repository checks passed:841 unique public-query entries (819catalogue+22eligible operational additions), existing MD-04816 retained, new unbound MD-03196 has NULL verification/publication authority, bulk retrieval4items, correct photo association, restoredV3 property source_data retrieval.

Separate unresolved merged-schema blockers: `fyp.favorite_property` absent; actual signed-in GET /api/v1/saved-properties/me returned500. `fyp.property_inference_features` and `fyp.verification_audit` previously absent; recommendation/detail paths may remain incompatible. Do not create replacement tables or fake verification. Full Stage1–5 property acceptance was NOT completed. Catalogue unauthenticated GET401 was expected, not authenticated acceptance. Stage4/Stage5 owner read endpoints did return200; publication status GET409 was not a new publication attempt.

## 5. Existing EGD-CS execution and evidence — preserve

Current24-question release contains24 independently adopted routing decisions; zero manufactured conditional dependencies. Mode `EGD_CS_READY_SET/1`. Six bounded mandatory collection questions; mandatory-first, ascending canonical stable-ID tie-breaking; static priority disabled. Group exits and burden budgets disabled. Narrow O02 alternative mapping approved for technical test only, not empirical psychometric equivalence. Incomplete `EVIDENCE_INSUFFICIENT` submission authorized for this synthetic release only.

Previously persisted normal-runtime evidence:
-60distinct existing synthetic respondents,60SUBMITTED sessions,60receipts.
-1380unique session/question presentations;1381presentation/render records including one deliberate answer revision.
-1440effective states:1241substantive,119non-substantive,20SKIPPED,60NOT_SHOWN.
-23questions each;60presentations avoided vs1440full-inventory baseline=4.1667% reduction.
-60/60deterministic replay, sixmandatory collectionquestions preserved,zeroincorrect omissions under approved policy.
-Next-question interpreter mean3.655ms,max18.760ms; answer-service mean1367.5ms is a different measure.
-M1counterfactual fixed baseline and M2matched interpreter replay were NOT separate fielded cohorts.
-All60 correctly `EVIDENCE_INSUFFICIENT`: original O03exact-offer acceptability and full O05independent feature importance remain unavailable. Relative preference/hypothetical appeal do not fulfil importance. Additional respondent-specific gaps remain possible.
-O02 e0e50f4d measured separately Q60/S60/A40/V20; ea1f7d26 NOT_SHOWN,not zero demand. No merged answers or denominator harmonization.
-24EE-01 snapshots,23drawable distributions,oneNOT_SHOWN. Production admission remainsheld.

Five requested adaptive behaviours are NOT all demonstrated by this release: real omission/selection/completion evidence exists; no adopted screen-out,conditional branches or evidence-sufficiency early completion. Existing symbolic unit-fixture paths are not actual adopted respondent paths. Do not force behaviours or claim allfivePASS. New scientific policies/release/test writes need exact authorization.

Main evidence directory: `backend/var/egd_24_pool_20261204/`:
- CONFIRMED_POOL.json,ACTUAL_ROUTING_RESULT.json,LIVE_ROUTING_REVIEW.md.
- EXACT_EGD_POLICY.json,EXACT_POLICY_RELEASE_BINDING.md,EGD_POLICY_ADOPTION_RECEIPT.json.
- SYNTHETIC_PUBLICATION_RECEIPT.json,FINAL_DATABASE_READBACK.json.
- runtime_results/egd-cohort-00.json through-59.json.
- M1_M2_M3_MEASURED_COMPARISON.json,FINAL_EGD_ACCEPTANCE_EVALUATION.md.
- EE01_PERSISTED_MEASUREMENTS.json,EE01_DYNAMIC_CHARTS.json,ACTUAL_REPORT_QUESTION_CHARTS.json.
- evidence_completeness/:ACTUAL_REQUIREMENT_CATALOGUE.json,CHECKPOINT_REGISTER.md,complete traces/CSV forcohort00/01/20/40,physical-phone screenshots,MINIMUM_FUTURE_CORRECTIONS.md.

Mobile implementation: fyp_mobile_app/lib/features/assessment/presentation/cq_session_page.dart; cq_view_model.dart; shared_logic API CQ repository. Previous-navigation defect was already corrected to server answered_question_order. Existing completed receipt retrieved on physical phone22c9eedb; no new answering should be claimed. Fresh interactive sessions require new authorized test participation. Do not reset old submissions.

## 6. Explanation LLM and report — actual completed state

Prior authorized23question-basedcalls:20accepted,persisted genuine deepseek-v4.1-flash-1017 results;2HTTP200 finish_reason=length at6000tokens;1returnedstop but omitted required exact per-code numerical echo (`EXPLANATION_TECHNICAL_CODE_VALUE_MISMATCH`). No retries.189.174s,196727total tokens,costnotreported. Prior consent manifest `274caa6ee8de6ae04c1c6a99b2f909a87c54dc43e30383fbddd6073413f0f12f` is consumed; no new call authorized.

Failures retained:
- v7:4ce6bf30-c414-562c-a23c-46ca329515f3,PROVIDER_INCOMPLETE_RESPONSE,run e05014f9-499e-43ab-a0ba-a6aa7ead38ff.
- v7:94d18123-0d9e-57fa-83fd-1dc6e79e7b1a,EXPLANATION_TECHNICAL_CODE_VALUE_MISMATCH,run38751ed8-3e91-410a-bfc6-cac73a4860a8.
- v7:758df7f1-4bf1-53f2-a6c0-8763d47b1162,PROVIDER_INCOMPLETE_RESPONSE,run0908a374-5d06-4f98-b226-c0c38540efcd.

Evidence: `backend/var/egd_24_pool_20261204/question_explanation_final/FINAL_FUNCTIONAL_EVALUATION.md` plus adjacent raw receipts/results. Do not relabel fallback as LLM or old snapshots as current.

Fresh browser verification on5December: normal signed-in SiteWise Assessment→target→Viewreport displayed sevensections,60participants/60submissions/60receipts,24questionitems,23drawable distributions,20 `LLM EXPLANATION · SYNTHETIC TECHNICAL TEST` panels with persisted resultID/model/registry provenance and3explicit offline fixture panels. Syntheticlimitations and O03/O05 gaps visible. Not a fresh respondent campaign or cloud dispatch.

Sevensections:Overview;BusinessDescription;Location&BusinessEnvironment;CustomerResearchOverview;CustomerQuestionnaireFindings;ResearchSummary&Recommendations;Methodology&Limitations. Preserve sidebar, R01–R12 composition, question-level charts, exact measurement bindings, additional-objective presentation whenauthorized. Location evidence currently unavailable in this report; do not invent it.

## 7. Current uncommitted changes and verification

Full tracked diff saved alongside this document as CURRENT_TRACKED_CHANGES.patch. It includes the2previous approved cataloguefilechanges plus3current report/testfiles. Do not apply blindly to a differentbaseline.

New report corrections (implemented and BUILT, NOT YET DEPLOYED):
1. fyp_jaspr_web/lib/features/assessment/data/question_charts.dart: NO_RESULT + NOT_SHOWN now states no distribution collected/not zero demand instead of falsely saying Measured.
2. fyp_jaspr_web/lib/features/assessment/presentation/pages/assessment_report_view.dart: summary no longer labels every explanation an offline fixture; refers accurately to each question's LLM/offline/availability provenance and syntheticscope.
3. fyp_jaspr_web/test/question_chart_explanation_binding_test.dart: added unshown/no-result regression.

Also corrected ignored offline fixture `backend/tests/project1/test_qg_all_catalogue_objectives.py`: mirror actual restored_v3_inputs envelope; include existing projection fields; separate owner admission from execution schema authority rather than obsolete blanket AO04–07 backlog expectation. Copy included here because Git ignores this path. No application approval gate changed to satisfy a test.

Essential checks completed thissession:
-110passed: test_egd_ready_set.py,test_transition_execution.py,test_explanation_numerical_regression.py,test_question_charts_route.py.
-39passed: test_qg_all_catalogue_objectives.py afterfixturecorrections.
-18passed: Dart question_chart_explanation_binding_test.dart.
-Dart analyze twochangedproductionfiles:Noissues.
-`dart run build_runner build --release --output web:build/jaspr`:success48s,57outputs.

Unrelated untracked backend/prepare_replacements.py exists; NOT inspected/edited or included. Preserve it.

## 8. Pending deployment — exact next action

New build bundle: fyp_jaspr_web/build/jaspr/main.client.dart.js.
SHA256 `92CA2A477D946AD00373C691D9EBEF0AD95647E2E7C2A18BA74AC0F510DA07E2`.
Currently served backend/var/e2e/frontend/main.client.dart.js remains previousbundle:
SHA256 `9E806B24CCFF316AEEF00380BAC03D01F276B231E7193635B80008A75FF0E78B`.

Deploy the normal generated frontend assets to the existing served frontend directory using established project procedure (preserve auth-config/settings). No duplicate server, no PostgreSQLrestart. Then hard-refresh signed-in report and verify summary and NOT_SHOWN label. Recheck all23charts/20liveexplanations remain. Capture updated screenshots. Buildsuccess alone is not deployment or acceptance.

## 9. Incomplete verification attempts — do not mistake for results

Two ad-hoc read-only database inventory attempts in thissession did NOT produce LIVE_DATABASE_READBACK.json:
- Runtime-role query returned NoResultFound because correct owner context was not bound. This is not evidence the assessment is missing. Reuse existing restricted binding helper/service; do not bypass RLS.
- Configured admin READ ONLY inspection subsequently used nonexistent cq_sessions.respondent_id and rolled back. Inspect actual columns before retrying; no databasewrites occurred.
Directory backend/var/final_integration_20261205 was created but no completedliveDBreadback claimed. Verify latest assessmentrevision/schema through actualcontract before continuing. Latest successful currentbrowser readback remainedrevision51.

## 10. Remaining checkpoint register and decisions

|Checkpoint|Current status|Next action|
|---|---|---|
|CP01 baseline|PARTIAL|Teamcataloguemigrationcomplete; missing fyp.favorite_property and othermoduledependencies requireauthoritative schema reconciliation,notunapprovedDDL.|
|CP02 QG additionalobjectives|PARTIAL|All13offline compatibilitytests pass; CP-QG-13B executionauthorization/schema blockers still requirelivereadback and separate migrationapproval ifgenuine. No paidQGneeded.|
|CP03 routing/runtime|PARTIAL|EGD-CS operational withactual60sessions; fiveadoptedlivebehavioursNOTallavailable. Prepare exact honestdemo coverage; retain policygates.|
|CP04 sufficiency|PARTIAL|O03/O05 insufficiencygenuine; no new30/100cohorts or arbitrarythresholds. Prepareconfigs only untiltestdatawrites authorized.|
|CP05 EE-01|PASS for existingbounded60cohort; broadercasesPARTIAL|24savedsnapshots/23distributions; verifylatestDBbindings; do notmixhistory.|
|CP06 explanation|PARTIAL|20liveaccepted,3failed withfallback; freshconsentrequired forretries. No automaticcalls.|
|CP07 report|PARTIAL|Sevensectionreferencealreadyimplemented;2labelcorrectionsbuilt, deployment/updatedscreenshotsPENDING. Locationevidencemissing, notfabricated.|
|CP08 finalacceptance|INCOMPLETE|Consolidate actualAPI/DB/screenshot evidence and exactNOT_TESTED/BLOCKEDcriteria; no broadcompletionclaim.|

No new approval is needed merely to deploy currentauthorized UI corrections or perform read-only checks. Ask only at a genuine new governance/migration/paidcall/testwrite boundary. Existing ownerapproval forhistorical releases doesnot authorizeanewpolicy.

## 11. Resume instruction to paste into a new chat

Read this resume checkpoint and WORKSPACE_READBACK.json. Continue the existing SiteWise finalintegration task from pending reportdeployment. Preserve all dirtywork and historicalrecords. Verify the real checkout/branch and effectiveconfig. Do not rerun completed migrations,QG,AR,60respondentcollection or paidexplanationcalls. Deploy thebuilt reportlabelfixes, verify the normal signed-in report, then complete remainingauthorizedintegrations and honestcheckpointregister. Obtain separateapproval only for newmigrations,paidcalls,scientificadoption,publication,testdatawrites,productionfielding orreportadmission.
