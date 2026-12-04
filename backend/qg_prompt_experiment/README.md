# SiteWise — ten-variant QG screening experiment

This is a standalone research harness, not a replacement for SiteWise's QG service, production validation or cloud authorization system. It sends only a synthetic counterpart of the business declaration, with fictional location and no real owner, customer, property, assessment identifiers, credentials or records. The six objective definitions are copied from the supplied BCB registry. O03 is deliberately held. O06 proposes a classifier link but cannot claim coverage until the runtime linkage is verified. The actual BCB export was marked Explanation-only, so do not replace this synthetic fixture with that packet. An exact real-BCB experiment must be run through the existing governed QG execution path with applicable authorization.

## Run on Windows (Python 3.10+)

Extract the ZIP and open PowerShell in the extracted `qg_prompt_experiment` folder. No third-party Python dependencies are required.

1. `python .\run_experiment.py --variant P01`
2. Review the manifest and `results/P01/request.json`. Check the provider's price, quota, model support and account authorization. Copy the manifest SHA-256 printed on screen.
3. Only after approval: `python .\run_experiment.py --variant P01 --execute --confirm "PASTE_MANIFEST_SHA256"`
4. Enter the authorized API key at the hidden local prompt. If TOKENHARBOR_API_KEY is already set in your local environment, the script uses it instead. Never share it. The script does not read `.env` or write the API key.
5. Inspect `results/P01/questions.json` and `evaluation.json`. If the provider and response contract work, prepare the remaining nine with `python .\run_experiment.py --variant P02,P03,P04,P05,P06,P07,P08,P09,P10`. Review and approve the newly printed manifest, then add `--execute --confirm "NEW_HASH"` to the same command. Do not use ALL after P01 has been attempted in the same output directory.
6. `python .\run_experiment.py --summarize` regenerates comparison.csv (including blank human-review columns). Fill those columns in a separate copy so you do not overwrite your review.

Default is one request per variant, sequential, 8,000 maximum output tokens each, 120-second network timeout, temperature 0.2, no retries. Ten calls have at most 80,000 output tokens, not a guaranteed monetary ceiling. `--max-tokens` changes the manifest. For repeated trials use a new `--out` directory and new approval. No automatic retry of a failed or uncertain attempt. A model identity mismatch, non-stop finish reason, or invalid JSON stops the run. An HTTP success is not an accepted questionnaire.

## Assessment rubric (100 points)

Use a blind review when practical, excluding variant names; prefer two independent reviewers. Compare the same generated instrument, not selected best questions from each variant. No candidate with a critical grounding, held-objective, identity, response-code, or measurement defect should win even with a high score.

- Construct alignment: 25 — O01/O02/O04/O05 correctly measured, O03 explicitly held, O06 classifier/link proposal appropriate with unverified status.
- BCB grounding: 20 — uses planned categories and service/features; no invented offering; Walking remains travel mode.
- Respondent-facing wording: 15 — natural, concise, neutral, single construct, no redundant scenario text.
- Response option and measurement quality: 15 — coherent formats, code partition, scale direction, exclusive states, denominators and interpretation.
- Semantic distinctness: 15 — no redundant constructs across objectives.
- Decision usefulness: 10 — answers relate to meaningful business decisions without claiming real demand.

Mechanical checks detect only some structural defects. Human review is required for semantic duplicates, neutrality, suitability, completeness, and measurement validity. Current production QG validator is not invoked. P01 is a common-rules reference, not a byte-identical reproduction of the current deployed QG prompt. For a formal FYP comparison, include the deployed prompt as a separate baseline, then repeat shortlisted variants on multiple scenarios (including one with a complete exact offer) and multiple runs. One output per variant is screening, not statistical evidence of superiority. Do not adopt or publish without the existing review/validation workflow.
