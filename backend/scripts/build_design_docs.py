#!/usr/bin/env python3
"""Generate the Phase 1-8 documents and the design-card preview from the results.

Every table in the output is computed from ``pretest_results.json`` and
``phase5_preflight.json``, so a document cannot disagree with the run that
produced it. The prose is authored; the numbers are not.
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_fixtures as FIX  # noqa: E402
from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402

OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
FONTS = BACKEND.parent / 'frontend_demo' / 'fonts'


def _load(name: str) -> dict:
    return json.loads((OUT / name).read_text(encoding='utf-8'))


def _table(headers: list[str], rows: list[list[str]]) -> str:
    out = ['| ' + ' | '.join(headers) + ' |',
           '|' + '|'.join('---' for _ in headers) + '|']
    for row in rows:
        out.append('| ' + ' | '.join(str(c) for c in row) + ' |')
    return '\n'.join(out)


def _code(cell: str) -> str:
    return f'`{cell}`' if cell and cell != '-' else cell


# ---------------------------------------------------------------------------
# Phase 1
# ---------------------------------------------------------------------------

def phase1(results: dict) -> str:
    lines = [
        '# Phase 1 — requirements reconciliation',
        '',
        'Prepared 2026-11-29. Status: **reconciliation only**. No requirement was',
        'redefined, renamed or renumbered, and no pretest phase was marked complete by',
        'this document.',
        '',
        '## What was retrieved',
        '',
        _table(['Artefact', 'Location', 'What it actually contains'], [
            ['`ADAPTIVE_ROUTING_PRETEST_REQUIREMENTS.md`',
             '`deliverables/pm/`',
             'RT-01…RT-12 routing oracles, the cause-effect model, the decision-object '
             'contract and the exit criteria'],
            ['`ADAPTIVE_PRETEST_RECONCILIATION.md`',
             '`deliverables/pm/`',
             'The consolidated AR-PT-01…AR-PT-12 register and the AR-PT → RT mapping'],
            ['`ADAPTIVE_ROUTING_PRETEST_PROMPT.md`',
             '`deliverables/pm/`',
             'Three reusable prompts, including the rejection criteria for a generated pretest'],
            ['`FINAL_ADAPTIVE_PRETEST_IMPLEMENTATION_PLAN.md`',
             '`deliverables/pm/`',
             'Phase 0–5 execution plan, no-go rules, FYP chapter structure'],
            ['18/18 E2 retest evidence',
             '`deliverables/adaptive_routing_retest_20261128/`',
             '`RETEST_RESULTS.md`, `trace.json`, 8 scenarios, 74 steps, 18 oracles'],
            ['O1–O6 fixed objectives',
             '`backend/src/sitewise/project1/objective_registry.py`',
             '`P1-OBJECTIVE-REGISTRY-1.0`, six mandatory objectives, R03/R04/R05/R07 mappings'],
            ['Q01–Q13 governed questions',
             'sealed CUST03 contract + `candidate_c0c1_v1.json`',
             f'contract sha256 `{results["contract_sha256"][:16]}…`, policy '
             f'`{results["policy_version"]}`'],
            ['Routing and measurement requirements',
             'same two artefacts + `qg_fixed_options.py`',
             'gate tokens, `token_predicates`, the five response formats, the fixed-option '
             'measurement schema'],
        ]),
        '',
        '## Findings from the reconciliation',
        '',
        '**R-1 — there is no verified question-to-objective mapping.** `O1 → R03` and',
        '`Q05 → R03` both exist, so `Q05 → O1` is inferable in two hops, but `O4` and `O6`',
        'have no report section at all (`REPORT_MAPPING_NOT_ESTABLISHED`). A one-hop',
        'table would therefore be complete for four objectives and invented for two. The',
        'design context consequently asserts **no** fixed-question objective edge, and',
        'every proposal must name its objectives explicitly. This is a gap, not a',
        'decision: closing it is a mapping exercise on real evidence, not a code change.',
        '',
        '**R-2 — `AR-PT-*` and `RT-*` are documentation identifiers, not code symbols.**',
        'Neither appears anywhere in `backend/src`. The authoritative register is the',
        'markdown table in `ADAPTIVE_PRETEST_RECONCILIATION.md`; nothing in this round',
        'creates a code-level equivalent, and no test asserts on those strings.',
        '',
        '**R-3 — `Q04_ANSWER` has five values, and the retest exercises three.** The',
        'contract\'s own `option_to_state_map` yields `NOT_ANSWERED`, `ZERO`,',
        '`SUBSTANTIVE_NONZERO`, `ANSWERED_NON_SUBSTANTIVE` and `REFUSED`. The 18/18',
        'retest never produced the last two. This is the single most consequential',
        'finding of the round: it is what makes `NE \'ZERO\'` look correct (see AR-LT-07).',
        '',
        '**R-4 — the 18/18 retest is E2 and stays E2.** It is evidence for the routing',
        'oracles under `AR-PT-07`. It is not evidence for `AR-PT-01…06` or `AR-PT-08…12`,',
        'and this round does not promote it.',
        '',
        '## What this round adds, and what it does not',
        '',
        _table(['Phase', 'Status after this round', 'Evidence level'], [
            ['1 — Requirements', 'Reconciled; no identifier redefined', 'E1'],
            ['2 — Controlled inputs', 'Four configurations built and validated', 'E2'],
            ['3 — Independent reference', 'Register authored, independent of any model', 'E1'],
            ['4 — Prompt and contract', 'Prompt versioned, contract implemented', 'E2'],
            ['5 — Cloud evaluation', '**BLOCKED at four of six gates**', 'E1 (preflight only)'],
            ['6 — Implementation', 'Validators and evaluators only; no persistence, no adoption',
             'E2'],
            ['7 — Frontend and report', 'Projection preview only', 'E1'],
            ['8 — Final verification', 'Register and regression run', 'E2'],
        ]),
        '',
        'No phase is marked PASS. Phase 5 is blocked, and Phases 6–7 are deliberately',
        'partial because the directive makes them conditional on Phase 5.',
        '',
    ]
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# Phase 2
# ---------------------------------------------------------------------------

def phase2(results: dict) -> str:
    fv = results['fixture_validation']
    rows = []
    for cid, title in FIX.CONFIGURATION_TITLES.items():
        data = FIX.for_configuration(cid)
        rows.append([cid, title, str(data['additional_objective_count']),
                     str(len(data['questions'])),
                     ', '.join(sorted({q['measurement']['response_format']
                                       for q in data['questions']})) or '—'])
    sel_rows = []
    for cid in FIX.CONFIGURATIONS:
        pairs = FIX.selections(cid)
        for objective_id, question_id in pairs:
            q = FIX.question(question_id)
            sel_rows.append([f'`{cid}`', f'`{objective_id}`', f'`{question_id}`',
                             f'`{q.response_format}`',
                             f'{len(FIX.objective(objective_id).question_ids)}'])
        if not pairs:
            sel_rows.append([f'`{cid}`', '—', '—', '—', '—'])
    qrows = []
    for q in fv['questions']:
        src = FIX.question(q['question_id'])
        sel_in = [cid for cid in FIX.CONFIGURATIONS
                  if q['question_id'] in {qq for _o, qq in FIX.selections(cid)}]
        qrows.append([f'`{q["question_id"]}`', f'`{q["response_format"]}`',
                      str(q['option_count']), f'`{src.objective_id}`',
                      ', '.join(f'`{c}`' for c in sel_in) or 'never selected',
                      _code(q['status'])])
    orows = []
    for o in fv['objectives']:
        obj = FIX.objective(o['objective_id'])
        orows.append([f'`{obj.objective_id}`', obj.objective_text,
                      f'`{obj.status}`', _code(o['status'])])
    return '\n'.join([
        '# Phase 2 — controlled test input preparation',
        '',
        'Prepared 2026-11-29. **Every additional objective and question in this phase is',
        '`TEST ONLY`.** They are not research objectives, they are never counted as',
        'coverage of O1–O6, and no respondent path exists for them',
        '(`VERIFIED_RESPONDENT_FORMATS` is empty).',
        '',
        '## The four configurations',
        '',
        _table(['ID', 'Configuration', 'Additional objectives', 'Additional questions',
                'Formats introduced'], rows),
        '',
        'The six fixed objectives are present and mandatory in all four. Configuration A',
        'is not a degenerate case: "no additional objective" is the baseline every other',
        'configuration is read against, and it is the configuration in which a model must',
        '**abstain** rather than propose.',
        '',
        '## One selected question per additional objective',
        '',
        'DD-186 caps an additional objective at one *unresolved* question candidate, and',
        '`qg_active_question` caps it at one *selected* question. A bank of candidates is',
        'legal; two live selections for the same objective are not. The five synthetic',
        'questions are therefore distributed by naming **one selected question per',
        'objective per configuration**, not by giving an objective two live questions.',
        '',
        _table(['Config', 'Objective', 'Selected question', 'Format', 'Bank size'],
               sel_rows),
        '',
        'This is a real constraint, not a formality. With three additional objectives in D',
        'and nested principal configurations, at most four of the five formats can be',
        'selected by the four principal configurations. `D-ALT` is a declared variant that',
        'selects the other A3 candidate, so the fifth format is exercised by a legitimate',
        'configuration instead of by an illegal double selection.',
        '',
        'Three functions enforce it rather than a comment:',
        '',
        '- `check_one_selected_per_objective()` refuses two selections for one objective',
        '  (`RD_TWO_SELECTED_QUESTIONS_FOR_ONE_OBJECTIVE`) and a selection borrowed from',
        '  another objective\'s bank (`RD_SELECTED_QUESTION_NOT_IN_OBJECTIVE_BANK`);',
        '- `validate_all()` refuses a question no configuration ever selects',
        '  (`RD_FIXTURE_QUESTION_NEVER_SELECTED`), because claiming its format is covered',
        '  would be claiming coverage for a question nobody asks;',
        '- `build_context()` exposes only the selected question, so a proposal cannot gate a',
        '  question the configuration does not carry. That check found AR-LT-11 pointing at',
        '  a question absent from configuration D — see defect D-5.',
        '',
        '## Additional objectives',
        '',
        _table(['Objective', 'Text', 'Status', 'Validation'], orows),
        '',
        'Each is refused if it asserts a finding, joins two constructs with "and", runs',
        'past thirty words, states no gap, or carries a status that contradicts its',
        'problem type. Those are the adopted objective prompt\'s own rules, applied to a',
        'fixture so the fixture cannot model something the real path would reject.',
        '',
        '## Additional questions',
        '',
        _table(['Question', 'Format', 'Options', 'Objective', 'Selected in', 'Validation'],
               qrows),
        '',
        '## What "contract-valid" means here',
        '',
        'Not a claim in a comment. Each question body is admitted by',
        '`qg_fixed_options.validate_fixed_measurement` — the production validator a real',
        'generated candidate must pass — with the strict switches the versioned adapter',
        'turns on (`require_contiguous`, `require_label_boundaries`), and each stem is',
        'passed through `validate_structured_wording`. A fixture therefore cannot be more',
        'permissive than production.',
        '',
        f'Formats covered: {", ".join(fv["formats_covered"])}. Required: '
        f'{", ".join(fv["formats_required"])}.',
        '',
        f'Selected formats across all configurations: {", ".join(fv["selected_formats"])} '
        f'— the set is equal to the required set, which is what '
        f'`RD_FIXTURE_FORMAT_NOT_EXERCISED` checks.',
        '',
        'The negative control matters as much as the positive one:',
        '`test_a_gapped_band_set_is_refused_so_the_validator_is_not_a_no_op` moves one',
        'band boundary by two minutes and asserts the production validator refuses it',
        'with `QG_RANGE_GAP_OR_DOUBLE_COVERED_BOUNDARY`. Without that, "all fixtures',
        'pass" would be consistent with a validator that accepts anything.',
        '',
    ])


# ---------------------------------------------------------------------------
# Phase 3
# ---------------------------------------------------------------------------

def phase3(results: dict) -> str:
    rows = []
    for r in REF.REFERENCE_RULES:
        conds = '; '.join(
            f'`{f} {o}' + (f' {list(v)}`' if v else '`') for f, o, v in r.conditions)
        rows.append([f'`{r.rule_id}`', f'`{r.question_id}`', f'`{r.objective_id}`',
                     conds or '—', f'`{r.logical_operator}`',
                     '`UNCONDITIONAL`' if r.unconditional else '`ADMITTED` / withheld',
                     'yes' if r.owner_review_required else 'no', r.rationale])
    prows = []
    for r in REF.REFERENCE_RULES:
        for p in r.prohibited:
            prows.append([f'`{r.rule_id}`', p])
    crows = []
    for r in REF.REFERENCE_RULES:
        if not r.counter_argument:
            continue
        crows.append([f'`{r.rule_id}`', f'`{r.question_id}`', r.counter_argument,
                      'yes' if r.owner_review_required else 'no'])
    srows = []
    for s in results['scenarios']:
        fc = s['fixed_core']
        srows.append([f'`{s["scenario_id"]}`', s['case'], f'`{s["configuration_id"]}`',
                      str(len(fc['asked'])), str(len(fc['shown'])),
                      str(len(fc['withheld'])), _code(fc['halt_kind'] or '—')])
    n_cond = sum(1 for r in REF.REFERENCE_RULES if not r.unconditional)
    n_uncond = len(REF.REFERENCE_RULES) - n_cond
    return '\n'.join([
        '# Phase 3 — independent cause–mechanism–effect–evidence reference',
        '',
        'Prepared 2026-11-29, revised the same day after the scientific',
        'reconciliation. This register is the authority a proposal is scored',
        'against. It reads no model output, and',
        '`test_the_reference_does_not_import_the_contract` asserts that structurally: the',
        'module imports nothing from the contract or the fixtures, so it cannot drift with',
        'them.',
        '',
        '## The rule that decides every case',
        '',
        '**A routing dependency is justified only when the stem\'s own construct cannot',
        'be reported without the fact.**',
        '',
        'Not "when the answer would be more interesting for a subset", and not "when the',
        'subset is commercially important". The stem fixes what is being measured, and the',
        'dependency has to follow the stem.',
        '',
        'Applied to the five synthetic questions, that rule **withdrew three of the five',
        'dependencies this register originally asserted** — one per question, and the',
        'register now holds one rule per question rather than one per configuration.',
        '',
        f'{n_cond} questions retain a dependency; {n_uncond} are `UNCONDITIONAL`.',
        '',
        '## The four outcomes',
        '',
        _table(['Outcome', 'Meaning'], [
            ['`ADMITTED`', 'The conditions hold'],
            ['`WITHHELD_INPUT_UNDECIDED`', 'An input the rule needs has not been given'],
            ['`WITHHELD_CONDITION_FALSE`', 'The input was given and does not satisfy the rule'],
            ['`UNCONDITIONAL`', 'The question has no dependency; any routing effect on it is '
                                'a defect'],
        ]),
        '',
        'The second and third are kept apart on purpose. They read identically to a',
        'respondent ("this question is not being asked") and mean different things to a',
        'reviewer: one is an incomplete interview, the other a routing decision. The engine',
        'already distinguishes them (`INPUT_UNDECIDED` vs `CLAUSE_FAILED`).',
        '',
        '`UNCONDITIONAL` is the outcome the reconciliation added, and it is not a fourth',
        'way of saying "ADMITTED". For an unconditional question the comparison is',
        'different in kind: the reference says the question has no dependency, so *any*',
        'routing effect on it is a defect — not because the effect points the wrong way,',
        'but because introducing a withhold redefines the population the construct',
        'describes.',
        '',
        '## Authored rules',
        '',
        _table(['Rule', 'Question', 'Objective', 'Conditions', 'Logic', 'Outcome',
                'Owner review', 'Rationale'], rows),
        '',
        '## Withdrawn dependencies and the case for keeping them',
        '',
        'Each of these was asserted in the first version of this register and withdrawn',
        'on 2026-11-29. The `counter_argument` column records the strongest case *for* the',
        'dependency, because a reviewer who disagrees should be able to see that the',
        'disagreement was considered rather than missed.',
        '',
        _table(['Rule', 'Question', 'Strongest case for the rejected dependency',
                'Owner review'], crows),
        '',
        'The three are marked `owner_review_required` because they are research-design',
        'judgements rather than mechanical readings of a stem. A business owner may',
        'reasonably decide that a buyer-only catchment is the number they want. What the',
        'register forbids is arriving there silently: a dependency that changes the',
        'population a construct describes is a measurement defect no structural validator',
        'can catch, and it has to be an explicit decision.',
        '',
        '## Prohibited formulations',
        '',
        'This is the most useful part of the register. Each entry is a formulation that',
        'looks equivalent and is not.',
        '',
        _table(['Rule', 'Prohibited because'], prows),
        '',
        '## Expected fixed-core outcomes per scenario',
        '',
        'The fixed-core columns are produced by `cq_runtime.route()` through the same',
        'manifest builder the 18/18 retest used. They are not authored here, and that is',
        'the point: for the governed questions the engine is the reference.',
        '',
        _table(['Scenario', 'Case', 'Config', 'Asked', 'Shown', 'Withheld', 'Halt'], srows),
        '',
        '## Restrictions the register records',
        '',
        '- **No semantic class for a test-only answer.** A test-only question exposes its',
        '  own option codes and nothing else. Deriving `ZERO`/`SUBSTANTIVE_NONZERO` for a',
        '  synthetic question would be an unapproved measurement interpretation.',
        '- **No objective coverage claim.** `TEST-OBJ-*` never enters',
        '  `objective_registry.coverage()`; coverage stays a count over approval records.',
        '- **No fielding.** Every rule here describes applicability, not authorisation.',
        '- **No rule where there is no dependency.** An unconditional question gets no',
        '  design card. `validate_design_candidate` refuses a proposal with no conditions,',
        '  and inventing one to fill a card would be the exact defect this revision',
        '  removed.',
        '',
    ])


# ---------------------------------------------------------------------------
# Phase 4
# ---------------------------------------------------------------------------

def phase4(results: dict) -> str:
    from sitewise.project1.routing_design_contract import CONTRACT_VERSION
    return '\n'.join([
        '# Phase 4 — routing-design prompt and structured output contract',
        '',
        'Prepared 2026-11-29. The prompt is **written and versioned**; it is **not',
        'registered for dispatch**. Those are different states and the module reports',
        'which one it is in (`is_registered()`), so "the prompt exists" cannot be read as',
        '"the prompt may be sent".',
        '',
        '## Identity',
        '',
        _table(['Field', 'Value'], [
            ['Prompt version', f'`{P.PROMPT_VERSION}`'],
            ['Contract version', f'`{CONTRACT_VERSION}`'],
            ['Proposed registry key', f'`{P.PROPOSED_PROMPT_KEY}`'],
            ['Registered', f'`{P.is_registered()}`'],
            ['Response schema', '`DesignCandidate.model_json_schema()`'],
        ]),
        '',
        '## What the prompt asks for',
        '',
        'Cause conditions over supplied facts, a logical operator, declared dependencies,',
        'routing effects, source references, measurement implications, scientific',
        'uncertainties, and — for every valid candidate — the five report fields the',
        'entrepreneur will read: design title, related questions and objectives, adaptive',
        'rule, research contribution, research limitation.',
        '',
        'It does **not** ask for an expected outcome. Asking for both the proposal and its',
        'marking would let one answer define its own evaluation.',
        '',
        '## What the contract refuses',
        '',
        _table(['Code', 'Refused because'], [
            ['`RD_CONTRACT_INVALID`', 'The answer is not the declared shape'],
            ['`RD_UNKNOWN_QUESTION`', 'It names a question this configuration does not carry'],
            ['`RD_UNKNOWN_OBJECTIVE` / `RD_OBJECTIVE_NOT_ELIGIBLE`',
             'It binds an objective that is absent or was rejected'],
            ['`RD_UNKNOWN_FACT`', 'It conditions on a fact the router does not compute'],
            ['`RD_VALUE_NOT_IN_DOMAIN`', 'The value cannot occur, so the rule can never fire'],
            ['`RD_OPERATOR_VALUE_MISMATCH`', 'The operator and the value list disagree'],
            ['`RD_NO_MEANINGFUL_DEPENDENCY`',
             'The condition is always true, or rests on a fact this instance fixes'],
            ['`RD_DEPENDENCY_UNDECLARED` / `RD_DEPENDENCY_OVERDECLARED`',
             'The declared dependencies are not the ones the conditions read'],
            ['`RD_SELF_DEPENDENCY`', 'A question is shown only when it has already been answered'],
            ['`RD_DUPLICATES_GOVERNED_RULE`',
             'The published manifest already gates this question on this fact'],
            ['`RD_ABSTENTION_CARRIES_RULES` / `RD_ABSTENTION_UNDOCUMENTED`',
             'An abstention is a different answer and cannot carry a proposal'],
            ['`RD_PRESENTATION_FIELDS_REQUIRED`',
             'A proposal the report cannot render would need its text written later'],
        ]),
        '',
        '## Why "no meaningful dependency" is a refusal and not a warning',
        '',
        'The directive forbids forcing an adaptive relationship where none exists. A rule',
        'conditioned on a fact that cannot vary in this configuration changes no decision;',
        'it passes every structural check and produces a card that claims a finding. Two',
        'scenarios exist only to prove the refusal: AR-LT-02 (undelivered stimulus) and',
        'AR-LT-11 (a policy flag held off).',
        '',
        '## Abort criterion',
        '',
        'The prompt is not revised to pass examples. If the twelve scenarios were scored',
        'and a formulation failed, the correction would have to change the *rule*, not the',
        'wording that produced it — and the corrected version would then be checked',
        'against held-out scenarios. That step is not reached in this round because Phase 5',
        'is blocked before dispatch.',
        '',
    ])


# ---------------------------------------------------------------------------
# Phase 5
# ---------------------------------------------------------------------------

def phase5(pre: dict) -> str:
    rows = [[g['gate'], _code(g['state']), _code(g.get('refusal_code') or '—'),
             g['evidence']] for g in pre['gates']]
    budget = pre['gates'][5]
    return '\n'.join([
        '# Phase 5 — cloud LLM evaluation preflight',
        '',
        f'Prepared 2026-11-29. **Verdict: {pre["verdict"]}.** No dispatch was attempted,',
        f'no provider call was made ({pre["provider_calls"]}), and no ledger row was',
        f'written ({pre["ledger_rows_written"]}).',
        '',
        '## The six conditions',
        '',
        _table(['Condition', 'State', 'Refusal code', 'Evidence'], rows),
        '',
        '## Budget reconciliation — why one document said 13 and this one says 12',
        '',
        f'Both numbers were correct when they were written, and the difference is not a',
        f'recalculation. The state file records **{budget["spent"]} attempts consumed of '
        f'{budget["authorized_limit"]}**, which leaves **{budget["remaining"]}**.',
        '',
        'Between the two readings of the same file, **attempt 38 was consumed by a',
        'different workstream** — `CP-08 synthetic QG research evaluation`, at',
        '`2026-11-28T23:12:06Z`. The attempt list is contiguous (`n` = 1…38, no gaps) and',
        f'`attempts_preserved` is {budget["attempts_preserved"]}, so nothing was lost or',
        'rewritten; the counter simply moved while the question was being asked.',
        '',
        'The earlier "13" was therefore correct at the time it was stated, and the "12" in',
        'this document is correct now. Recording the cause matters more than picking a',
        'number: a shared budget across workstreams is exactly the kind of value that goes',
        'stale between a plan and its execution, and a reconciliation that only says "12"',
        'would hide that another run can move it again.',
        '',
        f'`limit_matches_authorized` is `{budget["limit_matches_authorized"]}` — the state',
        f'limit and the authorised limit agree, so the remaining figure is not an artefact',
        'of a raised ceiling that was never recorded.',
        '',
        '**Budget is not the blocker.** The five calls this round would need — four',
        f'baselines plus one repeat, {SCN.DISPATCH_COUNT} in total — fit inside the '
        f'{budget["remaining"]} that remain. Reporting budget as the obstacle would have',
        'been easy and wrong.',
        '',
        '## Why this is a proof and not a description',
        '',
        'Each closed gate was tested by **calling the production predicate** with a',
        'well-formed input for the proposed purpose:',
        '',
        '- **Consent.** A grant is built through `build_consent`, its purpose is replaced',
        '  with the routing purpose, and its digest is **recomputed over the mutated',
        '  terms** so the refusal cannot be a tamper check firing first. `verify_consent`',
        '  still refuses it with `AI_PROCESSING_CONSENT_PURPOSE_MISMATCH`. The unmodified',
        '  BDJ grant is accepted by the same call (`control_refusal` is',
        f'  `{pre["gates"][0]["control_refusal"]}`), which is the control: the difference',
        '  is the purpose, not a malformed block.',
        '- **Disclosure.** `validate_synthetic` is called twice. With a synthetic data',
        '  class it refuses the purpose (`DISCLOSURE_PURPOSE_MISMATCH`); with a packet',
        '  classified as real entrepreneur declarations it refuses for want of an',
        f'  authorisation row (`{pre["gates"][1]["real_data_refusal_code"]}`). The packet',
        '  this pretest needs carries confirmed declarations, so it is the second refusal',
        '  that governs.',
        '- **Prompt identity.** The prompt has a version and a stable sha256, and is absent',
        '  from the dispatch registry.',
        '- **Execution authorisation.** Every on-disk artifact names a different purpose. An',
        '  authorisation is not transferable: the QG artifacts bind a QG fingerprint and a',
        '  QG scenario, and reusing one would attribute a routing evaluation to a',
        '  question-generation approval.',
        '',
        '## What is not the blocker',
        '',
        f'- **Model identity** is open: endpoint `{pre["gates"][3]["endpoint"]}`, model',
        f'  `{pre["gates"][3]["model"]}`, credential present.',
        f'- **Budget** is open: {budget["remaining"]} of {budget["authorized_limit"]}',
        '  attempts remain (see the reconciliation above).',
        '',
        'The four gates that are closed are closed for governance reasons, and no amount',
        'of remaining budget changes that.',
        '',
        '## What would unblock it',
        '',
        _table(['Step', 'What it is', 'Who decides', 'Prepared in'], [
            ['1', 'A processing-purpose consent for a routing-design evaluation, with its '
                  'own version constant and its own grant record',
             'Owner — a new purpose, not a widened one',
             '`PHASE5_SYNTHETIC_PURPOSE.md`'],
            ['2', 'A disclosure stage and purpose in `disclosure.py`, plus the packet '
                  'schema version it expects', 'Owner + implementation',
             '`PHASE5_SYNTHETIC_PURPOSE.md`'],
            ['3', 'A `RealDataAuthorization`-style artifact for the exact context digest '
                  'and prompt hash, or a synthetic packet that contains no confirmed '
                  'declaration', 'Owner', '`PHASE5_SYNTHETIC_PURPOSE.md`'],
            ['4', 'The prompt key added to `PROMPTS`', 'Owner + implementation',
             '`PHASE4_PROMPT_REGISTRATION.md`'],
            ['5', 'The authorisation decision for the four baseline calls and one repeat',
             'Owner', '`PHASE5_OWNER_AUTHORIZATION.md`'],
        ]),
        '',
        'The directive says to stop when authorisation is incomplete and report precisely',
        'what is missing. This is that report.',
        '',
        '## Distinguishing cloud execution from simulated results',
        '',
        'Every result in this round carries `answer_origin =',
        f'`{SCN.ANSWER_ORIGIN}``. The candidates are authored conformance fixtures written',
        'from the reference rules; they are not provider output. The harness is built so a',
        'real model answer would be scored by the same two functions and would be',
        'distinguishable by that field alone.',
        '',
    ])


# ---------------------------------------------------------------------------
# Phase 8 — checkpoint register
# ---------------------------------------------------------------------------

#: Which round-level defect each scenario exposed. A scenario that found nothing
#: is not less valuable; these are the ones that did.
_SCENARIO_DEFECTS = {
    'AR-LT-03': ('D-1', 'IN with one value was refused'),
    'AR-LT-04': ('D-1', 'IN with one value was refused'),
    'AR-LT-05': ('D-1', 'IN with one value was refused'),
    'AR-LT-07': ('D-8', 'reference asserted a dependency the stem does not support'),
    'AR-LT-08': ('D-6', 'scenario tested a rule the reconciliation withdrew'),
    'AR-LT-09': ('D-3', 'cycle check raised NameError'),
    'AR-LT-11': ('D-5', 'context exposed a question the configuration does not select'),
    'AR-LT-12': ('D-2, D-3', 'source-ref pattern; cycle check'),
}


def checkpoint(results: dict, pre: dict) -> str:
    rows = []
    for s in results['scenarios']:
        codes = ', '.join(v['code'] or 'ACCEPTED' for v in s['validations'])
        expected = s['expected']
        exp = (f'refuse `{expected["code"]}`' if expected['kind'] == 'REFUSED'
               else ('accepted, match=' + str(expected.get('match', True))
                     if expected['kind'] == 'ACCEPTED'
                     else f'{expected["conflicts"]} conflict(s), {expected["cycles"]} cycle(s)'))
        actual = (f'{codes}' + (f'; scores {[x["match"] for x in s["scores"]]}'
                                if s['scores'] else ''))
        defect = _SCENARIO_DEFECTS.get(s['scenario_id'], ('—', '—'))
        rows.append([f'`{s["scenario_id"]}`', f'{s["case"]} / config `{s["configuration_id"]}`',
                     exp, actual, 'NONE — no dispatch',
                     _code(s['verdict']), defect[0], defect[1],
                     '`tests/project1/test_routing_design_contract.py`', 'E2',
                     'Phase 5 blocked'])
    call_rows = []
    for c in results['baseline_calls']:
        call_rows.append([f'`{c["call_id"]}`', c['label'], f'`{c["configuration_id"]}`',
                          ', '.join(f'`{q}`' for q in c['selected_questions']) or '—',
                          f'`{c["prompt_sha256"][:16]}…`',
                          'yes' if c['prompt_registered'] else '**no**',
                          '**not executed**' if not c['executed'] else c['execution_id']])
    for c in results['repeatability']:
        call_rows.append([f'`{c["call_id"]}`', c['label'], f'`{c["configuration_id"]}`',
                          f'repeat of `{c["repeat_of"]}`', '—', '**no**',
                          '**not executed**' if not c['executed'] else c['execution_id']])
    phase_rows = [
        ['P1', 'Requirements reconciliation', 'All identifiers recovered, none redefined',
         'Recovered; 4 findings recorded', 'NONE', '`RECONCILED`', '—', '—',
         '—', 'E1', 'R-1 mapping gap'],
        ['P2', 'Four configurations A–D', 'All five formats, contract-valid',
         f'{len(FIX.TEST_QUESTIONS)} questions, {len(FIX.TEST_OBJECTIVES)} objectives, '
         '5/5 formats, 1 selected per objective', 'NONE', '`CONTRACT_VALID`', 'D-5', '—',
         'negative control on band gap; selection cap', 'E2', '—'],
        ['P3', 'Independent reference', 'Authored without model output',
         f'{len(REF.REFERENCE_RULES)} rules (one per question), 12 scenarios', 'NONE',
         '`AUTHORED`', 'D-7, D-8', 'three dependencies withdrawn',
         '`test_the_reference_does_not_import_the_contract`', 'E1',
         '3 rules await owner review'],
        ['P4', 'Prompt and contract', 'Versioned prompt, enforced contract',
         f'`{P.PROMPT_VERSION}` not registered', 'NONE', '`IMPLEMENTED`', '—', '—',
         'contract tests', 'E2', 'registration is an owner act'],
        ['P5', 'Cloud evaluation', 'Twelve AR-LT scenarios executed on the provider',
         f'{pre["verdict"]}: 4 gates closed', 'NONE', '`BLOCKED`',
         'no routing-design purpose, stage, prompt key or authorisation exists', '—',
         'preflight proves each refusal', 'E1',
         '**consent, disclosure, prompt, authorisation**'],
        ['P6', 'Implementation', 'Context builder, adapter, validators, persistence, adoption',
         'builder + validators + evaluators only', 'NONE', '`PARTIAL`',
         'persistence and adoption not built', 'deferred to Phase 5',
         'contract tests', 'E2', 'conditional on P5'],
        ['P7', 'Frontend and report', 'Design cards in the entrepreneur report',
         f'{len(results["reference_cards"])} conditional cards, '
         f'{len(results["unconditional_questions"])} questions with no card',
         'NONE', '`PARTIAL`', '—', '—',
         '`design_cards.html`', 'E1', 'conditional on P5'],
        ['P8', 'Final verification', 'Regression plus reconciled oracles',
         f'{results["summary"]["pass"]}/{results["summary"]["scenarios"]} scenarios, '
         f'{results["catalogue"]["cases"]} cases', 'NONE', '`PASS (scoped)`', '—', '—',
         'see below', 'E2', 'E3/E4 not claimed'],
    ]
    return '\n'.join([
        '# Checkpoint register',
        '',
        'Prepared 2026-11-29, revised after the scientific reconciliation. One row per',
        'scenario, one per phase and one per authorised call. **No row claims cloud',
        'execution**, because none occurred.',
        '',
        '## Scenarios',
        '',
        _table(['Requirement', 'Input configuration', 'Expected', 'Actual',
                'Cloud identity', 'Validation', 'Defect', 'Correction',
                'Regression evidence', 'Level', 'Blocker'], rows),
        '',
        '## Authorised calls — prepared, not executed',
        '',
        _table(['Call', 'Configuration', 'Config ID', 'Selected questions',
                'Prompt sha256', 'Registered', 'Execution identity'], call_rows),
        '',
        'The prompt hash is computed from a real context, so the authorisation document',
        'cannot approve a hash that no longer matches the prompt it describes. Every call',
        'carries `executed = False`; a prepared call is not a call that ran, and the two',
        'are kept in different fields for that reason.',
        '',
        '## Phases',
        '',
        _table(['Phase', 'Requirement', 'Expected', 'Actual', 'Cloud identity',
                'Validation', 'Defect', 'Correction', 'Regression evidence', 'Level',
                'Blocker'], phase_rows),
        '',
        '## Defects found and corrected in this round',
        '',
        _table(['ID', 'Defect', 'Correction', 'Evidence'], [
            ['D-1', '`IN` with a single value was refused as `RD_OPERATOR_VALUE_MISMATCH`, '
                    'so a natural formulation (`IN [\'SUBSTANTIVE_NONZERO\']`) could not be '
                    'expressed and had to be rewritten as `EQ` — adding a rewrite step that '
                    'changed nothing',
             'Cardinality relaxed to at least one value; the always-true check still '
             'catches the degenerate case',
             'AR-LT-03…05 validate'],
            ['D-2', '`GOVERNED:TESTQ-A3-2_ANSWER` was refused as `RD_SOURCE_REF_INVALID` '
                    'because the source-ref pattern allowed no hyphen',
             'Pattern widened to `[A-Z0-9_-]+`',
             'AR-LT-12 validates'],
            ['D-3', '`_cycles` referenced a comprehension variable outside its scope and '
                    'raised `NameError` on the first multi-candidate evaluation',
             'Edges built explicitly per candidate',
             'AR-LT-09/12 pass'],
            ['D-4', 'The self-dependency test asserted on a fixture that triggers '
                    '`RD_DEPENDENCY_UNDECLARED` first, so it would have passed a validator '
                    'with no self-dependency check at all',
             'Test rewritten to read the question\'s own answer, which is the only shape '
             'that is genuinely a self-dependency',
             'tests pass'],
            ['D-5', '`build_context` exposed the objective\'s **whole candidate bank**, so a '
                    'proposal could gate a question the configuration does not select — a '
                    'rule validating against a context no respondent ever sees',
             'Context now exposes only the selected question per objective '
             '(`F.selections()`), matching DD-186 and `qg_active_question`',
             'AR-LT-11 refused with `RD_UNKNOWN_QUESTION` until retargeted to `D-ALT`, '
             'which is the check working'],
            ['D-6', 'AR-LT-08 was written to test "two conflicting proposals" on the '
                    'travel-time question. After the reconciliation made that question '
                    '`UNCONDITIONAL`, both candidates would have been scored wrong for a '
                    'reason the scenario did not name, so it would have passed while '
                    'testing nothing',
             'Retitled to "a dependency the stem does not support" with one candidate and '
             '`expect match=False`; the conflict case is now AR-LT-09\'s alone',
             'AR-LT-08 PASS with `expected_outcome = UNCONDITIONAL`'],
            ['D-7', 'Five `ReferenceRule` prose fields were one-element **tuples** because of '
                    'a trailing comma inside wrapped parentheses, surfacing three modules '
                    'away as `RD_CONTRACT_INVALID` about a field that looked correct in the '
                    'source',
             '`ReferenceRule.__post_init__` coerces tuple-valued prose fields to strings, '
             'so the failure is local and cannot change a value that was already a string',
             'reference cards build'],
            ['D-8', 'The reference asserted five routing dependencies. Three were '
                    'scientifically wrong: they conditioned a *visit*, a *stated '
                    'willingness* and an *ordinal attitude* on a *purchase* fact, silently '
                    'redefining the population each construct describes. No structural '
                    'validator can catch this — every one of them passed every check',
             'Three dependencies withdrawn; each records a `counter_argument` and '
             '`owner_review_required=True` because the judgement is the owner\'s to '
             'overturn, not the register\'s to bury',
             '`PHASE3_REFERENCE_REGISTER.md` withdrawn-dependency table'],
        ]),
        '',
        '## Regression evidence',
        '',
        '- `tests/project1/test_routing_design_contract.py` — run through',
        '  `tools/p2_isolated_test_runner_20261122.py --db project1_pg18_migrated_tests`.',
        f'- `scripts/run_routing_design_pretest.py` — '
        f'{results["summary"]["pass"]}/{results["summary"]["scenarios"]} scenarios PASS.',
        '- `scripts/routing_design_preflight.py` — verdict `BLOCKED`, 4 gates closed.',
        '- The 18/18 routing retest is unchanged and remains the E2 evidence for the',
        '  governed fixed core.',
        '',
        '## What is explicitly not claimed',
        '',
        '- **E3** — no normal-application observation of this mechanism exists; there is no',
        '  routing-design route, table or UI to observe.',
        '- **E4** — owner acceptance is not claimed and cannot be, for a blocked phase.',
        '- **Model agreement** — no model was asked, so nothing here says a model would',
        '  produce these proposals. It says the validator and scorer discriminate.',
        '- **Coverage** — `TEST-OBJ-*` raises no objective coverage number.',
        '',
    ])


# ---------------------------------------------------------------------------
# Results document
# ---------------------------------------------------------------------------

def results_md(results: dict) -> str:
    s = results['summary']
    rows = []
    for r in results['scenarios']:
        codes = ', '.join(f'`{v["code"]}`' if v['code'] else 'ACCEPTED'
                          for v in r['validations'])
        scores = '; '.join(
            f'{x["rule_id"]}: {x["expected_outcome"]} → {x["observed_effect"]}'
            f'{" ✓" if x["match"] else " ✗"}'
            for x in r['scores']) or '—'
        rows.append([f'`{r["scenario_id"]}`', r['case'], codes, scores,
                     _code(r['verdict'])])
    return '\n'.join([
        '# AR-LT pretest results',
        '',
        f'Generated from `pretest_results.json`. **{s["pass"]}/{s["scenarios"]} scenarios',
        f'PASS.** Answer origin: `{results["answer_origin"]}` — these are authored',
        'conformance fixtures, not model output.',
        '',
        _table(['Scenario', 'Case', 'Validation', 'Score against reference', 'Verdict'],
               rows),
        '',
        '## Reading the scores',
        '',
        'A ✓ means the proposal\'s *applied* effect equalled the reference\'s expected',
        'effect. A ✗ is not a harness failure: AR-LT-07 and AR-LT-08 are designed to',
        'produce one, and those scenarios pass because the mismatch was detected.',
        '',
        '## The finding worth carrying forward',
        '',
        '**AR-LT-07.** A respondent refuses the spend question, so `Q04_ANSWER` is',
        '`REFUSED`. The reference withholds the time-of-day item: a refusal is not a',
        'purchase frequency. A proposal written as `Q04_ANSWER NE \'ZERO\'` is satisfied by',
        '`REFUSED`, so it admits the item. The proposal is structurally valid, passes',
        'every scenario the 18/18 retest exercises, and is scientifically wrong.',
        '',
        'This is only visible because the fact domain was derived from the contract\'s',
        '`option_to_state_map` rather than typed as the three values the retest happened',
        'to produce. A hand-written domain would have made the defect invisible and the',
        'proposal would have scored 100%.',
        '',
        '## The second finding, and the more uncomfortable one',
        '',
        '**AR-LT-08.** `TESTQ-A3-1` asks how long a respondent *would be willing* to',
        'travel. A proposal gating it on `Q04_ANSWER IN (\'SUBSTANTIVE_NONZERO\')` passes',
        'every structural check the contract makes: the fact exists, the value is in its',
        'domain, the dependency is declared, the objective is eligible, and the rule does',
        'not restate a governed gate. It is still wrong. It converts a stated tolerance',
        'into a property of existing buyers, and biases the catchment estimate towards',
        'the people who already come — the opposite of what a catchment question is for.',
        '',
        'Nothing in the validator can catch that, and nothing in the retest could have.',
        'It was caught by re-reading the stems, which withdrew three of the five',
        'dependencies this register originally asserted. The scenario exists so that',
        '"structurally valid" can never be read as "acceptable", and so the defect class',
        'has a regression test rather than a paragraph.',
        '',
        '## What the run does not establish',
        '',
        '- It does not evaluate a cloud model. No dispatch occurred (see',
        '  `PHASE5_PREFLIGHT.md`).',
        '- It does not establish that these rules should be adopted. A proposal agreeing',
        '  with the reference is a correctness signal about the validator, not a',
        '  scientific acceptance.',
        '- It does not change any fielding, publication or approval state.',
        '',
    ])


# ---------------------------------------------------------------------------
# Design cards (Phase 7 preview)
# ---------------------------------------------------------------------------

def _font(name: str) -> str:
    data = (FONTS / name).read_bytes()
    return base64.b64encode(data).decode('ascii')


def design_cards(results: dict) -> str:
    # The preview shows the *reference* design, not a candidate: a candidate
    # that disagrees with the reference is not presentable, and one that agrees
    # would only restate it. See ``_reference_cards`` in the runner.
    cards = results['reference_cards']
    unconditional = results['unconditional_questions']

    blocks = []
    for card in cards:
        qs = ''.join(
            f'<li><span class="qid">{q["question_id"]}</span>'
            f'<span class="qstem">{q["stem"]}</span>'
            f'<span class="fmt">{q["response_format"].replace("_", " ").lower()}</span></li>'
            for q in card['related_questions'])
        objs = ''.join(f'<span class="obj">{o}</span>' for o in card['related_objectives'])
        blocks.append(f"""
      <article class="card">
        <header>
          <span class="tag">Pretest reference</span>
          <span class="cid">{card['configuration_id']} · {card['candidate_id']}</span>
        </header>
        <h2>{card['design_title']}</h2>
        <div class="row"><h3>Related questions and objectives</h3>
          <ul class="qs">{qs}</ul>
          <div class="objs">{objs}</div>
        </div>
        <div class="row"><h3>Adaptive rule</h3>
          <p class="rule">{card['adaptive_rule']}</p>
        </div>
        <div class="two">
          <div class="row"><h3>Research contribution</h3>
            <p>{card['research_contribution']}</p></div>
          <div class="row"><h3>Research limitation</h3>
            <p>{card['research_limitation']}</p></div>
        </div>
        <footer>{card['note']}</footer>
      </article>""")

    # A question the reference says has no dependency gets no adaptive card.
    # Showing it as one would be inventing the rule the reconciliation removed;
    # omitting it would hide that three of five questions have no design.
    no_rule = ''.join(f"""
      <article class="card none">
        <header>
          <span class="tag tag-none">No adaptive design</span>
          <span class="cid">{u['configuration_id']} · {u['question_id']}</span>
        </header>
        <h2>{u['design_title']}</h2>
        <div class="row"><h3>Why there is no rule</h3>
          <p>{u['rationale']}</p>
        </div>
        <div class="row"><h3>The case for a rule anyway</h3>
          <p>{u['counter_argument']}</p>
        </div>
        <footer>Asked of everyone screened in. The owner may overrule this; a rule
          would then have to be argued for, not defaulted to.</footer>
      </article>""" for u in unconditional)

    return """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Adaptive design cards — pretest projection</title>
<style>
@font-face{font-family:Archivo;src:url(data:font/ttf;base64,__REG__) format('truetype');
  font-weight:400;font-display:swap}
@font-face{font-family:Archivo;src:url(data:font/ttf;base64,__SEMI__) format('truetype');
  font-weight:600;font-display:swap}
@font-face{font-family:Archivo;src:url(data:font/ttf;base64,__BOLD__) format('truetype');
  font-weight:700;font-display:swap}
:root{
  --background:#e8eef6; --surface:#ffffff; --surface-2:#f6f9fc;
  --text:#0f172a; --muted:#5a6b82; --faint:#8798ad;
  --action:#1d4ed8; --accent:#3b82f6; --success:#0d9488; --success-ink:#0f766e;
  --warning:#b45309; --line:#dbe4ef; --line-soft:#eaf0f7;
  --r-sm:10px; --r-md:12px; --r-lg:16px; --r-xl:20px;
  --shadow-sm:0 1px 2px rgba(15,23,42,.06),0 1px 3px rgba(15,23,42,.04);
  --shadow-md:0 4px 12px rgba(15,23,42,.07),0 2px 4px rgba(15,23,42,.04);
}
*{box-sizing:border-box}
body{margin:0;background:var(--background);color:var(--text);
  font-family:Archivo,system-ui,-apple-system,Segoe UI,sans-serif;
  font-size:14px;line-height:1.55;-webkit-font-smoothing:antialiased}
.page{max-width:1080px;margin:0 auto;padding:40px 28px 72px}
.masthead{margin-bottom:28px}
.eyebrow{font-size:11px;letter-spacing:.1em;text-transform:uppercase;
  color:var(--faint);font-weight:600;margin-bottom:10px}
h1{font-size:26px;line-height:1.25;margin:0 0 10px;font-weight:700;letter-spacing:-.01em}
.lede{color:var(--muted);max-width:66ch;margin:0 0 16px}
.banner{display:flex;gap:10px;align-items:flex-start;background:#fff7ed;
  border:1px solid #fed7aa;border-left:3px solid var(--warning);
  border-radius:var(--r-sm);padding:12px 14px;font-size:13px;color:#7c3f0a;
  max-width:76ch}
.banner b{color:#8a3f06}
.card{background:var(--surface);border:1px solid var(--line);border-radius:var(--r-lg);
  box-shadow:var(--shadow-sm);padding:22px 24px;margin-bottom:18px}
.card.none{border-style:dashed;background:var(--surface-2)}
.tag-none{color:var(--warning);background:#fff7ed;border-color:#fed7aa}
.section{margin:34px 0 14px}
.section h2{font-size:15px;font-weight:600;margin:0 0 6px;letter-spacing:-.005em}
.section p{color:var(--muted);margin:0;max-width:70ch;font-size:13px}
.card header{display:flex;align-items:center;justify-content:space-between;
  margin-bottom:10px}
.tag{font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;
  color:var(--success-ink);background:#ecfdf5;border:1px solid #a7f3d0;
  border-radius:999px;padding:3px 9px}
.cid{font-size:11px;color:var(--faint);font-family:ui-monospace,SFMono-Regular,Menlo,monospace}
.card h2{font-size:19px;line-height:1.3;margin:0 0 16px;font-weight:600;letter-spacing:-.005em}
.row{margin-bottom:16px}
.row h3{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--faint);
  font-weight:600;margin:0 0 7px}
.row p{margin:0;color:var(--muted)}
.rule{color:var(--text)!important;background:var(--surface-2);border:1px solid var(--line-soft);
  border-radius:var(--r-sm);padding:11px 13px;font-size:13.5px}
.qs{list-style:none;margin:0 0 10px;padding:0}
.qs li{display:flex;gap:10px;align-items:baseline;padding:7px 0;
  border-bottom:1px solid var(--line-soft);font-size:13px}
.qs li:last-child{border-bottom:none}
.qid{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:11.5px;
  color:var(--action);font-weight:600;flex:0 0 auto}
.qstem{flex:1 1 auto;color:var(--text)}
.fmt{font-size:10px;letter-spacing:.05em;color:var(--faint);text-transform:uppercase;
  flex:0 0 auto}
.objs{display:flex;gap:6px;flex-wrap:wrap}
.obj{font-size:11.5px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;
  background:#eff6ff;border:1px solid #bfdbfe;color:#1e40af;border-radius:999px;
  padding:2px 9px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.card footer{border-top:1px solid var(--line-soft);margin-top:4px;padding-top:12px;
  font-size:11.5px;color:var(--faint)}
.foot{margin-top:30px;font-size:12px;color:var(--faint);max-width:74ch}
@media (max-width:760px){.two{grid-template-columns:1fr}.page{padding:24px 16px 48px}}
</style></head>
<body><div class="page">
  <div class="masthead">
    <div class="eyebrow">Adaptive questionnaire design · pretest projection</div>
    <h1>What an entrepreneur would see for each design candidate</h1>
    <p class="lede">Five fields per card: the design title, the questions and objectives
      it relates to, the adaptive rule in one sentence, what it contributes, and what it
      cannot support. The clause table, the fact vector and the coverage matrix are
      technical verification evidence and are deliberately not shown here.</p>
    <div class="banner"><span>⚠</span><div><b>Pretest reference, not adopted rules.</b>
      These cards are projected from the independent reference rules, not from a cloud
      model. No rule has been adopted and no model was asked. Fielding and publication
      remain disabled.</div></div>
  </div>
  <div class="section">
    <h2>Questions with an adaptive design</h2>
    <p>A rule exists only where the question's own construct cannot be reported without
      the fact it depends on.</p>
  </div>
__CARDS__
  <div class="section">
    <h2>Questions with no adaptive design</h2>
    <p>Three of the five synthetic questions are asked of everyone screened in. Their
      first-draft rules were withdrawn because each would have measured a different
      population than its stem describes. They are shown here rather than omitted,
      because "no rule" is a finding.</p>
  </div>
__NORULE__
  <p class="foot">Generated from <code>pretest_results.json</code>. Status on every card
  is <code>PRETEST_CANDIDATE_NOT_ADOPTED</code>; <code>fielding_authorized</code> is false.
  No cloud execution occurred in producing this page.</p>
</div></body></html>
""".replace('__CARDS__', ''.join(blocks)) \
   .replace('__NORULE__', no_rule) \
   .replace('__REG__', _font('Archivo-Regular.ttf')) \
   .replace('__SEMI__', _font('Archivo-SemiBold.ttf')) \
   .replace('__BOLD__', _font('Archivo-Bold.ttf'))


def main() -> int:
    results = _load('pretest_results.json')
    pre = _load('phase5_preflight.json')

    (OUT / 'PHASE1_RECONCILIATION.md').write_text(phase1(results), encoding='utf-8')
    (OUT / 'PHASE2_TEST_CONFIGURATIONS.md').write_text(phase2(results), encoding='utf-8')
    (OUT / 'PHASE3_REFERENCE_REGISTER.md').write_text(phase3(results), encoding='utf-8')
    (OUT / 'PHASE4_PROMPT.md').write_text(phase4(results), encoding='utf-8')
    (OUT / 'PHASE5_PREFLIGHT.md').write_text(phase5(pre), encoding='utf-8')
    (OUT / 'PRETEST_RESULTS.md').write_text(results_md(results), encoding='utf-8')
    (OUT / 'CHECKPOINT_REGISTER.md').write_text(checkpoint(results, pre), encoding='utf-8')
    (OUT / 'design_cards.html').write_text(design_cards(results), encoding='utf-8')
    print('wrote 8 documents to', OUT)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
