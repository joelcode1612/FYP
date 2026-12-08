# CP-05 / CP-07 — Adaptive capability acceptance matrix

Observed: 2026-12-08 01:25 GMT+8  
Status vocabulary required by the owner: `IMPLEMENTED`, `GENERATION_VERIFIED`, `ADOPTION_VERIFIED`, `RUNTIME_VERIFIED`, `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE`, `NOT_VERIFIED`, `BLOCKED`, `FAILED`.

## 1. Matrix

| Capability row | Status | Authoritative evidence | Boundary / limitation |
|---|---|---|---|
| P01 screen-out — current EP-02341 | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | `ADAPTIVE_PATTERN_EVALUATION_20261208.md`: neither published item is a qualification gate; no qualification mapping exists. | Cannot be demonstrated here without fabricating an eligibility requirement. |
| P01 screen-out — system runtime | `RUNTIME_VERIFIED` | Controlled technical fixture run `1eeaaac7…`, session `6264d3e3-5316-5be9-bb72-4f3a90d4dd59`: qualification `NO` → `SCREEN_OUT`, 1 presentation, receipt `302e592d…`; `PERSISTED_JOURNEY_RESULTS.json`, `DATABASE_READBACK.json`. | Synthetic nonhuman fixture. Not a customer finding and not AR-cloud-generated. |
| P02 conditional branching — current EP-02341 | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | Genuine AR cloud: 0 `PROPOSE`, 2 `INDEPENDENT_QUESTION`; independent reference agrees. | No scientifically valid schema-expressible dependency. |
| P02 conditional branching — system runtime | `RUNTIME_VERIFIED` | Controlled fixture: channel `APP` → app ease; `COUNTER` → counter ease; `OTHER` → both channel-ease items inapplicable. Matching and non-matching paths are preserved in `BRANCH_FULL`, `NORMAL` and `SKIP_FULL`. | Deterministic EGD-CS policy, not cloud-generated AR. |
| P03 question skipping — current EP-02341 | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | No applicability condition exists in the adopted release. | No conditional skip can be exercised. |
| P03 question skipping — system runtime | `RUNTIME_VERIFIED` | `SKIP_FULL` session `3f79f5aa…`: channel `OTHER`, both channel-ease items become `NOT_SHOWN`, no answer events for them; 4 presentations instead of 6 unfiltered items. | Synthetic controlled fixture. |
| P04 early completion — current EP-02341 | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | Two items, no supplementary optional item and no early-completion policy in the adopted release. | Adopting one would be fabricated. |
| P04 early completion — system runtime | `RUNTIME_VERIFIED` | `EARLY` session `bf0b9275…`: mandatory evidence resolved, scope `SHORT`, optional detail omitted, 4 presentations vs applicable full 5, receipt `6beec36e…`. `EVIDENCE_INSUFFICIENT` nonresponse case proves the omission gate is not bypassed. | Synthetic controlled fixture; 20% is structural presentation reduction, not scientific efficiency. |
| P05 normal completion — current EP-02341 | `RUNTIME_VERIFIED` | Production session `28d168c1-832d-4d02-97d7-3b45db38b1a9`: `SUBMITTED / COMPLETED / NORMAL_COMPLETE`, `EV_O02` and `EV_O04` resolved, both answers `ANSWERED_SUBSTANTIVE`, receipt `ELIGIBLE`. | Controlled human development pretest, not a genuine customer-demand finding. |
| P05 normal completion — system runtime | `RUNTIME_VERIFIED` | Controlled fixture `NORMAL` and `BRANCH_FULL` sessions, both `NORMAL_COMPLETE`; answer-revision journey also completes normally after a context-changing channel change. | Same synthetic boundary. |
| Independent-question routing — generation | `GENERATION_VERIFIED` | Three genuine cloud AR executions, 15/15 question decisions `INDEPENDENT_QUESTION`, 0 fabricated `PROPOSE`, structural validation 15/15 accepted. | Correct for independent objectives; not a degraded fallback. |
| Independent-question routing — adoption | `ADOPTION_VERIFIED` | `4bf40ae2…` adopted release contains the two independent confirmed questions; no conditional edge was adopted. | — |
| Independent-question routing — runtime | `RUNTIME_VERIFIED` | Production session `28d168c1…` presented both independent questions in the production fielding path. | — |
| Cloud-generated conditional branch | `NOT_VERIFIED` | No legitimate representable dependency exists in any evaluated pool; 0 `PROPOSE`. | Not `FAILED`: the provider was not given a valid dependency to detect. |
| AR terminal-policy generation | `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` | `AR-LT-PROMPT-4-POOL-2` has no terminal-policy output field. P01/P04 are EGD-CS responsibilities. | Do not attribute screen-out/early completion to the AR model. |
| Candidate C generation provenance | `NOT_VERIFIED` | `CP03_CANDIDATE_C_GENERATION_PROVENANCE_20261208.json`: zero `m2_qg_v7_runs` rows for active version/fingerprint; historical questions came from predecessor prompt. | Requires new Candidate C cloud generation if this is mandatory. |

## 2. Generation / adoption / execution correctness separated

### Generation correctness

- Genuine cloud QG produced the historical two-question pool under `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2` / `f423d636…`, not under currently active Candidate C `5d3f3fb2…`.
- Genuine cloud AR produced accepted independent-question dispositions for all 15 evaluated questions. No candidate was manually authored, no provider response was edited, and no validation rejection was hidden.
- A fresh controlled EE cloud call reached the configured provider (`deepseek-v4.1-flash-1017`, HTTP 200, 5,155 tokens) but was correctly rejected by V-validation for an option-count mismatch; it was not persisted as a candidate. See `CP02_EE_CLOUD_CONTROLLED_RESULT_20261208.json`.

### Adoption correctness

- EP-02341 adopted release `4bf40ae2…` bound the two reviewed questions, manifest hash, policy hash and execution readback.
- FIELDING, MEASUREMENT and REPORT_MAPPING are authorized in three separate ledger events; `report_admission` remains false.
- AR produced no conditional proposal, so no conditional edge was adopted. Terminal policies in the controlled fixture were prepared/adopted through EGD-CS, not through AR.

### Execution correctness

- Production fielding and mobile respondent flow completed normally on device `22c9eedb`.
- Scope propagation was corrected so receipt `execution_scope` and nested adaptive `scope` agree; historical digest unchanged.
- Measurement now reads the production session as `Q=1, S=1, A=1, V=1`; the earlier `Q=0` snapshot is retained as immutable evidence of the consent-version defect.
- Controlled fixture demonstrates actual persisted matching/non-matching branch, skip, early completion, screen-out, normal completion, nonresponse and revision journeys.

## 3. Overall determination

The application has **runtime-verified system capability** for P01–P05 in a controlled synthetic instrument and **production runtime-verified** P05 plus independent-question routing on EP-02341. It has **not** demonstrated a cloud-generated conditional branch or cloud-generated terminal policy, because the evaluated instruments contain no legitimate dependency and the AR contract does not emit terminal policies. These are honest capability boundaries, not implementation failures.
