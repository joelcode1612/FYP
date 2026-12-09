# EGD-CS Independent Runtime Acceptance — Historical Ten-Question Instrument

**Overall verdict: FAIL** — EGS-T01 through EGS-T05 PASS; **EGS-T06 FAILS** because the frontend pattern-status derivation does not recognise derived-fact gates as P02 branch points.

> **Historical acceptance only.** This report tests the immutable ten-question release `88632cdc…` and adopted EGD-CS policy `6223c7fc…`. The current live assessment has eleven questions and a different confirmed pool; none of these results describe the current live assessment. No question pool, adoption, release or respondent row was modified.

---

## 1. Exact tested identities

| Item | Value |
|---|---|
| Property | `MD-00095 — Setia Alam Setia Indah Ground Floor Shop For Rent` |
| Marketplace assessment | `a9e56f9f-e13a-4878-bb8b-e69b8a8cf4ff` |
| M2 assessment | `da774d86-2e75-41a5-8ab2-39bb96a7cd12` |
| Original assessment revision | `14` |
| Historical release | `88632cdc-bae0-5b2c-8b9a-fe08720cd073` |
| Adopted EGD-CS policy event | `6223c7fc-9942-4848-9de1-5bbb98ebb1be` |
| Prepared policy event | `ee476f09-f443-4dd7-a4fb-29e0b78715cc` |
| Evidence catalogue adoption | `a2c98354-f754-4486-9ec1-26ef80739ec0` |
| Release manifest hash | `e605745ccf2a4b7c34662f85d972d26dfaf1bab5c4c9822990a8d61432f1c8a0` |
| Release policy hash | `f8c305b14899c9d2862671746d5cb43688bb3a17fcb86f40df84f9a109619e8d` |
| Adopted EGD policy manifest | `1bb874b40a620d5fdb87292da63a0a5161491986e7407e8ef209bd2c44441c0a` |
| Compiled design digest | `a4b2606efd928d1bdb276c7a5f9547dba7266abc50a449a705aa3048bc0f8066` |
| Execution mode | `EGD_CS_READY_SET/1` |
| Stopping policy | `ALL_APPLICABLE_RESOLVED/1` |

## 2. EGS-T01 — original instrument recovered: PASS

- Source: `immutable historical release + adoption ledger (not current pool)`.
- Release manifest hash recomputed with the release digest implementation: **MATCH** (`e605745ccf2a4b7c34662f85d972d26dfaf1bab5c4c9822990a8d61432f1c8a0`).
- Release policy hash recomputed: **MATCH** (`f8c305b14899c9d2862671746d5cb43688bb3a17fcb86f40df84f9a109619e8d`).
- Compiled design digest recomputed from the release: **MATCH**.
- Manifest questions: **10**; assignments: **10**; stored sessions: **1** (one pre-existing `WITHDRAWN` session, not created by this test).
- Respondent-facing questions: **10** (8 independent, 2 conditional follow-ups).
- Internal derived applicability nodes: **2** (server-owned, never respondent-facing).
- Adopted policy event manifest: `1bb874b40a620d5fdb87292da63a0a5161491986e7407e8ef209bd2c44441c0a` — matches the historical report value.
- Adopted bindings: 10 question versions, 10 routing bindings, 1 catalogue binding(s).
- Evidence requirements: **8** (6 mandatory, 2 derived/optional).

### Question key

| Short | Question id | Version |
|---|---|---|
| 7ad395db | `v7:7ad395db-bfe6-5a78-8099-c1b4c60cf8e3` | `330f2c0c339a` |
| 463ce9d2 | `v7:463ce9d2-5e31-55c6-be53-a99e2f4ac810` | `4e1f23a162e3` |
| 42ff5705 | `v7:42ff5705-392f-5038-8cb0-7bf189750d17` | `512176119ce6` |
| ff6cf053 | `v7:ff6cf053-593b-52db-b2a8-2466ef0d0a9c` | `9911073987ae` |
| efdc3664 | `v7:efdc3664-3d57-5ff7-8ba3-cbad197b7777` | `20b9e312ec35` |
| 10becdb2 | `v7:10becdb2-bbee-5035-a1f8-113da5499dcd` | `a4279484c0fb` |
| dd55dcc3 | `v7:dd55dcc3-7517-5959-8c53-a7c21f8cff54` | `b58bbe11805f` |
| 9fa760b7 | `v7:9fa760b7-85c3-5692-b52e-4faa543a9ebd` | `8baaa888c605` |
| 9dd49272 | `v7:9dd49272-803b-58d3-b12f-974e78a1266b` | `e563d507021f` |
| 83115457 | `v7:83115457-55fd-5bc2-8c22-f11ebc494105` | `8dbc51bf6b49` |

### Derived applicability facts

- `DERIVED:DERIVED_APPLICATION_6CEC4F230642` ← `10becdb2`; true codes `TAKEAWAY, EQUAL_PREFERENCE`; digest `210714fef1be`.
- `DERIVED:DERIVED_APPLICATION_F9591B0F1A43` ← `10becdb2`; true codes `DINE_IN, EQUAL_PREFERENCE`; digest `bc83437d8010`.

## 3. EGS-T02 — active implementation inspected: PASS

- `backend/src/sitewise/project1/routing_design_engine.py` — `_execute_ready_set()` at line 855 is the active deterministic ready-set interpreter.
- `backend/src/sitewise/services/confirmed_routing_policy.py` — adoption ledger and execution contract.
- `backend/src/sitewise/api/v1/project1_routing_design.py` — read-only adoption/policy endpoints.
- `backend/src/sitewise/project1/adaptive_design_cards.py` — design-card condition evidence.
- Regression files: `backend/tests/project1/test_egd_ready_set.py`, `backend/tests/project1/test_transition_execution.py`, `fyp_jaspr_web/test/adaptive_pattern_status_test.dart`.

The two previous corrections remain integrated in the engine and were exercised by the six traces:

1. **Permanently unresolved applicability** (engine lines 940–968, 1011–1012, 1044–1049): withheld follow-ups are reported in `unresolved_applicability`, not counted as outstanding obligations; J5/J6 now reach `NORMAL_COMPLETE` with reason `DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY`.
2. **Repeated follow-up presentation** (engine lines 969–989): each ready set is recomputed from recorded answers; no question was presented twice in any journey.

Observation (not a defect in this historical test): the *live* `/execution-contract` endpoint currently refuses with `AR_EGD_ADOPTED_POLICY_BINDING_INVALID`. That is expected drift: the current eleven-question pool no longer matches this historical ten-question adoption. The historical release was therefore read directly from the immutable release row.

## 4. EGS-T03 — six actual EGD-CS execution traces

All runs used the real `_execute_ready_set()` with the compiled release design and the adopted authority, in memory. No QG/AR call, no persistence, no synthetic respondent record.

| Journey | Forced answer | Presented (short ids) | Terminal | can_submit | Reason |
|---|---|---|---|---|---|
| J1_DINE_IN | `DINE_IN` | 10becdb2, 463ce9d2, 7ad395db, 83115457, dd55dcc3, efdc3664, 42ff5705, 9fa760b7, ff6cf053 | NORMAL_COMPLETE | True | `DECLARED_COLLECTION_SCOPE_COMPLETE` |
| J2_TAKEAWAY | `TAKEAWAY` | 10becdb2, 463ce9d2, 7ad395db, 83115457, dd55dcc3, efdc3664, 42ff5705, 9dd49272, ff6cf053 | NORMAL_COMPLETE | True | `DECLARED_COLLECTION_SCOPE_COMPLETE` |
| J3_EQUAL_PREFERENCE | `EQUAL_PREFERENCE` | 10becdb2, 463ce9d2, 7ad395db, 83115457, dd55dcc3, efdc3664, 42ff5705, 9dd49272, 9fa760b7, ff6cf053 | NORMAL_COMPLETE | True | `DECLARED_COLLECTION_SCOPE_COMPLETE` |
| J4_NEITHER | `NEITHER` | 10becdb2, 463ce9d2, 7ad395db, 83115457, dd55dcc3, efdc3664, 42ff5705, ff6cf053 | NORMAL_COMPLETE | True | `DECLARED_COLLECTION_SCOPE_COMPLETE` |
| J5_CANNOT_JUDGE | `CANNOT_JUDGE` | 10becdb2, 42ff5705, 463ce9d2, 7ad395db, 83115457, dd55dcc3, efdc3664, ff6cf053 | NORMAL_COMPLETE | True | `DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY` |
| J6_PREFER_NOT_TO_ANSWER | `PREFER_NOT_TO_ANSWER` | 10becdb2, 42ff5705, 463ce9d2, 7ad395db, 83115457, dd55dcc3, efdc3664, ff6cf053 | NORMAL_COMPLETE | True | `DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY` |

### J1_DINE_IN

- **Presentation order:** `10becdb2` → `463ce9d2` → `7ad395db` → `83115457` → `dd55dcc3` → `efdc3664` → `42ff5705` → `9fa760b7` → `ff6cf053`
- **Selected answers:** `10becdb2=DINE_IN`, `463ce9d2=VI`, `7ad395db=NOT_AT_ALL_IMPORTANT`, `83115457=ITEM_PRICE`, `dd55dcc3=FAMILY_MEAL`, `efdc3664=OTHER_BEVERAGES`, `42ff5705=DINE_IN`, `9fa760b7=NOT_AT_ALL_IMPORTANT`, `ff6cf053=OTHER_BEVERAGES`
- **Applicable questions:** `10becdb2`, `42ff5705`, `463ce9d2`, `7ad395db`, `83115457`, `9fa760b7`, `dd55dcc3`, `efdc3664`, `ff6cf053`
- **Non-applicable (skipped):** `9dd49272`
- **Withheld with unresolved applicability:** none
- **Derived applicability facts:** `D:6CEC4F230642=FALSE`, `D:F9591B0F1A43=TRUE`
- **Evidence status:** `EV_FACT_DERIVED_APPLICATION_6CEC4F230642`=optional:RESOLVED, `EV_FACT_DERIVED_APPLICATION_F9591B0F1A43`=optional:RESOLVED, `EV_O01`=mandatory:RESOLVED, `EV_O02`=mandatory:RESOLVED, `EV_O03`=mandatory:RESOLVED, `EV_O04`=mandatory:RESOLVED, `EV_O05`=mandatory:RESOLVED, `EV_O06`=mandatory:RESOLVED
- **Unresolved mandatory:** `[]`; **outstanding items:** `[]`; **remaining ready set:** `[]`.
- **Terminal:** `NORMAL_COMPLETE`, `can_submit=True`, reason `DECLARED_COLLECTION_SCOPE_COMPLETE`.
- **Repeated question:** False; **dead end:** False.

### J2_TAKEAWAY

- **Presentation order:** `10becdb2` → `463ce9d2` → `7ad395db` → `83115457` → `dd55dcc3` → `efdc3664` → `42ff5705` → `9dd49272` → `ff6cf053`
- **Selected answers:** `10becdb2=TAKEAWAY`, `463ce9d2=VI`, `7ad395db=NOT_AT_ALL_IMPORTANT`, `83115457=ITEM_PRICE`, `dd55dcc3=FAMILY_MEAL`, `efdc3664=OTHER_BEVERAGES`, `42ff5705=DINE_IN`, `9dd49272=NOT_AT_ALL_IMPORTANT`, `ff6cf053=OTHER_BEVERAGES`
- **Applicable questions:** `10becdb2`, `42ff5705`, `463ce9d2`, `7ad395db`, `83115457`, `9dd49272`, `dd55dcc3`, `efdc3664`, `ff6cf053`
- **Non-applicable (skipped):** `9fa760b7`
- **Withheld with unresolved applicability:** none
- **Derived applicability facts:** `D:6CEC4F230642=TRUE`, `D:F9591B0F1A43=FALSE`
- **Evidence status:** `EV_FACT_DERIVED_APPLICATION_6CEC4F230642`=optional:RESOLVED, `EV_FACT_DERIVED_APPLICATION_F9591B0F1A43`=optional:RESOLVED, `EV_O01`=mandatory:RESOLVED, `EV_O02`=mandatory:RESOLVED, `EV_O03`=mandatory:RESOLVED, `EV_O04`=mandatory:RESOLVED, `EV_O05`=mandatory:RESOLVED, `EV_O06`=mandatory:RESOLVED
- **Unresolved mandatory:** `[]`; **outstanding items:** `[]`; **remaining ready set:** `[]`.
- **Terminal:** `NORMAL_COMPLETE`, `can_submit=True`, reason `DECLARED_COLLECTION_SCOPE_COMPLETE`.
- **Repeated question:** False; **dead end:** False.

### J3_EQUAL_PREFERENCE

- **Presentation order:** `10becdb2` → `463ce9d2` → `7ad395db` → `83115457` → `dd55dcc3` → `efdc3664` → `42ff5705` → `9dd49272` → `9fa760b7` → `ff6cf053`
- **Selected answers:** `10becdb2=EQUAL_PREFERENCE`, `463ce9d2=VI`, `7ad395db=NOT_AT_ALL_IMPORTANT`, `83115457=ITEM_PRICE`, `dd55dcc3=FAMILY_MEAL`, `efdc3664=OTHER_BEVERAGES`, `42ff5705=DINE_IN`, `9dd49272=NOT_AT_ALL_IMPORTANT`, `9fa760b7=NOT_AT_ALL_IMPORTANT`, `ff6cf053=OTHER_BEVERAGES`
- **Applicable questions:** `10becdb2`, `42ff5705`, `463ce9d2`, `7ad395db`, `83115457`, `9dd49272`, `9fa760b7`, `dd55dcc3`, `efdc3664`, `ff6cf053`
- **Non-applicable (skipped):** none
- **Withheld with unresolved applicability:** none
- **Derived applicability facts:** `D:6CEC4F230642=TRUE`, `D:F9591B0F1A43=TRUE`
- **Evidence status:** `EV_FACT_DERIVED_APPLICATION_6CEC4F230642`=optional:RESOLVED, `EV_FACT_DERIVED_APPLICATION_F9591B0F1A43`=optional:RESOLVED, `EV_O01`=mandatory:RESOLVED, `EV_O02`=mandatory:RESOLVED, `EV_O03`=mandatory:RESOLVED, `EV_O04`=mandatory:RESOLVED, `EV_O05`=mandatory:RESOLVED, `EV_O06`=mandatory:RESOLVED
- **Unresolved mandatory:** `[]`; **outstanding items:** `[]`; **remaining ready set:** `[]`.
- **Terminal:** `NORMAL_COMPLETE`, `can_submit=True`, reason `DECLARED_COLLECTION_SCOPE_COMPLETE`.
- **Repeated question:** False; **dead end:** False.

### J4_NEITHER

- **Presentation order:** `10becdb2` → `463ce9d2` → `7ad395db` → `83115457` → `dd55dcc3` → `efdc3664` → `42ff5705` → `ff6cf053`
- **Selected answers:** `10becdb2=NEITHER`, `463ce9d2=VI`, `7ad395db=NOT_AT_ALL_IMPORTANT`, `83115457=ITEM_PRICE`, `dd55dcc3=FAMILY_MEAL`, `efdc3664=OTHER_BEVERAGES`, `42ff5705=DINE_IN`, `ff6cf053=OTHER_BEVERAGES`
- **Applicable questions:** `10becdb2`, `42ff5705`, `463ce9d2`, `7ad395db`, `83115457`, `dd55dcc3`, `efdc3664`, `ff6cf053`
- **Non-applicable (skipped):** `9dd49272`, `9fa760b7`
- **Withheld with unresolved applicability:** none
- **Derived applicability facts:** `D:6CEC4F230642=FALSE`, `D:F9591B0F1A43=FALSE`
- **Evidence status:** `EV_FACT_DERIVED_APPLICATION_6CEC4F230642`=optional:RESOLVED, `EV_FACT_DERIVED_APPLICATION_F9591B0F1A43`=optional:RESOLVED, `EV_O01`=mandatory:RESOLVED, `EV_O02`=mandatory:RESOLVED, `EV_O03`=mandatory:RESOLVED, `EV_O04`=mandatory:RESOLVED, `EV_O05`=mandatory:RESOLVED, `EV_O06`=mandatory:RESOLVED
- **Unresolved mandatory:** `[]`; **outstanding items:** `[]`; **remaining ready set:** `[]`.
- **Terminal:** `NORMAL_COMPLETE`, `can_submit=True`, reason `DECLARED_COLLECTION_SCOPE_COMPLETE`.
- **Repeated question:** False; **dead end:** False.

### J5_CANNOT_JUDGE

- **Presentation order:** `10becdb2` → `42ff5705` → `463ce9d2` → `7ad395db` → `83115457` → `dd55dcc3` → `efdc3664` → `ff6cf053`
- **Selected answers:** `10becdb2=CANNOT_JUDGE`, `42ff5705=DINE_IN`, `463ce9d2=VI`, `7ad395db=NOT_AT_ALL_IMPORTANT`, `83115457=ITEM_PRICE`, `dd55dcc3=FAMILY_MEAL`, `efdc3664=OTHER_BEVERAGES`, `ff6cf053=OTHER_BEVERAGES`
- **Applicable questions:** `10becdb2`, `42ff5705`, `463ce9d2`, `7ad395db`, `83115457`, `dd55dcc3`, `efdc3664`, `ff6cf053`
- **Non-applicable (skipped):** none
- **Withheld with unresolved applicability:** `9dd49272` ← 10becdb2=CANNOT_JUDGE, `9fa760b7` ← 10becdb2=CANNOT_JUDGE
- **Derived applicability facts:** `D:6CEC4F230642=UNRESOLVED`, `D:F9591B0F1A43=UNRESOLVED`
- **Evidence status:** `EV_FACT_DERIVED_APPLICATION_6CEC4F230642`=optional:UNRESOLVED, `EV_FACT_DERIVED_APPLICATION_F9591B0F1A43`=optional:UNRESOLVED, `EV_O01`=mandatory:RESOLVED, `EV_O02`=mandatory:RESOLVED, `EV_O03`=mandatory:RESOLVED, `EV_O04`=mandatory:RESOLVED, `EV_O05`=mandatory:RESOLVED, `EV_O06`=mandatory:RESOLVED
- **Unresolved mandatory:** `[]`; **outstanding items:** `[]`; **remaining ready set:** `[]`.
- **Terminal:** `NORMAL_COMPLETE`, `can_submit=True`, reason `DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY`.
- **Repeated question:** False; **dead end:** False.

### J6_PREFER_NOT_TO_ANSWER

- **Presentation order:** `10becdb2` → `42ff5705` → `463ce9d2` → `7ad395db` → `83115457` → `dd55dcc3` → `efdc3664` → `ff6cf053`
- **Selected answers:** `10becdb2=PREFER_NOT_TO_ANSWER`, `42ff5705=DINE_IN`, `463ce9d2=VI`, `7ad395db=NOT_AT_ALL_IMPORTANT`, `83115457=ITEM_PRICE`, `dd55dcc3=FAMILY_MEAL`, `efdc3664=OTHER_BEVERAGES`, `ff6cf053=OTHER_BEVERAGES`
- **Applicable questions:** `10becdb2`, `42ff5705`, `463ce9d2`, `7ad395db`, `83115457`, `dd55dcc3`, `efdc3664`, `ff6cf053`
- **Non-applicable (skipped):** none
- **Withheld with unresolved applicability:** `9dd49272` ← 10becdb2=PREFER_NOT_TO_ANSWER, `9fa760b7` ← 10becdb2=PREFER_NOT_TO_ANSWER
- **Derived applicability facts:** `D:6CEC4F230642=UNRESOLVED`, `D:F9591B0F1A43=UNRESOLVED`
- **Evidence status:** `EV_FACT_DERIVED_APPLICATION_6CEC4F230642`=optional:UNRESOLVED, `EV_FACT_DERIVED_APPLICATION_F9591B0F1A43`=optional:UNRESOLVED, `EV_O01`=mandatory:RESOLVED, `EV_O02`=mandatory:RESOLVED, `EV_O03`=mandatory:RESOLVED, `EV_O04`=mandatory:RESOLVED, `EV_O05`=mandatory:RESOLVED, `EV_O06`=mandatory:RESOLVED
- **Unresolved mandatory:** `[]`; **outstanding items:** `[]`; **remaining ready set:** `[]`.
- **Terminal:** `NORMAL_COMPLETE`, `can_submit=True`, reason `DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY`.
- **Repeated question:** False; **dead end:** False.

## 5. EGS-T04 — applicable design pattern matrix

| Pattern | Status | Evidence |
|---|---|---|
| **P01 — Screen-out** | **NOT_APPLICABLE** | adopted kinds `['NORMAL_COMPLETE']`; SCREEN_OUT observed: False |
| **P02 — Conditional branching** | **APPLICABLE** | one parent `10becdb2` gates 9dd49272, 9fa760b7; J1/J2/J3/J4 select different follow-up sets |
| **P03 — Skip logic** | **APPLICABLE** | 2 gates; skip observed: True; J1/J2/J4 skipped follow-ups |
| **P04 — Early completion** | **NOT_APPLICABLE** | adopted kinds `['NORMAL_COMPLETE']`; EARLY_COMPLETE observed: False |
| **P05 — Normal completion** | **APPLICABLE** | NORMAL_COMPLETE observed: True; stopping policy `ALL_APPLICABLE_RESOLVED/1`; adopted kinds `['NORMAL_COMPLETE']` |

P02/P03/P05 are independently confirmed from the compiled relationships and the six runtime traces, not merely from engine capability. P01/P04 have no adopted terminal policy and no runtime occurrence, so they are `NOT_APPLICABLE`.

## 6. EGS-T05 — completion correctness: PASS

- All six journeys reached a legitimate terminal state (`NORMAL_COMPLETE`).
- No question was presented twice; no journey ended with an actionable ready set left unserved.
- J1/J2/J4 skipped exactly the non-applicable follow-ups; no artificial mandatory evidence was created for them.
- J5/J6 (`CANNOT_JUDGE`, `PREFER_NOT_TO_ANSWER`) kept both derived facts `UNRESOLVED`, reported both follow-ups as withheld with the deciding answer code, resolved all six mandatory evidence requirements, and reached `NORMAL_COMPLETE` without coercion.
- No `DERIVED:` internal node appears in any presentation order; internal facts were evaluated server-side only.
- No bypass flags were used: `allow_incomplete_submission=False`, `allow_supplementary_omission=False`, `evidence_completion_policy_id=''`.

## 7. EGS-T06 — pattern-status display: FAIL

`stage4_adaptive_routing_panel.dart:658-709` renders `deriveAdaptivePatternStatus()` strings verbatim; it introduces no second classifier. P03, P05, P01 and P04 match the runtime evidence. P02 does not.

The historical design gates two follow-ups on two server-owned derived facts. `adaptive_design_cards.py:423-462` resolves derived-fact conditions to `OTHER_FACT` with no parent question id. `adaptive_pattern_status.dart:97-99` only accepts `ANSWER_OPTION` conditions as `parentAnswerConditions`, so `:236-249` builds an empty branch-parent map and `:251-265` displays “no answer-option branch point”.

Isolated derivation probe using two applied `OTHER_FACT` gates from the same source:

```text
P02 => Applied: 2 exclusion rule(s); no answer-option branch point — no single parent question differentiates two downstream questions
P03 => Applied: 2 question gate(s) — non-applicable questions are excluded without removing required evidence
branchParents => []
```

Runtime truth is the opposite: one O04 answer (`v7:10becdb2…`) gates two different downstream questions through its two derived facts. The UI under-reports P02 for this instrument. No result in this report is presented as a current live-assessment status.

## 8. Defects and observations

| ID | Severity | Finding | Root cause |
|---|---|---|---|
| DEF-01 | Medium | Stage 4 displays P02 as “no answer-option branch point” although the runtime has a real branch point. | Derived-fact conditions are emitted as `OTHER_FACT` without a parent question mapping; the Dart derivation counts only `ANSWER_OPTION`. |
| OBS-01 | Informational | Live `/execution-contract` refuses with `AR_EGD_ADOPTED_POLICY_BINDING_INVALID`. | Expected drift — the live pool is eleven questions; historical adoption was ten. Historical release read directly. |
| OBS-02 | Informational | One `WITHDRAWN` CQ session exists on the historical release. | Pre-existing (`cebd300c…`), not created by this acceptance run. |

No EGD-CS engine defect was found in the six journeys.

## 9. Regression tests

| Suite | Result |
|---|---|
| `test_egd_ready_set.py` + `test_transition_execution.py` (Python 3.11, `--confcutdir=tests/project1`) | **65 passed in 4.25s** |
| `adaptive_pattern_status_test.dart` | **11 passed** |
| Derived-fact pattern probe (isolated, removed after execution) | **1 passed** — documents DEF-01 |

The root pytest `conftest.py` requires `cryptography`, which is absent from the available Python 3.11 environment; `--confcutdir` avoids that unrelated harness import. No test was skipped.

## 10. Verdict

**FAIL.** The EGD-CS engine and the historical ten-question release pass EGS-T01–T05 completely, including all six terminal journeys and both prior corrections. EGS-T06 fails because the existing pattern-status derivation cannot recognise derived-fact branch points; the displayed P02 status does not match the actual runtime evidence.

Recommended remedy: enrich `OTHER_FACT` derived-fact condition evidence with its source question id (or expose the derived-fact→source map to the Dart contract), then let `deriveAdaptivePatternStatus` treat two different downstream targets from one source as a P02 branch point. Do not change the engine or re-adopt the policy.
