# Final Adaptive Questionnaire and Publication Acceptance — PUB10–PUB15

Assessment `a9e56f9f-e13a-4878-bb8b-e69b8a8cf4ff` (marketplace) /
`da774d86-2e75-41a5-8ab2-39bb96a7cd12` (M2), revision 14, owner
`f56fa3fa-6dde-4176-92e5-d8a460aafd01`.
Database `Final_Location_Analysis` on **5432** (5544 not restored). Branch
`merge_jed_branch_2`.

---

## PUB10 — Identity resolution: PASS

| Fact | Value |
|---|---|
| Marketplace assessment | `a9e56f9f-e13a-4878-bb8b-e69b8a8cf4ff` in `fyp.assessment` |
| Property | `MD-00095` — Setia Alam Setia Indah Ground Floor Shop For Rent |
| Marketplace status | `in_progress`; only `property_selected_at` set (2026-12-09 01:13:14) |
| M2 assessment | `da774d86-2e75-41a5-8ab2-39bb96a7cd12`, revision 14, `confirmed_revision` 14 |
| Link | `8a2151fe-6f83-40f7-8930-63fd666abf52`, created 01:13:17, **not revoked** |
| Cardinality | exactly **one** link in each direction |

**Conclusion:** these are **linked records of one assessment**, not two
assessments. The marketplace row is the property/workflow record; the M2 row is
the research instrument. Nothing was published or verified against the wrong id.

**Why the UI says "In progress":** the marketplace projection has
`requirements_saved_at`, `evidence_reviewed_at`, `explanation_reviewed_at` and
`report_generated_at` all `NULL`. The research side is complete; the marketplace
projection was never advanced. That divergence is a reporting state, not a
missing design.

---

## PUB11 — Adaptive Design: PASS (functionally complete)

Authoritative `confirmed-pool-policy` readback: **`ready = true`, `blockers = []`**.

| Item | Value |
|---|---|
| Confirmed question count | **10** (11 rows at revision 14; `45396734` approved but not selected) |
| Research objective coverage | O01 1, O02 2, O03 1, O04 2, O05 3, O06 1 — all six covered |
| Independent measurements | 8 |
| Conditional follow-up measurements | 2 |
| Genuine QG provider records | **12 LIVE runs**, 146,194 tokens (109,884 prompt / 36,310 completion) |
| Genuine AR provider records | **1 successful** (`fd2e990b`), 1 failed local attempt (`82063251`) |
| AR dispatches required | **1** |
| Validated applicability relationships | 2 derived facts, both bound |
| Routing candidate bindings | 10 (exactly one per question) |
| Owner-adopted conditional rules | 2 ACTIVE |
| Owner-confirmed independent questions | 8 |
| One eligible disposition per question | **yes** |

QG evidence: `execution_mode=LIVE`, `http_status=200`, `identity_verified=true`,
`model_returned == model_requested = deepseek-v4.1-flash-1017`, 11 ×
`finish_reason=stop` + 1 × `length` (the O03 truncation, since regenerated to
`stop` at 8,000 max tokens).

AR evidence: `fd2e990b`, 1 attempt, 0 retries, slot 83, 14,867 tokens,
`finish_reason=stop`, 2 proposals + 8 abstentions = complete coverage of 10.

**Do not regenerate.** The design is current and valid; the "Waiting" label is a
frontend status binding defect (see UI handoff).

**Minor finding (F1):** `confirm_independent` has no idempotency guard, so a
repeated confirmation appends another authority event. 8 questions carry 5
events each (40 total). `assemble()` takes the latest event, so dispositions are
correct; the rows were left untouched rather than deleted.

---

## PUB12 — EGD-CS: PASS, with one scientific finding

Adoption is real, not merely prepared:

| Item | Value |
|---|---|
| Evidence catalogue | `5971ab9d…`, version 1, 8 requirements (6 mandatory `EV_O01..O06` + 2 derived) |
| Prepared policy | draft event `ee476f09-f443-4dd7-a4fb-29e0b78715cc` |
| Adopted policy | event `6223c7fc-9942-4848-9de1-5bbb98ebb1be` |
| Catalogue adoption | `a2c98354-f754-4486-9ec1-26ef80739ec0` |
| Manifest hash | `1bb874b40a620d5fdb87292da63a0a5161491986e7407e8ef209bd2c44441c0a` |
| Routing adoption bindings | 10 |
| Question-version bindings | 10 |
| Execution mode | `EGD_CS_READY_SET/1` |
| Derived applicability nodes | 2 (`DERIVED_APPLICATION_6CEC4F230642`, `…F9591B0F1A43`) |
| Stopping policy | `ALL_APPLICABLE_RESOLVED/1`; one `NORMAL_COMPLETE` terminal |

### Complete journeys (driven through the real interpreter, not stopped at AWAITING_ANSWER)

| Journey | O04 answer | Withheld | Answered | Terminal |
|---|---|---|---|---|
| J1 | `DINE_IN` | takeaway follow-up | 9 | **NORMAL_COMPLETE** |
| J2 | `TAKEAWAY` | seating follow-up | 9 | **NORMAL_COMPLETE** |
| J3 | `EQUAL_PREFERENCE` | none | 10 | **NORMAL_COMPLETE** |
| J4 | `NEITHER` | both follow-ups | 8 | **NORMAL_COMPLETE** |
| J5 | `CANNOT_JUDGE` | n/a | 8 | EVIDENCE_INSUFFICIENT |
| J6 | `PREFER_NOT_TO_ANSWER` | n/a | 8 | EVIDENCE_INSUFFICIENT |

P02/P03/P05 demonstrated. P01 (screen-out) and P04 (early completion) are
**NOT APPLICABLE** — no such terminal policy is adopted.

**Finding (F2), for owner decision:** J5/J6 cannot submit. Both derived facts are
`UNRESOLVED`, so the two follow-ups are `TEMPORARILY_BLOCKED` rather than
`INAPPLICABLE`; `outstanding_items` stays non-empty and the runtime returns
`EVIDENCE_INSUFFICIENT` with `can_submit=false`. No *mandatory* requirement is
unresolved. This is fail-closed and does not fabricate "not applicable", but a
respondent who declines one question reaches a dead end. Two options, both
policy decisions, neither taken unilaterally:
1. set `allow_incomplete_submission=True` on the policy (then `can_submit`
   becomes true for this state) — but note that same flag is *refused* for
   production releases by `dynamic_cq_publication._source`;
2. adopt an early-completion or screen-out terminal (P01/P04).

---

## PUB13 — Publication requirements: PASS (one real blocker found and fixed)

### Classification of every requirement encountered

| Class | Requirement | Verdict |
|---|---|---|
| Obsolete / dead | `routing_design_store.is_publishable` returns constant `False` | **Dead code — zero callers.** Does **not** block publication. Left in place; recommend owner decision to delete |
| Obsolete / dead | `questionnaire_composition.compose_confirmed_dynamic` hardcodes `publication_readiness.ready=False` with `USE_CURRENT_PUBLICATION_AUTHORITY` (line 377) | **Reporting placeholder, not a gate.** Makes the panel read "not ready" after a successful publish. For Agent A |
| Stage completion | `stage5_completion` S5-01…S5-05 | Correctly **post-publication**. No circularity |
| Publication eligibility | `CQ_CONFIRMED_POOL_REQUIRED`, `CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED`, `CQ_DYNAMIC_LIVE_CONFIRMED_POOL_REQUIRED` | All satisfied |
| Publication eligibility | `CQ_DYNAMIC_RELEASE_BINDING_INVALID` | **Real blocker — fixed below** |
| Publication eligibility | `CQ_PUBLICATION_STALE_PREVIEW` | Correct guard; satisfied by binding to revision 14 + manifest hash |
| Respondent fielding | `CQ_CONSENT_NOTICE_NOT_APPROVED` | **Retained — legitimate** (OD-08) |
| Respondent fielding | `PRODUCTION_FIELDING_HOLD` / `CQ_RUNTIME_DISABLED` | **Retained — deployment switch** |

### The actual blocker and the correction

`dynamic_cq_release.verify` required the **full** design node set to equal the
manifest question ids:

```python
{q.question_id for q in design.questions} != set(ids)
```

An adaptive ready-set design carries 12 nodes — 10 respondent questions plus 2
server-owned `DERIVED:` applicability nodes. Those nodes are computed from a
primary answer and can never be manifest items, so the equality could never hold
and **every adaptive questionnaire was refused at the release boundary** with
`CQ_DYNAMIC_RELEASE_BINDING_INVALID`.

Correction: compare the respondent-facing node set instead, excluding
`internal_fact_ids(design)`. Integrity is preserved — the derived nodes are still
validated by `transition_design_from_dict`, which runs the ready-set policy
validator and the derived-fact contract.

Regression: **39 passed**, 13 skipped, across the publication/release suites.

### No circularity

`DynamicPublicationService.publish()` never consults Stage 5 completion. It was
verified by execution: publication succeeded **while S5-05 was unsatisfied**,
and S5-05 became `satisfied: true` only afterwards, citing release `88632cdc`.

---

## PUB14 — Publication: PASS

| Item | Value |
|---|---|
| Preview | `publication_eligible=true`, `publication_blockers=[]`, 10 questions |
| Release id | `88632cdc-bae0-5b2c-8b9a-fe08720cd073` |
| Manifest hash | `e605745ccf2a4b7c34662f85d972d26dfaf1bab5c4c9822990a8d61432f1c8a0` |
| State | `PUBLISHED` then `ALREADY_PUBLISHED` on repeat |
| Question assignments | 10 persisted |
| Campaign | `8b0996a9-b0e1-4f22-9e4c-b90e94e6487e`, `release_matches=true` |
| Adopted policy used | `6223c7fc…`; policy version `TransitionDesign/a4b2606e…` |
| Catalogue adoption in release | `a2c98354…` |
| Duplicate records | **none** — 1 release for the manifest, 1 campaign, after 2 publishes |
| Historical releases | 11 total, prior releases preserved |
| Source class | `ADOPTED` (not synthetic) |
| S5-05 | `satisfied: true` |

No QG or AR regeneration was performed to achieve this.

---

## PUB15 — Customer-side availability: BLOCKED (two legitimate gates)

| Item | Result |
|---|---|
| Release persisted and discoverable in metadata | **yes** — `state=PUBLISHED`, 10 assignments, 0 sessions |
| Respondent account | `tabhello1612@gmail.com` = `32ef694a-69b0-4863-a77f-b9cf6c056b56`, role `entrepreneur`, active, verified |
| Applicable/non-applicable presentation | **verified deterministically** (PUB12 J1–J4) |
| HTTP fielding surface | **held** |

Two independent refusals, both legitimate, neither bypassed:

1. **`PRODUCTION_FIELDING_HOLD`** (`reason: CQ_RUNTIME_DISABLED`) —
   `settings.cq_runtime_enabled` is `False` (`core/config.py:158`).
2. **`CQ_CONSENT_NOTICE_NOT_APPROVED`** — disclosure `withdrawal_and_retention` is
   `NOT_APPROVED_OWNER_DECISION_OUTSTANDING` with `decision = **OD-08**`;
   notice `approval_state = PRIVACY_APPROVAL_PENDING`,
   `blocked_decisions = ['OD-08']`.

### Required owner action

- **Decide OD-08** (retention period). Until then
  `withdrawal_and_retention.retention.value` must remain `None` by contract, and
  no production notice can be approved. This is a privacy decision, not a defect.
- **Then** set `CQ_RUNTIME_ENABLED=1` and restart the backend.
- The respondent needs an invitation for campaign `8b0996a9`; there is no
  `cq_invitation` table in this database, so invitation state lives elsewhere —
  confirm where before fielding.

`tabhello1612`'s role (`entrepreneur`) is **not** the blocker: the respondent
routes depend on `get_active_user`, so access is invitation-governed, not
role-gated.

**No synthetic or technical responses were recorded.** `session_count = 0`,
`submitted_session_count = 0` — real research counts are uncontaminated.

---

## PUB16 / PUB17 — not executed in this pass

A fresh assessment was **not** created, so no first-pass AR was run. Stated
plainly rather than reported as done.

Why: a complete Stage 1–5 run on a new property needs the declaration, objective
derivation, ~6 QG dispatches and 1 AR dispatch, plus EGD-CS and publication.
Budget is **37 of 120** remaining, so it is feasible, but it is a multi-hour
chain that was not started rather than half-finished.

Ready to proceed on authorisation, with:
- Candidate property: **`MD-01162`** — D'aman Crimson Retail Ground Floor Shoplot,
  Ara Damansara, Petaling Jaya, Selangor (shop lot, RM 3,000, 1,700 sq ft).
- Dispatches expected: ~7–9 (QG per objective + 1 full-pool AR).
- Both existing assessments preserved; no overwrite, reset or delete.

---

## UI handoff (Agent A) — backend facts only, no UI change made

| Surface | Location | Defect | Authoritative backend value |
|---|---|---|---|
| Section 2 summary | `stage_four_question_development._adaptiveSectionState` | reads as waiting | `assemble()` → `ready=true`, `blockers=[]` |
| Section 3 summary | `…_policySectionState` | returns Waiting regardless of adoption | `execution_contract.ready_set_policy_adopted=true`, manifest `1bb874b4…` |
| Publication readiness | `questionnaire_composition.py:377` | hardcoded `ready=False` + `USE_CURRENT_PUBLICATION_AUTHORITY` | `cq_publication_metadata` → `state=PUBLISHED`, release `88632cdc` |

---

## Remaining blockers

1. **OD-08** — owner privacy decision; blocks consent approval and therefore all
   customer-side fielding. Exact code `CQ_CONSENT_NOTICE_NOT_APPROVED`.
2. **`CQ_RUNTIME_ENABLED`** — deployment switch; set after (1).
3. **`:8090`** still serves the pre-change backend process, so the
   `dynamic_cq_release` correction is only live in-process until restart.
4. **PUB16/PUB17** — not started.
