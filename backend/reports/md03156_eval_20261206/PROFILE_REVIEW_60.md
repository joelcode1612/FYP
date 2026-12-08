# MD-03156 — Revised 60-Respondent Design (Revision 2, for approval)

**Property:** 3 Storey Shop Lot @ Permas Avenue, Permas Jaya, Johor (MD-03156)
**Published release:** `9b920bf0-29cd-56a2-8715-ec3be93184b4` *(unchanged — not regenerated)*
**Manifest hash:** `e089e3944c96db389ff07cfbe89f00d2f1ab936eabede5f55f2cb7a9778a8c54`
**Campaign:** `8914840a-95de-49f6-a6b0-3e77ddc69500`
**Instrument:** 10 questions, 6 permanent objectives, `SYNTHETIC_FIXTURE`
**Generation:** deterministic, seed `20261206` (`backend/tools/md03156_profiles_60.py`)

---

## 1. Why this revision exists

Revision 1 produced 9 MATCH / 1 DIVERGES. That is a *coverage* problem, not an
outcome problem: nine of ten questions exercised only one scenario class
(strong alignment), so the reporting layer would never be tested against a tie,
a narrow match, or a substantive-neutral field.

The audit found the cause was structural, not a matter of counts. The original nine
archetypes had **no segment capable of producing a tie**. Every archetype answered
from a committed position, so a tie could only have been manufactured by editing
individual answers — which would have been dishonest.

Two coherent segments were therefore added. Both are real parts of this catchment
that the original nine did not represent:

| Added segment | Why it is a genuine gap |
|---|---|
| **J_DELIVERY_HOUSEHOLD** | The delivery occasion was absent. F leaves the house to collect; J does not leave at all. Conflating them misstates why takeaway is chosen. |
| **K_INDIFFERENT_REACHABLE** | *Neutrality* was absent. H is non-substantive (CANNOT_JUDGE / NOT_SURE). K is substantive-neutral (NEITHER / NO_PREFERENCE). These are different constructs; only non-response was represented. |

The nine original archetypes are **retained in full**, with reallocated counts.
No archetype was deleted, and no individual answer was edited to move a result.

**No MATCH/DIVERGES ratio was targeted.** The segment mix was fixed from catchment
realism and coverage need; the verdicts below are reported as they fell.

## 2. Revised weights

| # | Archetype | Rev 1 | **Rev 2** | Change |
|---|---|---|---|---|
| A | `A_ENTHUSIAST_NEARBY` | 8 | **8** | — |
| B | `B_PRICE_SENSITIVE_NEARBY` | 9 | **10** | +1 |
| C | `C_TAKEAWAY_CONVENIENCE` | 7 | **5** | −2 |
| D | `D_SOCIAL_DINER` | 8 | **7** | −1 |
| E | `E_LOW_INTEREST` | 6 | **5** | −1 |
| F | `F_WIDER_PERMAS` | 8 | **6** | −2 |
| G | `G_OUTSIDE_AREA` | 5 | **3** | −2 |
| H | `H_UNDETERMINED` | 5 | **4** | −1 |
| I | `I_BEVERAGE_LED` | 4 | **4** | — |
| J | `J_DELIVERY_HOUSEHOLD` | — | **3** | new |
| K | `K_INDIFFERENT_REACHABLE` | — | **5** | new |
| | **Total** | 60 | **60** | |

Reallocation rationale: the released capacity came from segments whose behaviour is
already represented elsewhere (C is a subset of takeaway need; F and G are
out-of-area/edge cases; E overlaps B's negative tail). Capacity went to the two
missing constructs and to B, which carries the price judgement at RM19.90.

Still 60 rows, **13 distinct answer combinations**, no exclusivity violations
(`NONE_REQUIRED` never combined with a feature), no internal contradictions.

## 3. Scenario coverage audit

| Scenario class | Rev 1 | Rev 2 | Questions realising it (Rev 2) |
|---|---|---|---|
| Strong expectation alignment | ✔ | ✔ | O01_interest, O02_category, O02_component, O03, O05_importance, O06_residency, O06_regular |
| **Weak expectation alignment** | ✘ | **✔** | **O05_necessity** (23 vs 20, margin 3) |
| Expectation disagreement | ✔ | ✔ | **O04_format** (retained, margin 10) |
| **Mixed customer preferences** | partial | **✔** | O01_versus, O02_category, O03, O05_importance, O05_necessity |
| Minority preferences | incidental | **✔** | O01_interest, O02_category, O05_importance, O05_necessity, O06_residency, O06_regular |
| **Genuine tie** | ✘ | **✔** | **O01_versus** (24 / 24) |
| Nonresponse & uncertainty | ✔ | ✔ | O02_category (20.0%), O02_component (15.0%) |

All seven classes are now exercised, each by at least one question, with no question
carrying more than three classes.

## 4. Expected distributions

Linear instrument — every respondent answers all 10 questions.

| Objective | Question | Expected distribution | Modal | Margin | Verdict |
|---|---|---|---|---|---|
| O01 Interest | `3e395f95` | Somewhat 26 · Very 14 · Neither 11 · Not at all 5 · Cannot judge 4 | Somewhat (43.3%) | 12 | MATCH |
| O01 vs existing | `90fdecf5` | **Prefer proposed 24 · No preference 24** · Prefer existing 8 · Cannot judge 4 | **tied** | **0** | **TIE** |
| O02 Category | `bf8499fc` | Bread 23 · Not sure 12 · Coffee/tea 9 · Cakes 8 · None, set only 5 · Snacks 3 | Bread (38.3%) | 11 | MATCH |
| O02 Item | `97e5c361` | Latte 25 · No pref 13 · Croissant 13 · Not sure 9 | Latte (41.7%) | 12 | MATCH |
| O03 Price | `82a39f6c` | Somewhat acc 23 · Somewhat unacc 10 · Very unacc 8 · Neither 8 · Very acc 7 · Cannot judge 4 | Somewhat acceptable (38.3%) | 13 | MATCH |
| O04 Format | `ea9e68c6` | **Takeaway 25** · **Dine-in 15** · No pref 10 · Delivery 6 · Not sure 4 | **Takeaway (41.7%)** | 10 | **DIVERGES** |
| O05 Importance | `e40b90fb` | Somewhat imp 21 · Very imp 12 · Not very 10 · Neither 8 · Not at all 5 · Cannot judge 4 | Somewhat important (35.0%) | 9 | MATCH |
| O05 Features | `e0ab22b0` | Seating 23 · **None required 20** · Advance 7 · Quick+Advance 5 · Not sure 4 · Seating+Quick 1 | Seating (38.3%) | 3 | MATCH (weak) |
| O06 Residency | `75478fe4` | Nearby 47 · Permas not nearby 6 · Not sure 4 · Outside 3 | Nearby (78.3%) | 41 | MATCH |
| O06 Regular | `5008296a` | Somewhat 26 · Somewhat uninterested 10 · Neither 8 · Very 7 · Not at all 5 · Cannot judge 4 | Somewhat (43.3%) | 16 | MATCH |

**8 MATCH / 1 TIE / 1 DIVERGES.** This ratio was not sought; it is what the coverage
fix produced.

### 4.1 The two contested results

**O01 versus — genuine tie (24 / 24).** As many respondents prefer the offer as are
indifferent to it. The honest finding is *"the offer does not yet differentiate
itself from the respondent's current option"* — not that the entrepreneur's
`PREFER_PROPOSED` expectation was confirmed. The report must say "no dominant
preference", and the pipeline must not silently pick the expected answer as the mode.
This is the primary reason the tie was worth exercising.

**O04 format — disagreement (Takeaway 25 vs Dine-in 15).** Retained as instructed.
Mechanism: B (10) takes away because RM19.90 is the barrier; C (5) and J (3) are
structurally takeaway/delivery; I (4) buys coffee, not a sit-down occasion; F (6)
takes away because of the drive. Dine-in dominates only among A and D (15 of 60).
Reported as a **format-mix finding with a segment explanation**, not a failed
expectation.

**O05 features — weak alignment (23 vs 20).** Seating leads but `NONE_REQUIRED` holds
20 respondents, which is coherent with a takeaway-led format: a third of the sample
needs nothing the shop can offer. The report must not describe seating as settled.

## 5. Evaluation coverage

| Objective | Items | Expected V (substantive) |
|---|---|---|
| O01 Interest | 2 | 56 / 60 · **56 / 60 (tie)** |
| O02 Product preference | 2 | 48 / 60 · 51 / 60 |
| O03 Price acceptability | 1 | 56 / 60 |
| O04 Consumption format | 1 | 56 / 60 |
| O05 Required features | 2 | 56 / 60 · 56 / 60 |
| O06 Residency / segment | 2 | 56 / 60 · 56 / 60 |

EE-01 (`EE01_DYNAMIC_ACCEPTED_EFFECTIVE_V1`): **Q** = 60 consented invited eligible
sessions; **S** = 60 with acknowledged exposure; **A** = 60 per question; **V** as
above. Non-substantive codes are excluded from V and never pooled across questions.
Neutral-but-substantive answers (`NEITHER`, `NO_PREFERENCE`, `NONE_REQUIRED`) are
**counted in V**, because neutrality is a result, not a refusal. These are expected
figures; measured values will be reported as measured.

## 6. Disclosures carried into the report

1. **Linear execution design.** 10 questions, 10 unconditional transitions, **0
   conditional transitions**. Adaptive Routing and EGD-CS completed and were adopted
   (manifest `18673c92…`) but the routing model returned 10 `INDEPENDENT_QUESTION`
   abstentions and no proposals. Branching, skipping and early completion are shown
   in the separate adaptive technical demonstration.
2. **O02 limitation.** `bf8499fc` measures category preference *conditioned on the
   set*; `97e5c361` compares latte against croissant. Neither measures unconditional
   category demand. O02 findings read as "preference within the proposed set".
   Related: the category question has **no genuine neutral option**, which is why
   K's 5 neutral respondents appear as `NOT_SURE` and lift O02 non-response to 20%.
   That is a measurement observation, not a data fault.
3. **O06 is self-reported** (`membership_basis: SELF_REPORTED`), no geolocation.
4. **Synthetic provenance.** All 60 carry `source_class = SYNTHETIC_FIXTURE`,
   `real_reportable = false`. They exercise the measurement pipeline; they are not
   field data and are not presented as customer evidence.
5. **Designed coverage, not prediction.** The tie and the weak match are
   *sample-composition* outcomes chosen to exercise reporting behaviour. They are
   disclosed as such and are not empirical claims about Permas Jaya.
6. **Human pretest is separate.** `tabhello1612@gmail.com` holds a bounded cognitive
   pretest (`CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1`, expires 2026-12-07T00:06Z,
   `production_fielding_authorized: false`); its answers are excluded from findings
   and from AI explanations.
7. **Six pre-existing test failures** remain in `test_qg_fixed_options.py` and
   `test_qg_iteration.py`; verified to fail identically without the O03 fix.

## 7. Freeze

On approval this design is frozen. Execution proceeds with **no further
outcome-driven adjustment** to archetypes, counts or answers — including if a
measured result turns out differently from the expectation above.
