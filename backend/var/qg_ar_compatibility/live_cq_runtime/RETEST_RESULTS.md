# Adaptive Routing Retest — 2026-11-28

**Subject:** `sitewise.domain.cq_runtime.route()` + the sealed A2 gate interpreter.
**Policy:** `candidate_c0c1_v1.json` vCUST03-C0C1-CANDIDATE-20261107.1 — `PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED`.
**Contract:** CUST03 sha256 `ec2b5494ecf82447…` (139905 bytes) — verified on load.

> This is a functional retest of the decision rules. It is **not** a fielding authorization: `fielding_authorized` is false and stays false.

## Result: 18/18 oracles PASS

| Oracle | Clause | Result | Expected | Actual |
|---|---|---|---|---|
| R-01 | With no answers, exactly one question is admissible and it is Q01. | ✅ PASS | `["Q01"]` | `["Q01"]` |
| R-02 | q02_policy UNDECIDED withholds Q02 even for an eligible respondent. | ✅ PASS | `"NOT_SHOWN"` | `"NOT_SHOWN"` |
| R-03 | An item absent from authorized_question_ids is NOT_SHOWN with QUESTION_AUTHORITY_UNVERIFIED even though ALWAYS is true. | ✅ PASS | `["NOT_SHOWN", "QUESTION_AUTHORITY_UNVERIFIED"]` | `["NOT_SHOWN", "QUESTION_AUTHORITY_UNVERIFIED"]` |
| R-04 | CONCEPT_READY false withholds Q03 and names CONCEPT_READY in the refusal. | ✅ PASS | `["NOT_SHOWN", true]` | `["NOT_SHOWN", true]` |
| R-05 | An unregistered predicate resolves to NOT_SHOWN / NO_PREDICATE_IN_CONTRACT. | ✅ PASS | `["NOT_SHOWN", "NO_PREDICATE_IN_CONTRACT"]` | `["NOT_SHOWN", "NO_PREDICATE_IN_CONTRACT"]` |
| R-06 | A missing route input is NOT_SHOWN / INPUT_UNDECIDED, never coerced true. | ✅ PASS | `["NOT_SHOWN", "INPUT_UNDECIDED:CONCEPT_READY"]` | `["NOT_SHOWN", "INPUT_UNDECIDED:CONCEPT_READY"]` |
| R-07 | Q04 answered ZERO withholds Q08 and names Q04_ANSWER in the refusal. | ✅ PASS | `["NOT_SHOWN", true]` | `["NOT_SHOWN", true]` |
| R-07b | Q04 = ZERO still admits Q09 (its gate does not read Q04). | ✅ PASS | `"SHOWN"` | `"SHOWN"` |
| R-08 | An answer recorded against a different context digest returns to PENDING with no event id. | ✅ PASS | `["PENDING", null]` | `["PENDING", null]` |
| R-08b | The stale answer is absent from the effective answer set. | ✅ PASS | `false` | `false` |
| R-09 | Q10 expands to a single slot while feature_ids is empty (no governed bank). | ✅ PASS | `["Q10"]` | `["Q10"]` |
| R-10 | Two identical calls produce byte-identical decisions. | ✅ PASS | `"5735cf700249754d126c245f8c9d23751208d4d09c1ab4c28cdad4952c5bf8cd"` | `"5735cf700249754d126c245f8c9d23751208d4d09c1ab4c28cdad4952c5bf8cd"` |
| R-11 | The clause explainer reproduces the sealed interpreter verdict for every token. | ✅ PASS | `0` | `0` |
| R-12 | The candidate policy still declares fielding_authorized=false and status PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED. | ✅ PASS | `[false, "PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED"]` | `[false, "PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED"]` |
| R-13 | The sealed CUST03 bytes still match the pinned sha256. | ✅ PASS | `"ec2b5494ecf82447076e0d7a2bfb57599a24f049bbcc925a9ecbea6e833bce59"` | `"ec2b5494ecf82447076e0d7a2bfb57599a24f049bbcc925a9ecbea6e833bce59"` |
| R-14 | A failed predicate reports CLAUSE_FAILED plus the raw clause dict, not a named fact code (contrast R-06 INPUT_UNDECIDED:<fact>). | ✅ PASS | `true` | `true` |
| R-15 | Every scenario halts on the rules, never because the fixture ran out of answers. | ✅ PASS | `[]` | `[]` |
| R-16 | route() rebuilds facts per item: in one call Q01_COMPLETED is false on Q01's decision and true on Q13's. Facts must be read per decision. | ✅ PASS | `[false, true]` | `[false, true]` |

## Scenario coverage

| Question | Times selected as next |
|---|---|
| Q01 | 8 |
| Q02 | 6 |
| Q03 | 6 |
| Q04 | 7 |
| Q05 | 6 |
| Q06 | 6 |
| Q07 | 6 |
| Q08 | 6 |
| Q09 | 6 |
| Q10 | 6 |
| Q11 | 1 |
| Q12 | 1 |
| Q13 | 1 |

## Findings from this run

These are behaviours of the current engine, not failures of the retest. Each is
reproducible from `trace.json`.

**F-1 — a refusal reason is a clause dump, not a fact code.** When an `eq` or `is_true`
clause fails, `gate()` returns `CLAUSE_FAILED:{...}` with the raw clause dict. Only an
undecided input gets a named code (`INPUT_UNDECIDED:<fact>`). Any UI or audit log that
wants to say *which* condition withheld a question has to parse the string. Oracle R-14.

**F-2 — there is no single fact vector per step.** `route()` rebuilds `facts` for every
item in topological order, so within one call `Q01_COMPLETED` is `false` on Q01's own
decision and `true` on Q13's. Reading `decisions[0]["facts"]` as "the facts" renders a
self-contradicting screen; the facts that decided a question are on that question's
decision. Oracle R-16.

**F-3 — the shipped default stops the path at Q01.** With `q02_policy = UNDECIDED`,
`Q02_VISIBLE` is false for every respondent, so Q02 is withheld — but Q03 onward still
proceed, because their gates never read Q02. The default therefore produces a
questionnaire that skips a screening item rather than one that halts. Whether that is
the intended production default is an owner decision, not a routing defect.

## What this run does not establish

- It does not authorize fielding. `fielding_authorized` is false in the source policy and
  this script never writes to a release, a database or a provider.
- It does not approve any item. A `SHOWN` verdict is a routing fact; approval is a
  separate authority that no gate can confer.
- The stimulus bodies are fixtures. Only their `version` and digest reach the router; the
  wording is never read, so nothing here tests the governed stimulus bank.
- It does not re-run the v1.3 AR-001…AR-045 oracle set. Those artefacts are not present in
  this repository, so the eighteen oracles above were authored for this round and assert
  only on observable engine behaviour.

## Scenarios

### Eligible, every stimulus delivered

The full admissible path with the optional-context block off: ten questions are admissible and Q11-Q13 are withheld by declaration, not by answer.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q02 | Q02_POLICY | `DAYS_4_10` |
| 2 | Q03 | CONCEPT | `HOME` |
| 3 | Q04 | Q01_ELIGIBLE | `FOUR_SEVEN` |
| 4 | Q05 | CONCEPT | `PROB_YES` |
| 5 | Q06 | MENU | `['COFFEE_ESPRESSO']` |
| 6 | Q07 | Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS | `SOMEWHAT_ACCEPTABLE` |
| 7 | Q08 | Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO | `['WORK_BREAK']` |
| 8 | Q09 | FUTURE_OCCASION | `['SOCIAL']` |
| 9 | Q10 | FEATURES | `VERY_IMPORTANT` |
| 10 | — | — | `` |

### Screened out at Q01 (NEVER)

AREA_OUTSIDE. Every downstream gate reads Q01_SCREEN == ELIGIBLE, so nothing follows and the other twelve answers are never reached.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['NEVER']` |
| 1 | — | — | `` |

### Eligible but the concept card was never delivered

CONCEPT_READY stays false, so Q03, Q05, Q06, Q09 and Q10 stay withheld even though the respondent answered them in this fixture.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q02 | Q02_POLICY | `DAYS_4_10` |
| 2 | Q04 | Q01_ELIGIBLE | `FOUR_SEVEN` |
| 3 | Q07 | Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS | `SOMEWHAT_ACCEPTABLE` |
| 4 | Q08 | Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO | `['WORK_BREAK']` |
| 5 | — | — | `` |

### Zero spend at Q04

Q04_ANSWER becomes ZERO, so Q08 (conditional on substantive non-zero) is withheld. Q09 and Q10 are unaffected: their gates never read Q04.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q02 | Q02_POLICY | `DAYS_1_3` |
| 2 | Q03 | CONCEPT | `HOME` |
| 3 | Q04 | Q01_ELIGIBLE | `ZERO` |
| 4 | Q05 | CONCEPT | `UNSURE` |
| 5 | Q06 | MENU | `['NONE']` |
| 6 | Q07 | Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS | `NEITHER` |
| 7 | Q09 | FUTURE_OCCASION | `['SOCIAL']` |
| 8 | Q10 | FEATURES | `VERY_IMPORTANT` |
| 9 | — | — | `` |

### Optional context block off

Q11-Q13 require OPTIONAL_CONTEXT_ENABLED, a declared manifest field rather than a stimulus, so they are withheld even though they were answered.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q02 | Q02_POLICY | `DAYS_4_10` |
| 2 | Q03 | CONCEPT | `HOME` |
| 3 | Q04 | Q01_ELIGIBLE | `FOUR_SEVEN` |
| 4 | Q05 | CONCEPT | `PROB_YES` |
| 5 | Q06 | MENU | `['COFFEE_ESPRESSO']` |
| 6 | Q07 | Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS | `SOMEWHAT_ACCEPTABLE` |
| 7 | Q08 | Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO | `['WORK_BREAK']` |
| 8 | Q09 | FUTURE_OCCASION | `['SOCIAL']` |
| 9 | Q10 | FEATURES | `VERY_IMPORTANT` |
| 10 | — | — | `` |

### Optional context block on

The same declarations with OPTIONAL_CONTEXT_ENABLED true: all thirteen become admissible and the path runs to Q13.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q02 | Q02_POLICY | `DAYS_4_10` |
| 2 | Q03 | CONCEPT | `HOME` |
| 3 | Q04 | Q01_ELIGIBLE | `FOUR_SEVEN` |
| 4 | Q05 | CONCEPT | `PROB_YES` |
| 5 | Q06 | MENU | `['COFFEE_ESPRESSO']` |
| 6 | Q07 | Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS | `SOMEWHAT_ACCEPTABLE` |
| 7 | Q08 | Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO | `['WORK_BREAK']` |
| 8 | Q09 | FUTURE_OCCASION | `['SOCIAL']` |
| 9 | Q10 | FEATURES | `VERY_IMPORTANT` |
| 10 | Q11 | Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED | `DINE_IN` |
| 11 | Q12 | Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED | `WALK` |
| 12 | Q13 | Q01_ELIGIBLE_AND_OPTIONAL_CONTEXT_ENABLED | `RM12_TO_1499` |
| 13 | — | — | `` |

### Q02 policy UNDECIDED (production default)

Q02_VISIBLE is false unless the policy is SHOW_ALL or ELIGIBLE_ONLY, so Q02 is withheld even for an eligible respondent. This is the shipped default, and it stops the path at Q01.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q03 | CONCEPT | `HOME` |
| 2 | Q04 | Q01_ELIGIBLE | `FOUR_SEVEN` |
| 3 | Q05 | CONCEPT | `PROB_YES` |
| 4 | Q06 | MENU | `['COFFEE_ESPRESSO']` |
| 5 | Q07 | Q01_ELIGIBLE_AND_APPROVED_EXACT_OFFER_STIMULUS | `SOMEWHAT_ACCEPTABLE` |
| 6 | Q08 | Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO | `['WORK_BREAK']` |
| 7 | Q09 | FUTURE_OCCASION | `['SOCIAL']` |
| 8 | Q10 | FEATURES | `VERY_IMPORTANT` |
| 9 | — | — | `` |

### Q07 authority withheld

The gate admits Q07, but the item is absent from authorized_question_ids, so authority overrides the gate with QUESTION_AUTHORITY_UNVERIFIED. Q08 still follows.

| Step | Selected | Gate | Answer |
|---|---|---|---|
| 0 | Q01 | ALWAYS | `['LIVE']` |
| 1 | Q02 | Q02_POLICY | `DAYS_4_10` |
| 2 | Q03 | CONCEPT | `HOME` |
| 3 | Q04 | Q01_ELIGIBLE | `FOUR_SEVEN` |
| 4 | Q05 | CONCEPT | `PROB_YES` |
| 5 | Q06 | MENU | `['COFFEE_ESPRESSO']` |
| 6 | Q08 | Q01_ELIGIBLE_AND_Q04_SUBSTANTIVE_NONZERO | `['WORK_BREAK']` |
| 7 | Q09 | FUTURE_OCCASION | `['SOCIAL']` |
| 8 | Q10 | FEATURES | `VERY_IMPORTANT` |
| 9 | — | — | `` |

