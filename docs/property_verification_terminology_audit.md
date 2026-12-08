# Property Verification Terminology Audit — 2026-12-06

Branch: `merge_jed_branch_2`  
Scope: user-facing Property Verification terminology only. Internal names, API shapes and status codes were preserved.

## Change summary

| File | Original | Updated | Reason | Verification |
|---|---|---|---|---|
| `fyp_mobile_app/lib/features/property_management/presentation/widgets/provider_agent_inspection_panel.dart` | `Inspection saved.` | `Verification draft saved.` | Draft saved, not final approval. | Code-reviewed; save flow unchanged. |
| `provider_agent_inspection_panel.dart` | `The inspection could not be saved.` | `The verification draft could not be saved.` | Failure is scoped to draft saving. | Code-reviewed; error path unchanged. |
| `provider_agent_inspection_panel.dart` | `The inspection request is still loading.` | `The verification request is still loading.` | The assignment request is part of Property Verification. | Capture gating unchanged. |
| `provider_agent_inspection_panel.dart` | `Accept the inspection request before starting a 360° capture.` | `Accept the verification request before starting a 360° capture.` | Standardizes request wording. | Capture gating unchanged. |
| `provider_agent_inspection_panel.dart` | `The inspection status could not be loaded.` | `The verification status could not be loaded.` | Uses the new workflow noun. | Refresh path unchanged. |
| `provider_agent_inspection_panel.dart` | `Sync the 360° tour for this inspection before submitting.` | `Sync the 360° tour for this verification before submitting.` | Refers to the whole submission workflow. | Submission checks unchanged. |
| `provider_agent_inspection_panel.dart` | `Could not check whether the inspection is ready.` | `Could not check whether the verification is ready.` | Readiness is workflow readiness. | Readiness rendering unchanged. |
| `provider_agent_inspection_panel.dart` | `Submit inspection?` / `Submit inspection` | `Submit verification?` / `Submit verification` | Confirmation is for agent submission. | Dialog behaviour unchanged. |
| `provider_agent_inspection_panel.dart` | `Inspection summary` | `Verification summary` | Standardizes summary heading. | Bottom-sheet layout unchanged. |
| `provider_agent_inspection_panel.dart` | `Inspection findings` | `Verification findings` | Standardizes findings label. | Notes binding unchanged. |
| `provider_agent_inspection_panel.dart` | `You have unsaved inspection changes.` | `You have unsaved verification changes.` | Describes the overall draft workflow. | Dirty-state tracking unchanged. |
| `provider_agent_inspection_panel.dart` | `Inspection unavailable` | `Verification unavailable` | Standardizes unavailable state. | Loading/error shell unchanged. |
| `provider_agent_inspection_panel.dart` | `Unable to load the inspection.` / `The inspection could not be loaded.` | `Unable to load the verification.` / `The verification could not be loaded.` | Workflow-level load failure. | Retry handlers unchanged. |
| `provider_agent_inspection_panel.dart` | `inspection evidence is kept.` | `verification evidence is kept.` | Standardizes evidence wording. | Property edit card unchanged. |
| `provider_agent_inspection_panel.dart` | `Review and submit the inspection` | `Review and submit the verification` | Next action refers to the workflow. | Next-action routing unchanged. |
| `provider_agent_inspection_panel.dart` | `Complete Inspection Checklist` | `Complete Verification Checklist` | Standardizes checklist wording. | Checklist focus unchanged. |
| `provider_agent_inspection_panel.dart` | `Add inspection notes (optional)` | `Add verification notes (optional)` | Standardizes notes label. | Field controllers unchanged. |
| `provider_agent_inspection_panel.dart` | `Recorded inspection notes` | `Recorded verification notes` | Standardizes notes label. | Read-only review unchanged. |
| `provider_agent_inspection_panel.dart` | `Property details and inspection evidence are locked.` | `Property details and verification evidence are locked.` | Evidence lock is workflow-wide. | Lock condition unchanged. |
| `provider_agent_inspection_panel.dart` | `Awaiting Inspection` | `Awaiting Verification` | Requested status label. | Status mapping unchanged. |
| `provider_agent_inspection_panel.dart` | `Inspection in Progress` | `Verification in Progress` | Accepted status label. | Progress calculation unchanged. |
| `provider_agent_inspection_panel.dart` | `Inspection checks` / `Inspection checks completed` | `Verification checks` / `Verification checks completed` | Standardizes checklist status text and semantics. | Progress bar unchanged. |
| `fyp_mobile_app/lib/features/property_management/presentation/widgets/property_verification_progress.dart` | `Inspection in Progress` | `Verification in Progress` | Accepted status label. | Status mapping unchanged. |
| `property_verification_progress.dart` | `The property inspection has been completed and submitted...` | `The property verification has been completed and submitted...` | Describes submitted workflow, not only the physical visit. | Status body unchanged. |
| `property_verification_progress.dart` | `before the inspection can continue.` | `before verification can continue.` | Uses workflow noun. | Blocker flow unchanged. |
| `property_verification_progress.dart` | `The inspection request was sent...` | `The verification request was sent...` | Standardizes request wording. | Owner view unchanged. |
| `property_verification_progress.dart` | `the inspection can continue.` | `the verification can continue.` | Uses workflow noun. | Correction flow unchanged. |
| `property_verification_progress.dart` | `The Agent declined this inspection request.` | `The Agent declined this verification request.` | Standardizes decline wording. | Decline reason unchanged. |
| `property_verification_progress.dart` | `Inspection Completion` | `Verification Completion` | Standardizes completion heading. | Progress bar unchanged. |
| `property_verification_progress.dart` | `Inspection submitted` | `Verification submitted` | Timeline fact label. | Timestamp source unchanged. |
| `fyp_mobile_app/lib/features/property_management/presentation/widgets/inspection_request_ui.dart` | `The Agent responds to the inspection assignment.` | `The Agent responds to the verification assignment.` | Timeline description uses workflow noun. | Stage indexing unchanged. |
| `inspection_request_ui.dart` | `The submitted inspection is reviewed by an Administrator.` | `The submitted verification is reviewed by an Administrator.` | Refers to the whole submission. | Administrator stage unchanged. |
| `inspection_request_ui.dart` | `The inspection request has been sent...` | `The verification request has been sent...` | Standardizes request wording. | Requested explanation unchanged. |
| `inspection_request_ui.dart` | `the inspection is completed.` | `the verification is completed.` | Refers to workflow completion. | Accepted explanation unchanged. |
| `inspection_request_ui.dart` | `The inspection has been submitted...` | `The verification has been submitted...` | Refers to the submitted workflow. | Submitted explanation unchanged. |
| `inspection_request_ui.dart` | `the inspection can continue.` | `the verification can continue.` | Correction path wording. | Correction flow unchanged. |
| `inspection_request_ui.dart` | `Send an inspection request to an Agent to begin verification.` | `Send a verification request to an Agent to begin verification.` | Avoids two names for the same action. | Empty-state behaviour unchanged. |
| `inspection_request_ui.dart` | `Decline inspection request?` | `Decline verification request?` | Standardizes decline dialog. | Decline note requirement unchanged. |
| `fyp_jaspr_web/lib/features/property_verification/presentation/components/verification_detail_view.dart` | `360° Inspection` | `360° Virtual Tour` | Standardizes panorama tab label. | Tab id remains `panorama`. |
| `verification_detail_view.dart` | `Submitted Agent inspection checklist` | `Submitted Agent verification checklist` | Standardizes submitted checklist. | `inspection` payload key unchanged. |
| `verification_detail_view.dart` | `Submitted agent inspection` / `No submitted agent inspection is available.` | `Submitted agent verification` / `No submitted agent verification is available.` | Standardizes agent workflow wording. | Data source unchanged. |
| `verification_detail_view.dart` | `Agent inspection` (three labels) | `Agent verification` | Standardizes agent workflow labels. | `axes.agentInspectionLabel` unchanged. |
| `verification_detail_view.dart` | `('inspection', 'Agent inspection')` | `('inspection', 'Agent verification')` | Updates visible label only. | Internal value `"inspection"` unchanged. |
| `fyp_jaspr_web/lib/features/property_verification/presentation/components/admin_review_split.dart` | `Awaiting inspection` | `Awaiting verification` | Standardizes queue badge. | Status branch unchanged. |
| `fyp_jaspr_web/lib/features/panorama_viewer/presentation/components/canonical_panorama_panel.dart` | `Inspection evidence` / `360° property inspection` / `Loading inspection panorama…` | `Verification evidence` / `360° Virtual Tour` / `Loading 360° Virtual Tour…` | Standardizes panorama evidence heading and labels. | Panorama API and viewer unchanged. |
| `canonical_panorama_panel.dart` | `360 degree property inspection. Drag or use arrow keys to look around.` | `360° Virtual Tour. Drag or use arrow keys to look around.` | Uses approved tour name. | Accessibility behaviour unchanged. |
| `fyp_jaspr_web/lib/features/administration/presentation/pages/dashboard_page.dart` | `Agent inspection workload` | `Agent verification workload` | Standardizes dashboard metric label. | Data source unchanged. |
| `fyp_mobile_app/lib/features/property_management/presentation/widgets/provider_process_overview.dart` | `Inspection and 360° evidence` / `Submit inspection to Admin` | `Verification and 360° evidence` / `Submit verification to Admin` | Standardizes workflow step names. | Steps and actions unchanged. |
| `fyp_mobile_app/lib/features/notifications/presentation/notification_inbox_sheet.dart` | `New property updates and inspection requests will appear here.` | `New property updates and verification requests will appear here.` | Standardizes notification copy. | Notification source unchanged. |
| `fyp_mobile_app/lib/features/dashboard/application/provider_dashboard_controller.dart` | `no inspection request behind it yet.` / `Review the inspection and submit...` | `no verification request behind it yet.` / `Review the verification and submit...` | Uses workflow noun for task guidance. | Lifecycle logic unchanged. |
| `fyp_mobile_app/lib/features/property_management/domain/entities/agent_workflow.dart` | `New inspection request` / `Inspection in progress` / `no inspection request behind it yet.` | `New verification request` / `Verification in progress` / `no verification request behind it yet.` | Standardizes lifecycle labels. | Enum values unchanged. |
| `fyp_mobile_app/lib/features/property_management/presentation/pages/provider_property_detail_mobile_page.dart` | `Inspection submitted` | `Verification submitted` | Fact-row label uses workflow noun. | Timestamp source unchanged. |
| `fyp_mobile_app/lib/features/property_management/presentation/pages/sitewise_add_property_mobile_page.dart` | `Inspection submitted for Admin review` / `Send inspection request?` / `Send inspection request` / `Inspection request` / `The inspection was submitted...` | Verification equivalents | Owner request/summary wording standardized. | API and step flow unchanged. |
| `fyp_mobile_app/lib/features/property_management/presentation/pages/owner_property_workflow_mobile_page.dart` | `Send inspection request?` / `The inspection request could not be sent.` / `Send inspection request` | Verification equivalents | Owner request path standardized. | Send flow unchanged. |
| `shared_logic/lib/src/domain/entities/property_verification.dart` | `'submitted' => 'Inspection submitted'` | `'submitted' => 'Verification submitted'` | Shared human-readable stage label. | Stage value unchanged. |
| `backend/src/sitewise/api/v1/agent_only_flow.py` | `accepted the property inspection request` / `declined the inspection request` | Verification request equivalents | User-facing notification wording. | Accept/decline branch unchanged. |
| `backend/src/sitewise/repositories/agent_assignment_repository.py` | `Inspection evidence is protected...` | `Verification evidence is protected...` | User-facing conflict message. | Conflict rule unchanged. |
| `backend/src/sitewise/services/property_verification_service.py` | `Submit a completed Agent inspection checklist.` | `Submit a completed Agent verification checklist.` | User-facing blocker message. | Blocker logic unchanged. |

## Intentionally preserved wording and identifiers

- Physical-inspection wording remains where it describes the specific on-site visit or physical checks, including:
  - `Physical inspection checklist`
  - `Physical property inspection`
  - `Saved physical inspection checks`
  - `Inspect the physical facts`
  - `This requests an inspection`
  - `on-site inspection`
- Internal identifiers remain unchanged:
  - `ProviderAgentInspectionPanel`, `_InspectionState`, `_InspectionOverview`, `_InspectionStatusCard`
  - `ProviderWorkspaceService.saveInspection()`, `submitInspection()`, `inspection()`, `inspectionCommand()`
  - `inspectionDetail`, `InspectionLifecycle`, `InspectionStatusPill`, `InspectionTone`, `InspectionSummaryCard`, `InspectionSheetResult`, `InspectionConfirmSheet`, `InspectionTimeline`, `InspectionEmptyState`
  - JSON/API fields such as `inspection`, `inspection_notes`, `inspection_checks`, `inspectionUpdatedAt`, `agentInspectionLabel`
  - Backend blocker string matching on `'inspection checks'`, because it reads the existing backend payload.
- No endpoint, database column, persisted status code, backend service method, authentication/authorization control or workflow state machine was renamed or changed.

## Verification results

- Targeted mobile static analysis on touched files: exit code 0. It reports 13 pre-existing style/deprecation infos; no terminology-related errors.
- Full mobile analyzer: 32 issues, all pre-existing/unrelated; no errors introduced by this terminology pass.
- Targeted web static analysis on touched files: no issues.
- Targeted shared-logic static analysis: no issues.
- `python -m py_compile` on the three touched backend files: passed.
- Shared regression tests `property_verification_numeric_wire_test.dart` + `confirmed_review_contract_test.dart`: 15/15 passed.
- Targeted mobile regression test `provider_verification_actions_test.dart`: currently fails on pre-existing action-visibility expectations (`Reject`/`Continue` buttons absent). The failure is unrelated to terminology; no test assertion refers to the changed strings.
- `git diff --check`: clean for all touched paths.

## Scenario verification

1. Agent accepts request: verification request wording applied.
2. Agent opens Property Verification screen: `Verification unavailable` and workflow labels applied.
3. Agent saves draft: `Verification draft saved.` applied.
4. Draft save failure: `The verification draft could not be saved.` applied.
5. Agent reviews findings: `Verification summary` and `Verification findings` applied.
6. Agent submits verification: `Submit verification?` and `Submit verification` applied.
7. Owner views progress: `Verification request`, `Verification in Progress` and `Verification submitted` applied.
8. Administrator reviews evidence: `Agent verification` and `Submitted Agent verification checklist` applied.
9. Administrator accesses tour: `360° Virtual Tour` applied.
10. Existing statuses, API fields and workflow logic remain functionally unchanged.
