# Legacy / current routing compatibility matrix

Audit date: 2026-12-05. This matrix separates compatibility from current authority. A legacy fallback proving that a deterministic engine works is **not** evidence that the current EGD-CS policy has been adopted.

## 1. Mode lifecycle

| Question | Finding | Exact source / evidence |
| --- | --- | --- |
| Which modes exist? | `LEGACY_TRAVERSAL/1` and `EGD_CS_READY_SET/1` | `services/confirmed_routing_policy.py::execution_contract_readiness`, lines 156–157 |
| Which mode is currently reported for target revision 14? | `LEGACY_TRAVERSAL/1` | Fresh read-only call: `ready_set_policy_adopted=false`, `future_compilation_mode=LEGACY_TRAVERSAL/1` |
| Which mode is used by the customer questionnaire service? | The mode pinned in the released policy. No mode is selected dynamically at respondent time. | `services/customer_questionnaire_service.py::_view` → `_transition_route`; `services/dynamic_cq_release.py::verify` |
| Can the dynamic pool be released in legacy mode? | Yes for an ordinary dynamic release when whole-pool routing dispositions are adopted but no EGD policy is adopted. The design then has no `ready_set_policy`. | `dynamic_cq_publication.py::_source` only requires `routing['ready']`; EGD adoption is required explicitly for `synthetic_run_id` |
| Can a legacy fixed-core questionnaire be released? | Yes, through the existing `cq_publication_service` path when no dynamic V7 questions exist. | `dynamic_cq_publication.py::{preview,publish}` return `self.legacy...` when `_source` is `None` |
| Is EGD-CS policy adoption implemented? | Yes. Two ledger events are written: `EVIDENCE_CATALOGUE_ADOPTED` and `EGD_EXECUTION_POLICY_ADOPTED`. | `confirmed_routing_policy.py::adopt_execution_policy`, lines 229–260 |
| Has EGD-CS policy been adopted for the current assessment? | No. Current routing event count is 0; readiness reports no adopted policy. | Read-only target query |
| Is legacy traversal a compatibility fallback? | Yes. It preserves the functional fixed-core and non-EGD dynamic paths. | `routing_design_engine.py::compile_confirmed_pool_design` without `ready_set_policy`; `TransitionDesign` interpreter |
| What activates fallback? | (1) No M2 V7 questions → legacy publication path; (2) complete pool dispositions but no adopted EGD policy → legacy compiled design; (3) no adopted execution policy in readiness output. | `dynamic_cq_publication.py::_source`, `confirmed_routing_policy.py::execution_contract_readiness` |
| Can an adopted EGD-CS policy bind to the actual questionnaire? | Yes. The policy bundle is frozen into `policy_json.confirmed_pool_transitions` and checked against the manifest and release hashes. | `dynamic_cq_release.py::{build,verify}`; `customer_questionnaire_service.py::_release,_transition_route` |
| Can a path accidentally bypass the adopted policy? | Not in the dynamic path. `seed_route` initially lists all questions as SHOWN, but `_transition_route` replaces every design question row using the pinned design. `verify` requires design IDs == manifest IDs. | `customer_questionnaire_service.py::_transition_route`, lines 215–267; `dynamic_cq_release.py::verify`, lines 46–69 |
| Does historical routing adoption prove current adoption? | No. It proves the lifecycle works. Current target has zero candidates/rules/events. | `backend/var/egd_24_pool_20261204/EGD_POLICY_ADOPTION_RECEIPT.json` is for a different assessment/revision |
| Should the deterministic respondent-time engine be replaced? | No. The current architecture deliberately reuses it. | `routing_design_engine.py::{execute_test_transitions,execute_release_transitions}` |

## 2. Responsibility matrix

| Responsibility | Legacy path | EGD-CS path | Current target state | Classification |
| --- | --- | --- | --- | --- |
| Question universe | Fixed Q01–Q13 | Whole confirmed V7 pool | Pool count 0 | BLOCKED_BY_CONFIRMED_POOL |
| Design generation | Historic model proposals | Whole-pool routing campaign | No current candidates | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Conditional rule | Fixed governed gates | Adopted code-fact dependencies | No current graph | IMPLEMENTED_AND_VERIFIED at source |
| Independent question | Fixed core always present | Explicit abstention confirmation | No current dispositions | IMPLEMENTED_AND_VERIFIED at source |
| Ready-set selection | Sequential fixed traversal | Evidence/dependency driven | No current policy | IMPLEMENTED_AND_VERIFIED at source |
| Evidence sufficiency | Not represented | Catalogue requirements and mappings | No current catalogue | IMPLEMENTED_AND_VERIFIED at source |
| Screen-out | Q01/governed legacy screen | Explicit adopted qualification terminal | No current release | PARTIALLY source-verified, live blocked |
| Early completion | Fixed terminal rules only | Explicit evidence-completion policy | No current release | IMPLEMENTED_AND_VERIFIED at source |
| Publication | `cq_publication_service` | `DynamicPublicationService` with EGD checks | No current adaptive release | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Respondent state | Shared CQ service | Same CQ service plus `_transition_route` | No current sessions | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Reporting design cards | Fixed core display | Candidate/independent/adopted design cards | Read path exists, no current results | LEGACY_COMPATIBILITY + IMPLEMENTED_PENDING_INTEGRATION |

## 3. Fallback activation detail

### 3.1 No dynamic question rows

`DynamicPublicationService._source` first checks:

```sql
SELECT 1 FROM m2_qg_v7_questions
WHERE assessment_id = :a AND owner_user_id = :u LIMIT 1
```

If none is found, it returns `None` and both `preview` and `publish` delegate to the legacy publication service. This is intentional compatibility, not a route around an adopted EGD policy: an adopted policy for the same assessment would require a confirmed dynamic pool.

### 3.2 Complete pool but no adopted EGD policy

`confirmed_routing_policy.assemble` compiles a `TransitionDesign` when per-question dispositions are adopted but no `EGD_EXECUTION_POLICY_ADOPTED` event exists. `execution_contract_readiness` labels this `LEGACY_TRAVERSAL/1`. The dynamic release can still be composed, but it is not EGD-CS ready-set execution.

### 3.3 Adopted EGD policy

`_adopted_execution_policy` reads the latest exact event and refuses stale, malformed, test-only, revision-mismatched, question-version-mismatched, or catalogue-unauthorised policy. If valid, `assemble` compiles a `ReadySetTransitionDesign`. For synthetic publication, `dynamic_cq_publication.py` additionally requires:

- `design.execution_mode == EGD_CS_READY_SET/1`
- `execution_policy_adoption_id`
- non-empty `evidence_catalogue_adoption_ids`

## 4. Bypass analysis

| Potential bypass | Protection |
| --- | --- |
| Caller supplies a design through HTTP | Candidate injection route deliberately absent; generation is harness-owned and persistence is `record_admitted` only |
| Caller supplies status/revision/owner | Adoption API derives from server state; expected revision must match; ownership checked |
| Legacy rule still ACTIVE after pool change | `is_current` compares binding fingerprint; stale rules excluded; `mark_stale`/`supersede` preserve history |
| Preview answers become evidence | Stage 5 preview is explicitly linear and non-submitting; respondent service requires display/context/revision |
| Non-substantive answer becomes evidence | `resolution_codes` exclude non-substantive codes; refusal cannot prove substantive evidence |
| Adopted policy silently changes | Digest covers design, policy, question versions, manifest and release hashes; `_release` rejects mismatch |
| EGD policy adopted without scientific review | `approve_evidence_catalogue` must be true; catalogue adoption event and approval ref are required |
| Historical synthetic adoption reused for current assessment | Current context digest, revision, question versions, actor and adoption IDs are rechecked |

## 5. Conclusion

Legacy traversal is a live compatibility mechanism and must be preserved. EGD-CS readiness is present at source and historically executed, but it is not adopted for the current target. The correct path is not to replace the legacy engine; it is to complete the current pool, execute and adopt the existing EGD-CS mechanisms through their existing authority ports.
