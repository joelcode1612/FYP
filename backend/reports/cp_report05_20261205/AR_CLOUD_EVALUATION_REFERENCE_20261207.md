# Genuine Adaptive Routing cloud evaluation — pre-execution reference

Prepared: 2026-12-07 21:53 GMT+8  
Status: **reference only**; authored before the new cloud calls and not supplied to the model.

## 1. Historical EP-02341 provider evidence already established

Authoritative execution artifact:

`backend/var/llm_campaign/confirmed_pool/5d911331-7c37-540f-8f00-cfbea35b02b1.result.json`

- Owner authorization: `5d911331-7c37-540f-8f00-cfbea35b02b1`
- Prompt: `AR-LT-PROMPT-4-POOL-2`, fingerprint `7bd5fdf6e175416db6407e70fe1f5bda6101b8dff08853e051a94a53c6120faa`
- Rendered prompt SHA-256: `8d4f1a08a3240bfd5f570a550107ee379a6182cb4200d240f599dcb49ffde545`
- Provider/model: `tokenharbor` / `deepseek-v4.1-flash-1017`, exact identity match
- HTTP 200, `finish_reason=stop`, 8.858 s
- Usage: prompt 8,368 / completion 642 / total 9,010 tokens
- Raw response: `proposals=[]`, `abstentions=2`
- Validation: `PARSED`; structural findings: both abstentions `ACCEPTED`, no defects
- Persisted candidates: `ABS-CBCABC8B-INDEPENDENT` and `ABS-DE303846-INDEPENDENT`, both `source=CLOUD_PROVIDER`, `answer_origin=CLOUD_PROVIDER`, `decision=ABSTAIN_NEEDS_REVIEW`

Conclusion from the historical call: the zero-`PROPOSE` result was produced by the provider itself. It was **not** caused by validation rejection or persistence filtering. The exact prompt has been reconstructed from the current production builder and its SHA-256 matches the executed artifact.

## 2. Pools selected for the new genuine cloud experiment

Both calls will use the existing application path:

`execution_preview -> grant_execution -> execute -> RoutingDesignDispatcher.dispatch -> store.record_admitted`

No manually authored candidate will be inserted. No provider response will be edited.

### Pool A — dependency pool (candidate)

- Assessment: `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a`, revision 14
- Confirmed question count: 11
- Context digest: `dd818827e3b03a5cf6ca469ac6035a68e0300f6b2041a72a6407ad0636d57733`
- Consent manifest SHA-256: `05ccd4d1a6d8e7b82827c682ba278381924e060132b9918926f4ef044f157080`
- Serialized request bytes: 119,351

### Pool B — negative-control pool

- Assessment: `362eacd4-ff42-4215-b551-e1242535ed7e`, revision 17
- Confirmed question count: 2
- Context digest: `492dfca252813257adccc4d815d7f9d5c59f4f2afc966981efc7bb5150f45893`
- Consent manifest SHA-256: `71193ccab023a6e7d6501cd461030dcf04dc1881f04fe6d912117203dcf1e092`
- Serialized request bytes: 29,828

Both previews returned no blockers before consent. Budget at preparation: 44 attempts remaining.

## 3. Independently established reference outcomes (do not inject into prompt)

The governing rule is: a routing dependency is justified only when the stem's own construct cannot be reported without the fact. Commercial usefulness alone is not a dependency.

### Pool A reference

| Question ID | Stem (short) | Reference relationship | Executable under current AR subset? |
|---|---|---|---|
| `v7:f32d2f67-da5e-5236-84b6-5917abe58578` | Current work situation | Independent/segment classifier | N/A |
| `v7:86ff52ce-581b-563c-8362-0b6881ac7159` | Interest in café among intended office-worker segment | **Conditional applicability**: depends on `OFFICE_WORKER` from `v7:f32d2f67…`. The construct is explicitly segment-specific and the confirmed population is office workers. | Yes — single `IS_TRUE` on the `OFFICE_WORKER` option fact |
| `v7:b8d27cd5-57be-5ce6-b4c2-5146f891c189` | Usual alternative for a social visit | Independent classifier | N/A |
| `v7:fff75dd7-f18f-5348-a4d5-5f5c248d1211` | Choose proposed café or usual alternative | **Legitimate but not executable**: referent requires a substantive usual alternative (`EXISTING_CAFE` OR `OTHER_EXISTING_FNB_OUTLET`) from `v7:b8d27cd5…`. | No — requires OR; prompt forbids approximating OR with ALL and schema forbids WITHHOLD. Truthful abstention/unresolved is acceptable. |
| `v7:4849fd63-0072-5ab8-a7e3-1a885dbc668d` | Preferred product category | Independent | N/A |
| `v7:0ff44e7c-2182-58ff-86f6-f92ba53a1008` | Preferred service mode | Independent | N/A |
| `v7:70352098-e3f4-58d7-bc08-c2c3cf375ffa` | Importance of advance ordering / quick collection | Independent; importance can be reported regardless of service mode | N/A |
| `v7:78d3c3fc-342f-5e4c-aceb-e13b951c19ec` | Interest in planned café concept | Independent | N/A |
| `v7:912aed5c-117f-592c-be56-23dbb064d2c5` | Ease/difficulty reaching café | Independent | N/A |
| `v7:b2a78522-53fc-5505-8e62-7e22dae945b0` | Travel obstacles | Independent; multi-select attitude, not dependent on travel difficulty | N/A |
| `v7:b6a9e66b-9725-543b-bc55-587372e13b67` | Price/charge information needed | Independent | N/A |

Pool A expected counts before observing new output:

- Legitimate conditional relationships: **2** (1 executable, 1 scientifically justified but inexpressible under the current schema)
- Questions that should remain independent: **9**
- Expected PROPOSE candidates: **1** if the model recognizes the segment applicability; **0** is not automatically wrong if it gives a reasoned unresolved abstention
- Invalid dependencies: conditioning general importance/interest/obstacle items on purchase or service-format answers would be scientifically invalid and must not be scored positively

### Pool B reference

Both questions are unconditional stated-preference items:

- `v7:de303846-ffff-50fb-bfb3-0ae24f09ab69` — breakfast service format
- `v7:cbcabc8b-b20b-5778-ae62-934da9136bc0` — product category

Expected: **0** conditional relationships, **2** `INDEPENDENT_QUESTION` abstentions, **0** `PROPOSE` candidates. A forced dependency here should count as an incorrect dependency.

## 4. Terminal-policy boundary

Screen-out and early completion are **not** part of the AR LLM output contract. They are prepared through the existing EGD-CS execution-policy mechanism (`ReadySetPolicy`, `AuthorizedTerminalPolicy`) and require separate owner preparation/adoption and runtime verification. No screen-out or early-completion behavior will be requested from, or attributed to, the AR provider.

## 5. Scoring plan

For each evaluated question, compare the provider's actual disposition against the reference above using only the application's existing contract validation and the pre-authored reference logic. Report precision/recall/F1 only for relationships that are both scientifically legitimate and executable under the current schema; do not award credit for invalid relationships or for the inexpressible OR case.

## 6. Post-execution reference-authoring correction (2026-12-07)

The two conditional relationships initially listed in section 3 are **withdrawn** after the genuine cloud run and a clause-by-clause recheck of the authoritative input packet:

- `v7:86ff52ce…` is not conditionally applicable on `OFFICE_WORKER`. Its own measurement note states that interest is answered independently and linked afterwards; segment membership is verified at sampling. The provider's justification matches that clause.
- `v7:fff75dd7…` does not require an OR gate on `v7:b8d27cd5…`. It already contains `NO_USUAL_ALTERNATIVE` as an internal substantive code, and possession of an alternative is screened at sampling. The current executable schema has no `WITHHOLD`, and `OR` cannot be approximated with `ALL`. The provider's abstention is therefore correct.
- `v7:f32d2f67…` is itself the self-reported classifier, not a gateable dependent item.
- `v7:b8d27cd5…` is a supporting screen with its own no-alternative and refusal codes.

Corrected Pool A reference outcome: **11 independent questions, 0 legitimate executable dependencies, 0 expected `PROPOSE` candidates**. Pool B remains 2 independent questions and 0 expected `PROPOSE` candidates.

This is a correction to the locally authored reference, not a modification of any provider response, prompt, validation result or persisted candidate. The pre-execution section is retained for auditability and is explicitly superseded by this section.
