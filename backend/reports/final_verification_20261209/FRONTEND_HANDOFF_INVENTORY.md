# Frontend Handoff Inventory

**Owner reference:** `#109` (owner-referenced ID; no repository provenance)
**Classification:** `RECONSTRUCTED_FROM_VERIFIED_EVIDENCE`
**Date:** 2026-12-09
**Scope:** `fyp_jaspr_web` — the single compiled Jaspr web client served by FastAPI on port 8090
**Method:** static extraction from `lib/app.dart`, `lib/core/routing/**`, `lib/features/assessment/**`

---

## 1. Delivery architecture

There is **one** application server and **one** frontend bundle.

```
Browser / Flutter mobile
        │
        ▼
Unified FastAPI :8090            (backend/src/sitewise/main.py)
        ├── fyp_jaspr_web/build/jaspr  ← compiled client + SPA fallback
        ├── /api/v1/**                 ← JSON API
        ├── /health, /docs
        └── Supabase auth + PostgreSQL/PostGIS (Final_Location_Analysis:5432)
```

- Build command: `jaspr build` → `fyp_jaspr_web/build/jaspr/index.html`
- Launcher: `run-sitewise.ps1` (port 8090 default, `PYTHONPATH=backend/src`)
- No SSR process, no second server, no Node/Express tier.

## 2. Route inventory — 44 declared paths

Extracted from `lib/app.dart` (`path:` declarations, line numbers are source positions).

| # | Path | Line | Area |
|---|---|---:|---|
| 1 | `/entrepreneur/recommendations` | 178 | Recommendations |
| 2 | `/login` | 242 | Auth |
| 3 | `/staff/signin` | 254 | Auth (staff) |
| 4 | `/auth/callback` | 264 | Auth (Supabase callback) |
| 5 | `/signup` | 269 | Auth |
| 6 | `/forgot` | 279 | Auth |
| 7 | `/staff/verify` | 286 | Auth (staff MFA) |
| 8 | `/staff/mfa` | 297 | Auth (staff MFA) |
| 9 | `/reset-password` | 308 | Auth |
| 10 | `/admin` | 317 | Admin |
| 11 | `/admin/users` | 326 | Admin |
| 12 | `/admin/user-detail` | 338 | Admin |
| 13 | `/admin/campaigns` | 350 | Admin |
| 14 | `/admin/surveys` | 360 | Admin |
| 15 | `/admin/listings` | 370 | Admin |
| 16 | `/admin/listing-detail` | 378 | Admin |
| 17 | `/admin/activity` | 394 | Admin |
| 18 | `/admin/profile` | 401 | Admin |
| 19 | `/owner` | 428 | Property owner |
| 20 | `/owner/add-property` | 437 | Property owner |
| 21 | `/owner/properties` | 448 | Property owner |
| 22 | `/owner/property-detail` | 455 | Property owner |
| 23 | `/entrepreneur` | 466 | Entrepreneur home |
| 24 | `/entrepreneur/preferences` | 476 | Preferences |
| 25 | `/entrepreneur/explore` | 490 | Exploration |
| 26 | `/entrepreneur/map` | 510 | Map |
| 27 | `/entrepreneur/explanation` | 524 | Explanation |
| 28 | `/entrepreneur/ai-recommendations` | 535 | AI recommendations |
| 29 | `/entrepreneur/listing` | 549 | Listing |
| 30 | `/entrepreneur/property-detail` | 561 | Property |
| 31 | `/entrepreneur/property-analysis` | 592 | Property analysis |
| 32 | `/entrepreneur/tour` | 607 | 360° tour |
| 33 | `/entrepreneur/recommendations` | 618 | Recommendations |
| 34 | `/entrepreneur/compare` | 634 | Comparison |
| 35 | `/entrepreneur/saved` | 641 | Saved |
| 36 | `/entrepreneur/reports` | 668 | Reports |
| 37 | `/entrepreneur/cafe-report/view` | 676 | Café report (view) |
| 38 | `/entrepreneur/cafe-report` | 685 | Café report |
| 39 | `/entrepreneur/activity-history` | 692 | Activity history |
| 40 | `/entrepreneur/assessments/history` | 701 | Assessment history |
| 41 | `/entrepreneur/assessments` | 725 | **Assessment workspace (Stage 1–5)** |
| 42 | `/entrepreneur/profile` | 740 | Profile |
| 43 | `/entrepreneur/report` | 770 | Report |
| 44 | `/entrepreneur/assessment-report` | 785 | **Assessment report (CP16-C)** |

### Role gating

`lib/core/routing/navigation.dart` L181–183 maps path prefixes to roles:

```
/admin*  → AppRole.admin
/agent*  → AppRole.agent
/owner*  → AppRole.owner
```

`lib/features/authentication/data/staff_guard.dart` L112–114 applies the same prefixes for staff guard enforcement.

## 3. Assessment workspace — Stage 1 to Stage 5

The entire research workflow is a single route (`/entrepreneur/assessments`) with an internal stage machine, not five separate routes. This is the handoff-critical fact: a reviewer cannot navigate to "Stage 4" by URL; it is a state inside the workspace, selected by `?stage=` where supported.

| Stage | Surface | File |
|---|---|---|
| Stepper / navigation | `assessment_journey_stepper.dart` | `presentation/components/` |
| Stage 1 — **Property Selection** | `research_objective_selection_page.dart`, `research_workflow_panel.dart`, `bdj_objective_proposal_panel.dart` | `pages/`, `components/` |
| Stage 2 — M2 declaration & business understanding | `m2_workflow_panel.dart` (4,800+ lines — the largest component), `business_understanding_panel.dart`, `guided_assessment_presentation.dart` | `components/` |
| Stage 3 — evidence review / objectives confirmed | `stage3_evidence_review_view.dart`, `restored_v3_diagnosis_view.dart` | `components/` |
| Stage 4 — adaptive preparation | `adaptive_preparation_panel_v2.dart`, `adaptive_design_cards.dart`, `adaptive_routing_card.dart`, `qg_v7_review_panel.dart`, `qg_candidate03_review_panel.dart`, `question_generation_control.dart` | `components/` |
| Stage 5 — publication / respondent target | `customer_questionnaire_step5.dart`, `stage5_composed_api.dart`, `stage5_publication_api.dart` | `components/`, `data/` |
| Assessment list | `assessment_list_component.dart` | `components/` |
| Report | `report_page.dart`, `assessment_report_view.dart`, `report_action.dart`, `chart_spec_view.dart` | `pages/`, `components/` |

### Data-layer contracts (frontend → backend)

| Contract | File |
|---|---|
| Assessment API (stages, readiness, contracts v3/v4) | `data/assessment_api.dart` |
| Stage 4 adaptive routing | `data/stage4_adaptive_routing_api.dart` |
| Stage 4 preview / question development | `data/stage4_preview_api.dart`, `data/stage4_question_development.dart` |
| Stage 5 collection / composition / publication | `data/stage5_collection_api.dart`, `data/stage5_composed_api.dart`, `data/stage5_publication_api.dart` |
| Stage 3 evidence review | `data/stage3_evidence_review.dart` |

### State holders

| Notifier | Responsibility |
|---|---|
| `stage4_adaptive_routing_notifier.dart` | adaptive routing selection and adoption |
| `stage4_development_notifier.dart` | question generation / review state |
| `m2_presentation_groups.dart` | Stage 2 declaration grouping projection |

## 4. Backend route surface referenced by the frontend

| Endpoint family | Purpose |
|---|---|
| `/api/v1/m2/assessments/{id}/qg-v7/generate` | adaptive-aware question generation |
| `/api/v1/m2/confirmations/{id}/research-objectives` | Stage 3 objective confirmation |
| `/api/v1/routing-design/assessments/{id}/confirmed-pool-input` | strict full-pool AR input |
| `/api/v1/routing-design/assessments/{id}/confirmed-pool-execution/{authorization_id}` | AR execution |
| `/api/v1/routing-design/assessments/{id}/candidates/{id}/adopt` | adaptive routing adoption |
| `/api/v1/routing-design/assessments/{id}/execution-policy/draft` \| `/prepare` \| `/adopt` | EGD-CS policy |
| `/api/v1/project1-workflow/assessments/{id}/stage5/composed-questionnaire` | final composition |
| `/api/v1/cq/publication/{id}` (GET/POST) | publication preparation |
| `/api/v1/cq/assessments/{id}/collection/report-eligibility` | Assessment List report action facts |
| `/api/v1/assessments/{id}/workflow-readiness` | Stage 4 readiness |

## 5. Known handoff gaps

1. **Stage 4/5 are not URL-addressable.** Only `?stage=` query values reach them, and the report route has a deliberate development/localhost synthetic-preview gate. Any handoff document that gives five distinct stage URLs is wrong.
2. **`m2_workflow_panel.dart` is a 4,800-line monolith** containing the Stage 2 UI, the Stage 3 transition guard (`_stage3TransitionPending`, `_handOffToStage3`) and the confirmed-pool trigger. It is the single highest-risk file for future modification.
3. **15 full-suite frontend tests fail** at HEAD (745 pass, 2 skip). They map to pre-existing areas: M2 declaration grouping, questionnaire preview unavailable, report register/chart rendering, explanation binding, restored-V3 submit, Stage 2 single action, report jump chips, and one missing fixture. None are adaptive-scope regressions, but they are not green.
4. **Authenticated rendering of the report is unverified** (`EX-02`). Backend returns 11 charts and 3 bound explanations; no browser capture exists in this session.
5. **Mobile is a separate client** (`fyp_mobile_app`, Flutter) reaching the same API through `adb reverse tcp:8090`. It is not part of this bundle and was not re-verified here.
