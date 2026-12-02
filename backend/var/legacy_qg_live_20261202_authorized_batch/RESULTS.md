# Actual Legacy QG LIVE results

Run: 85cefeb7-8135-5478-bedc-271e592f6847

One call. Requested maximum 15. Returned 5 candidate records: 4 DRAFT, 1 ABSTAIN_NEEDS_REVIEW. Validated 0; rejected 5; persisted question rows 0. Run and full rejection receipt persisted.

HTTP 200; finish_reason stop; exact model identity verified. 18,264 input tokens + 2,684 output tokens = 20,948. Provider duration 77.424 seconds; service duration 78.798 seconds. Actual cost unavailable.

## O01 — DRAFT

Thinking about the confirmed concept â€” a small takeaway-first counter in Selangor serving brewed filter coffee (12 oz) and warm light meals such as a chicken puff, aimed at office workers and visitors â€” how interested would you be in this concept?

Purpose supplied by model: EXPLORATION
Validation: REJECTED — PROHIBITED_DEMAND_CLAIM

- `VI` — Very interested
- `SI` — Somewhat interested
- `N` — Neither interested nor uninterested
- `SU` — Somewhat uninterested
- `NU` — Not at all interested

Interpretation: Stated interest in the confirmed business concept as described, not purchase intent or demand.
Justification: EXPLORATION: O01 measures stated interest in the confirmed concept. Stimulus uses only confirmed elements (filter coffee 12 oz, chicken puff, takeaway, Selangor, office workers/visitors). Service-model conflict (dine-in declared vs takeaway offered) is avoided by describing the takeaway-first counter from the entrepreneur note rather than asserting a single resolved model. Ordered scale, no price or charges asserted.
Missing facts: []
Assumptions: ['Respondents can evaluate a described concept without a physical stimulus.', 'Takeaway-first framing is acceptable despite declared dine-in model.']
BCB citations: ['bcb:M2V2-13@21ef2541606776a157ca5209c4d33f4ce02cff8b88008d446b9367553ec55156', 'bcb:M2V2-15@8538b47df1ee5f770222487410938f92875e11299873f90e69c971ca13d23c30', 'bcb:M2V2-01@fe6c6a137d0aca9e5a39671aae65f30653bad81df9ed66aa9b995b920394fb10', 'bcb:M2V2-04@c03dfd983f0a1d1c4ff2a9697ef6bc3072ce02a23dadad20188f8fbda6c59227', '12']

## O02 — DRAFT

Among the confirmed products â€” a 12 oz filter coffee and a chicken puff â€” which would you most prefer to order on a short break?

Purpose supplied by model: EXPLORATION
Validation: REJECTED — PROHIBITED_DEMAND_CLAIM

- `COFFEE` — 12 oz filter coffee
- `CHICKEN_PUFF` — Chicken puff

Interpretation: Stated preference among the two confirmed products, not purchase or demand.
Justification: EXPLORATION: O02 measures stated preference among the specified confirmed products only. Options are limited to the two confirmed items; no invented products or prices. Single choice avoids ranking.
Missing facts: []
Assumptions: ['Respondents treat the two items as comparable single choices.']
BCB citations: ['bcb:M2V2-13@21ef2541606776a157ca5209c4d33f4ce02cff8b88008d446b9367553ec55156', '12']

## O04 — ABSTAIN_NEEDS_REVIEW

(No question: abstention)

Purpose supplied by model: EXPLORATION
Validation: REJECTED — QG_ABSTENTION_CODE_UNRECOGNISED


Interpretation: 
Justification: EXPLORATION: O04 asks preference among allowed service modes, but the confirmed record conflicts: declared primary service model is dine-in while the only offered format is takeaway (SERVICE_MODEL_NOT_OFFERED). A respondent cannot be shown a single resolved set of allowed service modes, so no valid fixed-option item can be drafted until the owner reconfirms the service format.
Missing facts: ['SERVICE_FORMAT']
Assumptions: []
BCB citations: ['bcb:M2V2-02@f08e60252726c71cf9e3d349ea952b78726f7863114e41b559e497fd4d778aec', 'bcb:M2V2-15@8538b47df1ee5f770222487410938f92875e11299873f90e69c971ca13d23c30']

## O05 — DRAFT

The concept emphasises convenience for office workers on short breaks. How important is a quick, easy takeaway collection experience to you?

Purpose supplied by model: EXPLORATION
Validation: REJECTED — PROHIBITED_DEMAND_CLAIM

- `EI` — Extremely important
- `VI` — Very important
- `MI` — Moderately important
- `SLI` — Slightly important
- `NI` — Not at all important

Interpretation: Stated importance of a convenient takeaway experience, not a demand or price measure.
Justification: EXPLORATION: O05 measures preference for an experience feature (convenience) that is a confirmed planned emphasis. Ordered importance scale; no invented features beyond the confirmed convenience emphasis.
Missing facts: []
Assumptions: ['Convenience maps to a quick takeaway collection experience.']
BCB citations: ['bcb:M2V2-06@93ecb0c05d4ae57d203c72125a719b7fa4e587694fcfa253b8fa541c31f9da24', 'bcb:M2V2-04@c03dfd983f0a1d1c4ff2a9697ef6bc3072ce02a23dadad20188f8fbda6c59227']

## O06 — DRAFT

For office workers on short breaks, how interested would you be in a takeaway-first counter serving brewed filter coffee and warm light meals?

Purpose supplied by model: EXPLORATION
Validation: REJECTED — PROHIBITED_DEMAND_CLAIM

- `VI` — Very interested
- `SI` — Somewhat interested
- `N` — Neither interested nor uninterested
- `SU` — Somewhat uninterested
- `NU` — Not at all interested

Interpretation: Stated interest reported by the office-worker segment, not demand.
Justification: EXPLORATION: O06 measures interest reported by the verified segment (office workers). Population restricted to office workers per confirmed intended customer groups; stimulus uses confirmed takeaway format and products. Ordered interest scale.
Missing facts: []
Assumptions: ['Office-worker segment can be identified in the sample.']
BCB citations: ['bcb:M2V2-04@c03dfd983f0a1d1c4ff2a9697ef6bc3072ce02a23dadad20188f8fbda6c59227', 'bcb:M2V2-15@8538b47df1ee5f770222487410938f92875e11299873f90e69c971ca13d23c30', 'bcb:M2V2-13@21ef2541606776a157ca5209c4d33f4ce02cff8b88008d446b9367553ec55156']

## Limits of these results

The model labelled all candidates EXPLORATION, but the four draft stems concern existing planned offerings. The labels are model output, not accepted classification. The service-model contradiction remains unresolved. O06 intended customer groups do not establish a verified respondent segment. None of these rejected items is approved, selected, published or eligible for routing.

Stage 4 storage and selection services read successfully. The new run is retrievable, but there are no valid question rows to display. No browser/mobile testing was performed.