# Candidate identifier contract — frontend correction report

**From:** Agent A (Stage 4 frontend)
**To:** Agent B (backend / authoritative lifecycle)
**Commit:** `fix: adaptive design ui v3` follow-up
**Date:** 2026-12-09

## Summary

Four frontend defects were corrected in the Stage 4 routing surfaces. **No
backend change is requested and none is needed** — the backend was already
correct in every case below. This note records the verified contract so the two
surfaces cannot drift again.

## Verified backend contract (unchanged)

### 1. The lifecycle routes address the row UUID, never the logical label

`GET …/candidates` returns two identifiers per row:

| Field | Column | Type | Addressable |
|---|---|---|---|
| `id` | `project1.routing_design_candidates.id` | `uuid` (PK) | **yes** |
| `candidate_id` | `project1.routing_design_candidates.candidate_id` | `text` | no |

Every lifecycle route declares `candidate_id: UUID` and resolves it with:

```sql
SELECT * FROM project1.routing_design_candidates WHERE id = CAST(:id AS uuid)
```

(`project1_routing_design.py::_candidate`, line 179). A logical label therefore
fails the cast before any handler runs. This is correct and was left untouched —
the frontend was sending the wrong field.

Routes affected, all confirmed by signature: `review`, `adopt`, `reject`,
`withdraw`, `supersede`, `stale`, `confirm-independent`.

### 2. Design cards publish the row UUID under a misleading key

`project1/adaptive_design_cards.py` emits:

```python
'candidate_id': str(row['id'])
```

So `provenance['candidate_id']` **is the row UUID**. The frontend now treats it
as such and documents the key. This is the reason a set built from design cards
matched nothing when compared against the logical label.

### 3. Stale revisions are refused, not silently served

`execution_contract_readiness()` → `_pool(...)` raises
`RD_CURRENT_REVISION_REQUIRED` when `binding['revision'] != expected_revision`,
and both the contract and policy routes set `Cache-Control: no-store`. The
frontend's stale-verdict defect was therefore purely client-side (it kept the
previous payload after a failed read); the server was already refusing.

## Frontend corrections

| ID | Defect | Correction |
|---|---|---|
| FIX-01 | Review queue dispatched `candidate_id` before `id`, so every lifecycle call sent a non-UUID label | One helper, `stage4CandidateRowId()`, is now the only way a lifecycle identifier is obtained. No fallback to the label; a row without `id` offers no control. |
| FIX-02 | `stage4RoutingCandidateAction` tested the logical label against a set of row UUIDs, so a confirmed independent question was offered confirmation for ever | Membership is tested with the same helper. Verified after readback and on a fresh bind. |
| FIX-03 | Section summaries ignored routing and contract state (`confirmed pool read`, `waiting: adaptive design review`) | Both summaries are now pure functions over `assemble()` readiness and `ready_set_policy_adopted`, and report a failed read as unknown. |
| FIX-04 | A failed contract read left the previous `ready_set_policy_adopted: true` in state | The notifier drops the four verdict payloads (`pool`, `consent`, `policy`, `contract`) when their read fails. Candidates and designs are kept — they are historical records. |

## What Agent B may want to confirm

1. **`candidate_id` is never a UUID by design.** The frontend now assumes this.
   If any writer ever stores a UUID in that column, the two identifiers become
   indistinguishable and the distinction stops being enforceable. Worth an
   assertion at write time.
2. **`confirm_independent` deliberately leaves the candidate at `UNDER_REVIEW`.**
   That is why the review queue needs the design-card signal at all. If the
   candidate status were moved to a terminal state on confirmation, the
   frontend could drop the cross-payload lookup entirely. Not requested — noted
   as the simpler contract if it is ever revisited.
3. **`provenance['candidate_id']` naming.** It holds the row UUID. Renaming it
   to `candidate_row_id` would remove the trap; the frontend tolerates either
   name today only because the value is what matters.

## Test evidence

Realistic payloads now carry **both** a non-UUID logical `candidate_id` and a
valid row `id`, in every fixture that exercises a lifecycle action:

- `test/stage4_adaptive_routing_panel_test.dart` — all three actions clicked
  through the rendered panel; asserts the dispatched identifier is the UUID and
  that no label reaches the port.
- `test/stage4_adaptive_routing_notifier_test.dart` — identifier contract,
  readback behaviour, and contract-read health.
- `test/stage4_section_state_test.dart` — every section-summary branch.

Authenticated HTTP verification against port 8090 remains **pending**: no
authenticated session is available and no dev login or bypass was added.
