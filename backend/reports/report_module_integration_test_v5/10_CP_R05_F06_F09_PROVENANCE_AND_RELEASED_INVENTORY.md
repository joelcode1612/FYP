# CP-R05 — F06 provenance separation and F09 released inventory

Session: `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
Baseline: `test_V5` = `0457b93522a49a751cca45e8b3c669b60a5c968f` (branch `merge_jed_branch_2`)
Scope: research-design records vs published respondent evidence; permanent vs
approved-additional objectives; confirmed vs released questions; Stage-4
revision immutability. No new table, no new column, no migration.

---

## 1. The defect F06 names

Section 06 ("Additional questions") decided "is this an admitted objective?" with
a literal string test:

```python
counts['objectives_admitted'] = sum(
    1 for o in objectives if o.get('objective_id')
    and not str(o.get('objective_id')).startswith('proposal:'))
```

That one expression collapsed four different authorities into one number:

* a **permanent** objective (`O01`, legacy `O1`) — present for every assessment;
* an **approved additional** objective (`AO01`..`AO07`);
* an **unadmitted proposal reference** (`proposal:<uuid>`) — provenance for a
  future objective, not an objective at all;
* and, on the item side, a **research-design record** was reported with the same
  shape as a released question, distinguished only by an `admission_stage`
  string a reader had to interpret.

Nothing separated a question the owner had **designed** from a question a
respondent had actually been **asked**. The reporting inventory also did not
state that it derived from the published release: the released rows existed
(`released_report_rows()`), but their provenance was not carried beside them.

Two structural facts made the conflation invisible:

1. every one of Section B's items is a design record, so no live row ever
   exercised the released branch;
2. no test exercised the classification at all.

## 2. The correction — one classification, read from the record

**New module** `backend/src/sitewise/services/report_inventory_provenance.py`
(`sitewise-report-inventory-provenance/1`). Pure: it reads no database, so a test
pins it without a live store. Two orthogonal axes, because *which objective* and
*which question* are independent questions.

Objective provenance — `objective_provenance(objective_id)`:

| Value | Meaning |
|---|---|
| `PERMANENT_OBJECTIVE` | one of the six fixed objectives (`O01`..`O06`; legacy `O1`..`O6`) |
| `APPROVED_ADDITIONAL_OBJECTIVE` | an admitted additional objective (`AO01`..`AO07`) |
| `PROPOSAL_REFERENCE` | a `proposal:<uuid>` — a future objective's provenance, not an objective |
| `UNRESOLVED_OBJECTIVE` | cannot be resolved without inventing a mapping |

Question provenance — `question_provenance(question_id, released_ids, confirmed_ids)`:

| Value | Meaning |
|---|---|
| `RELEASED_QUESTION` | in the published release manifest — the only class a respondent may have been asked |
| `CONFIRMED_QUESTION` | confirmed into the current revision but not released — a design record |
| `RESEARCH_DESIGN_RECORD` | never confirmed — never respondent evidence |

`may_carry_respondent_evidence()` is true for `RELEASED_QUESTION` alone.
`objective_identity` remains the single identity authority; this module only
names what that authority already decided, and never invents an objective.

`objective_class_counts()` de-duplicates **by canonical identity**, not by raw
spelling: `O01` and its legacy spelling `O1` are one objective and are counted
once. It reports the catalogue sizes (6 permanent, 7 additional) beside the input
counts, so a reader can see six expected versus how many arrived.

## 3. Where the classification is now applied

| Site | Change |
|---|---|
| `report_composition.summarise_additional()` | Each item is annotated with `provenance`, `objective_provenance`, `respondent_evidence`. Objectives are counted as `objectives_permanent` / `objectives_additional_admitted` / `proposal_references` / `unresolved_objectives`; `objectives_admitted` is gone. `design_records` and `released_questions` are counted separately. |
| `report_composition._additional_section()` | Section 06 carries a `provenance` block (objective classes, per-question classes, and a note that a design record is not a released question). |
| `report_composition._decision_section()` / `_decision_item()` | Section 04 rows carry `objective_provenance`, so a permanent objective, an admitted additional objective and a proposal reference are labelled on the row. |
| `report_decision_register._counts()` | `objectives_permanent` and `objectives_additional_admitted` counted apart. |
| `report_additional_research.load_restored_report_sources()` | Register objectives carry `objective_provenance`. |
| `customer_questionnaire.build_question_charts()` | The released inventory is built with `report_inventory_provenance.build_inventory()`, which calls the **preserved** `report_question_inventory.released_report_rows()` verbatim; the result is returned as `released_inventory_provenance`. |

## 4. Where the inventory derives from the published release

`build_inventory()` orders the core through `released_report_rows()` — the single
ordering authority, reused unchanged — then labels every row. A caller cannot
receive a released inventory whose provenance was inferred rather than read. A
design record whose id happens to match a released identity is **not** presented
as a design record.

`questionnaire_stability(published, current)` answers the Stage-4 immutability
requirement. It reports `stable` true only when the identity sets match **and**
every shared question that records a version on both sides records the same one.
A version comparison is skipped when either side records none — an unverifiable
design is not accused of replacing anything — but a changed **identity set** is
always detected. Instability is reported as
`QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION`, never absorbed.

## 5. Live evidence (read-only)

`tools/verify_f06_provenance.py` — every statement a `SELECT`, run against the
application `DATABASE_URL`.

**Catalogue.** 6 permanent (`O01`..`O06`), 7 additional (`AO01`..`AO07`), legacy
spellings `O1`..`O6`; overlap `[]`. Each additional id classifies
`APPROVED_ADDITIONAL_OBJECTIVE`; each permanent id classifies
`PERMANENT_OBJECTIVE`.

**Release `d90251ff-b774-5da4-b4d3-0d13dc6af226`**, `manifest_hash`
`f42e19f0…931c`, `source_class` `SYNTHETIC_FIXTURE`, **11** released questions.

`build_inventory` over the persisted manifest:

```
by_question_provenance = {RELEASED_QUESTION: 11, CONFIRMED_QUESTION: 0, RESEARCH_DESIGN_RECORD: 0}
respondent_evidence_count = 11
released_objective_provenance = {PERMANENT_OBJECTIVE: 4, APPROVED_ADDITIONAL_OBJECTIVE: 0, ...}
permanent_catalogue_size = 6
```

Eleven released questions serve **four** distinct permanent objectives
(`O01`, `O04`, `O05`, `O06`). This is the "no fixed number of questions per
objective" property observed against real data: 11 ≠ 6, and one objective may
carry several questions.

**Stability.** The release's own frozen design
(`policy_json.confirmed_pool_transitions.design`, revision 44, 11 questions)
reproduces the published 11 identities exactly:

```
stability = {stable: true, code: null, added: [], removed: [], replaced: []}
```

Dropping one identity — what a later Stage 4 revision that removed a question
would do — is reported, not absorbed:

```
stability = {stable: false, code: QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION,
             removed: ["v7:0f767905-a193-5735-8b98-a08188c4a0f3"]}
```

## 6. Tests

`backend/tests/test_report_inventory_provenance.py` — **31 tests**:

* objective provenance for every class, including both spellings of one
  objective and an unknown id (`O7`, `''`, `None`, `garbage`);
* no additional objective is classified permanent and the two sets are disjoint;
* release wins over confirmation; confirmed-but-unreleased is a design-stage
  record; identity in neither registry is a research-design record;
* only a released question may carry respondent evidence;
* class counts separate the four values without a fixed total; two spellings of
  one objective count once; catalogue sizes reported;
* `build_inventory` follows release order, labels every row `RELEASED_QUESTION`,
  keeps permanent and additional objectives apart, lists design records apart,
  drops a design record that reuses a released identity, and does not assume one
  question per objective;
* stability true only for an exact reproduction; a changed version, an added and
  a removed identity each reported; missing registries are named states; a
  version-less design is not accused of replacement but a dropped identity is;
* Section 06 integration: the three objective classes separated (the old
  `objectives_admitted` gone), a design record labelled and carrying no evidence,
  a released item marked released;
* decision-register counts separate permanent from additional.

Result: **157 passed** across the report-adjacent suite (13 modules), 2 warnings
(the pre-existing test-isolation guard).

Preserved untouched (F09): `report_question_inventory.released_report_rows()` and
its dedicated tests — `git status`/`git diff` show no change to either file.

## 7. Owner decisions

None new. This change introduces no policy: it classifies identities the store
already distinguishes. `D-03` (reportable sections) remains the only decision
that gates whether a section may render a finding, and it remains
`NOT_CONFIGURED` in the live store (CP-R03 §8).

## 8. Verdict

**F06 — PASS (implemented and verified).** Provenance is read from the record,
applied at every report site that names an objective or a Section B item, derives
the inventory from the published release, and detects a later Stage-4 change.
Evidence: live release manifest, live catalogue, 31 tests, 157-module regression.

**F09 — PASS (preserved and regression-run).** `released_report_rows()` is
byte-identical; its ordering and refusal behaviour are exercised through
`build_inventory()` and its own tests, which pass.

## 9. Constraints respected

No new table. No new column. No migration. No fabricated objective identity. No
hardcoded reference identifier in production source (the synthetic cohort ids
appear only in the read-only verification tool and in this document). No
validator disabled. No paid LLM dispatch. `released_report_rows()` not modified.
