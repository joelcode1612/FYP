# QG V7 — production adoption verification for candidate C

Overall: **PASS**

Read-only assessment database access; no additional provider call; no assessment row was written. Genuine C provider output from the bounded A/B/C comparison was replayed through the production input builder, validator and generator control flow.

| Check | Status | Evidence |
|---|---|---|
| registry-and-manifest | PASS | {"version": "QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1", "sha256": "5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30", "purpose": "active-integrity"} |
| candidate-is-active-and-consistent | PASS | {"legacy_prompt_key": "QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1", "execution_prompt_key": "QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1"} |
| consent-binding-under-candidate | PASS | {"prompt_version": "QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1", "prompt_sha256": "5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30"} |
| production-input-and-prompt-binding:low_yield/O02_VALIDATION | PASS | {"user": "29914282a7dd64ca94ff156e8cd78248128c52863b6dff4c2e47320050e5814a", "system": "c17c3b6a7853476104081bfbb29d87a5917a2d70faed937efac8b2e7dee74821"} |
| production-validator:low_yield/O02_VALIDATION | PASS | {"status": "VALID", "decision": "DRAFT"} |
| question-pool-and-expected-response-fields:low_yield/O02_VALIDATION | PASS | {"option_count": 7, "denominator_codes": ["COFFEE_TEA", "OTHER_BEVERAGES", "BREAD_PASTRIES", "CAKES_DESSERTS", "NO_PREFERENCE"], "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER"]} |
| production-input-and-prompt-binding:low_yield/O02_EXPLORATION | PASS | {"user": "5f772836b3eb7a9845e9c9c99283e97f484d836e8839d6fc5c1cea6dbe30398d", "system": "c17c3b6a7853476104081bfbb29d87a5917a2d70faed937efac8b2e7dee74821"} |
| production-validator:low_yield/O02_EXPLORATION | PASS | {"status": "VALID", "decision": "DRAFT"} |
| question-pool-and-expected-response-fields:low_yield/O02_EXPLORATION | PASS | {"option_count": 7, "denominator_codes": ["COFFEE_TEA", "OTHER_BEVERAGES", "BREAD_PASTRY", "CAKES_DESSERTS", "NONE"], "non_substantive_codes": ["NOT_SURE", "PREFER_NOT_TO_ANSWER"]} |
| production-input-and-prompt-binding:low_yield/O05_VALIDATION | PASS | {"user": "093338b7741095e3ca0eb3e3533fecf0954cf2db3d471c08e6b87018e8a900d6", "system": "c17c3b6a7853476104081bfbb29d87a5917a2d70faed937efac8b2e7dee74821"} |
| production-validator:low_yield/O05_VALIDATION | PASS | {"status": "VALID", "decision": "DRAFT"} |
| question-pool-and-expected-response-fields:low_yield/O05_VALIDATION | PASS | {"option_count": 8, "denominator_codes": ["QC", "FAM", "WS", "SEAT"], "non_substantive_codes": ["ALL_EQ", "NONE", "CANT_JUDGE", "NO_ANSWER"]} |
| duplicate-prevention | PASS | {"same_question_duplicate": true, "different_question_duplicate": false} |
| recovery-classification-preserved | PASS | {"validation_rejected": "RECOVERABLE", "unknown_outcome": "RECONCILE_FIRST"} |
| full-generator-replay-with-candidate-prompt | PASS | {"validation_result": "VALID", "prompt_version": "QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1", "prompt_sha256": "5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30", "persisted": 1} |
| persistence-receipt-and-readback | PASS | {"receipt_prompt_version": "QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1", "receipt_prompt_sha256": "5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30", "readback_question_count": 1} |
| adaptive-routing-input-parity | PASS | [{"case": "low_yield/O02_VALIDATION", "same_user_message": true, "different_system_messages": true}, {"case": "low_yield/O02_EXPLORATION", "same_user_message": true, "different_system_messages": true}, {"case": "low_yield/O05_VALIDATION", "same_user_message": true, "different_system_messages": true}, {"case": "second_config/O01_VALIDATION", "same_user_message": true, "different_system_messages": true}] |

## Limitations

- Consent issuance, provider dispatch and persistence were faked locally; the production database was not modified.
- The genuine C provider response was captured in the bounded cloud comparison and replayed; no new cloud call was made here.
- The isolated PostgreSQL test cluster was unavailable, so a live post-adoption campaign was not executed in this verification.
