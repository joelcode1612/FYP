# Explanation Engine V2 recovery — exact differences and proposed restoration scope

Date: 2026-12-08 GMT+8.
Status: **INVESTIGATION COMPLETE — AWAITING OWNER APPROVAL**. No cloud call was made, no explanation was regenerated, no historical row was changed, and no production source was modified in this pass. The only file edited was `CORE_FEATURE_CHECKPOINT_REGISTER.md` to add the E2E checkpoint count.

## 1. Approved execution recovered

| Item | Approved value | Verified from |
| --- | --- | --- |
| Prompt identifier | `EE01-ENTREPRENEUR-REPORT-2` | `EXECUTION_RESULTS.json`, `EXECUTION_MANIFEST.json`, archived `DRY_RUN/*.messages.json`, DB `project1_ai.explanation_results` |
| Prompt SHA-256 | `3495c7701e6b24f1aa55656861396fcb974f4f19efb38d0c803dface462fb1ec` | archived provider messages; recomputed from current source |
| Prompt length | `6,528` characters | archived system message and current `system_prompt()` output |
| Model | `deepseek-v4.1-flash-1017` | 13 archived provider responses; DB readback |
| Execution manifest SHA-256 | `87f424cca1dee0a003d0b082935efd6421dc598b0d8e3f9aac9058b6394d4942` | `EXECUTION_MANIFEST.json`; recomputed from its manifest body |
| Validated explanations | 10 archived results, all `AI_VALIDATED / valid / origin=LLM / admitted=false` | `EXECUTION_RESULTS.json`; all 10 result IDs still present in DB |
| Provider calls | 13 (10 final + 3 archived failed attempts) | 13 unique provider response IDs in `explanations_entrepreneur_v2/` |
| Tokens | `69,322` | sum of `usage.total_tokens` across the 13 provider responses |

The exact previously executed system prompt is byte-for-byte identical to the archived provider message:

```text
archived_len 6528
current_len  6528
identical    True
archived_sha 3495c7701e6b24f1aa55656861396fcb974f4f19efb38d0c803dface462fb1ec
current_sha  3495c7701e6b24f1aa55656861396fcb974f4f19efb38d0c803dface462fb1ec
```

The V2 implementation is not present in Git `HEAD`; it exists only in the uncommitted working tree (`explanation_prompt.py`, `explanation_technical.py`, `explanation_context.py`, `ee01_explanation_service.py`, read service, frontend) plus the untracked operator tool `backend/tools/md03156_explanations.py`. Therefore there is no earlier commit to restore by rollback.

## 2. Exact differences: recovered V2 vs current implementation

| Area | Finding |
| --- | --- |
| Prompt text | **No difference.** `_entrepreneur_v2_prompt()` emits the archived 6,528-character prompt and the recomputed SHA is `3495c770…`. |
| Prompt identity | **No difference.** `system_prompt()` routes `ENTREPRENEUR_PROMPT_VERSION_V2` to `_entrepreneur_v2_prompt()`. No identifier was merely renamed. |
| Evidence contract | **No difference.** `build_request()` V2 branch requires `entrepreneur.response_accounting`, injects `measurement_semantics` and `who_answered`, and preserves the V2 sections contract. |
| Response accounting | **No difference.** `response_accounting.py` is unchanged from `HEAD`; `entrepreneur_baseline()` includes excluded answers, multi-select semantics and sub-majority lead wording. |
| Validator | **Compatible.** V2 validator branch and the `EXPLANATION_ENTREPRENEUR_COUNT_MISMATCH` correction are present. Focused regression: **4 passed**. The validator was not weakened. |
| Persistence/readback | **Preserved.** All ten archived result IDs are still in `project1_ai.explanation_results`. A later lawful retry also exists; it was not deleted. |
| Report presentation | **Preserved.** `persisted_entrepreneur_view()` and `EntrepreneurNarrative.supportedPromptVersions` accept V1 and V2. The approved report-presentation corrections remain intact. |
| **Production activation** | **Actual divergence.** `api/v1/ee01_explanation.py::get_explanation_service()` still builds `Ee01ExplanationService` with only `build_ee01_service(...)` and `store=...`. It injects no `dispatch`, no `execution_authorized=True`, no `authorized_prompt_version=V2`, no V2 prompt binding, no context/accounting. The production route is therefore still deterministic-only. |
| **Current report explanations** | **Different contract, not a V2 edit.** `tools/execute_current_report_explanations.py` wrote three `EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2` audit explanations into assessment `5d961aa4-…`. They are technical QA outputs, not V2 reader narratives. Different snapshots are involved; they did not overwrite the ten V2 rows on `58c02b83-…`. |

Conclusion: the approved prompt was **not accidentally modified**. The accidental/incomplete part is **activation**: the approved V2 cloud composition survives only in the operator tool, while the application production seam was never wired to it. A later technical-audit prompt was separately used for the current report and must not be presented as V2.

## 3. `EXPLANATION-V7-CAND` identity

- Exact string `EXPLANATION-V7-CAND` was not found in the repository or persisted prompt versions.
- The closest real identity is the dynamic registry contract `v7-explanation-registry/1/<sha>` defined in `dynamic_question_registry.py`. It appears in **both** the approved V2 results and the later technical-audit results.
- Therefore it is a **registry identifier**, not a historical prompt version and not a separate activated replacement prompt.
- The actual prompt versions are:
  - approved reader-facing: `EE01-ENTREPRENEUR-REPORT-2` / `3495c770…`;
  - later technical audit: `EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2`;
  - historical context audit: `EE01-CONTEXT-AWARE-1-CAND`;
  - earlier reader-facing V1: `EE01-ENTREPRENEUR-REPORT-1`.

## 4. Proposed restoration scope — requires approval before execution

1. **Do not change** the V2 prompt text, SHA, manifest, the ten validated explanations, the later retry result, historical prompt hashes, AR/EGD-CS components, or approved report-presentation corrections.
2. **Reuse the original composition**, not a new engine:
   - `ExplanationPromptBinding(..., prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2)`
   - `prepare_dispatch(...)`
   - configured `TokenHarbor` / `deepseek-v4.1-flash-1017`
   - `Ee01ExplanationService` with `execution_authorized=True`, `authorized_prompt_version=V2`, `technical_interpretation=True`, `explanation_context`, `entrepreneur_concept`, `entrepreneur_accounting`
   - existing `validate_authoritative()` and `PostgresExplanationStore`
3. **Add only the missing production seam** in the existing application service factory/route so the adopted V2 path is reachable through the running SiteWise application. No parallel Explanation Engine.
4. **Keep controls intact**: synthetic-source guard, disclosure/authorization ledger, deterministic statistics and validator, `authority=CANDIDATE_UNVERIFIED`, `admitted=false` until governed report admission is separately authorized.
5. **Keep the technical prompt as an audit path only**; do not use it as the final reader-facing production explanation.
6. After approval, execute one final E2E on the current assessment identity and record prompt version/SHA, provider/model, authorization, snapshot binding, raw response, token usage, validation, persistence and report presentation.
7. No cloud quota will be consumed and no production source will be edited before the owner approves this scope.

## 5. E2E checkpoint count now recorded

`CORE_FEATURE_CHECKPOINT_REGISTER.md` now records:

- **3 E2E-blocking checkpoints remain**: production V2 cloud EE adoption; governed report admission/presentation for that result; final single-identity E2E plus regression/owner sign-off.
- **4 additional documented/deferred items**: CP-F06 advanced P01–P04 verification (`PARTIALLY_VERIFIED / DEFERRED_BY_OWNER`), host Flutter widget tests blocked by missing VS 2022 MSVC, comprehensive RLS/security acceptance deferred, production customer-demand fielding outside this submission scope.
- **Total open/deferred items: 7.**
