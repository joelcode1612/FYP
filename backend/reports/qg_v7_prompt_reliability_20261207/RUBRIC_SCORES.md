# QG V7 — questionnaire quality rubric scores (A/B/C)

Each dimension is scored 0–5 and weighted by the owner-specified percentage. A provider failure has no question to score. A production validator rejection is a hard reject: the final score is 0 even when the prose appears strong.

| Dimension | Weight |
|---|---:|
| Objective alignment | 20% |
| Construct correctness | 15% |
| Clarity / readability | 15% |
| Option quality | 15% |
| Grounding | 10% |
| Neutrality | 10% |
| Non-redundancy | 5% |
| Denominator consistency | 5% |
| Validation / exploration alignment | 5% |

| Case | Version | Objective alignment | Construct correctness | Clarity / readability | Option quality | Grounding | Neutrality | Non-redundancy | Denominator consistency | Validation / exploration alignment | Weighted score | Hard reject reason |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| low_yield/O02_VALIDATION | A_original | 5 | 4 | 4 | 3 | 5 | 5 | 3 | 4 | 5 | 85.0 | — |
| low_yield/O02_VALIDATION | B_reliability | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN |
| low_yield/O02_VALIDATION | C_p05_quality | 5 | 5 | 4 | 5 | 5 | 5 | 4 | 5 | 5 | 96.0 | — |
| low_yield/O02_EXPLORATION | B_reliability | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | PROVIDER_INCOMPLETE_RESPONSE |
| low_yield/O02_EXPLORATION | C_p05_quality | 5 | 5 | 4 | 5 | 5 | 5 | 4 | 5 | 5 | 96.0 | — |
| low_yield/O02_EXPLORATION | A_original | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | PROVIDER_INCOMPLETE_RESPONSE |
| low_yield/O05_VALIDATION | C_p05_quality | 5 | 4 | 5 | 5 | 5 | 5 | 4 | 5 | 5 | 96.0 | — |
| low_yield/O05_VALIDATION | A_original | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | PROVIDER_INCOMPLETE_RESPONSE |
| low_yield/O05_VALIDATION | B_reliability | 5 | 4 | 4 | 3 | 5 | 5 | 4 | 5 | 5 | 87.0 | — |
| second_config/O01_VALIDATION | C_p05_quality | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | QG_CITED_FACT_NOT_CONFIRMED |
| second_config/O01_VALIDATION | B_reliability | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | QG_CITED_FACT_NOT_CONFIRMED |
| second_config/O01_VALIDATION | A_original | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 | QG_CITED_FACT_NOT_CONFIRMED |

## Aggregate

| Version | Cases | Mean score | Mean on non-rejected cases |
|---|---:|---:|---:|
| A_original | 4 | 21.25 | 85.0 |
| B_reliability | 4 | 21.75 | 87.0 |
| C_p05_quality | 4 | 72.0 | 96.0 |
