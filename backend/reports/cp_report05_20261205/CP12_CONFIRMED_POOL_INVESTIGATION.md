# CP12 confirmed-pool investigation — verified owner-terminal readback

Source: CP12_QUESTION_POOL_AUDIT.json. Database remains localhost:5432/Final_Location_Analysis. Latest current/confirmed revision was rechecked as 14. Marketplace 25f6e217-4b00-476c-85ef-69ac2eb5c523 maps to M2 5d961aa4-a1af-4425-b21e-7c7b7cbdf60a, confirmation 233b6055-9713-4ba2-b39c-4103fe4a9776, BCB e734416b-728f-565b-a487-4012a1303bfc. BCB reproduces and is current.

## Why both pool and exclusion ledgers are empty

| Existing owner-scoped store/readback, including earlier revisions | Rows |
| --- | --- |
| m2_qg_v7_runs | 0 |
| m2_qg_v7_questions | 0 |
| m2_qg_v7_pool_decisions | 0 |
| m2_qg_candidates (Direct-QG) | 0 |
| V7 current/historical/excluded-test readback | 0 / 0 / 0 |
| Direct-QG candidate readback | 0 |

These reads completed successfully through the current owner binding; they were not substituted with empty lists after an exception. The source tables and selection contract exist. No persisted generated candidate reaches review or selection, so there is nothing to exclude or confirm. There is no evidence of a successful historical generation for this assessment. Unpersisted failed provider attempts cannot be ruled out from candidate stores alone. No unrelated assessment or other desktop's questions were copied.

Legacy BDJ proposal/admission rows are also absent. This does not invalidate Restored V3 additional objectives: they use their own deterministic justification decision contract.

## Objectives and measurement readiness

| Objective | Current authority | Validation stimulus readiness | Important limit |
| --- | --- | --- | --- |
| O01 Concept Interest | Permanent, eligible | Ready | Stated concept interest only |
| O02 Product Preference | Permanent, eligible | Ready | Specified-product preferences, not actual purchases |
| O03 Price Acceptability | Permanent, eligible | **Not ready** | Exploration of price-information preferences is available; it does not satisfy exact-priced-offer acceptability |
| O04 Service Preference | Permanent, eligible | Ready | Only confirmed allowed service modes |
| O05 Experience Preference | Permanent, eligible | Ready | Stated experience preferences |
| O06 Segment Interest | Permanent, eligible | Ready for question preparation | Self-reported groups are not verified population membership; no segment verification claim follows |
| AO01 Switching Intention | APPROVED, applicable, eligible | Ready | Decision a625c5c5-f632-4011-8eb8-c9b6514815e1; preparatory alternative-use classification does not itself measure switching |
| AO03 Accessibility Barriers | APPROVED, applicable, eligible | Ready | Decision a0f532a5-d830-40dc-b904-df47bd724216; perceived accessibility is not verified physical accessibility |

Both additional decisions are revision-14 records linked to the exact current confirmation and BCB. Other AO identities remain in the catalogue; this audit found no additional applicable approved objective in the current source. Eligibility and engine readiness are not scientific measurement approval: all eight source objects carry PROPOSED_NOT_CONFIRMED measurement basis.

## Thirteen permanent questionnaire definitions

All Q01–Q13 definitions are present in PreviewQuestionCatalogue. All thirteen have authorized=false and no activation authority. They remain preview-only; their existence is not confirmation, applicability approval, a published release or respondent exposure.

| Definition status | Questions |
| --- | --- |
| BLOCKED_MEASUREMENT | Q01, Q04, Q05, Q06, Q07, Q12 |
| BLOCKED_SOURCE | Q03, Q08, Q09 |
| BLOCKED_OWNER | Q11, Q13 |
| SCIENTIFIC_APPROVAL_PENDING | Q02 |
| G06_APPROVAL_PENDING | Q10 |

Templates can be populated only from declared versioned sources; missing placeholders remain unresolved. Template completeness is separate from routing applicability. A current released question/version and adopted routing policy are required before per-respondent applicability can be accepted. Do not promote the thirteen previews to bypass Stage 4.

## Governed path to a legitimate pool

1. Recheck current confirmation/BCB before any action.
2. Since no eligible stored candidate exists, obtain new questions through the existing governed generation workflow only after separate paid-execution consent, or present a separately reviewed, explicitly nonhuman technical fixture proposal. Do not label manual/fixture questions as model output or persisted history.
3. Use the existing question validation/persistence path. Owner review APPROVED/REJECTED is distinct from pool selection.
4. Select eligible question versions with valid intended option codes, then explicitly confirm the exact pool fingerprint/revision/confirmation. V7 pool decisions bind BCB hash and question SHA; changes invalidate confirmation. No selection is written in this investigation.
5. Re-read confirmed_question_pool.build. Use the entire resulting pool for routing input, including permanent and eligible additional questions; never silently slice to 10/15/20 or import the unapproved preview bank.

Existing API flow: qg-v7/execution-preview -> separate execution-consent -> generate -> questions/{row_id}/decision -> selection -> questions/{row_id}/selection -> confirmed-selection. Preview/read operations create no consent or provider attempt. Approval/selection/confirmation remain named owner actions.

## Exact paid QG proposal — not consented or dispatched

Prepared through the existing read-only qg_v7_execution.prepare service, not a fabricated manifest. Exact file: CP12_QG_EXECUTION_MANIFEST.json. Canonical manifest SHA256:

```text
1d886973e931f4165ba8aab2b82b121adab7abc43831ba722d56c112c556b075
```

The preparation assumption was one candidate per each of eight eligible objectives. Six permanent-objective requests are executable; AO01 and AO03 are held by QG_ADDITIONAL_EXECUTION_CONSENT_SCHEMA_UNSUPPORTED and QG_ADDITIONAL_EXECUTION_AUTHORITY_SCHEMA_UNSUPPORTED. The manifest exposes those holds; ready_for_consent=true means only that the six executable requests can receive separate consent. It does not promise eight questions or additional-objective coverage.

Executable requests: O01 validation, O02 validation, O03 exploration, O04 validation, O05 validation, O06 validation. O03 exploration must never be interpreted as exact-price acceptance.

| Disclosed execution term | Exact proposal |
| --- | --- |
| Provider endpoint | https://tokenharbor.ai/v1/chat/completions |
| Model | deepseek-v4.1-flash-1017 |
| Prompt version | QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2 |
| Requested / executable maximum questions | 8 requested / 6 executable |
| Initial / maximum provider calls | 6 / 18 |
| Recovery | At most 2 bounded recovery rounds after initial; no transport retry |
| Output budget | 4,000 tokens/call; maximum_total_tokens field 72,000 under output-token accounting |
| Input limit / timeout | 64,000 bytes/call / 30 seconds |
| Concurrency | At most 6 |
| Monetary cap | Not supplied; maximum_cost=null, no price table deployed |
| Data disclosed | Objective-relevant confirmed BCB projection, objective/measurement intent, source/binding metadata and applicable uncertainties; not entire context packet |
| Consent/execution/admission | No consent created; 0 calls; no question approval, fielding or report authority |

The existing proposed additional-QG migration is backend/migrations/proposed/20261204_01_additional_qg_execution.sql, with a companion rollback file. It changes existing consent/authority constraints and is **not included in CP11 approval**. No such migration is applied or requested implicitly. Decide whether to review that dependency or explicitly authorize a permanent-only first generation before spending. Re-prepare/revalidate the exact manifest if scope, revision, model or limits change.

## Outstanding implementation decisions

The deployment lacks project1 schema and sitewise_e2e role as well as the three routing tables. Applying the routing DDL alone would not establish a restricted routing runtime principal. Do not introduce superuser runtime access or add grants to bypass this. Keep the principal/grant dependency explicit and separately reviewed.

No exact EGD catalogue, scientific design selection or released synthetic questionnaire can honestly be completed while the confirmed pool is empty. CP13–CP16 preparation proceeds against the existing implementation; actual acceptance waits for legitimate version-bound questions and explicit authorizations.
