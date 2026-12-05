# CP13–CP16 implementation preparation

Latest verified baseline: confirmed revision 14; reproducible BCB; 0 confirmed questions; no generated history; AO01/AO03 approved but QG execution schema-held; routing persistence absent. This document grants no adoption, synthetic writes, measurement execution, provider execution, fielding or report admission.

## CP13 — actual design-selection architecture

The existing mechanism is governed per-question routing-design review and whole-pool assembly, not an autonomous comparison/optimizer of questionnaire-design families.

| Stage | Existing implementation and acceptance |
| --- | --- |
| Prepare | confirmed_question_pool.build -> routing_design_context.build_confirmed_pool_context reads all and only owner-confirmed questions; rejects empty/unconfirmed pools, duplicate IDs and invalid codebooks; binds exact question digests. No silent subset. |
| Generate candidates | routing_pool_integration prepares the registered versioned routing prompt and separate bounded consent manifest. Actual provider dispatch needs separate paid consent. It must produce a disposition for every confirmed question, not a generated answer history. No call made here. |
| Validate | routing_design_contract checks source/fact references, question/option vocabularies, declared dependencies, semantics and supported compiler subset. Current bound parser permits option-derived IS_TRUE conditions with empty values, ALL conjunction and supported ADMIT effects; it refuses advertised-but-unexecutable operators/effects. |
| Evaluate | evaluate_candidates checks cycles, conflicts and uncovered questions. Its result explicitly is structural soundness, not scientific correctness or adoption authority. Contribution/limitation prose is required evidence to review, not proof by itself. |
| Select/review | Owner must review rationale, population/applicability and dependencies. PROPOSE requires reviewed semantic VALID before adoption. INDEPENDENT_QUESTION abstention needs a separate current version-bound independence confirmation; an abstention is not adopted as a causal rule. |
| Assemble | confirmed_routing_policy.assemble requires exactly one current authorized disposition per question, checks adoption/rule/context/version fingerprints and compiles the entire pool. Conflicting/missing dispositions block readiness; the engine does not invent a winner. |
| Execute | EGD_CS_READY_SET/1 chooses a next eligible question only after that scientific review/adoption. Runtime next-question ranking is not Adaptive Design Selection. LEGACY_TRAVERSAL/1 remains supported for historical releases. |

81 hermetic tests passed across test_ic01_pool_subset.py, test_egd_ready_set.py and test_transition_execution.py. They verify compiler/schema/prompt consistency, unsupported shapes, whole-pool technical fixtures, EGD selection and all five transition behaviours. They do not establish actual candidate generation, owner adoption or current-release execution.

## CP14 — exact evidence catalogue preparation contract

No adoptable policy is manufactured for an empty pool. Once actual question versions are confirmed, populate this review matrix for every question and requirement:

| Review field | Required decision and safeguard |
| --- | --- |
| Identity | Requirement ID, construct, population, catalogue ID/version and source references. No objective composite score. |
| Mandatory / optional | Explicit research requirement and per-item obligation, reviewed individually. A questionnaire item being optional does not automatically make its research requirement optional. |
| Applicability | Conditions tied to actual earlier question versions/accepted answer codes. Unknown is unresolved, not false. |
| Exact mapping | Actual question ID and digest, measurement intent, requirement ID and approval reference. No mapping based on similar wording or objective ID alone. |
| Response codes | Exact stored substantive codes; separate refusal, uncertainty, no-preference, none and not-applicable semantics. No global guessed codebook. |
| Availability | Stimulus/version dependencies and explicit unavailable reasons. O03 exact-offer validation remains unavailable even if its exploration question is measured. |
| Dependencies | Hard dependency graph plus applicability/framing references; prove acyclic and invalidate downstream evidence after relevant revisions. |
| Equivalence | Default none. Any alternative evidence mapping or retry after refusal requires explicit equivalence/alternative-attempt authority. Do not merge questions for convenience. |
| Priority and ties | Existing engine ranks mandatory paths first, then reviewed ordinal priority if enabled, then question ID. DISABLED priority still has stable ID tie-breaking. Propose a mode for review; do not invent a scoring/weighting engine. |
| Screen-out | A scientifically justified explicit qualification policy, not negative concept interest. Bind policy ID and exact triggering codes. If no valid qualification item exists, this case is unavailable for the actual instrument. |
| Early completion | Explicit adopted terminal authority, satisfied required evidence and necessary item obligations. Optional omission requires its own policy; do not hide missing mandatory evidence. |
| Normal completion | Declared applicable collection scope complete, with accepted-effective events and terminal reason. Never treat submission alone as research-level sufficiency. |
| Insufficiency | Explicit unresolved/unavailable mandatory requirements, no actionable question or blocked applicability. Do not coerce refusal/uncertainty to a substantive answer. |

Reuse ReadySetPolicy/EvidenceRequirement/EvidenceMapping/ReadyQuestionRule and bind_ready_set_policy in routing_design_engine.py. Do not create another engine. prepare_execution_policy validates/compiles and produces a manifest with question versions, context digest, routing-adoption IDs, catalogue digest and compiled-design digest. record_preparation=False supports a nonpersistent preparation check. Persisted preparation requires the existing reviewed-routing anchor and separate authorization for that write. adopt_execution_policy requires explicit scientific catalogue acknowledgement and exact manifest hash, rechecks the current pool, then appends catalogue and policy adoption events. Preparation cannot substitute for adoption.

Current status: no actual question bindings, no prepared policy, no adopted catalogue. Mandatory/optional assignments, exact option-code mappings, dependencies and terminals remain UNBOUND_PENDING_CONFIRMED_POOL. This is preparation, not completed CP14 acceptance.

## CP15 — authorized synthetic demonstration plan

Use the same configured application/database and existing synthetic provenance/case services after separately authorizing the exact nonhuman release/run/session write scope. Reuse an existing eligible run only if its actual bindings and grants match; do not import obsolete profiles. Reader DSNs and read-only defaults stay unchanged. A compatible restricted write connection and any missing object/permission remain explicit prerequisites, not reasons to use postgres or add grants automatically.

Five independently verified case paths must be prepared from the actual adopted design: qualification screen-out; positive/negative conditional branches; definitive inapplicability skip; legitimate evidence-complete early termination; ordinary completion. Do not add scientifically meaningless conditions to make the demonstration show all five. If actual question content does not support one case, label its technical-fixture demonstration separately and leave actual-release acceptance open.

Drive CustomerQuestionnaireService through SyntheticExecutionService: simulated consent, necessary exposure, presentation, answer, revision and submit with expected revision/manifest hashes. Do not directly insert answer events. Capture presented and not-shown questions, accepted-effective event IDs, dependency invalidation, requirement proofs, terminal policy/reason and immutable history. Restore the same persisted session after reconnect and compare state. Replay frozen accepted events twice through the existing interpreter and compare design digest, next item and terminal results. No session/write or adoption was performed here.

Provenance must remain SYNTHETIC_TEST, real_reportable=false and SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT. A synthetic case is technical execution evidence, never historical customer demand or production participation.

## CP16 — three separate acceptance dimensions

| Dimension | Proof required |
| --- | --- |
| Individual completion | Actual session lifecycle/submission and terminal reason; incomplete submission only under an explicitly adopted policy |
| Routing exposure | Actual presentations/exposure and effective paths at the cutoff; eligible is not the same as shown; skipped/NOT_SHOWN is not a negative answer |
| Research sufficiency | Adopted requirement mappings plus legitimate availability/denominator/sample limitations. Nonzero responses or individual completion do not establish population representativeness or adequate research evidence |

EE-01 uses one effective unit per session at a frozen cutoff. The existing funnel counts Q as qualified units; S as actually shown units; A as shown units classified substantive, non-substantive, refused or invalid under the selected diagnostic contract; V as substantive valid units. A is not shorthand for accepted event count. Check 0 <= V <= A <= S <= Q, exact release/question/source hashes, accepted-effective revision handling, category cells and nonresponse codes. Do not derive demand from NOT_SHOWN or invent percentages where V=0. Source-integrity, claim authority and scientific sufficiency are separate checks.

Question-level ExplanationReadService retrieves existing exact assessment/campaign/snapshot/question results, validates fingerprint/registry/ruleset/context and model provenance, and refuses stale/invalid/mocked evidence. Current stored explanation count is 0 visible, so no genuine persisted LLM readback can be certified. Keep unavailable and deterministic/technical fixture states explicit. No paid regeneration occurs.

The questionnaire-based seven-section report remains intact. Final CP16 acceptance requires actual canonical released-question coverage, authorized charts, matching explanations or legitimate unavailable states, synthetic provenance and R01–R12 admission restrictions. Seven headings or passing unit tests are not that acceptance.
