# Assessment identity, objective readback and exact compatibility advisories

## Verified identity

Marketplace assessment bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2 links to M2 assessment15ad0136-6b51-4ce7-aeb8-762f7db41119 through active m2_assessment_links row0ee0cfa6-d8f2-4db5-a1dc-92f5c88e1606. Same owner32ef694a-69b0-4863-a77f-b9cf6c056b56; revoked_at null. Current and confirmed revision51; confirmation10aff961-7144-4f97-9a18-f71155eb507c; BCB59f76f0d7faec2da74bd90badb173adc76d1247ef4a8754d7086d92806a45729. These are two domain identities for the same linked workflow, not competing assessments. No transfer or reconfirmation performed.

## Proven readback defect and correction

objective_resolution._fixed_rows/collect still depended on M2V2-09 and legacy m2_confirmed_uncertainties priority mappings. Restored V3 does not have that declaration item. collect now passes its persisted confirmation-bound V3 BCB into resolve_from_records. Permanent scope comes from the existing registry; per-objective readiness reuses qg_v7_input._readiness and current exact-offer guard. Before:false readable/0fixed-selected/0ready. After:true/6/5. Selected means permanent registry scope here, not six fabricated owner clicks. measurement_state is STIMULUS_READY or STIMULUS_PENDING, never APPROVED from stimulus existence. O03 remains held; no scientific or publication authority inferred. Legacy resolution remains unchanged when no V3 packet exists.

## Seven original advisories — exact wording and reasons

### 1. v7:b528e4c7-7a1f-5ed7-b02a-d90d6b3cdd1a — O01 / EXPLORATION

Thinking hypothetically about a planned café in Alma, Penang, with a price band per customer below RM10, which one of the following occasions, if any, would you most likely find such a café useful for? Select one.

Original reasons:
- Original cited premise requires review against the current context: Required measurement stimulus is not ready for this question purpose.

Recommended resolution: Resolved technical false positive: obsolete O03-only exploration readiness check. Retain unchanged as hypothetical occasion preference; not direct concept-interest scale evidence.

### 2. v7:8a5cee72-53b0-5bc9-a6a0-acdda6c0a195 — O04 / EXPLORATION

Thinking about a hypothetical café near Pusat Perniagaan Alma, Bukit Mertajam that targets students and keeps spending below RM10 per customer, which one service mode would you most prefer if you visited? Please choose one.

Original reasons:
- Original cited premise requires review against the current context: Expected customer travel mode (not service fulfilment): Walking
- Original cited premise requires review against the current context: Required measurement stimulus is not ready for this question purpose.

Recommended resolution: Travel changed Walking → Public transport, but the stem is explicitly hypothetical and does not claim Walking. Recommend scientific review declaring travel mode irrelevant to this service-preference construct; retain response alternatives as hypothetical, not confirmed offerings. No automatic adoption.

### 3. v7:4b8709ef-70d9-567d-b7a3-fa26cac6d3d7 — O05 / EXPLORATION

Thinking hypothetically about a student-oriented café near Pusat Perniagaan Alma, Bukit Mertajam, with a typical spend below RM10 per customer and walk-in service: which one of the following experience features, if offered, would most improve your café experience? Please choose the single option that best applies.

Original reasons:
- Original cited premise requires review against the current context: Expected customer travel mode (not service fulfilment): Walking
- Original cited premise requires review against the current context: Required measurement stimulus is not ready for this question purpose.

Recommended resolution: Travel changed and stem explicitly asserts walk-in service. Do not reinterpret travel as fulfilment. Recommend exclude this version from the next test release or make a governed child revision removing unsupported walk-in wording. Preserve original question/approval/history; no automatic replacement.

### 4. v7:7d89fe57-0047-550a-942e-24dfbab0592a — O05 / VALIDATION

Thinking about a student-oriented café near Pusat Perniagaan Alma, Bukit Mertajam, with a price band below RM10 per customer and walk-in service, how important is each of the following convenience features to you? Select one answer per feature is not possible here, so instead: which ONE of these convenience features would matter MOST to you?

Original reasons:
- Original cited premise requires review against the current context: Expected customer travel mode (not service fulfilment): Walking

Recommended resolution: Travel changed; stem asserts walk-in service and mixes importance with forced preference. Recommend exclude from next test release or governed revision to one construct. Preserve original version/approval. Requires explicit owner decision.

### 5. v7:a7cbab8c-9771-51d5-bc3e-95322293436f — O04 / EXPLORATION

Assuming each of the following service modes were available at a student-oriented café in the Alma area of Penang, which one would you most prefer? (This describes a hypothetical café; none of these modes is confirmed to be offered.)

Original reasons:
- Original cited premise requires review against the current context: Expected customer travel mode (not service fulfilment): Walking
- Original cited premise requires review against the current context: Required measurement stimulus is not ready for this question purpose.

Recommended resolution: Explicitly hypothetical alternatives; travel not part of the measured construct. Recommend scientific review declaring travel dependency nonessential; retain as hypothetical service preference only. Do not claim dine-in is confirmed.

### 6. v7:cc7c8927-98fd-59b3-bce2-0d03aca7e9ce — O01 / EXPLORATION

Thinking about a café near Pusat Perniagaan Alma, Bukit Mertajam (Alma, Penang) with a price band below RM10 per customer, which of the following occasions would be the most likely reason you would visit? Please select one.

Original reasons:
- Original cited premise requires review against the current context: Required measurement stimulus is not ready for this question purpose.

Recommended resolution: Resolved technical false positive: obsolete O03-only exploration whitelist. Retain unchanged; classify as anticipated occasion preference, not direct concept interest or actual visits.

### 7. v7:fdd4b1b6-5889-57ae-a63a-1cd6f5a3f5b5 — O06 / EXPLORATION

Which best describes your relationship to the Pusat Perniagaan Alma / Bukit Mertajam area in Penang?

Original reasons:
- Original cited premise requires review against the current context: Required measurement stimulus is not ready for this question purpose.

Recommended resolution: Resolved technical false positive: obsolete exploration whitelist. Retain unchanged as self-reported area relationship; this alone establishes neither student membership nor segment interest.

## Technical compatibility correction

qg_v7_input._restored_exploration_readiness previously returned false for O01/O02/O04/O05/O06 regardless of a grounded exploratory construct, while the active legacy generator already allowed such exploration. It now reflects that existing policy and retains relevant concept/product prerequisites. This removes only the blanket purpose false positives. Four genuine source-difference advisories remain. The current BCB A5 is Public transport, source bcb:A5@3f978e4a-4656-4d20-ad1c-237ca15f1deb; the old source is Walking. Neither means walk-in fulfilment.

## Verification and deployment

19 targeted backend tests passed: corrected V3 registry/readiness, unchanged absent/legacy path, grounded exploration, existing integrity/atomicity and BCB consumption checks. Existing backend8090 restarted to load corrections; PostgreSQL unchanged. Read-only actual DB confirms28approved/selected/confirmed. No Stage4 reconfirmation, generation, cloud dispatch, publication or synthetic submission performed. Browser remains unavailable; service/DB verification is not browser acceptance.

## Next authorization gates

1. Resolve four retained advisories with exact scientific applicability decisions or governed revisions/exclusions, without silently changing the confirmed28-question pool.
2. Fresh cloud consent for prepared whole-pool routing if owner proceeds: AR-LT-PROMPT-4-POOL-2; Token Harbor/deepseek-v4.1-flash-1017;1call;236551actual input bytes;4000000input ceiling;8000output tokens;90s;no retries/substitution;cost unavailable/no monetary cap. Manifest remains c93f9eecc370c19c7a255476269e82b334dd375ffc7bc9d38dab09159e1c340c after technical readback correction. Any pool change requires re-preparation and new manifest.
3. Routing review/adoption, evidence catalogue and exact EGD_CS_READY_SET/1 policy scientific adoption. All28routing dispositions remain unadopted; no prepared adopted-policy draft exists.
4. Test-only publication and release-bound grants for60existing synthetic respondents, new sessions preserving historical submissions. Production FIELDING remains unauthorized.
5. EE01 test measurement/report authority and any fresh Explanation cloud consent.

The current pool remains development-only; no claim that EGD-CS activation, publication,60respondent execution or new report evaluation is complete.