# CP01–CP07 — Customer-side execution: results

Date: 2026-12-09
Branch: `merge_jed_branch_2`
Base retained: `2e92089c`
Commits this phase: `4a637b05`, `b23e203c`, `15f2c251`, `b72e7d6b`
Database: `Final_Location_Analysis` on **5432** (port 5544 not restored, not used)
Backend: `127.0.0.1:8090`, restarted from the working tree at each correction

Assessment under acceptance: M2 `da774d86-2e75-41a5-8ab2-39bb96a7cd12`, revision 14,
property `MD-00095` (Setia Alam), marketplace row `a9e56f9f-e13a-4878-bb8b-e69b8a8cf4ff`.

---

## CP01 — OD-08 retention contract

### Where the contract lives

Retention is defined in **two separate places**, and they are not the same contract.

**1. The CUST03 contract (hash-pinned, read-only).** `consent_notice.build_notice()`
derives six disclosures from it. Five are entailed by the contract; retention is not:

```
withdrawal_and_retention.retention = {value: null, unit: null,
    status: NOT_APPROVED_OWNER_DECISION_OUTSTANDING, decision: 'OD-08'}
approval_state = PRIVACY_APPROVAL_PENDING
pending_disclosures = ['withdrawal_and_retention']
blocked_decisions = ['OD-08']
```

`consent_notice.py` states the reason in its own module docstring: the contract
supplies no retention period, and authoring one there would be the same class of
defect as inventing the suppression floor `k`. The gate row is
`OD-08 privacy/consent/withdrawal/retention`, owner `DPO + committee`,
status `PRIVACY_APPROVAL_PENDING`; `identity_model.privacy_status` is the same.

**2. The owner-configured privacy policy (per campaign, writable).**
`backend/var/privacy_drafts/<campaign_id>.json` → `terms`, validated by
`cq_privacy_policy.validate()`.

### Supported retention values

The validator is the authoritative schema, and it accepts a free period, not an enum:

| key | required | accepted values |
|---|---|---|
| `retention_period` | yes | integer > 0 |
| `retention_unit` | yes | `DAYS` \| `MONTHS` \| `YEARS` |
| `retention_start` | yes | non-empty string |
| `purpose` | yes | non-empty string |
| `withdrawal` | yes | non-empty string |
| `deletion` | yes | non-empty string |
| `aggregates` | yes | non-empty string |
| `access` | yes | non-empty string |
| `disclosure` | yes | non-empty string |
| `collection_duration` | no | integer > 0, with `collection_duration_unit` in `DAYS`\|`MONTHS` |

`collection_duration` must be configured independently; the validator explicitly
refuses to infer it from retention.

### Affected data categories

Per-question answer revisions and effective answers, presentation and render
events, consent events, routing decisions, submission receipts, and session rows
(`cq_answer_revisions`, `cq_effective_answers`, `cq_presentations`,
`cq_render_events`, `cq_consent_events`, `cq_routing_decisions`,
`cq_submission_receipts`, `cq_sessions`). Responses are pseudonymous
(`respondent_unit_pseudonym`); precise respondent GPS is a prohibited output and
is never collected.

### Withdrawal behaviour

Supported and separate from retention. `POST /api/v1/cq/sessions/{session_id}/withdraw`
sets the session to `WITHDRAWN`; `withdrawn_session_count` is reported in the
publication metadata. The contract's lifecycle contains `CONSENT_REVIEWED`, which
is what the notice cites for the withdrawal statement.

### Disclosed or enforced?

**Disclosed only, for questionnaire responses.** `retention_period`,
`retention_unit` and `retention_start` appear in exactly two places in the tree:
the validator, and the draft JSON. There is no deletion job, no retention sweep
and no expiry column on any `cq_*` table, so no code applies the configured period.

By contrast, **AI raw responses are enforced**: `project1_ai.bdj_raw_responses.retention_until`
is `NOT NULL`, `key_custody.py` holds a per-record key so a deadline can actually
be honoured, and `project1_retention_receipt_path` records the evidence.

So the application is honest about retention (it discloses that no period is
approved) but it does not enforce one for questionnaire responses.

### Integrity finding (reported, not changed)

`cq_production_authority.owner_notice()` stamps `approval_state='APPROVED'` and
`approved_for_scope=True` unconditionally, reading only `terms` from the draft and
**ignoring the draft's own `approval_state`**. Both existing drafts are
`PENDING_INSTITUTIONAL_APPROVAL`, and the fielding gate still reports the notice
as approved. That is the reason OD-08 does not block fielding in code: the block
comes from the absence of a privacy draft and a FIELDING event, not from the
notice. Changing this is a privacy-policy decision, so it is reported rather than
silently corrected.

### Recommendation (owner-confirmed 2026-12-09, not an approval)

- `retention_period = 24`, `retention_unit = MONTHS`,
  `retention_start = "When the response is submitted"` — consistent with the two
  campaigns already configured this way.
- `withdrawal` wording aligned with the endpoint, which also allows withdrawal
  after submission, not only before.
- Institutional DPO/committee sign-off of OD-08 remains outstanding and is
  recorded as such in `decision_reference`; it is not claimed here.

---

## CP02 — Runtime and deployment

`CQ_RUNTIME_ENABLED` was already `'true'` in `backend/.env`; the running process
predated it. The backend was stopped and restarted from the working tree
(`PYTHONPATH=src uvicorn sitewise.main:app --host 127.0.0.1 --port 8090`), and the
runtime was verified **from outside the process**:

```
GET /api/v1/cq/invitations  (respondent bearer token)
→ 200 {"state":"ready","reason":null,"availability_blockers":[
        {"code":"CQ_FIELDING_AUTHORIZATION_REQUIRED"},
        {"code":"CQ_CONTROLLED_PRETEST_NOT_AUTHORIZED"}]}
```

Before the restart the same call returned `reason: CQ_RUNTIME_DISABLED`. The
`reason` field is the additive field that separates "the feature is switched off"
from "this respondent is not authorized"; both used to report
`PRODUCTION_FIELDING_HOLD`.

Prerequisites verified: database `Final_Location_Analysis@5432`; publication
principal `p1_cq_publisher` with `CQ_PUBLICATION_EXPECTED_DATABASE` set; every
code correction listed above loaded by the running process (each restart is
recorded in the commit sequence).

`GET /api/v1/cq/availability` still reports `state: held` — that endpoint is a
constant projection by design and is not a runtime flag.

---

## CP03 — Invitation and respondent access

The authoritative mechanism is a **participant row**, not a separate invitation
table:

- `public.cq_participants(campaign_id, respondent_user_id, created_at)` — 443 rows.
- Owner operation: `POST /api/v1/cq/campaigns/{campaign_id}/participants` (`respondent_id`)
  or `/participants/by-email` (`email`, resolved server-side against active accounts).
- Respondent view: `GET /api/v1/cq/invitations` lists only campaigns where a
  participant row exists.

Before CP03 the respondent saw four invitations and **not** the published Setia
Alam campaign — the campaign had zero participants. No bypass was used: the
respondent was invited through the documented owner endpoint.

```
POST /api/v1/cq/campaigns/8b0996a9-.../participants/by-email
→ 200 {"campaign_id":"8b0996a9-...","respondent_id":"32ef694a-..."}

GET /api/v1/cq/invitations  → 5 invitations, including
  {"campaign_id":"8b0996a9-b0e1-4f22-9e4c-b90e94e6487e",
   "release_id":"88632cdc-bae0-5b2c-8b9a-fe08720cd073",
   "title":"Customer questionnaire (10 questions)",
   "execution_scope":"PRODUCTION",
   "production_fielding_authorized":true,
   "research_mode":"CUSTOMER_DEMAND_SURVEY","session_id":null}
```

Ownership, authentication, consent and eligibility are unchanged: the respondent
account is `entrepreneur`/`active`/`email_verified`, and access remains
invitation-governed, not role-governed.

---

## CP04 — The unresolved-applicability dead end

### Diagnosis

Two journeys (`CANNOT_JUDGE`, `PREFER_NOT_TO_ANSWER`) terminated
`EVIDENCE_INSUFFICIENT` with `can_submit=false` and no actionable question left,
even though `unresolved_mandatory` was empty. Three independent causes:

1. A conditional follow-up gated on a derived fact that is permanently
   `UNRESOLVED` was still counted as an outstanding `ASK_WHEN_APPLICABLE` item.
2. The same fact made its `EvidenceRequirement` `APPLICABILITY_UNRESOLVED`, which
   counted as a mandatory obligation whenever the requirement was mandatory.
3. The internal `DERIVED:` node itself was counted in `unfinished`, because it is
   never `recorded` when `UNRESOLVED`.

### Correction (`b23e203c`)

A gate is *permanently unresolved* when every derived node that gates it is
`UNRESOLVED` **and** its source question is already answered — no future answer
can change it. Such a gate is withheld, not outstanding:

- the requirement is reported `APPLICABILITY_WITHHELD` and is not mandatory;
- the follow-up is reported in a new `unresolved_applicability` list with the
  deciding code, and is never marked `INAPPLICABLE`;
- internal facts are excluded from `unfinished`;
- completion stays `NORMAL_COMPLETE` (the only adopted terminal kind) with reason
  `DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY`.

Not done: `allow_incomplete_submission` is untouched (production publication still
refuses synthetic-only EGD policies); uncertainty and refusal are not coerced to
`false`; declining respondents are not screened out.

### Six journeys after the correction

| journey | answer to the partition question | terminal |
|---|---|---|
| J1 | `DINE_IN` | `NORMAL_COMPLETE` |
| J2 | `TAKEAWAY` | `NORMAL_COMPLETE` |
| J3 | `EQUAL_PREFERENCE` | `NORMAL_COMPLETE` |
| J4 | `NEITHER` | `NORMAL_COMPLETE` |
| J5 | `CANNOT_JUDGE` | `NORMAL_COMPLETE` + withheld applicability |
| J6 | `PREFER_NOT_TO_ANSWER` | `NORMAL_COMPLETE` + withheld applicability |

J5/J6 carry `unresolved_applicability` naming both follow-ups, the source
question, and `CANNOT_JUDGE` / `PREFER_NOT_TO_ANSWER` respectively; the derived
facts stay `UNRESOLVED` and the two `EV_FACT_*` requirements stay visible as
unresolved (non-mandatory). No dead end.

---

## CP05 — Publication recognition and reporting

### The published release is recognised by the running application

```
GET /api/v1/cq/publication/da774d86-...  (owner bearer token)
→ 200 {"state":"ALREADY_PUBLISHED","assessment_revision":14,
        "release_id":"88632cdc-bae0-5b2c-8b9a-fe08720cd073",
        "manifest_hash":"e605745ccf2a4b7c34662f85d972d26dfaf1bab5c4c9822990a8d61432f1c8a0",
        "question_count":10,"authorized_count":10,"excluded_count":0}
```

### Marketplace workflow projection

`GET /api/v1/assessments/a9e56f9f-...` (owner):

| stage | key | status |
|---|---|---|
| 1 | `select_property` | complete |
| 2 | `business_requirements` | complete |
| 3 | `location_evidence` | complete |
| 4 | `ai_explanation` | complete |
| 5 | `assessment_report` | complete |

`completed_stages: 5`, `remaining_stages: 0`, `progress_percent: 100`. The
assessment-level `status: in_progress` is **not** a Stage 4/5 defect: it follows
`report_available: false` / `report_access.release_authorized: false`, i.e. the
report-release decision, which is separate from questionnaire publication.

### The reporting placeholder and its correction (`15f2c251`)

`project1_stage5_composed.composed_questionnaire` returned
`compose_confirmed_dynamic(...)` verbatim for a v7 pool. That payload carries a
constant:

```json
{"ready": false, "fielding_authorized": false,
 "blockers": [{"code": "USE_CURRENT_PUBLICATION_AUTHORITY",
               "detail": "Publication and fielding are separate owner decisions."}]}
```

so a published, adopted questionnaire still reported itself unpublishable.

Reusing `questionnaire_readiness.derive()` is **not** the fix: it judges a
fixed-core Q01–Q13 document, so on a dynamic instrument QR-01 reports "no governed
core question is populated" and QR-03 reports all ten admitted v7 questions as
carrying no authorising objective. That is a false verdict, not a stricter one.

Readiness is now derived from the dynamic authority chain — a `VALID` composition
with every confirmed question approved, plus a persisted release whose
`is_current_for_revision` is true:

```json
{"ready": true, "blockers": [], "reasons": [], "basis": "DYNAMIC_CONFIRMED_POOL",
 "publication_state": "PUBLISHED",
 "release_id": "88632cdc-bae0-5b2c-8b9a-fe08720cd073",
 "manifest_hash": "e605745ccf2a4b7c34662f85d972d26dfaf1bab5c4c9822990a8d61432f1c8a0",
 "published_at_revision": 14, "current_revision": 14,
 "fielding_authorized": false}
```

A read failure is reported as `publication_state: UNAVAILABLE`, never as "not
published". `fielding_authorized` stays `false` — it is a different decision.

---

## CP06 — Customer-side execution

### What was verified over HTTP, as the invited respondent

```
POST /api/v1/cq/sessions
→ 200 session cebd300c-ea15-4be8-88e3-237f46131ff4
   execution_scope=PRODUCTION  production_fielding_authorized=true
   authority_receipt=713453a2-fbc0-48c7-a55e-82fc3a88959f
   execution_mode=EGD_CS_READY_SET/1  design_digest=a4b2606e...
   consent_notice.approval_state=APPROVED
   consent_notice.approval_basis=EXPLICIT_PROJECT_OWNER_FIELDING_DECISION_REQUIRED
   consent_notice.terms.retention_period=24 / MONTHS
```

Consent was accepted, and the adaptive instrument was answered in routing order,
including the conditional follow-up branch (`10becdb2 = DINE_IN` →
follow-up presented, the other follow-up correctly `AR_EGD_INAPPLICABLE`). Answers
persisted as `ANSWERED_SUBSTANTIVE` with `AR_RESOLVED`.

### Two defects found and corrected (`b72e7d6b`)

1. **`AR_RELEASE_QUESTION_SET_MISMATCH` on session start.** The route compared the
   full design node set (10 respondent + 2 derived) with the release assignments,
   which can only hold respondent questions. Derived nodes are now excluded.
2. **A derived-gated follow-up was re-presented for ever.** The replay decided
   applicability from the accepted respondent answers alone, but the follow-up's
   gate is an internal node the interpreter materialises from its source answer.
   Applicability was never `True`, the answer was never accepted, and the
   interpreter kept naming the same question as next — one session recorded 18
   accepted answers to `9fa760b7` without progressing. The replay now materialises
   derived facts into a read-only view before evaluating applicability, and defers
   a follow-up whose gate is not yet decided instead of dropping it as unanswered.

### Remaining blocker (single, and it is mine)

**Record correction.** Commit `b72e7d6b`'s message says the journey was "verified
over HTTP ... answers the adaptive instrument in routing order including the
conditional follow-up". That observation is from the run *before* the replay fix —
it is what exposed the loop. After the fix a fresh session could not be created on
this campaign (see below), so the corrected replay has **not** yet been re-verified
end to end over HTTP. It is verified by the six-journey engine run and by the two
regression suites, not by a completed customer session.

The 18-repeat test session had to be withdrawn to stop it being counted as a real
response. Withdrawal is final, and `create_session` returns the existing session
for a `(campaign, respondent)` pair **regardless of state**, so:

- `POST /sessions` returns the `WITHDRAWN` session, and
- `POST /sessions/{id}/consent` then fails `CQ_STALE_REVISION` (revision 24).

So the respondent cannot re-participate in campaign `8b0996a9`. This is a genuine
finding, not a bypass opportunity: one respondent gets exactly one session per
campaign, and a withdrawn session permanently consumes it. The same release also
cannot get a second campaign — `POST /assessments/{id}/campaign` is idempotent per
release and returned the existing campaign.

Consequently a full completion-and-submission journey on **this** campaign is
BLOCKED. It is not blocked by consent, runtime, authorization, invitation or the
engine: all of those are verified working above.

### Physical device

Not attempted, because the respondent's single slot for this campaign is consumed
and a device run would produce the same `CQ_STALE_REVISION`. No test response was
submitted to this campaign, so the reportable counts are not contaminated:
`submitted_session_count = 0`, `withdrawn_session_count = 1`.

---

## CP07 — Fresh assessment

Authorized by the owner and **not started**. The fresh assessment is now the
correct place to finish CP06, because it provides a new assessment, a new release
and a new campaign with an unused respondent slot.

Plan and cost: property `MD-01162` (D'aman Crimson Retail, Ara Damansara, Petaling
Jaya, Selangor; shop lot, RM 3,000, 1,700 sq ft); Stages 1–5 through the normal
workflow; planner derivation, QG questions, one full-pool AR dispatch, EGD-CS
adoption, publication, then the CP06 journey. Expected 7–9 provider dispatches
against a budget of 37 of 120 remaining.

---

## Owner actions outstanding

1. **OD-08 institutional sign-off** by DPO + committee. Fielding currently proceeds
   under the owner's explicit FIELDING decision, and the privacy draft records
   institutional approval as pending. The `owner_notice()` integrity gap above is
   the reason those two facts can coexist.
2. **Retention enforcement** is not implemented for questionnaire responses. Either
   a deletion mechanism is added, or the disclosure continues to state only what is
   enforced.
3. **Withdrawn-session policy**: decide whether a respondent may start a new
   session for the same campaign after withdrawing. Today they cannot, and the
   failure surfaces as `CQ_STALE_REVISION` rather than a clear refusal.
