# Objective-based EGD-CS verification

## Conclusion
The engine enforces the mandatory applicable requirements supplied by its adopted catalogue. It does not independently ensure that the catalogue includes every selected research objective. Structural validation is necessary but not sufficient for scientific objective completeness. No engine or adopted policy was modified in this investigation.

## Source findings and minimum corrections

| Requirement | Existing behaviour / finding | Evidence | Minimum necessary correction |
|---|---|---|---|
| Negative preference/low interest must not terminate | PASS for actual low-interest Kota case and negative-ease technical case. No generic low-value terminal in engine; termination uses explicit terminal policies | _execute_ready_set; actual readback below | Preserve signed/substantive negative response codes; never derive eligibility from business sentiment |
| Explicit eligibility only; segment is not eligibility | Terminal validator restricts screen-out conditions to RESPONDENT_QUALIFICATION mappings. This is a role-marker guard, not semantic proof of legitimate eligibility. Kota O06 segment membership is currently labelled qualification and terminates NOT_OFFICE_WORKER; its legitimacy depends on an independently justified office-worker sampling restriction | validate_terminal_policies; KOTA_OBJECTIVE_CATALOGUE_READBACK.json | At catalogue/terminal adoption require documented eligibility justification distinct from segment-analysis objective. If office-worker membership is only segment classification, retire/supersede that future policy with explicit owner-scientific review; do not silently alter frozen release |
| Preserve every selected objective | GAP: EvidenceRequirement has requirement_id/construct/population/mandatory/applicability/role, but no authoritative selected-objective binding. bind_ready_set_policy checks question set and substantive codes, not selected objective-to-requirement completeness | routing_design_engine.py:EvidenceRequirement, _validate_ready_set_policy, bind_ready_set_policy; confirmed_routing_policy.prepare_execution_policy | Freeze explicit selected-objective→mandatory-required-evidence bindings in the existing adoption manifest JSON; verify complete current objective scope before adoption/publication and use those pinned bindings for completeness. Reject missing/optionalized required obligations. Reuse current engine; no new tables/router. Semantic sufficiency remains reviewed, not inferred from question counts |
| Item coverage implies objective coverage | CONDITIONAL: only with a valid exhaustive objective/evidence catalogue. Same codebook/question set does not prove same construct. Counterexample makes TECH.APP optional and early-completes with APP evidence UNRESOLVED | CATALOGUE_SCOPE_COUNTEREXAMPLE.json, isolated/unadopted only | Add adoption-boundary regression rejecting dropped/downgraded selected objective obligations; retain a diagnostic objective coverage matrix |
| Branch/skip and nonresponse | PASS for correctly adopted catalogue. False applicability marks requirement INAPPLICABLE; unknown/refusal leaves applicability unresolved. REFUSED is not substantive evidence | Existing _ready_condition_state and _execute_ready_set; new persisted cases | Preserve three-valued applicability and require reviewed objective-specific applicability, not interest-based de-scoping |
| Early/normal completion | Early requires no unresolved mandatory requirement, no unattempted ASK_WHEN_APPLICABLE item, explicit omission and terminal policy. Normal also checks unfinished collection obligations. allow_incomplete_submission can separately permit submission with EVIDENCE_INSUFFICIENT if explicitly enabled; current releases disable it | _execute_ready_set; adopted policy JSON | Production/adoption boundary must disallow incomplete submission when sufficient evidence for all selected objectives is required; never describe an insufficient receipt as sufficient completion |
| Answer revisions | PASS persisted technical REVISION trace: dependent answer context invalidated, historical answer retained, new path evaluated | CustomerQuestionnaireService._ready_set_route and ready_set_answer_context; existing seven-journey record | Derive objective completeness from current effective proof events, never historical answer presence; bind diagnostic matrix to decision/revision |

Current Kota catalogue contains all eight previously verified objectives and 11 mandatory evidence requirements; this audit found no omitted objective in that frozen mapping. That does not prove every possible catalogue is exhaustive, nor that the scientific interpretations and qualification policy are automatically valid. Original policy/release and all seven technical journeys are preserved.

## New actual persisted cases
Release819f0c53-9c08-50c5-bc16-a0d1f1481d03, run1eeaaac7-d572-5cf3-b7aa-09d527c2a22c. No new questions or release. Two append-only nonhuman sessions through existing grants/service. Explicit audit scope: TECH.CHANNEL, TECH.APP and TECH.COUNTER are mandatory technical research constructs; qualification and feedback choice are procedural; optional detail is supplementary, not a mandatory selected research objective. This is not a replacement for the business objective registry.

| Case/session | Exact sequence | Outcome |
|---|---|---|
| NEGATIVE_CORE_SUFFICIENT / `a3740f2d-67d1-502d-b77f-76634a800e6a` | v7:c759eb9f-83a5-523a-aee8-a7541210d065=YES → v7:f09b76f9-2b22-5c6b-a3d0-f4bc8689ccb2=APP → v7:78744bbc-3a44-5d14-bf03-8a7f3ca2a451=DIFFICULT → v7:770398ab-6015-53fc-a408-12ccac7a9ef6=SHORT | EARLY_COMPLETE |
| NEGATIVE_CORE_INSUFFICIENT / `078d19f6-a751-574e-bbbb-7e5b95f5fd0d` | v7:c759eb9f-83a5-523a-aee8-a7541210d065=YES → v7:f09b76f9-2b22-5c6b-a3d0-f4bc8689ccb2=APP → v7:78744bbc-3a44-5d14-bf03-8a7f3ca2a451=REFUSED → v7:770398ab-6015-53fc-a408-12ccac7a9ef6=SHORT → v7:bb1b8c90-833d-529c-9365-6bfbcb782f93=NONE | EVIDENCE_INSUFFICIENT |

## Objective coverage before and after

| Case | Objective | Before | After negative/refused ease | Final |
|---|---|---|---|---|
| NEGATIVE_CORE_SUFFICIENT | TECH.CHANNEL | INSUFFICIENT | SUFFICIENT | SUFFICIENT |
| NEGATIVE_CORE_SUFFICIENT | TECH.APP | INSUFFICIENT | SUFFICIENT | SUFFICIENT |
| NEGATIVE_CORE_SUFFICIENT | TECH.COUNTER | INSUFFICIENT | INAPPLICABLE | INAPPLICABLE |
| NEGATIVE_CORE_INSUFFICIENT | TECH.CHANNEL | INSUFFICIENT | SUFFICIENT | SUFFICIENT |
| NEGATIVE_CORE_INSUFFICIENT | TECH.APP | INSUFFICIENT | INSUFFICIENT | INSUFFICIENT |
| NEGATIVE_CORE_INSUFFICIENT | TECH.COUNTER | INSUFFICIENT | INAPPLICABLE | INAPPLICABLE |

SUFFICIENT requires all explicitly mapped requirements RESOLVED or demonstrably INAPPLICABLE. INAPPLICABLE is reported separately, not counted as answered. Full per-step evidence proof IDs, states, routing decisions and revision numbers are in OBJECTIVE_COVERAGE_RESULTS.json. Database answers and receipt verification are in OBJECTIVE_DATABASE_READBACK.json.

## Literal negative-interest proof and limits
Original Kota session `361bf53a-cd44-5e89-ac95-17172fee45e0` answered NOT_AT_ALL_INTERESTED, subsequently saved 6 further answers and ended SUBMITTED. This is actual persisted low-interest continuation on the original release, not fabricated as a technical-demo question. The six-question technical instrument contains no interest item: its DIFFICULT response tests negative experience, not interest. A single new six-question journey therefore cannot prove literal negative interest; combined independent persisted evidence establishes the two claims without changing wording.

The insufficient case explicitly chose SHORT but refused mandatory app-ease evidence. Optional NONE feedback did not substitute for that evidence; final EVIDENCE_INSUFFICIENT, can_submit=false and zero submission receipts. In the sufficient case DIFFICULT is substantive proof; counter-ease is inapplicable, and optional detail can be omitted only after all mandatory obligations resolve. Four questions versus five on its applicable full path omits one supplementary item; no mandatory objective evidence was omitted.

## Acceptance and next correction boundary
Runtime compliance with a correct exhaustive catalogue: PASS for the demonstrated policies. Independent preservation of selected-objective scope at adoption: FAIL / genuine gap. Literal negative-interest technical single-case request: NOT_APPLICABLE to current six-question wording; actual original-release proof supplied. Generic scientific sufficiency and eligibility-role correctness: OWNER_SCIENTIFIC_REVIEW_REQUIRED. Owner acceptance remains pending. No runtime modification was made before findings were established; the objective-binding guard is the minimum pending implementation correction, rather than another routing engine. Local agent retains normal distribution, mobile lifecycle, concurrency and final CP15 database verification.
