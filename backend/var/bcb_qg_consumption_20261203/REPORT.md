# BCB consumption correction — revision 44

No cloud calls, new questions, BCB writes, confirmation changes, publication changes or respondent writes were performed.

Assessment: 15ad0136-6b51-4ce7-aeb8-762f7db41119; revision: 44; BCB hash: 84cf0fe3f0eabcdb461cb9e01cfbf13a2767751aa8d96fadba94232844bfd652

## CP01 — Full inventory and exact request comparison

[Full frozen BCB](PERSISTED_BCB.json) · [Attribute inventory](FULL_BCB_ATTRIBUTE_INVENTORY.csv) · [Mapping JSON](BCB_TO_QG_MAPPING.json)

The actual saved O02 request in campaign 695be981… transmitted seven facts, omitting product categories, fulfilment formats, features and occasion. Earlier captured campaigns sent zero facts. The later omission is proven in scope_request_input: it deduplicated solely on source_ref, so every distinct block fact after the first was discarded. These omissions are not missing business declarations.

[Exact BEFORE dispatched body](O02_BEFORE_DISPATCH_BODY.json) · [AFTER actual planner request and exact prompt, not dispatched](O02_VALIDATION_AFTER_REQUEST.json)

| Frozen attribute | Correct QG mapping | Provenance |
|---|---|---|
| restored_v3.fixed.F1 | Business stage | Per-answer revision |
| restored_v3.fixed.F2 | Confirmed concept / concept_type | bcb:F2@640ca90f-5d80-443b-9d0e-c449e36b0dd7 |
| restored_v3.fixed.F3 | customer_segments | bcb:F3@83b2b7d9-80d2-472a-8379-f1317aa03bf1 |
| restored_v3.fixed.F4 | spending_band_not_exact_offer | bcb:F4@9573c142-0f0b-4ecf-bff7-521a42f38d94 |
| restored_v3.fixed.F5 | Self-reported preparations, list preserved before source lookup | Per-answer revision |
| restored_v3.details.products | product_categories; Planned product categories | bcb:V3_DETAILS@64900b2b-dbcf-4f17-bd32-2281efdbf167 |
| restored_v3.details.services | service_fulfilment_formats | bcb:V3_DETAILS@64900b2b-dbcf-4f17-bd32-2281efdbf167 |
| restored_v3.details.features | customer_facing_features; explicit ordering_capabilities subset | bcb:V3_DETAILS@64900b2b-dbcf-4f17-bd32-2281efdbf167 |
| restored_v3.details.occasion | customer_occasion | bcb:V3_DETAILS@64900b2b-dbcf-4f17-bd32-2281efdbf167 |
| restored_v3.details.exact/product/portion/price/fulfil/charges | Exact Offer only when exact is true; otherwise absent | V3_DETAILS revision, never F4 spending band |
| restored_v3.adaptive.A5 | expected_customer_travel_mode; never service format | bcb:A5@50a4e58f-0653-448c-ab7c-a0346d49f8a7 |
| restored_v3.adaptive.A6 | Reported basis for spending range | Per-answer revision |
| restored_v3.property | Separate property identity/coarse location/quality; no entire catalogue | Frozen confirmation snapshot digest |
| measurement_readiness | Selected objective stimulus readiness; can is not an execution permission | Existing frozen BCB |
| objective_definitions | Selected frozen definition + existing permanent registry definition | Existing BCB and registry-bound authorization |
| deterministic_findings | Only selected-objective findings; no unapproved additional objectives auto-executed | Existing frozen BCB |
| source_references.answer_revisions | Match original typed values and exact V3_DETAILS revision before display formatting | Existing frozen BCB |

## CP02 — Semantic and readiness corrections

- Deduplicate by (source_ref, value), never reference alone. Distinct values may legitimately share V3_DETAILS provenance.
- Cite V3_DETAILS answer revision 64900b2b-dbcf-4f17-bd32-2281efdbf167 for products/services/features/occasion. Match F5 lists before converting them to text.
- Walking is expected travel mode. Delivery/Takeaway are fulfilment formats. Advance ordering is a declared capability, not proof of an online channel. Quick collection is a customer-facing feature. Students is a declared segment, not observed respondent membership.
- The earlier Service decision: Walking label is corrected. Actual provider responses asserted walk-in service; see [saved excerpts](WALK_IN_PROVIDER_EVIDENCE.json). Future VALIDATION candidates asserting undeclared walk-in/dine-in modes are refused. Relevant explicitly hypothetical EXPLORATION remains permitted.
- The property listing title is separated from the business concept: Café is the concept; MD-04816 is the selected property.

| Objective | Frozen stimulus ready | VALIDATION hold |
|---|---|---|
| O01 | True | None |
| O02 | True | None |
| O03 | False | MISSING_EXACT_OFFER_TERMS |
| O04 | True | None |
| O05 | True | None |
| O06 | True | None |

O03 exact-offer validation remains MISSING_EXACT_OFFER_TERMS: exact=false and product/portion/exact price/fulfilment/charges absent. Below RM10 cannot fill the exact price. A non-price-acceptability exploratory information-preference question can still be prepared independently; it is not O03 exact-offer coverage. The actual planner read-only result is [here](ACTUAL_PLANNER_READINESS.json).

O02 was attempted, not simply omitted by objective selection. Its saved exploration justification says the supplied facts contain no product set; the validation request failed provider schema validation. Both are recorded in [historical request outcomes](HISTORICAL_REQUEST_RESULTS.json).

Historical dependencies remain for historical contracts only: sections.questionnaire_stimuli and M2V2-14/15/16. Restored offer extraction and measurement_stimulus now use restored_v3.details. No migration or wholesale historical parser removal is needed.

## CP03 — Property evidence availability

| Item | Proven cause / status |
|---|---|
| suitability_score=null | Deliberately distinct from the source score 0.7391822184306477. Source score_provenance explicitly says is_business_suitability_score=false and is_success_probability=false. Do not relabel that research association as suitability. |
| city/postcode empty | Catalogue columns are empty. A district field exists, but district is not city/postcode; no location value was invented. |
| Peer n=1 | Only one Pulau Pinang catalogue record is present in the actual database, and it is MD-04816 itself. The cohort is not a catalogue-wide sample. |
| P75 unavailable | Original engine requires at least 20 finite competitor-count records; same-type and same-state fallback both leave n=1. No fabricated benchmark or changed threshold. |
| Property verification / inspection | No MD-04816 match in the checked verification or property geospatial tables. F5 does not report site inspection. Source verification fields are null/unknown. Owner declaration and catalogue imports are not independent inspection. |
| Additional geospatial data | Source_data contains recorded competition/transit/road/population fields; property_population_spatial has a matching row. Only competitor count 500m and transit walk distance were mapped into the frozen property block. Other current records must not be silently inserted into revision 44. |
| Frozen quality metadata | Confirmation snapshot already contains feature_snapshot_at=2026-11-03, inventory snapshot raw value, availability UNKNOWN_NOT_VERIFIED, field mapping and limitation. restored_v3_context.build projects property/peers but omits this outer property_evidence metadata from BCB. This is an adapter omission of quality metadata, not proof that verification occurred. |

[Detailed current availability](PROPERTY_EVIDENCE_AVAILABILITY.json) · [Exact confirmation-frozen evidence](FROZEN_PROPERTY_EVIDENCE.json)

Minimum proposed evidence: QG needs concept, categories, formats, features, declared audience/occasion and selected-property coarse identity plus source-quality limitations. Diagnosis additionally needs rental/budget, dated competitor/transit observations and a genuinely sufficient defined peer cohort. Reporting needs exact released question versions, customer/synthetic provenance, EE-01 snapshots, source dates/quality and approved mappings. A suitability score, precise coordinates, all catalogue rows and images are not necessary QG input.

Future confirmation improvement (not applied to revision 44): preserve the existing frozen property_evidence quality metadata in the new BCB; add a small allow-list of district/spatial source references and dated access observations only where actually verified. Missing verification stays missing. Enlarging the real peer dataset requires separate data work, not a fabricated percentile.

## CP04 — Future question quality and duplicate protection

Active future prompt identity: QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2. Input adapter: LEGACY-QG-INDIVIDUAL-RESTORED-CONTEXT/4. Instructions require concise stems (aim ≤35 words), one distinct construct, declared grounding, hypothetical exploratory alternatives, and no copying assumptions from prior questions. The O06 exploratory intent now uses the declared segment rather than hardcoded office-worker/visitor alternatives.

Existing genuinely LIVE questions are duplicate references only, never approved business facts or measurement coverage. The short existing assessment advisory lock now also checks identical declared construct/population/interpretation/response semantics across objective IDs and generation runs. This conservative semantic signature does not claim to resolve every linguistic paraphrase; owner review remains necessary.

## CP05 — Implementation and verification

Changed: qg_v7_input.py, legacy_qg_generation.py, measurement_stimulus.py, qg_fixed_options.py, qg_v7_store.py and prompts.py. Existing services, authorization, validator, generation/persistence, current pool and historical release remain. Targeted checks: 22 passed. Actual persisted revision-44 source was used for all six after-inputs and the real request planner; no cloud dispatch occurred.

[Proposed replacement measurement pool for review](PROPOSED_REPLACEMENT_POOL.md)

Deployment verified on the existing port 8090 (health HTTP 200), PostgreSQL project1_pg18_migrated_tests on 5544. Readback confirms revision 44, original BCB hash, production eleven-question release manifest hash and 60 submitted synthetic sessions unchanged. No new generation or explanation calls were executed during this correction.
