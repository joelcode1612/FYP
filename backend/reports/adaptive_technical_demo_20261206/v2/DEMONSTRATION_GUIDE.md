# Actual separate adaptive technical demonstration

Run `1eeaaac7-d572-5cf3-b7aa-09d527c2a22c`; assessment `728b6bd0-4124-5c4b-addd-c13fed1df981`; release `819f0c53-9c08-50c5-bc16-a0d1f1481d03`; campaign `93cb5433-f94b-5fe3-a4e3-77eb1b09911f`.

This is a deterministic owner-authorized nonhuman technical fixture registered through the existing operator fixture mechanism. It is not cloud-generated QG, a business-confirmed scientific instrument or production fielding. Technical routing/catalogue receipts are stored in the run registry and frozen policy. Kota Damansara is unchanged. No new schema, services or cloud requests.

## Reviewed actual questions

### qualification: `v7:c759eb9f-83a5-523a-aee8-a7541210d065`
In the past 30 days, have you personally collected a food or drink order for takeaway?

- `YES`: Yes
- `NO`: No
- `REFUSED`: Prefer not to answer

Evidence: Self-reported recent takeaway-collection experience; qualification only. Substantive codes: YES, NO. REFUSED never supplies evidence.

### channel: `v7:f09b76f9-2b22-5c6b-a3d0-f4bc8689ccb2`
Thinking only about your most recent takeaway collection in the past 30 days, how did you place that order?

- `APP`: Through an app or website before collection
- `COUNTER`: In person at the counter
- `OTHER`: Another way
- `REFUSED`: Prefer not to answer

Evidence: Ordering channel for one recalled collection; OTHER is substantive, not missing. Substantive codes: APP, COUNTER, OTHER. REFUSED never supplies evidence.

### app: `v7:78744bbc-3a44-5d14-bf03-8a7f3ca2a451`
For that most recent order placed through an app or website, how easy or difficult was placing the order?

- `EASY`: Easy
- `NEUTRAL`: Neither easy nor difficult
- `DIFFICULT`: Difficult
- `REFUSED`: Prefer not to answer

Evidence: Perceived online ordering ease for the recalled event; applies only to APP. Substantive codes: EASY, NEUTRAL, DIFFICULT. REFUSED never supplies evidence.

### counter: `v7:a1a98205-6eea-5eb1-9b3d-d79b5eb96cbb`
For that most recent order placed in person, how easy or difficult was placing the order at the counter?

- `EASY`: Easy
- `NEUTRAL`: Neither easy nor difficult
- `DIFFICULT`: Difficult
- `REFUSED`: Prefer not to answer

Evidence: Perceived in-person ordering ease for the recalled event; applies only to COUNTER. Not pooled with app ease. Substantive codes: EASY, NEUTRAL, DIFFICULT. REFUSED never supplies evidence.

### scope: `v7:770398ab-6015-53fc-a408-12ccac7a9ef6`
The core questions are complete. Would you like to answer one optional question about improving takeaway collection?

- `SHORT`: Finish after the core questions
- `FULL`: Answer the optional question
- `REFUSED`: Prefer not to answer

Evidence: Choice of optional feedback scope; no demand or preference inference. Substantive codes: SHORT, FULL. REFUSED never supplies evidence.

### detail: `v7:bb1b8c90-833d-529c-9365-6bfbcb782f93`
For that most recent takeaway collection, which one change would have helped you most?

- `WAIT`: A shorter wait at collection
- `STATUS`: Clearer order-ready information
- `LOCATION`: A clearer collection point
- `NONE`: No change needed
- `OTHER`: Another change
- `REFUSED`: Prefer not to answer

Evidence: Optional exploratory collection improvement; NONE and OTHER are substantive. May be omitted only by explicit short-route policy. Substantive codes: WAIT, STATUS, LOCATION, NONE, OTHER. REFUSED never supplies evidence.

## Actual persisted journeys

| Profile | Exact sequence (question=answer) | Presentations / answer events | Termination / receipt |
|---|---|---|---|
| BRANCH_FULL / `aada8336-1212-57d2-afd6-fa88c9ef4a7f` | qualification=YES → channel=APP → app=EASY → scope=FULL → detail=WAIT | 5 / 5 | NORMAL_COMPLETE / `0469e745-0c7c-41d2-9bcf-302585b10d81` |
| SKIP_FULL / `3f79f5aa-6a6e-52e6-9310-888e3757633e` | qualification=YES → channel=OTHER → scope=FULL → detail=WAIT | 4 / 4 | NORMAL_COMPLETE / `e5250c1b-aa28-42a3-a725-35cc49533d1a` |
| EARLY / `bf0b9275-a853-5024-bec9-0d23f5eb3c95` | qualification=YES → channel=APP → app=EASY → scope=SHORT | 4 / 4 | EARLY_COMPLETE / `6beec36e-385a-4abe-8d95-9d404bd32ad6` |
| NORMAL / `74a975da-0743-5dd7-8c53-dae630406b0c` | qualification=YES → channel=COUNTER → counter=DIFFICULT → scope=FULL → detail=WAIT | 5 / 5 | NORMAL_COMPLETE / `266c2bf6-7d83-4c79-b581-50fd262964aa` |
| SCREEN / `6264d3e3-5316-5be9-bb72-4f3a90d4dd59` | qualification=NO | 1 / 1 | SCREEN_OUT / `302e592d-6931-4ece-8dba-363238a9cb8d` |
| NONRESPONSE / `94bf7606-3fda-5812-aec7-5c8117d3a83d` | qualification=YES → channel=OTHER → scope=REFUSED → detail=NONE | 4 / 4 | EVIDENCE_INSUFFICIENT / `None` |
| REVISION / `c95d1399-992b-5447-b67b-904646d6fbcf` | qualification=YES → channel=APP → app=EASY → channel=COUNTER → counter=NEUTRAL → scope=FULL → detail=WAIT | 7 / 7 | NORMAL_COMPLETE / `f2d6bce0-1940-41a3-87fc-c72048866e77` |

Full event IDs, answer revision numbers, routing decisions, mandatory evidence states, render acknowledgements and receipts: PERSISTED_JOURNEY_RESULTS.json and journeys/*.json. DATABASE_READBACK.json independently re-reads sessions, answers, effective route rows (including NOT_SHOWN states), decisions, renders and receipts. Six assignment content hashes match, six receipt hashes validate, nonresponse has no receipt, and the reserved case has zero answers/events.

## Routing and evidence rationale
Qualification NO → SCREEN_OUT; YES enables core questions. Channel APP makes app ease applicable and counter ease inapplicable; COUNTER reverses them; OTHER makes both inapplicable. Mandatory channel/ease evidence remains unresolved on refusal. Scope SHORT permits EARLY_COMPLETE only after every mandatory requirement is resolved; optional detail may then be omitted. FULL proceeds to detail and ends NORMAL_COMPLETE. REFUSED scope leaves mandatory scope evidence insufficient even after optional detail. APP→COUNTER revision invalidates the app answer context without deleting its historical event.

```mermaid
flowchart TD
  Q[Recent takeaway collection?] -->|No| S[Screen-out]
  Q -->|Yes| C[Ordering channel]
  C -->|App| A[App ordering ease]
  C -->|Counter| B[Counter ordering ease]
  C -->|Other| M[Optional feedback choice]
  A --> M
  B --> M
  M -->|Short + core evidence resolved| E[Evidence-sufficient early completion]
  M -->|Full| D[Optional improvement]
  D --> N[Normal completion if obligations resolved]
  M -->|Refused| I[Insufficient mandatory evidence; submission blocked]
```

## Measured burden comparison
EARLY: four distinct questions presented/answered versus the applicable full path of five (qualification, channel, relevant ease, scope, optional detail). One optional item omitted: 1/5 = 20% fewer presentations while retaining mandatory evidence. This is a technical burden comparison, not proof that optional detail adds no research value, population efficiency or market validity.
BRANCH_FULL and NORMAL: five of six instrument items presented; one inapplicable channel item avoided (16.7% of unfiltered instrument). SKIP_FULL: four of six, two inapplicable channel items avoided (33.3% of unfiltered instrument). Against each respondent’s scientifically applicable full sequence, these full journeys omit zero applicable questions: 0%. These are structural avoidance counts, not randomized efficiency estimates.
SCREEN: one question, independent qualification terminal; no evidence-sufficient efficiency percentage. NONRESPONSE: four answers, no completion or savings claim. REVISION: seven presentation/answer events, six distinct items because of a changed channel; no efficiency improvement claimed.

## Manual presentation on device 87a63d4e
Sign in as the owner who has the developer preview grant. Open Surveys (or Assess on older navigation) → Developer-only synthetic inspection → run `1eeaaac7-d572-5cf3-b7aa-09d527c2a22c` → `technical-developer_manual_reserved` → Open synthetic questionnaire. Act as the operator of the explicit nonhuman test, not a human research participant. Do not enter personal data. The fixture acknowledgement represents simulated nonhuman consent only.
Choose YES → APP → EASY → SHORT to reproduce early completion. Alternatively choose FULL → WAIT for normal completion. One reserved session supports one terminal attempt; do not reset it for further routes. Use the seven preserved cases/traces to demonstrate other routes, or prepare separately authorized append-only cases through the same mechanism.
To demonstrate revision in a fresh active case: after APP/EASY, use the existing answer-edit UI only if exposed; otherwise inspect the completed REVISION trace and explain that the service edit was actually executed but UI editing is not yet accepted. Never present an API-only edit as observed UI functionality.
Normal second-account invitations and mobile pause/resume/concurrency remain the local agent’s independent P0 work; this developer fixture does not resolve that distribution requirement.

## Limitations and preserved failed version
Version1 failed its first answer before any answer write because its validator metadata omitted exclusive_codes. That release, consent/presentation events and failure trace remain in the parent directory. Version2 adds every required answer-validator field and prevalidates every code using classify_answer; immutable prior records were not rewritten. No production/scientific acceptance or normal respondent invitation was granted. Owner acceptance and live device visual completion remain pending.
