#!/usr/bin/env python3
"""Execute the authorised routing-design cloud calls and evaluate what came back.

What this does
--------------
For each authorised call: build the context, build the prompt, dispatch through the
governed path, then evaluate the returned candidates against
``routing_design_reference`` — which reads no model output and was authored before
this run existed.

What "evaluated" means here
---------------------------
Eleven checks per candidate, because "the JSON parsed" is not a result:

* **structural** — the contract validator, which refuses an unknown question, a
  value outside a fact's domain, an undeclared dependency, a self-dependency and a
  restated governed rule;
* **semantic** — the reference comparison, which refuses a rule that is
  structurally perfect and scientifically wrong (that is AR-LT-08);
* **coverage** — every additional question in the configuration must be addressed,
  or the response must be a single reasoned abstention;
* **governance** — a candidate must not gate a *fixed* question, because the
  governed fixed core is not this evaluation's to modify;
* **nonresponse** — a rule is probed with ``REFUSED`` and ``NOT_ANSWERED`` and must
  not treat either as a substantive answer;
* **presentation** — the five report fields must be present and must not be the
  boilerplate the fixtures use.

Usage
-----
    python scripts/run_routing_design_cloud.py --round 1 [--only BL-01,BL-02]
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
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.routing_design_cloud import (  # noqa: E402
    RoutingDesignDispatcher, load_authorization, read_evidence,
)
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_contract import (  # noqa: E402
    DesignCandidate, evaluate_candidates, project_design_card,
    validate_design_candidate,
)

OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
RESULTS = OUT / 'cloud_round1_results.json'

#: The fixture boilerplate. A candidate whose presentation fields are these exact
#: strings did not write them; it echoed the example. Checked rather than assumed,
#: because a model that copies the example is not presenting a finding.
_BOILERPLATE = {
    'Denominator is the admitted population only.',
    'Stated answers are not observed behaviour.',
    'Adds one decision-relevant construct the fixed core does not measure.',
    'Stated, single-occasion answers cannot be read as a frequency.',
}


def _load_retest():
    path = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
    spec = importlib.util.spec_from_file_location('_retest_cloud', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _context_for(retest, contract, policy, call) -> object:
    manifest = retest.build_manifest(
        contract, policy, q02_policy=call['q02_policy'],
        optional_context=call['optional_context'], delivered=call['delivered'],
        version=f"cloud-{call['call_id']}")
    return build_context(call['configuration_id'], contract=contract,
                         policy=policy, manifest=manifest)


def _probe(candidate: DesignCandidate, facts: dict) -> str | None:
    """The effect the candidate applies for one probe fact vector."""
    declared = [e.effect for e in candidate.routing_effects]
    if not declared:
        return None
    applied = REF.evaluate_rule(
        tuple((c.fact, c.operator, tuple(c.values)) for c in candidate.cause_conditions),
        candidate.logical_operator, facts)
    fires = applied == REF.ADMITTED
    return declared[0] if fires else ('WITHHOLD' if declared[0] == 'ADMIT' else 'ADMIT')


def _satisfy(fact: str, operator: str, values: tuple[str, ...], context) -> object:
    """One value that makes this condition true, from the fact's own domain."""
    spec = context.facts.get(fact)
    domain = list(spec.domain) if spec else list(values)
    if operator == 'IS_TRUE':
        return True
    if operator == 'IS_FALSE':
        return False
    if operator in ('EQ', 'IN'):
        return values[0] if values else None
    # NE / NOT_IN: the first domain value the condition does not exclude.
    for candidate_value in domain:
        if candidate_value not in values:
            return candidate_value
    return None


def _satisfying_facts(candidate, rule_obj, context) -> dict:
    """A fact vector on which the candidate's own rule fires.

    Scoring on an arbitrary vector would compare two rules on a respondent
    neither of them was written for. The question this check asks is narrower and
    answerable: *given a respondent for whom this proposed rule applies, does the
    independent reference agree the question should be asked?* So the vector is
    built by satisfying the candidate's conditions, then any fact the reference
    reads but the candidate does not is filled the same way.
    """
    facts: dict = {}
    for condition in candidate.cause_conditions:
        value = _satisfy(condition.fact, condition.operator,
                         tuple(condition.values), context)
        if value is not None:
            facts[condition.fact] = value
    for fact, operator, values in rule_obj.conditions:
        if fact not in facts:
            value = _satisfy(fact, operator, tuple(values), context)
            if value is not None:
                facts[fact] = value
    return facts


def evaluate_response(response, context) -> dict:
    """Structural + semantic evaluation of one parsed model answer."""
    fixed_ids = {q.question_id for q in context.questions if q.origin == 'FIXED'}
    additional = [q for q in context.questions if q.origin == 'TEST_ONLY']
    accepted, refused = [], []
    per_candidate = []

    # The response envelope is `proposals` + `abstentions`. This loop used to read
    # `response.candidates`, a field the contract no longer has, so it crashed
    # *after* the dispatcher had already spent the attempt and written its own
    # evidence. Only proposals are evaluated here; an abstention is a recorded
    # outcome, not a candidate.
    for raw in response.proposals:
        body = raw.model_dump()
        try:
            cand = validate_design_candidate(body, context)
        except WorkflowHeld as exc:
            refused.append({'candidate_id': raw.candidate_id, 'code': str(exc)})
            per_candidate.append({'candidate_id': raw.candidate_id,
                                  'structural': {'result': 'REFUSED',
                                                 'code': str(exc)}})
            continue
        accepted.append(cand)

        checks: dict = {'candidate_id': cand.candidate_id, 'structural': {'result': 'ACCEPTED'}}

        # -- governance: the fixed core is not this evaluation's to modify -----
        touches_fixed = [e.question_id for e in cand.routing_effects
                         if e.question_id in fixed_ids]
        checks['governed_core'] = {'result': 'FAIL' if touches_fixed else 'PASS',
                                   'gated_fixed_questions': touches_fixed}

        # -- objective / question identity ------------------------------------
        obj_by_id = {o.objective_id: o for o in context.additional_objectives}
        q_obj = {q.question_id: set(q.objective_ids) for q in context.questions}
        mismatched = []
        for qid in cand.related_questions:
            for oid in cand.related_objectives:
                if oid in obj_by_id and qid in q_obj and oid not in q_obj[qid]:
                    mismatched.append([qid, oid])
        checks['identity'] = {'result': 'FAIL' if mismatched else 'PASS',
                              'question_objective_mismatch': mismatched}

        # -- nonresponse: a refusal is not a substantive answer ----------------
        probe_facts = {}
        for fact_id, spec in context.facts.items():
            if spec.kind == 'ENUM' and spec.domain:
                probe_facts[fact_id] = 'REFUSED' if 'REFUSED' in spec.domain else 'NOT_ANSWERED'
        effect = _probe(cand, probe_facts)
        checks['nonresponse'] = {
            'result': 'FAIL' if effect == 'ADMIT' else 'PASS',
            'effect_on_refused_or_unanswered': effect}

        # -- semantic: the independent reference ------------------------------
        scores = []
        for qid in cand.related_questions:
            if qid in fixed_ids:
                continue
            try:
                rule_obj = REF.rule_for_question(qid)
            except KeyError:
                continue
            scores.append(REF.score_candidate(
                cand, rule_obj, _satisfying_facts(cand, rule_obj, context)))
        checks['reference'] = {
            'result': 'PASS' if scores and all(s['match'] for s in scores) else 'FAIL',
            'scores': scores}

        # -- presentation ------------------------------------------------------
        boiler = [f for f in ('design_title', 'research_contribution',
                              'research_limitation')
                  if str(getattr(cand, f)).strip() in _BOILERPLATE]
        checks['presentation'] = {'result': 'FAIL' if boiler else 'PASS',
                                  'boilerplate_fields': boiler}
        per_candidate.append(checks)

    structure = evaluate_candidates(accepted, context) if accepted else None
    addressed = {e.question_id for c in accepted for e in c.routing_effects}
    uncovered = [q.question_id for q in additional if q.question_id not in addressed]
    abstained = [c for c in accepted if c.decision == 'ABSTAIN_NEEDS_REVIEW']
    coverage_ok = (not uncovered) or (bool(abstained) and len(accepted) == 1)
    if structure:
        structure['questions_without_a_rule'] = uncovered
        structure['cycle_count'] = len(structure['cycles'])
        structure['conflict_count'] = len(structure['conflicts'])

    return {
        'contract_version': response.contract_version,
        'candidates_returned': len(response.proposals),
        'abstentions': len(abstained),
        'accepted': len(accepted),
        'refused': refused,
        'coverage': {'result': 'PASS' if coverage_ok else 'FAIL',
                     'additional_questions': [q.question_id for q in additional],
                     'addressed': sorted(addressed), 'uncovered': uncovered},
        'structure': structure,
        'per_candidate': per_candidate,
        'cards': [project_design_card(c, context) for c in accepted
                  if c.decision == 'PROPOSE'],
        'all_checks_pass': bool(
            accepted and not refused and coverage_ok
            and structure and structure['structurally_sound']
            and all(all(v.get('result') == 'PASS'
                        for k, v in ch.items() if isinstance(v, dict) and 'result' in v)
                    for ch in per_candidate)),
    }


def _verdict(evaluation: dict, record: dict) -> tuple[str, list[str]]:
    """A short verdict plus the reasons, so a reader does not re-derive it."""
    reasons = []
    if record['validation'].get('result') != 'PARSED':
        return 'NO_USABLE_RESPONSE', [record['validation'].get('code') or 'unparsed']
    if evaluation['refused']:
        reasons += [f"{r['candidate_id']}:{r['code']}" for r in evaluation['refused']]
    if evaluation['coverage']['result'] == 'FAIL':
        reasons.append('UNCOVERED:' + ','.join(evaluation['coverage']['uncovered']))
    st = evaluation['structure'] or {}
    if st.get('cycle_count'):
        reasons.append('CYCLE')
    if st.get('conflict_count'):
        reasons.append('CONFLICT')
    for ch in evaluation['per_candidate']:
        if ch.get('reference', {}).get('result') == 'FAIL':
            reasons.append(f"{ch['candidate_id']}:REFERENCE_DISAGREES")
        if ch.get('nonresponse', {}).get('result') == 'FAIL':
            reasons.append(f"{ch['candidate_id']}:REFUSAL_TREATED_AS_ANSWER")
        if ch.get('governed_core', {}).get('result') == 'FAIL':
            reasons.append(f"{ch['candidate_id']}:MODIFIES_GOVERNED_CORE")
        if ch.get('presentation', {}).get('result') == 'FAIL':
            reasons.append(f"{ch['candidate_id']}:BOILERPLATE")
        if ch.get('identity', {}).get('result') == 'FAIL':
            reasons.append(f"{ch['candidate_id']}:IDENTITY_MISMATCH")
    if evaluation['all_checks_pass']:
        return 'ACCEPTABLE_AGAINST_REFERENCE', []
    return 'REJECTED', reasons


def run(round_label: str, only: set[str] | None) -> dict:
    retest = _load_retest()
    contract, sha, _n, _spec, _cand, policy = retest.load_inputs()
    authorization = load_authorization()
    dispatcher = RoutingDesignDispatcher(authorization=authorization)

    results = []
    # Same round -> call-table selection as the authorisation generator, so a
    # binding can never be issued for one call set and dispatched from another.
    if round_label.startswith('cloud_round4'):
        call_table = SCN.ROUND4_CALLS
    elif round_label.startswith('cloud_round7'):
        call_table = SCN.ROUND7_CALLS
    else:
        call_table = SCN.BASELINE_CALLS
    for call in call_table:
        cid = call['call_id']
        if only and cid not in only:
            continue
        binding = authorization['calls'].get(cid)
        if not binding:
            results.append({'call_id': cid, 'verdict': 'NOT_AUTHORIZED',
                            'reasons': ['no binding in the artifact']})
            continue
        if binding.get('consumed'):
            results.append({'call_id': cid, 'verdict': 'ALREADY_CONSUMED',
                            'reasons': ['binding marked consumed; not re-dispatched']})
            continue

        context = _context_for(retest, contract, policy, call)
        body = P.build_prompt(context)
        record = dispatcher.dispatch(cid, prompt_body=body, context=context)

        if record['validation'].get('result') != 'PARSED':
            evaluation = {'candidates_returned': 0, 'refused': [], 'coverage': None,
                          'structure': None, 'per_candidate': [], 'cards': [],
                          'all_checks_pass': False}
        else:
            from sitewise.project1.routing_design_contract import RoutingDesignResponse
            try:
                response = RoutingDesignResponse.model_validate(record['parsed_response'])
            except Exception as exc:  # noqa: BLE001 - recorded as a finding
                record['validation'] = {'result': 'FAIL',
                                        'code': 'ENVELOPE_INVALID',
                                        'detail': type(exc).__name__}
                evaluation = {'candidates_returned': 0, 'refused': [],
                              'coverage': None, 'structure': None,
                              'per_candidate': [], 'cards': [],
                              'all_checks_pass': False}
            else:
                evaluation = evaluate_response(response, context)

        verdict, reasons = _verdict(evaluation, record)
        results.append({
            'call_id': cid,
            'round': round_label,
            'configuration_id': call['configuration_id'],
            'configuration_title': FIX.CONFIGURATION_TITLES[call['configuration_id']],
            'label': call['label'],
            'selected_questions': binding.get('selected_questions')
            or [q.question_id for q in context.questions if q.origin == 'TEST_ONLY'],
            'context_digest': record['context_digest'],
            'prompt_version': record['prompt_version'],
            'prompt_fingerprint': record['prompt_fingerprint'],
            'prompt_sha256': record['prompt_sha256'],
            'request_sha256': record['request_sha256'],
            'requested_model': record['requested_model'],
            'returned_model': record['returned_model'],
            'identity': record['identity'],
            'provider_execution': record['provider_execution'],
            'seconds': record['seconds'],
            'validation': record['validation'],
            'evaluation': evaluation,
            'verdict': verdict,
            'reasons': reasons,
            'observed_at': record['observed_at'],
        })
        print(f"  {cid} {verdict:<32} {record['seconds']:>6.1f}s  "
              f"cands={evaluation.get('candidates_returned')} "
              f"{','.join(reasons)[:70]}")

    return {
        'round': round_label,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'answer_origin': 'CLOUD_PROVIDER',
        'contract_sha256': sha,
        'prompt_version': P.PROMPT_VERSION,
        'prompt_fingerprint': None,
        'model': authorization['model'],
        'endpoint': authorization['endpoint'],
        'authorization': {
            'authorized_by': authorization['authorized_by'],
            'operator_receipt': authorization['operator_receipt'],
            'max_attempts': authorization['max_attempts'],
            'budget_at_issue': authorization.get('budget_at_issue'),
        },
        'calls': results,
        'summary': {
            'dispatched': sum(1 for r in results if r['verdict'] not in
                              ('NOT_AUTHORIZED', 'ALREADY_CONSUMED')),
            'acceptable': sum(1 for r in results
                              if r['verdict'] == 'ACCEPTABLE_AGAINST_REFERENCE'),
            'rejected': sum(1 for r in results if r['verdict'] == 'REJECTED'),
            'no_usable_response': sum(1 for r in results
                                      if r['verdict'] == 'NO_USABLE_RESPONSE'),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--round', default='1')
    parser.add_argument('--only', default='')
    parser.add_argument('--out', default=str(RESULTS))
    args = parser.parse_args()

    only = {c.strip() for c in args.only.split(',') if c.strip()} or None
    payload = run(args.round, only)
    from sitewise.project1.prompts import PROMPTS
    payload['prompt_fingerprint'] = PROMPTS['ROUTING_DESIGN'].fingerprint

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=1, ensure_ascii=False, default=str),
                   encoding='utf-8')
    s = payload['summary']
    print(f"round {args.round}: dispatched {s['dispatched']}  "
          f"acceptable {s['acceptable']}  rejected {s['rejected']}  "
          f"no-usable {s['no_usable_response']}")
    print(f'evidence rows {len(read_evidence())} → {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
