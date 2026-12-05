# Evaluation: Retirement of `fyp.recommendation_result` Persistence

**Date:** 2026-12-04
**Branch:** `merge_jed_branch_2` @ `c71e53c9`
**Database:** `Final_Location_Analysis` @ `127.0.0.1:5432`
**Scope:** evaluation and proposal only. No table drop, no record deletion, no destructive migration.

---

## 1. Recommendation

**Replace the permanent store with a short-lived, latest-batch cache, then retire the table in a later, separately approved step.**

Retain-as-is is not justified: only the latest batch is ever read, history has no consumer, and two of the three stored batches are already unreachable. Full retirement in one step is also not justified today: two public endpoints and both clients address a generated batch by `result_id`, and that contract must be migrated first.

| Option | Verdict | Reason |
|---|---|---|
| A. Retain permanently | **Reject** | Unbounded growth with no reader of history |
| B. Retain, latest-batch only | **Accept as interim** | Zero contract change, removes dead batches |
| C. Short-lived cache | **Recommended target** | Bounds storage, preserves contract during transition |
| D. Immediate full retirement | **Reject for now** | Breaks `/me/generated` and `/{result_id}/explanation` |

---

## 2. Current dependency inventory

### Database

| Item | Value |
|---|---|
| Table | `fyp.recommendation_result` (13 columns, PK `result_id` uuid) |
| Rows | 60 |
| Distinct users / batches | 2 / 3 |
| Date range | 2026-11-17 → 2026-11-26 |
| Rows carrying SHAP | 60 (all) |
| FK | `user_id → public.users.user_id ON DELETE CASCADE` |
| `property_id` | TEXT catalogue id (`EP-…`/`MD-…`), **not** a rental-property FK |
| Legacy plural table | `fyp.recommendation_results` does **not** exist |

### Backend

| Component | Role |
|---|---|
| `db/models/recommendation_result.py` | ORM model |
| `repositories/generated_recommendation_store.py` — `DatabaseRecommendationStore` | `save_batch`, `attach_shap`, `get`, `latest`, `shap_of`, `clear` |
| `services/recommendation_generation_service.py` | Calls `save_batch` (L391), `latest` (L238, L555), `attach_shap` (L598) |
| `api/v1/personalised_recommendations.py` | `POST /generate`, `GET /me/generated`, `GET /{result_id}/explanation` |
| `api/v1/recommendations.py` | Legacy CRUD: `GET /`, `GET /me`, `GET /user/{id}`, `POST /`, `DELETE /{id}` |
| `repositories/recommendation_repository.py` | CRUD used only by the legacy endpoints |
| `services/recommendation_search_service.py` | `POST /search` — **does not persist anything** |

### Frontend

| Client | Endpoints used |
|---|---|
| Flutter mobile | `POST /search`, `POST /generate`, latest generated batch, explanation |
| Jaspr web | `POST /search`, `POST /generate`, latest generated batch, explanation |

Neither client calls the legacy CRUD endpoints (`GET /me`, `GET /user/{id}`,
`POST /`, `DELETE /{id}`).

---

## 3. Is historical recommendation data required?

| Consumer | Requires history? | Evidence |
|---|---|---|
| Assessment Stage 1–5 | **No** | No reference to `recommendation_result` in `assessment_service.py` or `report_service.py` |
| Report generation | **No** | Report reads assessment/verification tables only |
| Explanation | **No** | `explain()` reads one `result_id`, then recomputes/loads SHAP |
| Research evaluation | **No** | `project1_ai` ledger is independent |
| Recommendation ranking | **No** | `POST /search` recomputes from live preferences |

Only `latest(user_id)` and `get(result_id)` are used. No code path reads a batch
older than the user's most recent one.

---

## 4. `DatabaseRecommendationStore` replacement analysis

The store currently provides three capabilities:

1. **Reuse of an unchanged batch** (`latest` + `generation_inputs_hash`). Avoids recomputation when preferences, model artifact and inputs are unchanged.
2. **Durable addressing** (`result_id` → payload) for the explanation endpoint.
3. **SHAP attachment** (`attach_shap`) writing a second copy of an explanation that already exists in `fyp.ml_explanation_cache`.

Capability 3 is redundant: `ml_explanation_cache` is keyed by
(property, model name/version, artifact SHA-256, feature-vector digest,
background SHA-256), so the same explanation is already retrievable without the
result row. `attach_shap` duplicates it into `recommendation_result.shap`.

Capability 2 is the only real coupling and can be preserved by keeping a
short-lived cache entry with the same `result_id` shape.

Capability 1 is an optimisation, not a requirement: `POST /search` already
performs the same candidate listing and 64-feature inference on every request.

---

## 5. SHAP retrieval redesign

Current path:

```
result_id → recommendation_result.payload (property_id, model identity)
          → _resolve_shap(property_id, score, model, version)
          → ml_explanation_cache (identity-keyed)
          → attach_shap(result_id)   # duplicate write
```

Proposed path:

```
batch cache entry → property_id + model identity
                  → ml_explanation_cache (identity-keyed)
                  → no duplicate write
```

Score and model consistency are preserved because the cache key already binds
the artifact SHA-256 and feature vector; the existing guard that rejects a SHAP
payload whose `artifact_sha256` or `scores_agree` disagrees with the ranked row
remains in force.

---

## 6. Endpoint evaluation

| Endpoint | Verdict | Notes |
|---|---|---|
| `POST /search` | Keep | Already stateless |
| `POST /generate` | Keep | Becomes cache-backed; response contract unchanged |
| `GET /me/generated` | Keep | Served from the cache; returns `available: false` after expiry |
| `GET /{result_id}/explanation` | Keep | Resolves through the cache; recomputes if expired |
| `GET /` (admin list) | **Retire candidate** | No client; admin overview of a cache is meaningless |
| `GET /me` | **Retire candidate** | Superseded by `/me/generated` |
| `GET /user/{id}` | **Retire candidate** | No client |
| `POST /` | **Retire candidate** | Lets a client inject an arbitrary scored row |
| `DELETE /{id}` | **Retire candidate** | No client; cache expiry replaces it |

Removing the five legacy CRUD endpoints also removes `RecommendationService`
and `RecommendationRepository` from the request path.

---

## 7. Performance implications

| Scenario | Current | After cache replacement |
|---|---|---|
| Repeat generate, identical inputs | One DB read (`latest`) | One cache read; same cost |
| Generate after preferences change | Candidate query + inference | Unchanged |
| Generate after cache expiry | n/a (never expires) | Candidate query + inference |
| Explanation | Row read + SHAP cache read | Cache read + SHAP cache read |

No benchmark was executed for this evaluation. The inference cost is already
paid on every `POST /search`, so removing persistence does not introduce a new
class of load; it removes a reuse path that only triggers on an exact
`generation_inputs_hash` match.

Storage: 60 rows today is negligible. The concern is unbounded growth under
repeated generation, which the cache TTL resolves.

---

## 8. Proposed implementation (staged, each stage separately approved)

**Stage 1 — latest-batch retention (no contract change).**
On `save_batch`, delete the user's superseded batches in the same transaction.
Retains reuse and explanation addressing. Removes 2 dead batches today.

**Stage 2 — TTL cache.**
Add `expires_at` (or reuse `created_at` with a 24-hour window); reads ignore
expired batches; generation regenerates on expiry. Rename the table only if
approved; no new permanent table is required.

**Stage 3 — stateless explanation.**
Serve explanations from `ml_explanation_cache` using property + model identity;
stop writing `recommendation_result.shap`.

**Stage 4 — retire the table (separate approval).**
Drop the five legacy CRUD endpoints and the repository, verify no runtime
dependency remains, then drop `fyp.recommendation_result` with a tested
rollback. Do not use `DROP TABLE CASCADE`.

---

## 9. Regression plan

| Area | Test |
|---|---|
| Ranking parity | Same inputs produce identical order and scores before/after |
| Explanation parity | Same SHAP payload and status for the same property/artifact |
| Persistence boundary | Generate → restart → `/me/generated` returns the cached batch |
| Expiry | After TTL, `/me/generated` returns `available: false`; regenerate succeeds |
| Ownership | A foreign `result_id` is indistinguishable from a missing one |
| Comparison / property detail | Unaffected (no dependency) |
| Assessment Stage 1–5 | Unaffected (verified: no reference) |

---

## 10. Risks

1. **Expiry changes user-visible behaviour.** A user returning after the TTL sees `available: false` until they regenerate. Acceptable only if the client handles it; both clients already render that state.
2. **Explanation addressing.** If `result_id` is removed before the stateless path exists, the endpoint breaks. Stage 3 must precede Stage 4.
3. **Model drift.** Cached batches pin an artifact SHA-256; after a model change, `_has_expanded_score` already rejects stale batches, so expiry is consistent with existing behaviour.
4. **Unverified performance.** No benchmark was run; the claim that cost is unchanged rests on the `POST /search` code path, not measurement.

## 11. Status

| Item | Status |
|---|---|
| Dependency inventory | **COMPLETE** |
| Historical-requirement analysis | **COMPLETE** — no consumer |
| Store replacement analysis | **COMPLETE** |
| SHAP redesign | **PROPOSED** |
| Endpoint retirement list | **PROPOSED** |
| Performance | **QUALITATIVE — no benchmark** |
| Implementation | **NOT STARTED — awaiting owner decision** |

No database change and no code change were made for this evaluation.
