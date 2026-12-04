# Actual LIVE QG results — 2 December 2026

Campaign: 6ce9e417-8dc2-4faf-8c98-907c5d396364

Four authorized calls, four concurrent, four validated and persisted drafts; no retries, abstentions or automatic approvals.

{
  "requests_authorized": 4,
  "requests_dispatched": 4,
  "actual_concurrency_achieved": 4,
  "provider_successes": 4,
  "provider_failures": 0,
  "drafts_generated": 4,
  "abstentions": 0,
  "rejected_questions": 0,
  "validated_questions": 4,
  "persisted_questions": 4,
  "input_tokens": 15699,
  "output_tokens": 21786,
  "total_tokens": 37485,
  "actual_cost": null,
  "cost_currency": null,
  "fastest_request_seconds": 28.017,
  "slowest_request_seconds": 34.981,
  "average_request_seconds": 30.507,
  "median_request_seconds": 29.514,
  "end_to_end_seconds": 35.631,
  "time_to_first_persisted_question_seconds": 28.664,
  "validated_questions_per_minute": 6.736,
  "tokens_per_persisted_question": 9371.25
}

## O01 — VALIDATION

How interested would you be in a planned café concept in Selangor offering filter coffee (12 oz) and chicken puff, with a convenience emphasis and social-meeting occasion, aimed at office workers and visitors?

- `VI` — Very interested
- `SI` — Somewhat interested
- `NE` — Neither interested nor uninterested
- `SU` — Somewhat uninterested
- `NI` — Not at all interested

Validation: VALID; persisted ID: `d3cbde63-5e42-5d38-83a6-afbde0b3cc28`; database state: UNDER_REVIEW.
Duration: 28.71 seconds.

Measurement specification:
```json
{
  "contract_version": "P1-QG-FIXED-OPTION-1.0",
  "response_format": "ORDERED_SCALE",
  "construct": "Stated interest in a planned café concept in Selangor offering filter coffee (12 oz) and chicken puff, with convenience emphasis and social-meeting occasion, aimed at office workers and visitors.",
  "population": "Intended customer groups: office workers and visitors in Selangor, Malaysia.",
  "reference_period": "Not applicable; current stated interest at time of survey.",
  "options": [
    {
      "code": "VI",
      "label": "Very interested",
      "order": 0,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "SI",
      "label": "Somewhat interested",
      "order": 1,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "NE",
      "label": "Neither interested nor uninterested",
      "order": 2,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "SU",
      "label": "Somewhat uninterested",
      "order": 3,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "NI",
      "label": "Not at all interested",
      "order": 4,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    }
  ],
  "min_selections": 1,
  "max_selections": 1,
  "exclusive_codes": [],
  "interpretation": "Ordered 5-point stated-interest scale: VI=very interested; SI=somewhat interested; NE=neither interested nor uninterested; SU=somewhat uninterested; NI=not at all interested. Higher order indicates greater stated interest. Exactly one option is required. Measures stated interest in the described concept only; it is not service-format preference, purchase intent, demand, or observed behavior.",
  "limitations": "The declared primary service model DINE_IN conflicts with offered TAKEAWAY formats; this item avoids service-format wording and does not resolve that conflict. It cannot estimate format preference, demand, price sensitivity, product availability, package size or profitability. Office-worker/visitor membership is self-identified; sampling verification is later. No reference period applies to current stated interest.",
  "unit": ""
}
```

Denominator: Codes VI, SI, NE, SU and NI are in the denominator; no codes are excluded. Exactly one option is required, so each respondent contributes once.

## Exact provider evidence

Evidence directory: `C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\var\legacy_qg_individual\1ec3e873-265d-4c45-a4ed-1a121bfd66c5\6ce9e417-8dc2-4faf-8c98-907c5d396364`

Each numbered request directory contains request.json (exact prompts/input), provider_response.json (raw provider response), and execution evidence.

All generated questions remain drafts awaiting owner review. Passing automated validation is not scientific acceptance. O01 VALIDATION has a scale-direction inconsistency: the ordered options run from very interested to not interested while its interpretation says higher order means greater interest. Do not use that direction for scoring without a versioned correction.

## O01 — EXPLORATION

If a café in Selangor offered filter coffee (12 oz) and chicken puff, in which of the following situations, if any, could it be useful to you? Select all that apply.

- `SOCIAL_MEETINGS` — Social meetings with friends or family
- `WORKDAY_BREAK` — A quick break during the workday
- `MEETING_COLLEAGUES` — Meeting colleagues or other office workers
- `VISITOR_STOP` — A convenient stop while visiting Selangor
- `NONE` — None of these situations

Validation: VALID; persisted ID: `6b461b58-5999-5a29-a474-b857d02b140b`; database state: UNDER_REVIEW.
Duration: 34.981 seconds.

Measurement specification:
```json
{
  "contract_version": "P1-QG-FIXED-OPTION-1.0",
  "response_format": "MULTIPLE_CHOICE",
  "construct": "Perceived situational usefulness (occasion-based interest) in a hypothetical café concept offering filter coffee (12 oz) and chicken puff in Selangor.",
  "population": "Office workers and visitors in Selangor.",
  "reference_period": "",
  "options": [
    {
      "code": "SOCIAL_MEETINGS",
      "label": "Social meetings with friends or family",
      "order": 0,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "WORKDAY_BREAK",
      "label": "A quick break during the workday",
      "order": 1,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "MEETING_COLLEAGUES",
      "label": "Meeting colleagues or other office workers",
      "order": 2,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "VISITOR_STOP",
      "label": "A convenient stop while visiting Selangor",
      "order": 3,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "NONE",
      "label": "None of these situations",
      "order": 4,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    }
  ],
  "min_selections": 1,
  "max_selections": 4,
  "exclusive_codes": [
    "NONE"
  ],
  "interpretation": "Higher selection of occasion codes indicates broader perceived situational usefulness of the hypothetical café concept; NONE indicates no listed occasion. This is occasion-based interest, not purchase intent or demand. NONE is exclusive.",
  "limitations": "Service format is unresolved (DINE_IN vs TAKEAWAY); the item deliberately omits format. 'Visitors' is broad. The concept is hypothetical; no price, availability or demand is confirmed. The occasion list may not exhaust all uses.",
  "unit": "N/A; categorical item, not a numeric range."
}
```

Denominator: Codes SOCIAL_MEETINGS, WORKDAY_BREAK, MEETING_COLLEAGUES, VISITOR_STOP are in the denominator; code NONE is reported separately and excluded from occasion-usefulness shares.

## Exact provider evidence

Evidence directory: `C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\var\legacy_qg_individual\1ec3e873-265d-4c45-a4ed-1a121bfd66c5\6ce9e417-8dc2-4faf-8c98-907c5d396364`

Each numbered request directory contains request.json (exact prompts/input), provider_response.json (raw provider response), and execution evidence.

All generated questions remain drafts awaiting owner review. Passing automated validation is not scientific acceptance. O01 VALIDATION has a scale-direction inconsistency: the ordered options run from very interested to not interested while its interpretation says higher order means greater interest. Do not use that direction for scoring without a versioned correction.

## O06 — EXPLORATION

Which best describes your relationship to Selangor (the study area) at present? Select one.

- `OFFICE_WORKER` — An office worker in Selangor
- `VISITOR` — A visitor to Selangor
- `BOTH` — Both an office worker in Selangor and a visitor to Selangor
- `NEITHER` — Neither
- `PREFER_NOT_TO_SAY` — Prefer not to say

Validation: VALID; persisted ID: `d0951ff3-5716-5c76-ab8e-7f74250092e2`; database state: UNDER_REVIEW.
Duration: 30.318 seconds.

Measurement specification:
```json
{
  "contract_version": "P1-QG-FIXED-OPTION-1.0",
  "response_format": "SINGLE_CHOICE",
  "construct": "Self-reported relationship to the Selangor study area for segment-identification support only: office worker, visitor, both, neither, or prefer not to say. This is not an interest measure or verified membership measure.",
  "population": "Respondents answering the paired interest item in the same session; self-reported relationship only, with no external verification of office-worker or visitor status.",
  "reference_period": "Current status at the time of survey; no recall window.",
  "options": [
    {
      "code": "OFFICE_WORKER",
      "label": "An office worker in Selangor",
      "order": 0,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "VISITOR",
      "label": "A visitor to Selangor",
      "order": 1,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "BOTH",
      "label": "Both an office worker in Selangor and a visitor to Selangor",
      "order": 2,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "NEITHER",
      "label": "Neither",
      "order": 3,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "PREFER_NOT_TO_SAY",
      "label": "Prefer not to say",
      "order": 4,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    }
  ],
  "min_selections": 1,
  "max_selections": 1,
  "exclusive_codes": [],
  "interpretation": "Responses classify self-reported relationship only. In the single-choice format, OFFICE_WORKER, VISITOR, BOTH and NEITHER are substantive response categories; PREFER_NOT_TO_SAY is non-substantive and excluded from the denominator. The item is a support item, not an interest measure, and must be linked within the same session to an independently answered interest item. It cannot by itself establish segment interest or verify external membership.",
  "limitations": "Self-report only; no verification of office employment or visitor status. The labels 'office worker', 'visitor' and 'both' may be interpreted differently by respondents. Same-session linkage to a separately answered interest item is required before any segment interpretation. PREFER_NOT_TO_SAY is excluded from the denominator. No inference about demand, profit or missing numerical thresholds is supported.",
  "unit": ""
}
```

Denominator: Codes OFFICE_WORKER, VISITOR, BOTH and NEITHER are in the denominator; code PREFER_NOT_TO_SAY is excluded and reported separately.

## Exact provider evidence

Evidence directory: `C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\var\legacy_qg_individual\1ec3e873-265d-4c45-a4ed-1a121bfd66c5\6ce9e417-8dc2-4faf-8c98-907c5d396364`

Each numbered request directory contains request.json (exact prompts/input), provider_response.json (raw provider response), and execution evidence.

All generated questions remain drafts awaiting owner review. Passing automated validation is not scientific acceptance. O01 VALIDATION has a scale-direction inconsistency: the ordered options run from very interested to not interested while its interpretation says higher order means greater interest. Do not use that direction for scoring without a versioned correction.

## O04 — EXPLORATION

For a hypothetical café concept, if both dine-in and takeaway service were available, which service mode would you prefer for a social meeting? Please select one option.

- `DINE_IN` — Dine-in
- `TAKEAWAY` — Takeaway
- `NO_PREFERENCE` — No preference between dine-in and takeaway
- `NEITHER` — Neither

Validation: VALID; persisted ID: `d50d26af-8d48-57f4-82ea-d5d6c2e6b9b9`; database state: UNDER_REVIEW.
Duration: 28.017 seconds.

Measurement specification:
```json
{
  "contract_version": "P1-QG-FIXED-OPTION-1.0",
  "response_format": "SINGLE_CHOICE",
  "construct": "Stated preference among explicitly hypothetical service modes for a café concept, including no-preference and neither responses; not satisfaction, demand, or confirmed offering.",
  "population": "Intended customer groups office workers and visitors as stated; respondent-group membership is not verified here and requires later sampling verification.",
  "reference_period": "Not applicable; no time window required for stated preference.",
  "options": [
    {
      "code": "DINE_IN",
      "label": "Dine-in",
      "order": 0,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "TAKEAWAY",
      "label": "Takeaway",
      "order": 1,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "NO_PREFERENCE",
      "label": "No preference between dine-in and takeaway",
      "order": 2,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    },
    {
      "code": "NEITHER",
      "label": "Neither",
      "order": 3,
      "lower": null,
      "upper": null,
      "lower_inclusive": true,
      "upper_inclusive": true
    }
  ],
  "min_selections": 1,
  "max_selections": 1,
  "exclusive_codes": [],
  "interpretation": "DINE_IN indicates stated preference for dine-in under hypothetical availability; TAKEAWAY indicates stated preference for takeaway; NO_PREFERENCE indicates indifference between the two; NEITHER indicates no preference for either mode. Results describe stated preference only and must not be treated as demand, revenue, actual behavior, or evidence that a service format is confirmed.",
  "limitations": "The source conflict between planned primarily dine-in and offered takeaway remains unresolved; hypothetical wording prevents asserting an offering. The item does not measure satisfaction, price sensitivity, demand, or actual behavior. Options are limited to dine-in, takeaway, no preference and neither; other service modes are not measured. Respondent-group membership is not verified. No price, product, package size, location or reference period is specified.",
  "unit": ""
}
```

Denominator: Codes DINE_IN, TAKEAWAY, NO_PREFERENCE and NEITHER are in the denominator; no response codes excluded. Single selection is required.

## Exact provider evidence

Evidence directory: `C:\Users\HP\OneDrive\Desktop\sport-marketplace\FYP\backend\var\legacy_qg_individual\1ec3e873-265d-4c45-a4ed-1a121bfd66c5\6ce9e417-8dc2-4faf-8c98-907c5d396364`

Each numbered request directory contains request.json (exact prompts/input), provider_response.json (raw provider response), and execution evidence.

All generated questions remain drafts awaiting owner review. Passing automated validation is not scientific acceptance. O01 VALIDATION has a scale-direction inconsistency: the ordered options run from very interested to not interested while its interpretation says higher order means greater interest. Do not use that direction for scoring without a versioned correction.
