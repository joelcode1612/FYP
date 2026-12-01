# Restored V3 correction — candidate checkpoint, not application activation

## Latest outcome — owner-directed rollback

The owner subsequently authorized this migration on the actual development database, project1_pg18_migrated_tests at port 5544, without a separate database. A full recoverable custom-format backup was created and fully decoded without executing a restore. The additive decision table was applied and passed real database constraint/RLS checks, including cross-owner denial, duplicate refusal and stale-revision refusal. MIGRATION_RESULTS.json is historical evidence of that successful DDL step, not the current deployment state.

The following application candidate built successfully and passed three backend projection tests and the actual-runtime legacy/cross-owner guard checks. Two frontend regression tests then failed: the candidate held-state view omitted the permanent objective cards and replaced unknown saved-decision state with empty values. Per the owner's explicit instruction to stop and roll back on integration verification failure, implementation stopped. The empty new decision table, its policies/constraints/trigger and its own trigger function were rolled back; zero persisted receipts were deleted. Existing BDJ counts remain 95 proposals and 82 decisions. See ROLLBACK_RESULTS.json for current database state.

The candidate production-source files and integration hooks were archived to C:/Users/HP/Documents/SiteWise_Design_Deliverables/Restored_V3_Evidence/WITHDRAWN_APPLICATION_SOURCE.zip, then withdrawn. Stage 3's two modified source files were restored from the prior verified source package; the candidate router registration was removed. The focused frontend rollback tests pass: 8/8. The app process was not restarted and its served static files were not replaced by this correction. No actual V3 Approve/Reject action, persisted browser readback or positive QG input-builder integration was verified. Those remain NOT_IMPLEMENTED in the active application.

Backup: C:/Users/HP/Documents/SiteWise_Design_Deliverables/database_backups/20261201T053240Z/project1_pg18_migrated_tests.dump. Archive list and full decode pass; no restore into another database was attempted, as requested. Full database restoration was unnecessary for the empty additive-table rollback and could have overwritten unrelated work.

The remaining earlier sections record the initial candidate checkpoint and are superseded by this outcome wherever they describe approvals or deployment status. The authoritative source HTML and source-extraction parity results remain valid. No further migration or activation should run automatically from this folder.

Authoritative supplied file: C:/Users/HP/Downloads/SiteWise_Adaptive_Assessment_V3_Restored.html. No `(2)` file was present at the supplied location. SOURCE_MAP.json records its exact SHA-256 and the requested function locations/digests. The original file remains unchanged.

## Completed implementation work

reference_engine.cjs contains the exact extracted fixed questionnaire, catalogues and requested function bodies, with deliveryOnly, exactReady, refsLinks and auditHTML dependencies. This is executable deterministic code in the backend candidate area, not a new generated diagnosis specification. It accepts caller-supplied property/peer data; none of the embedded demonstration dataset is included. The wrapper selects the first two eligible ranked rules exactly as next() does. Clock and revision inputs are supplied explicitly for reproducible tests. Original business-rule bodies are unchanged.

Eight executable synthetic test cases pass, including P75 nearest-rank at 20 peers, 19-peer hold/state fallback, A1/A2 cap overriding A3/A5, eligible-but-unasked A3 findings, D1, >500 m boundary, delivery-only exclusion, reported preparation, exact-offer validation and AO04–AO07 backlog. These are reference-engine regression tests, not independent Python-port parity, authenticated API tests or live database persistence evidence.

test_source_parity.cjs additionally executes the original supplied HTML script in a restricted offline JavaScript context, with its embedded property dataset and startup rendering removed, and compares all extracted output fields across 192 synthetic combinations. All pass, including exact diagnosis/catalogue HTML, finding explanations, routing and objective readiness. Both sides use caller-supplied synthetic peers and a pinned clock. This proves extraction parity only; production service-port parity remains open. No browser is launched by this test. The browser tool separately refused file-protocol navigation, so interactive visual inspection of the original reference remains blocked, not passed.

The extracted buildBCB retains the original DEMO schema/version and limitations. It is deliberately NOT a production packet, not imported by the running backend, not a registered M2 instrument and not QG authorization. Simulated coverage is always uncertain, demoReview false and chosen empty. Illustrative items remain reference outputs only. Node is used for faithful reference execution; choosing a Python translation or a reviewed JavaScript runtime adapter for production remains engineering work, not something silently activated here.

## Incorrect/missing current application behavior

| HTML source | Current application difference | Required correction |
|---|---|---|
| fixed / questions / next | Existing bound M2V2 has 19 items; earlier ten-group UI was presentation only | Register exact F1–F5, A1–A6, D1 and supporting detail schema as a new family |
| percentile | No authorized current peer-cohort integration in the new UI | Authorized same-state/type cohort, state fallback, minimum 20, nearest-rank P75; pin evidence snapshot |
| rules / diag | Current UI does not implement ranking/cap/D1 | Backend returns eligible, selected, cap-excluded and conditional D1 states |
| buildBCB | Existing current-family BCB lacks this exact adaptive/routing envelope | New family/version adapter, canonical hash and confirmation/evidence bindings; retain old readers |
| findings / evidenceText | Published Stage 3 generically displays all candidate concern cards | Render only reference-triggered BP01–BP07, preserving unasked-versus-answered evidence wording |
| coverageExplanation | Earlier UI did not contain the source's construct-specific justification | Reuse exact source notes; no regeneration |
| evaluate | Earlier UI exposes AO04–AO06 as candidate cards | AO01–AO03 evidence triggers only; AO04–AO07 backlog; stimulus readiness separate from decisions |
| findingsCards / diagnosisHTML | Visual hierarchy matches, but content was not source-exact | Preserve card layout while rendering deterministic backend projections |
| catalogueHTML | Current catalogue selection is unavailable; source uses simulated coverage | Replace simulation with immutable justification review; actual coverage remains QG preparation only |
| items | Illustrative items do not establish approved Q01–Q13 coverage | Never adopt them or modify customer routing/QG prompts in this correction |

## Existing persistence inspected

public.m2_instrument_versions: id/code/version_tag/approval_state/schema_digest.
public.m2_item_versions: instrument_id/item_key/question_text/answer_kind/option_values/allowed_states/lifecycle/sort_order.
public.m2_assessments: owner_user_id/instrument_id/revision/confirmed_revision.
public.m2_answer_revisions: assessment_id/item_version_id/assessment_revision/answer_state/value_json.
public.m2_review_events and public.m2_confirmation_snapshots retain review/current revision/snapshot_json/snapshot_digest.
public.m2_business_contexts stores versioned context packet and hash via the existing context repository.
Its source-declared columns include context_id, assessment_id, owner_user_id, confirmation_id, assessment_revision, schema_version, builder_version, purpose, tenant_id, concept_version, snapshot_digest, packet_hash, canonical_body, packet_json, lifecycle_status, created_at. public.m2_business_context_builds tracks confirmation_id, assessment_id, owner_user_id, assessment_revision, status, last_code, context_id, attempt_count and timestamps. This is a source-schema inspection, not proof that every declared column is currently deployed.
public.m2_bdj_findings has rule/version/explanation/source-answer references, but BDJ-specific semantics must not be changed by pretending V3 was a BDJ provider result.
public.m2_clarification_events points to BDJ findings and records clarification decisions, not this new justification approval contract.
public.m2_bdj_objective_decisions supports APPROVED/REJECTED and unique proposal_id, but proposal_id is a mandatory FK to m2_bdj_objective_proposals. It cannot directly reference a deterministic BP finding without a compatible source/proposal contract change. Existing decisions must retain their meaning.

DECISIONS_MIGRATION_REVIEW.sql is one concrete additive alternative for owner/DB review, not applied. It introduces a decision receipt only because the existing decision FK targets the wrong entity. It proposes owner RLS, unique per-confirmation finding decisions, immutable history and source/rule/justification/context digests. Service-side locking/applicability checks and isolated migration validation remain required; no grants are proposed. The file ends ROLLBACK for review safety. No production migration or activation has occurred.

## Next approval and remaining work

Required owner choice: approve isolated execution/validation of the proposed decision-storage migration; revise the storage approach; or abort that migration. This does not approve production activation. After isolated validation, finish registration manifest, backend endpoints/adapters, actual authorized property/GEO cohort reads, replacement questionnaire UI, source-exact diagnosis review, immutable save/readback/concurrency/revision tests and screenshots. Submit those concrete release results for the separately required activation approval.

The HTML contains no real Approve/Reject persistence definition. Binding a decision to a confirmation + finding key + exact justification digest is an explicit proposed integration contract, not a claim that the original localStorage already implemented it. Approval never changes measurement readiness, coverage or backlog authority.

No new live API route, database write, grant, frontend release, QG prompt change, customer Adaptive Routing change, service restart, commit or push was performed in this correction checkpoint. Actual Restored V3 application screenshots and full-stack acceptance remain NOT_IMPLEMENTED, not replaced by the prior generic UI screenshots.
