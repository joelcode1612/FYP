# Stage 4 deferred research checks — S4-DEFERRED-RESEARCH-REVIEW/1

Owner instruction: Stage 4 Targeted UI and Workflow Simplification, 4 December 2026.
Scope: development selection and atomic confirmation only. No scientific acceptance, FIELDING or publication authority.

| Rule retained | Development treatment | Review required before production |
|---|---|---|
| Different source BCB / changed cited premises | Compatibility findings remain visible as advisory; source pool unchanged | Confirm factual and measurement compatibility |
| OBJECTIVE_NOT_QUESTIONNAIRE_ELIGIBLE | Advisory | Reconcile applicable objective evidence requirements |
| OBJECTIVE_NOT_ELIGIBLE relevance/applicability portions | Advisory | Validate scientific applicability; actual objective authorization remains mandatory |
| Purpose-specific measurement readiness in compatibility | Advisory | Review intended construct, factual dependencies and required stimulus |
| Original question revision differs | No new review-revision veto; immutable approval retained | Current owner confirmation still binds current revision, BCB and question digest |

Hard gates retained: owner authentication/RLS, actual registry/additional-objective authorization, question approval, provenance and fixture exclusion, superseded version exclusion, schema, immutable digest, intended code/cardinality/exclusivity checks, stale-context/pool race protection, single-use cloud consent and execution limits. QG factual readiness in qg_v7_input._readiness remains unchanged for generation, particularly O03 exact-offer holds.

Deferred logic remains in v7_question_selection._all_reasons/compatibility/advisory_reasons; reasons filters only the enumerated advisory codes. confirmed_question_pool.build preserves advisory metadata and marks any affected confirmed pool development_only. Dynamic publication refuses CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED for such a pool. Existing releases are unchanged.

Final review acceptance: approve the measurement/applicability rules, resolve or explicitly decide each affected question's factual dependencies, test hard-versus-advisory behavior, then version and activate the approved policy. Do not silently treat development confirmation as research acceptance.
