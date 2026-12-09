# CP08 — Automatic Questionnaire Distribution and Customer-Side Synchronisation

**Status:** `IMPLEMENTATION_COMPLETED_AWAITING_OWNER_VERIFICATION`

**Date:** 2026-12-09
**Assessment:** `da774d86-2e75-41a5-8ab2-39bb96a7cd12` (Setia Alam)
**Campaign:** `2f105616-7c0f-4c25-a786-de12573b3047` — release `f2981630` (11 questions)
**Inherited policy source:** campaign `8b0996a9-b0e1-4f22-9e4c-b90e94e6487e` — release `88632cdc` (historical 10 questions)

Final functional verification and acceptance testing are left to the owner. Nothing below claims
the feature is accepted; it records what was implemented and the technical checks that were run.

---

## 1. What was inspected first

- `services/customer_questionnaire_service.py` — `create_campaign`, `invite`, `invitations`, and the
  single `_release` choke point that enforces fielding and consent.
- `services/dynamic_cq_publication.py` and `services/cq_publication_service.py` — the publish
  transaction and `_bind_campaign`.
- `repositories/cq_repository.py` — `cq_participants` access (`add_participant`,
  `invitations`) and `create_campaign` (already `ON CONFLICT DO NOTHING` on `release_id`).
- `services/cq_production_authority.py` — `owner_notice`, `record`, `ProductionCqAuthority`.
- `services/cq_privacy_policy.py` — the nine required privacy terms.
- `fyp_mobile_app/.../cq_invitations_page.dart` and the `/api/v1/cq/invitations` path.
- `fyp_jaspr_web/.../customer_questionnaire_step5.dart` — the Stage 5 participation card.

Two facts shaped the design:

1. `cq_participants` is keyed `(campaign_id, respondent_user_id)` and every existing write is
   `ON CONFLICT DO NOTHING`, so idempotent distribution needs no new table.
2. `owner_notice(campaign)` reads `backend/var/privacy_drafts/{campaign}.json` and refuses
   `CQ_PRIVACY_CONFIGURATION_REQUIRED` when it is absent. Campaign `8b0996a9` already had a valid
   draft recording the owner's **OD-08** decision (24 months). Campaign `2f105616` did not.

---

## 2. Implementation summary

### CP08H — privacy policy inheritance (`services/cq_distribution.py`, new)

`inherit_privacy_policy()` runs on publication and on Retry Distribution:

- a valid draft for the campaign is **left untouched** (`PRESENT`);
- otherwise the newest prior campaign of the **same owner and assessment** with a valid draft is
  copied — terms and the OD-08 `decision_reference` — into the new campaign (`INHERITED`);
- otherwise nothing is written and the specific requirement
  `CQ_PRIVACY_POLICY_NOT_CONFIGURED` is reported (`OUTSTANDING`).

Fielding is authorised automatically **only** when both are already established:

- an approved (inherited) notice, and
- an owner `FIELDING` `AUTHORIZE` event for the same assessment (`owner_fielding_evidence`).

If either is missing, distribution is `HELD` with the exact code and no write occurs.

### CP08 — automatic distribution

- `run_post_publication()` is called from **both** publish paths after the release and campaign are
  committed. A failure is reported, never raised, so it cannot un-publish a committed release.
- `_distribute()` resolves eligible respondents on the M2 engine, then inserts them through
  `PostgresCqStore.open(owner)` — the same principal and RLS predicates as `invite`.
- `CqUnit.add_participants()` is a bulk `ON CONFLICT DO NOTHING`; a retry inserts only the rows that
  are still missing. Inserted count is derived from the participant count before and after, never
  from the number offered.
- Counts (`published`, `distributed`, `respondents`, `consented`, `target`) are read from
  `cq_manifest_releases`/`cq_campaigns`, `cq_participants`, `cq_sessions` and
  `cq_publication_targets`.

### API

- `GET  /api/v1/cq/assessments/{assessment}/campaigns/{campaign}/distribution`
- `POST /api/v1/cq/assessments/{assessment}/campaigns/{campaign}/distribution/retry`

### Preview consistency fix

`dynamic_cq_publication._report` previously reported fielding from the **contract-derived** notice,
whose retention disclosure is structurally `NOT_APPROVED` (SD-11). After the owner configured terms
and authorised fielding, the Stage 5 preview still said "Not authorised" while respondents could
answer. `_report` now consults the authoritative production-authority read once a campaign exists.

### Mobile (Flutter)

`cq_invitations_page.dart` re-reads the list every 30 s while visible and on app resume, with an
in-flight guard. No WebSocket or new infrastructure. The existing pull-to-refresh is unchanged.

### Web (Jaspr, Stage 5)

`Stage5FieldingApi` gained `readDistribution` and `retryDistribution`. The existing
"Respondent access" card now shows `assigned · started · target` and a **Retry Distribution**
button, shown only when a distribution record exists. Layout is otherwise unchanged.

---

## 3. Modified files

| File | Change |
|---|---|
| `backend/src/sitewise/services/cq_distribution.py` | **New** — inheritance, distribution, counts, retry |
| `backend/src/sitewise/services/dynamic_cq_publication.py` | Publish hook; preview now uses authoritative fielding |
| `backend/src/sitewise/services/cq_publication_service.py` | Legacy publish hook |
| `backend/src/sitewise/api/v1/customer_questionnaire.py` | Distribution GET + retry endpoints |
| `backend/src/sitewise/repositories/cq_repository.py` | `CqUnit.add_participants` bulk insert |
| `fyp_jaspr_web/lib/features/assessment/data/stage5_publication_api.dart` | `readDistribution`, `retryDistribution` |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart` | Distribution summary + Retry button |
| `fyp_mobile_app/lib/features/assessment/presentation/cq_invitations_page.dart` | 30 s auto-refresh + resume refresh |
| `backend/tests/project1/test_cp08_distribution.py` | **New** — 5 inheritance tests (**gitignored** by `/backend/tests/project1/*`) |

No new database table, role, RLS policy, WebSocket or Firebase dependency was introduced. Stage 5
layout, Adaptive Design, EGD-CS and the historical release `88632cdc` are untouched.

---

## 4. Technical checks performed (actual results)

Executed against the live database and server on 2026-12-09:

| Check | Result |
|---|---|
| Privacy inheritance | `INHERITED` from `8b0996a9`, 24 MONTHS, OD-08 reference |
| Fielding authorisation | `AUTHORISED`, new event `11c0963b-95e0-42a9-b9d3-5f96cf8617b2` |
| Distribution | 211 eligible, **211 inserted**, 211 total |
| Retry (idempotency) | `PRESENT` / `ALREADY_AUTHORISED` / **0 inserted**; FIELDING events 1→1; duplicate participant rows **0** |
| Authoritative read | `fielding_authorized: true`, `fielding_blockers: []`, privacy `approved_for_scope: true` |
| Stage 5 preview | `fielding_authorized: true`, blockers `[]`, PUB-V2 **7/7 ELIGIBLE** |
| Participant respondent view | `state: ready`, 1 invitation for `2f105616` |
| Non-participant view | `state: empty`, `NO_INVITATION_FOR_ACCOUNT` |
| Backend tests | **24 passed** (incl. 5 new inheritance tests) |
| Mobile analyze | `No issues found!` |
| Web analyze | no errors; `info`-level style notices only (mostly pre-existing) |
| Frontend rebuild | `jaspr build` completed; `/` and `/health` return 200 |

---

## 5. Known limitations

1. **Eligibility predicate.** There are no active `role='customer'` accounts in this deployment, so
   eligibility is `account_status='active' AND lower(role) IN ('entrepreneur','customer') AND
   user_id <> owner` — 211 users. Widening or narrowing this is a policy decision; it is one
   constant (`ELIGIBLE_ROLES`) plus the SQL predicate.
2. **Auto-authorisation is conditional by design.** Without a prior owner `FIELDING` `AUTHORIZE`
   for the same assessment, distribution stays `HELD` (`CQ_FIELDING_AUTHORIZATION_REQUIRED`). It
   never manufactures owner authorisation.
3. **DPO sign-off.** The OD-08 reference states institutional DPO/committee sign-off remains
   outstanding. The system authorises fielding on the owner decision; it does not represent that
   sign-off as complete.
4. **Mobile refresh is poll-based** (30 s + resume), per the no-WebSocket restriction. A newly
   published questionnaire appears within 30 s or on pull-to-refresh.
5. **Distribution is post-commit.** A distribution failure does not roll back publication; the
   owner retries from the Retry Distribution action.
6. **Test file is gitignored.** `backend/tests/project1/test_cp08_distribution.py` is excluded by the
   existing `/backend/tests/project1/*` rule; it runs locally but will not be committed unless the
   `.gitignore` allowlist is extended.

---

## 6. Owner testing instructions

1. Confirm the server is up: `GET http://127.0.0.1:8090/health` → 200.
2. Open the assessment in Stage 5 and expand **Respondent access**.
   Expect **Authorised**, and **Distribution: 211 assigned · 0 started · target 100**.
3. Press **Retry Distribution**. The counts must not change (idempotent); no duplicate participants
   and no second fielding event.
4. On the phone (USB, `adb reverse tcp:8090 tcp:8090`), open `http://127.0.0.1:8090`, sign in as an
   eligible respondent, open the **Questionnaire invitations** tab. The questionnaire should appear
   within 30 s or on pull-to-refresh.
5. Sign in as an account that was not distributed to; confirm it shows the "no questionnaire"
   message rather than the instrument.
6. Confirm the historical campaign `8b0996a9` still shows 10 questions with its participants intact.

To reverse the fielding decision, `POST .../authority` with `scope=FIELDING`, `action=REVOKE`.
Participant rows should only be removed deliberately; publication and historical data are not
affected by distribution.

---

## 7. Verification boundary

This report records implementation and technical checks only. It does not assert owner acceptance.
Final functional verification — including the on-device walk-through in §6 — remains with the owner.
