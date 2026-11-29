#!/usr/bin/env python3
"""Run the AR-LT-01..12 pretest against the independent reference.

What this does
--------------
1. Builds the same ``cq-manifest/1`` DTO the 18/18 retest used, through the same
   module — so the fixed-core outcome in every scenario is produced by
   ``cq_runtime.route()`` and not by a second implementation.
2. Builds a ``DesignContext`` for each configuration from the sealed contract,
   the candidate policy and the manifest.
3. Validates each authored candidate answer with the real contract validator.
4. Scores every accepted candidate against ``routing_design_reference``.
5. Records the expected outcome *computed from the reference*, the actual
   outcome, and a verdict per scenario.

What this does not do
---------------------
* It does not call a provider. ``ANSWER_ORIGIN`` in the output says
  ``AUTHORED_CONFORMANCE_FIXTURE`` so no result can be mistaken for model
  output or cloud evidence.
* It does not write to a database, a release or a campaign.

Usage
-----
    python scripts/run_routing_design_pretest.py [--out DIR]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_fixtures as FIX  # noqa: E402
from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1 import routing_design_comparison as CMP  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_contract import (  # noqa: E402
    evaluate_candidates, project_design_card, validate_design_candidate,
)

DEFAULT_OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'


def _load_retest():
    """Import the 18/18 harness so both rounds build the same manifest."""
    path = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
    spec = importlib.util.spec_from_file_location('_retest18', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _fact_vector(step_facts: dict, additional_answers: dict) -> dict:
    """The governed fact vector plus one fact per additional question.

    An additional question's fact is its option code, or ``NOT_ANSWERED``. No
    semantic class is derived — see ``routing_design_context``.
    """
    facts = dict(step_facts)
    for question_id in FIX_QUESTION_IDS:
        value = additional_answers.get(question_id)
        if not value:
            facts[f'{question_id}_ANSWER'] = 'NOT_ANSWERED'
        elif isinstance(value, (list, tuple)):
            facts[f'{question_id}_ANSWER'] = ('+'.join(str(v) for v in value)
                                              if len(value) > 1 else str(value[0]))
        else:
            facts[f'{question_id}_ANSWER'] = str(value)
    return facts


FIX_QUESTION_IDS = tuple(q.question_id for q in FIX.TEST_QUESTIONS)


def _reference_cards(retest, contract, policy) -> tuple[list[dict], list[dict]]:
    """Project the independent reference rules for the report preview.

    The card preview shows the *reference* design, not a candidate: a candidate
    that disagrees with the reference is not presentable, and a candidate that
    agrees with it would only restate it. Building the card from the rule keeps
    the projection honest and makes the five report fields independently
    authored rather than lifted from a model's wording.

    Returns ``(cards, unconditional)``. A question the reference says has no
    dependency gets **no card** — ``validate_design_candidate`` refuses a
    proposal with no conditions, and inventing a rule to fill the card would be
    the exact defect the reconciliation removed. Those questions are returned
    separately so the preview can say so plainly instead of omitting them.
    """
    cards, unconditional = [], []
    seen: set[str] = set()
    for configuration_id in ('B', 'C', 'D', 'D-ALT'):
        manifest = retest.build_manifest(
            contract, policy, q02_policy='ELIGIBLE_ONLY', optional_context=False,
            delivered=SCN.ALL_STIMULI, version=f'ref-{configuration_id}')
        context = build_context(configuration_id, contract=contract, policy=policy,
                                manifest=manifest)
        for question in context.questions:
            if question.origin != 'TEST_ONLY' or question.question_id in seen:
                continue
            seen.add(question.question_id)
            rule_obj = REF.rule_for_question(question.question_id)
            if rule_obj.unconditional:
                unconditional.append({
                    'rule_id': rule_obj.rule_id,
                    'question_id': rule_obj.question_id,
                    'objective_id': rule_obj.objective_id,
                    'response_format': question.response_format,
                    'stem': question.stem,
                    'design_title': rule_obj.design_title,
                    'rationale': rule_obj.rationale,
                    'counter_argument': rule_obj.counter_argument,
                    'owner_review_required': rule_obj.owner_review_required,
                    'configuration_id': configuration_id,
                })
                continue
            deps = sorted({context.fact(f).question_id for f, _o, _v in rule_obj.conditions
                           if context.fact(f).question_id})
            raw = {
                'candidate_id': rule_obj.rule_id.replace('REF-', 'DESIGN-'),
                'decision': 'PROPOSE',
                'design_title': rule_obj.design_title,
                'related_objectives': [rule_obj.objective_id],
                'related_questions': [rule_obj.question_id],
                'cause_conditions': [
                    {'fact': f, 'operator': o, 'values': list(v),
                     'source_ref': f'GOVERNED:{f}'} for f, o, v in rule_obj.conditions],
                'logical_operator': rule_obj.logical_operator,
                'declared_dependencies': deps,
                'routing_effects': [{'question_id': rule_obj.question_id, 'effect': 'ADMIT'}],
                'source_references': [f'GOVERNED:{f}' for f, _o, _v in rule_obj.conditions],
                'measurement_implications': rule_obj.measurement_implication,
                'scientific_uncertainties': rule_obj.uncertainty,
                'research_contribution': rule_obj.research_contribution,
                'research_limitation': rule_obj.research_limitation,
            }
            cand = validate_design_candidate(raw, context)
            card = project_design_card(cand, context)
            card['configuration_id'] = configuration_id
            card['rule_id'] = rule_obj.rule_id
            card['source'] = 'INDEPENDENT_REFERENCE'
            cards.append(card)
    return cards, unconditional


def _baseline_calls(retest, contract, policy) -> list[dict]:
    """The four authorised-call requests, with the identity each would carry.

    The prompt hash is computed from a real context rather than written down, so
    the authorisation document cannot approve a hash that no longer matches the
    prompt it describes.
    """
    out = []
    for call in SCN.BASELINE_CALLS:
        manifest = retest.build_manifest(
            contract, policy, q02_policy=call['q02_policy'],
            optional_context=call['optional_context'], delivered=call['delivered'],
            version=f"baseline-{call['call_id']}")
        context = build_context(call['configuration_id'], contract=contract,
                                policy=policy, manifest=manifest)
        prompt = P.build_prompt(context)
        out.append({
            'call_id': call['call_id'],
            'configuration_id': call['configuration_id'],
            'configuration_title': FIX.CONFIGURATION_TITLES[call['configuration_id']],
            'label': call['label'],
            'intent': call['intent'],
            'additional_objectives': [o.objective_id for o in context.additional_objectives],
            'selected_questions': [q.question_id for q in context.questions
                                   if q.origin == 'TEST_ONLY'],
            'context_digest': prompt['context_digest'],
            'prompt_version': prompt['prompt_version'],
            'prompt_sha256': prompt['prompt_sha256'],
            'prompt_registered': prompt['registered'],
            'executed': call['executed'],
            'execution_id': call['execution_id'],
        })
    return out



def run(out_dir: Path) -> dict:
    retest = _load_retest()
    contract, sha, nbytes, spec, candidate_policy, policy = retest.load_inputs()

    results = []
    for scn in SCN.SCENARIOS:
        config = scn['configuration_id']
        manifest = retest.build_manifest(
            contract, policy,
            q02_policy=scn['q02_policy'],
            optional_context=scn['optional_context'],
            delivered=scn['delivered'],
            version=f"design-{scn['scenario_id']}",
        )
        path = retest.run_path(manifest, policy, scn['answers'], scn['scenario_id'])
        last = path['steps'][-1]
        facts = _fact_vector(last['facts_final'], scn['additional_answers'])
        # ``facts_override`` lets a scenario present a value the manifest alone
        # cannot produce: a readiness fact that is false, or one that has no
        # value yet because the interview is still in progress. ``None`` means
        # "absent", which is how ``evaluate_rule`` sees an undecided input —
        # distinct from ``False``, which is a decided negative.
        for key, value in (scn.get('facts_override') or {}).items():
            if value is None:
                facts.pop(key, None)
            else:
                facts[key] = value

        eligible_objectives = tuple(
            o for o, _q in FIX.CONFIGURATIONS[config]
            if o not in set(scn['rejected_objectives']))
        context = build_context(config, contract=contract, policy=policy,
                                manifest=manifest,
                                additional_objective_ids=eligible_objectives)

        validations, scores, comparisons, structure = [], [], [], None
        accepted = []
        for raw in scn['candidates']:
            try:
                cand = validate_design_candidate(raw, context)
            except Exception as exc:  # WorkflowHeld carries the reason code
                validations.append({'candidate_id': raw.get('candidate_id'),
                                    'outcome': 'REFUSED',
                                    'code': str(exc) or type(exc).__name__})
                continue
            validations.append({'candidate_id': cand.candidate_id, 'outcome': 'ACCEPTED',
                                'code': None})
            accepted.append(cand)

        cards = []
        if accepted:
            for cand in accepted:
                if cand.decision == 'PROPOSE':
                    card = project_design_card(cand, context)
                    card['scenario_id'] = scn['scenario_id']
                    card['configuration_id'] = config
                    cards.append(card)
            for rule_id in scn['subject_rule_ids']:
                rule_obj = REF.rule(rule_id)
                for cand in accepted:
                    scores.append(REF.score_candidate(cand, rule_obj, facts))
                    # The corrected comparison runs alongside the effect-only
                    # score, not instead of it. The effect score is the authored
                    # conformance oracle this catalogue was built on and is kept
                    # as a regression baseline; the comparison adds the
                    # condition-set finding D-18 was missing. Keeping both means
                    # a change in one is visible rather than averaged away.
                    comparisons.append({
                        'rule_id': rule_id,
                        'candidate_id': cand.candidate_id,
                        **CMP.compare_candidate(cand, rule_obj, facts=facts,
                                                facts_spec=context.facts),
                    })
            structure = evaluate_candidates(accepted, context)

        verdict, detail = _judge(scn['expect'], validations, scores, structure)

        fixed_core = {
            'halt_kind': last.get('halt_kind'),
            'asked': [s.get('answer', {}).get('question_id') for s in path['steps']
                      if s.get('answer')],
            'shown': [d['question_id'] for d in last['decisions'] if d['verdict'] == 'SHOWN'],
            'withheld': {d['question_id']: d['reason'] for d in last['decisions']
                         if d['verdict'] != 'SHOWN'},
            'fact_vector': facts,
        }

        results.append({
            'scenario_id': scn['scenario_id'],
            'title': scn['title'],
            'case': scn['case'],
            'configuration_id': config,
            'configuration_title': FIX.CONFIGURATION_TITLES[config],
            'rejected_objectives': list(scn['rejected_objectives']),
            'context_digest': context.digest(),
            'fixed_core': fixed_core,
            'validations': validations,
            'scores': scores,
            'comparisons': comparisons,
            'structure': structure,
            'design_cards': cards,
            'expected': scn['expect'],
            'actual': detail,
            'verdict': verdict,
            'why': scn['why'],
        })

    summary = {
        'scenarios': len(results),
        'pass': sum(1 for r in results if r['verdict'] == 'PASS'),
        'fail': sum(1 for r in results if r['verdict'] != 'PASS'),
        'by_case': {},
    }
    for r in results:
        slot = summary['by_case'].setdefault(r['case'], {'pass': 0, 'fail': 0})
        slot['pass' if r['verdict'] == 'PASS' else 'fail'] += 1

    reference_cards, unconditional_questions = _reference_cards(retest, contract, policy)

    return {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'answer_origin': SCN.ANSWER_ORIGIN,
        'answer_origin_note': (
            'Candidates are authored conformance fixtures written from the reference '
            'rules. They are not provider output. No cloud execution occurred in this '
            'run and no result here is cloud evidence.'),
        'contract_sha256': sha,
        'contract_bytes': nbytes,
        'policy_version': policy['version'],
        'policy_status': candidate_policy.get('status'),
        'fielding_authorized': bool(candidate_policy.get('fielding_authorized')),
        'fixture_validation': FIX.validate_all(),
        'catalogue': SCN.check_catalogue(),
        'reference_reconciliation': REF.RECONCILIATION_20261129,
        'summary': summary,
        'baseline_calls': _baseline_calls(retest, contract, policy),
        'repeatability': [dict(c) for c in SCN.REPEATABILITY],
        'reference_cards': reference_cards,
        'unconditional_questions': unconditional_questions,
        'scenarios': results,
    }


def _judge(expect: dict, validations: list[dict], scores: list[dict],
           structure: dict | None) -> tuple[str, dict]:
    kind = expect['kind']
    if kind == 'REFUSED':
        codes = [v['code'] for v in validations]
        ok = (len(validations) == 1 and validations[0]['outcome'] == 'REFUSED'
              and codes[0] == expect['code'])
        return ('PASS' if ok else 'FAIL',
                {'refusal_codes': codes, 'expected_code': expect['code']})
    if kind == 'ACCEPTED':
        if not scores:
            return 'FAIL', {'reason': 'no accepted candidate was scored'}
        want_match = bool(expect.get('match', True))
        matches = [s['match'] for s in scores]
        ok = all(m == want_match for m in matches)
        if 'outcome' in expect:
            ok = ok and all(s['expected_outcome'] == expect['outcome'] for s in scores)
        return ('PASS' if ok else 'FAIL',
                {'matches': matches, 'expected_match': want_match,
                 'outcomes': [s['expected_outcome'] for s in scores]})
    if kind == 'STRUCTURE':
        if structure is None:
            return 'FAIL', {'reason': 'no accepted candidate set'}
        ok = (len(structure['conflicts']) == expect['conflicts']
              and len(structure['cycles']) == expect['cycles'])
        return ('PASS' if ok else 'FAIL',
                {'conflicts': len(structure['conflicts']),
                 'cycles': len(structure['cycles']),
                 'expected_conflicts': expect['conflicts'],
                 'expected_cycles': expect['cycles']})
    return 'FAIL', {'reason': f'unknown expectation kind {kind!r}'}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    payload = run(out)
    (out / 'pretest_results.json').write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding='utf-8')

    s = payload['summary']
    print(f"scenarios {s['scenarios']}  pass {s['pass']}  fail {s['fail']}")
    for r in payload['scenarios']:
        codes = [v['code'] or 'ACCEPTED' for v in r['validations']]
        print(f"  {r['scenario_id']}  {r['verdict']:4s}  {r['case']:26s} "
              f"{','.join(codes)}")
    return 0 if s['fail'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
