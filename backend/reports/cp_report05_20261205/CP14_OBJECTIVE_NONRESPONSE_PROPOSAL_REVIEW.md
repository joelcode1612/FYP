# CP14 objective completeness and nonresponse decision proposal

Status: PROPOSAL_UNDER_REVIEW. Date: 2026-12-06, Asia/Kuala_Lumpur.

Latest owner instruction supersedes implementation authorization. No source, database, adoption, questionnaire or cloud changes performed during this proposal review. Source edits already made under the preceding authorization remain uncommitted and undeployed; they have not been accepted as a completed correction. They are not reverted, deployed or extended here. The earlier 17 focused hermetic checks do not constitute final integration acceptance. An attempted broader regression run stopped at unsupported parameterized fixtures and was not claimed as passing.

## Recommended combination

1. Pin an authoritative, reviewed selected-objective-to-required-evidence binding in the existing versioned adoption manifest, independently of the proposed execution policy.
2. Preserve REFUSED as nonresponse. It resolves the collection attempt, not the substantive construct.
3. Keep the relevant mandatory evidence obligation unresolved unless an explicitly approved alternative supplies valid evidence or genuine reviewed inapplicability applies.
4. Respect refusal without repeated forced questioning: continue independent applicable questions and offer pause/end/withdraw. If incomplete submission is approved, classify its receipt as evidence-insufficient, never evidence-sufficient completion.
5. Evaluate sufficiency from current effective answer events, recomputing after edits. Keep screening, participation lifecycle and evidence completeness separate.

These are complementary controls: objective binding defines what evidence is required; nonresponse policy defines how a failed attempt is treated. Neither substitutes for the other.

## Binding contract and guarantees

Authoritative selected scope must come from current objective resolution, including selected objectives absent from the question pool. Preserve independent additional objectives. Do not derive scope from available questions or allow a policy proposal to supply its own smaller expected set.

For each selected objective, review its necessary evidence obligations, their applicability, acceptable substantive codes, exact question/version mappings and any genuinely equivalent alternative sources. Multiple required constructs are AND obligations; alternative approved measurements for one construct can be OR evidence. Merely covering one question per objective is insufficient.

The review is immutable and bound to owner, assessment, confirmed revision, BCB/context identity, objective-scope identity and question versions. Preparation, adoption and new publication compare against that review. Reject omitted objectives/obligations, optionalized mandatory evidence, altered conditions, incompatible substitutions and stale bindings. Optional supplementary questions may be omitted only if they supply no unique mandatory obligation. Genuine objective applicability must not be inferred from negative interest or refusal.

This establishes a conditional engineering guarantee: a sufficient completion has proof for every applicable obligation in the exhaustive reviewed objective catalogue. It cannot establish that a question scientifically measures a construct, that the reviewed obligations are adequate, or that a sample is representative. Those remain scientific review requirements. A mistaken initial review can still encode an inadequate measurement model; hash integrity cannot fix it.

## Decision comparison

| Alternative | Validity/completeness | Fit and complexity | Bias/risks | Decision |
|---|---|---|---|---|
| Classify refusal as negative substantive | Invalid for the unanswered preference/interest construct; fabricates unfavorable opinion and apparent completeness | Superficially easy; conflicts with current codebooks and EE-01 | Downward sentiment bias, distorted denominators, misleading explanations | Reject |
| Record unsuccessful collection attempt | Valid operational/paradata outcome, not substantive objective evidence | Existing REFUSED state; low complexity | Calling it unfavorable without specifying collection could mislead | Adopt with precise label |
| Keep mandatory evidence unresolved | Preserves objective guarantee | Existing EGD state; low complexity | Permanent blocked-submit loop if no voluntary exit exists | Adopt with explicit end/pause/withdraw handling |
| Offer approved alternative evidence | Valid only for reviewed construct/population/reference-period/response compatibility and authorized attempt policy | Existing mappings/equivalence/alternative-attempt references; moderate review work | Proxy mismatch, repeated pressure, mode effects, respondent burden | Optional and bounded; no automatic rewording or LLM rescue |
| Permit incomplete submission with refusal retained | Valid administrative endpoint, not sufficient completion | Existing allow_incomplete_submission capability can be assessed for controlled use; lifecycle/receipt/report integration needs validation | UI or report may conflate submitted with scientifically complete | Recommended policy option, separately approved |
| Withdraw/end without submitting sufficient evidence | Respects respondent choice; does not satisfy missing objectives | Existing withdrawal rights; partial end must remain distinct from withdrawal | Conflating stopping, withdrawal and data-use permission | Always preserve withdrawal; specify partial-end handling |
| Imputation/weighting/proxy inference | Cannot prove that an individual supplied missing evidence | Outside necessary respondent execution correction | Assumption-sensitive inference presented as observation | Do not use to unlock completion |
| Objective-to-required-evidence binding | Necessary scope guard; no measurement validation by itself | Existing adoption ledger/manifests; moderate, no new router/table | Self-authored expected set or incomplete scientific review defeats guarantee | Adopt in principle, implementation held pending decision |

## Proposed execution workflow

Resolve current selected objectives → review and pin necessary evidence obligations/eligibility separately → validate policy against pinned review → adopt and freeze release → qualify only using justified eligibility rules → evaluate applicability and current effective evidence → present a necessary ready question.

On response: substantive positive/negative evidence may resolve its reviewed obligation; REFUSED records an attempted collection but leaves its construct unresolved; skip/no answer does not supply evidence. Applicability unknown stays unknown. Continue independent work; offer only approved bounded alternatives. Do not coerce the same question repeatedly.

After each answer/edit, recompute affected applicability and effective proof context. Stop early only if every applicable selected-objective obligation is resolved and no required collection obligation remains. Otherwise continue actionable questions; when none remain, mark evidence insufficient and offer the chosen pause/partial-end/withdraw options. A receipt can record an ended/submitted insufficient session without asserting sufficient completion.

## Downstream measurement and reporting

Existing EE-01 count_states: Q=qualified source units, S=actually shown, A=recorded attempt states including refusal/invalid, V=substantive answers. Preserve those exact definitions. A refusal may contribute to A and a refusal count, not V or an unfavorable-response numerator. Keep NOT_SHOWN, SKIPPED, REFUSED, uncertainty and genuine negative responses distinct. Report valid denominator and missingness side by side; exclude missing values from a valid-answer proportion only under the declared measurement rule, not by silently relabeling them.

An unanswered item need not invalidate every other answer, but any per-item use of partial sessions must pass existing consent, source, eligibility, cutoff and report-admission controls. Do not claim whole-objective sufficiency from a partial record. AI explanations must state unavailable evidence/missingness, avoid attributing motives to refusal, and avoid converting refusal into low demand. Nonresponse can cause bias; its direction and size are not inferable from a refusal code alone.

## Affected existing components

- confirmed_question_pool / objective_resolution: authoritative scope, including missing questions and unresolved source obligations.
- confirmed_routing_policy: independent reviewed bindings, catalogue/preparation/adoption validation; exact manifest identity.
- routing_design_engine: reuse current mandatory evidence/three-valued applicability/ready-set logic; no replacement engine. Conditional objective coverage diagnostics may be added without rewriting historical policy hashes.
- dynamic_cq_publication and release builder: gate new publication against the same reviewed bindings; preserve historical release reads.
- CustomerQuestionnaireService: effective-answer proof after edits; clear completion/eligibility/lifecycle outputs; preserved refusal and withdrawal; explicit partial endpoint semantics if adopted.
- EE-01, explanation and report adapters: preserve denominators, partial provenance, insufficiency and admission distinctions.
- Existing mobile lifecycle UI: accurate wording and available exits, coordinated with local agent P0; no cosmetic redesign or mobile report.

## Scope/disposition reconciliation proposal

ISOLATED_TEST is the actual grant scope of the technical demonstrations; nested historical PRODUCTION is a runtime-authority label defect, not evidence of production permission. UNRESOLVED describes eligibility in the old synthetic envelope, not the EARLY_COMPLETE evidence terminal. Keep these axes distinct. Proposed new read-envelope fields reconcile actual scope and completion while preserving hashed raw historical decisions/receipts. New versioned policies/receipts would persist correct scope plus separate eligibility/completion dispositions. Never rewrite historical receipt JSON to repair a label.

## Expected acceptance criteria

1. Missing selected objective, omitted reviewed mandatory obligation and the TECH.APP optionalization counterexample are rejected before adoption or new publication, with no partial writes.
2. Correct conditional mappings pass; missing/refused condition input is not interpreted as inapplicable. Negative sentiment cannot remove selected objectives.
3. Mandatory scope is exhaustive independently of available question counts; alternative questions need not all be answered when reviewed proof is equivalent.
4. REFUSED remains separately persisted; it resolves an attempt, not an evidence obligation, V count, preference polarity or eligibility decision.
5. An approved alternative may resolve evidence without erasing refusal history; repeated attempts are bounded and voluntary.
6. Insufficient mandatory evidence never yields evidence-sufficient normal/early completion. Partial submission, if approved, has explicit insufficient receipt and report safeguards.
7. Pause/end/withdraw always remain possible under their intended consent semantics; withdrawal is not falsely relabelled as completed research.
8. An answer edit invalidates dependent stale proof and recomputes objective sufficiency; an earlier receipt or historical answer alone cannot satisfy a new context.
9. Qualification screen-out requires separately reviewed eligibility justification, not merely segment membership or unfavorable interest.
10. Existing releases, answer revisions, receipts, original seven journeys, additional objective-proof sessions and Kota report retain exact historical integrity.
11. New execution labels match grant scope; receipt completion is distinct from eligibility; old raw records remain unchanged.
12. Positive/negative hermetic tests, adoption/publication rollback tests, persisted service journeys, EE-01 denominator/explanation checks and actual UI lifecycle acceptance pass before the correction is called complete.

## Decision requested before implementation resumes

Choose whether to allow a voluntary evidence-insufficient partial submission or only save/pause/end/withdraw without a submitted receipt. Both can preserve the primary guarantee if neither is called evidence-sufficient completion. My recommendation is to allow clearly labelled partial submission under an explicit adoption policy, retaining item-level evidence subject to existing report-admission rules, and default to no repeated alternative after refusal unless specifically reviewed.

Sources: AAPOR Best Practices https://aapor.org/standards-and-ethics/best-practices/ ; AAPOR Institutional Review Boards https://aapor.org/standards-and-ethics/institutional-review-boards/ ; Pew item nonresponse methodology https://www.pewresearch.org/decoded/2021/10/14/why-do-some-open-ended-survey-questions-result-in-higher-item-nonresponse-rates-than-others/ . These support separating missing/refused responses and respecting voluntary response; the proposed SiteWise architecture and acceptance design are engineering recommendations, not prescribed by those sources.


## Superseding owner decision — 2026-12-06
DEFERRED_BY_OWNER — CONDITIONAL_FUTURE_EXECUTION. Preserve this proposal; no implementation/adoption/deployment until baseline checkpoints and owner acceptance are complete, followed by effort/dependency/regression review and separate approval. Source preservation: deferred_cp14_20261206/. Known objective-completeness gap remains unresolved.
