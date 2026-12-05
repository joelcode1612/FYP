# CP15.3 — Customer application access verification

Date: 2026-12-05. Device ID supplied by owner for debugging (masked here): `22c9****`. This was a read-only application inspection; no database row, release, campaign, invitation or production fielding was created.

## 1. Device and app state

| Check | Result |
| --- | --- |
| Android device connected | `22c9eedb`, product `redwood_global`, model `22101320G` |
| Installed app | `com.example.fyp` |
| Local backend | `http://127.0.0.1:8090/` returned HTTP 200 from the workstation |
| Initial app launch | Login screen showed **Connection unavailable** |
| Connectivity setup | `adb reverse tcp:8090 tcp:8090` enabled; app relaunched |
| After reconnect | App opened in an existing signed-in session on **Questionnaire invitations** (`Surveys` tab) |

The `adb reverse` mapping is a local USB debugging route only. It is not a persistent device setting and does not create credentials.

## 2. Observed customer application access

The customer-facing route is present and reachable in the installed app:

```text
Sitewise mobile app → bottom navigation → Surveys
Route: /entrepreneur/customer-assessments
Heading: Questionnaire invitations
```

The app displayed:

> Questionnaires are not available right now. Please try again later.

This is the expected respondent-safe message while no current customer questionnaire campaign/invitation is available for the signed-in account.

## 3. Current release evidence

Read-only database checks on the configured local database:

| Check | Result |
| --- | --- |
| Confirmed pool for target assessment | 0 questions; 20 V7 rows excluded |
| `cq_campaigns` for target owner/assessment IDs | 0 |
| `cq_campaigns` for target owner ID | 0 |
| Overall historical releases/campaigns | Present, but on other assessments/owners only |

Therefore the access path itself works, but CP15.3 cannot pass until a current release, campaign and respondent invitation exist.

## 4. Evidence

Screenshots saved under `backend/var/cp15_device_access/`:

- `01_signin_connection_unavailable.png` — initial login screen with connection banner.
- `02_surveys_no_questionnaires.png` — signed-in Surveys page with no invitations.

## 5. Status

| Item | Classification |
| --- | --- |
| Device connection and app launch | VERIFIED |
| Customer app navigation to Surveys | VERIFIED |
| Authentication session | VERIFIED (existing signed-in session; no credentials entered here) |
| Current release/campaign/invitation | BLOCKED_BY_CP12_CP14 |
| CP15.3 overall | BLOCKED — app access is ready, current release required |

No owner acceptance is claimed. When Codex publishes the synthetic release and assigns the test respondent, repeat this device path and replace the “not available” state with the actual invitation and questionnaire journey.
