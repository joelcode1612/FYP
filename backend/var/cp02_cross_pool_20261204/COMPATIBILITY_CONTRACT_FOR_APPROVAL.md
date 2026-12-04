# CP02 cross-pool confirmation contract — proposed, not activated

## Verified persistence

Existing m2_qg_v7_runs.bcb_fingerprint provides immutable source-pool identity. Current assessment has two fingerprints, seven and eleven questions. Generation batches/runs are not pools. Existing append-only m2_qg_v7_pool_decisions can bind a manually reused question ID/digest to a different current confirmation/BCB without rewriting its original generation provenance. No schema migration is necessary for this contract.

## Proposed application contract

1. Source pool = assessment identity plus original BCB fingerprint. Same fingerprint across revisions/runs remains one pool. Unknown fingerprints are not merged.
2. Manual SELECT expresses reuse intent; it does not establish applicability, confirm evidence, transfer source-pool ownership or publish. A fingerprint/revision difference alone does not disable the checkbox.
3. CONFIRM evaluates the original immutable question and measurement specification against the current authoritative objective, source-bound business facts and applicable measurement prerequisites. Approval, provenance, digest, codebook, supersession and objective authorization guards remain mandatory.
4. A deterministic compatibility proof may pass when the declared factual dependencies can all be uniquely resolved and are unchanged under current semantic attributes. Reference IDs may change while the same attribute value remains unchanged. Missing/ambiguous dependency mapping is an explicit unresolved dependency, never assumed compatibility. The entire BCB hash is not a semantic dependency.
5. Confirmed business claims embedded in the stem and response alternatives must be verified. Explicit hypothetical exploratory alternatives are not asserted offerings and must not require their presence in the BCB. Exploration cannot fulfil unrelated validation/exact-price obligations.
6. Material changed premises, missing stimuli or incompatible populations/constructs block CONFIRM with the affected attribute, original/current evidence, reason and required resolution. Unknown legacy dependencies require a governed correction/review of the exact dependency mapping; no paid regeneration is implied.
7. Preserve original review and intended-answer history. New SELECT/CONFIRM/DESELECT events bind to the current target context. Never automatically copy a past selection. Unselected historical pools do not contribute to completion blockers.
8. Duplicate checks operate on the combined target selection: identical question versions/content are rejected; semantic overlap is disclosed and requires distinct measurement justification rather than silently deleting a question.
9. Stage5 uses only the combined confirmed target pool, with original source fingerprint plus current compatibility proof/decision binding. Stage4 coverage is evaluated over that combined pool using existing applicable objective obligations.

## Approval boundary

This changes the existing selection/confirmation contract, which currently requires source fingerprint equality. Owner approval requested before implementing/activating that replacement. No database migration, cloud call, automatic scientific mapping approval or publication is included.

## Prepared implementation

Source-pool grouping and nested objective classification were added to the existing Stage4 component, preserving its footer selector and controls. Dart analysis passes. This UI edit is not yet rebuilt/deployed; backend guards remain unchanged pending contract approval.

## Required verification

Same fingerprint across different revisions/runs; different fingerprints; manual cross-pool SELECT; specific incompatible and unresolved dependencies; hypothetical exploration; deselection; refresh; intention history; target confirmation race; combined coverage; duplicate content; AR provenance; historical releases unchanged. No owner records should be modified for technical checks without an authorized test context.
