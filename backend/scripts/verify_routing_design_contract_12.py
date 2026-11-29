#!/usr/bin/env python3
"""Verify contract 1.2 before spending another cloud attempt.

What this proves, and why each check is here
--------------------------------------------
The directive requires verification "using controlled fixtures and previously
recorded outputs" and forbids fabricating missing fields in historical provider
responses. So this script does three separate things:

1. **Schema facts, read from the generated JSON Schema.** That the three report
   fields are in ``required`` and carry no default; that an abstention has no
   field for a rule; that the provider-facing ``fact`` vocabulary is the packet's
   own fact ids. These are asserted on the schema the provider receives, not on
   the model's tolerance, because the provider enforces the schema and never
   reads the instruction.

2. **Identity agreement.** That the digest the authorizer approves is the digest
   the runner would send, for every call. The two used to derive the manifest
   version differently, which would have refused every call as a context
   mismatch — a fail-closed refusal that looks like governance and is a bug.

3. **Replay of the eight recorded provider responses.** Each recorded candidate
   is passed to the inspector *exactly as recorded*. Nothing is filled in: the
   point is to show that the semantic defects which a presentation refusal used
   to hide are now reported alongside it. If a field was empty in the record it
   is empty here, and the inspector says so.

What this does not do
---------------------
It opens no socket, reserves no budget and writes no evidence. It is the check
that runs *before* the check that costs money.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_routing_design_contract_12.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_contract import (  # noqa: E402
    CONTRACT_VERSION, PROMPT_VERSION, AbstainCandidate, ProposeCandidate,
    RoutingDesignResponse, inspect_candidate, response_schema_for,
)

RECORDS = ROOT / 'deliverables' / 'adaptive_llm_design_20261129'
ROUNDS = ('cloud_round1', 'cloud_round3')

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    CHECKS.append((name, bool(ok), detail))


def _load_retest():
    spec = importlib.util.spec_from_file_location(
        '_retest_verify', BACKEND / 'scripts' / 'adaptive_routing_retest.py')
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _context(retest, contract, policy, configuration_id, **manifest_kw) -> object:
    manifest = retest.build_manifest(
        contract, policy, version=SCN.manifest_version(configuration_id),
        **manifest_kw)
    return build_context(configuration_id, contract=contract, policy=policy,
                         manifest=manifest)


def schema_checks(context) -> None:
    schema = RoutingDesignResponse.model_json_schema()
    propose = schema['$defs']['ProposeCandidate']
    abstain = schema['$defs']['AbstainCandidate']

    for field in ('design_title', 'research_contribution', 'research_limitation'):
        check(f'1.2 requires ProposeCandidate.{field}',
              field in propose.get('required', []),
              'absent from required' if field not in propose.get('required', []) else '')
        # The trap the directive names: min_length alone does nothing while a
        # default remains, because pydantic does not validate defaults and the
        # field stays omittable.
        check(f'1.2 leaves ProposeCandidate.{field} without a default',
              'default' not in propose['properties'][field],
              'a default keeps the field out of required')

    for field in ('cause_conditions', 'routing_effects', 'design_title'):
        check(f'AbstainCandidate cannot carry {field}',
              field not in abstain['properties'])

    check('the envelope carries proposals and abstentions, not a mixed list',
          set(schema['properties']) == {'contract_version', 'proposals', 'abstentions'},
          str(sorted(schema['properties'])))

    bound = response_schema_for(context)
    enum = None
    for definition in bound['$defs'].values():
        prop = (definition.get('properties') or {}).get('fact')
        if isinstance(prop, dict) and 'enum' in prop:
            enum = prop['enum']
    check('the provider-facing fact vocabulary is this packet\'s facts',
          enum is not None and set(enum) == set(context.facts),
          f'{len(enum or [])} ids bound')

    check('contract and prompt versions moved together',
          CONTRACT_VERSION == 'p1-routing-design/1.2'
          and PROMPT_VERSION == P.PROMPT_VERSION == 'AR-LT-PROMPT-4',
          f'{CONTRACT_VERSION} / {PROMPT_VERSION}')


def identity_checks(retest, contract, policy) -> None:
    """The authorizer's digests must be the runner's digests, per call."""
    calls = {}
    for call in SCN.ROUND4_CALLS:
        context = _context(retest, contract, policy, call['configuration_id'],
                           q02_policy=call['q02_policy'],
                           optional_context=call['optional_context'],
                           delivered=call['delivered'])
        calls[call['call_id']] = P.build_prompt(context)['context_digest']

    # R4-04 repeats R4-01's packet, so the digests must be identical.
    check('the repeatability call re-sends the identical packet',
          calls['R4-04'] == calls['R4-01'],
          f"{calls['R4-01'][:12]} vs {calls['R4-04'][:12]}")

    # Each configuration produces a distinct packet, or the round would be
    # asking the same question four times.
    distinct = len({calls[k] for k in ('R4-01', 'R4-02', 'R4-03')})
    check('the three distinct configurations produce three distinct packets',
          distinct == 3, f'{distinct} distinct')

    check('the registry fingerprint is the one the module builds',
          PROMPTS['ROUTING_DESIGN'].fingerprint == _fingerprint(),
          PROMPTS['ROUTING_DESIGN'].fingerprint[:16])


def _fingerprint() -> str:
    from sitewise.project1.contracts import digest
    # ``examples`` is part of the registry's fingerprint even when empty. Omitting
    # it here produced a digest that could never match, which would have looked
    # like a registry drift rather than a mistake in the check.
    return digest({'version': P.PROMPT_VERSION, 'role': P.ROLE,
                   'instruction': P.INSTRUCTION, 'examples': ()})


def replay_checks(retest, contract, policy) -> None:
    """Replay recorded provider responses exactly as recorded."""
    total = 0
    masked = 0
    for round_name in ROUNDS:
        directory = RECORDS / round_name
        if not directory.is_dir():
            check(f'{round_name} records present', False, 'directory absent')
            continue
        for path in sorted(directory.glob('BL-0*.json')):
            record = json.loads(path.read_text(encoding='utf-8'))
            raw = record.get('parsed_response') or {}
            candidates = raw.get('candidates') or []
            context = _context(retest, contract, policy,
                               record['configuration_id'],
                               q02_policy='ELIGIBLE_ONLY', optional_context=False,
                               delivered=SCN.ALL_STIMULI)
            for candidate in candidates:
                total += 1
                report = inspect_candidate(candidate, context)
                codes = {d['code'] for d in report['defects']}
                # The historical shape had no proposals/abstentions split; the
                # inspector infers the kind from `decision`, which is how a
                # recorded answer is replayed without being rewritten.
                is_abstention = report['decision'] == 'ABSTAIN_NEEDS_REVIEW'
                if 'RD_PRESENTATION_FIELDS_REQUIRED' in codes:
                    masked += 1
                    # The requirement: the semantic reading must exist even
                    # though the candidate is inadmissible.
                    check(f'{path.stem}/{report["candidate_id"]} keeps its semantics '
                          'visible behind a presentation refusal',
                          report['semantics'] is not None
                          and bool(report['semantics']['facts_read']),
                          str(report['semantics']['facts_read']))
                if is_abstention:
                    # An abstention was never the defect under test. Recorded
                    # abstentions are documented answers and must stay admissible,
                    # which is what shows the new type did not break the old one.
                    check(f'{path.stem}/{report["candidate_id"]} abstention still '
                          'admissible', report['admissible'], str(sorted(codes)))
                else:
                    check(f'{path.stem}/{report["candidate_id"]} proposal is not admitted',
                          report['admissible'] is False, str(sorted(codes)))

    # Eleven, not eight: there were eight *calls*, and two of them returned more
    # than one candidate. Counting calls and expecting candidates is the kind of
    # arithmetic that makes an evidence table wrong in a way nobody checks.
    check('every recorded candidate was replayed without being rewritten',
          total == 11, f'{total} candidates replayed')
    check('presentation refusals no longer hide the conditions',
          masked >= 5, f'{masked} candidates refused on presentation')


def negative_checks(retest, contract, policy) -> None:
    context = _context(retest, contract, policy, 'B-A2',
                       q02_policy='ELIGIBLE_ONLY', optional_context=False,
                       delivered=SCN.ALL_STIMULI)

    base = {
        'candidate_id': 'NEG-1', 'design_title': 't',
        'related_objectives': ['TEST-OBJ-A2'], 'related_questions': ['TESTQ-A2-1'],
        'research_contribution': 'c', 'research_limitation': 'l',
        'cause_conditions': [{'fact': 'CONCEPT_READY', 'operator': 'IS_TRUE',
                              'values': [], 'source_ref': 'GOVERNED:CONCEPT_READY'}],
        'declared_dependencies': [],
        'routing_effects': [{'question_id': 'TESTQ-A2-1', 'effect': 'ADMIT'}],
        'measurement_implications': 'm', 'scientific_uncertainties': 'u',
    }

    # D-12: a citation that looks like a fact and names nothing.
    bad_ref = json.loads(json.dumps(base))
    bad_ref['cause_conditions'][0]['source_ref'] = 'GOVERNED:Q11'
    codes = {d['code'] for d in inspect_candidate(bad_ref, context)['defects']}
    check('an unresolvable citation is refused (D-12)',
          'RD_SOURCE_REF_UNKNOWN' in codes, str(sorted(codes)))

    # An unknown fact is refused, and the refusal names the fact.
    bad_fact = json.loads(json.dumps(base))
    bad_fact['cause_conditions'][0]['fact'] = 'Q11_SERVICE_FORMAT'
    codes = {d['code'] for d in inspect_candidate(bad_fact, context)['defects']}
    check('a fact outside the packet is refused', 'RD_UNKNOWN_FACT' in codes,
          str(sorted(codes)))

    # A rule that reads a question it never declares.
    undeclared = json.loads(json.dumps(base))
    undeclared['cause_conditions'] = [{'fact': 'TESTQ-A2-1_ANSWER', 'operator': 'EQ',
                                       'values': ['YES'],
                                       'source_ref': 'GOVERNED:TESTQ-A2-1_ANSWER'}]
    codes = {d['code'] for d in inspect_candidate(undeclared, context)['defects']}
    check('an undeclared dependency is refused', 'RD_DEPENDENCY_UNDECLARED' in codes,
          str(sorted(codes)))

    # An abstention that tries to carry a rule.
    abstain = {'candidate_id': 'NEG-2', 'abstention_code': 'X_CODE',
               'abstention_reason': 'r',
               'cause_conditions': base['cause_conditions']}
    codes = {d['code'] for d in inspect_candidate(abstain, context)['defects']}
    check('an abstention carrying a rule is refused',
          'RD_ABSTENTION_CARRIES_RULES' in codes, str(sorted(codes)))

    # An empty envelope is refused at parse, so nothing is spent on it.
    try:
        RoutingDesignResponse.model_validate({'proposals': [], 'abstentions': []})
        check('an empty envelope is refused', False)
    except ValueError:
        check('an empty envelope is refused', True)

    # A structurally valid proposal passes, or every negative above is vacuous.
    report = inspect_candidate(base, context)
    check('the conformant proposal is still admissible', report['admissible'],
          str([d['code'] for d in report['defects']]))

    # Fail-closed: the validator refuses rather than returning a candidate.
    try:
        from sitewise.project1.routing_design_contract import validate_design_candidate
        validate_design_candidate(bad_ref, context)
        check('validate_design_candidate fails closed', False)
    except WorkflowHeld:
        check('validate_design_candidate fails closed', True)


def reference_checks() -> None:
    """The reconciled reference: one conditional rule, one two-condition rule."""
    conditional = [r for r in REF.REFERENCE_RULES if not r.unconditional]
    check('exactly two rules survive as conditional',
          len(conditional) == 2, str([r.rule_id for r in conditional]))
    check('REF-A1-1 no longer gates the takeaway band on spend',
          REF.rule('REF-A1-1').unconditional is True)
    check('REF-A4-1 is the justified two-condition rule',
          len(REF.rule('REF-A4-1').conditions) == 2,
          str(REF.rule('REF-A4-1').conditions))
    # A2's dependency is a mechanical reading of the stem (the concept must have
    # been shown), so it needs no owner judgement. A1-1 and A4-1 are research
    # decisions with a recorded counter-argument, so they do.
    check('the rules that rest on a judgement are flagged for owner review',
          REF.rule('REF-A1-1').owner_review_required
          and REF.rule('REF-A4-1').owner_review_required,
          'A1-1 and A4-1 must carry owner_review_required')


def main() -> int:
    retest = _load_retest()
    contract, _sha, _n, _s, _c, policy = retest.load_inputs()

    context = _context(retest, contract, policy, 'B-A2',
                       q02_policy='ELIGIBLE_ONLY', optional_context=False,
                       delivered=SCN.ALL_STIMULI)

    schema_checks(context)
    identity_checks(retest, contract, policy)
    replay_checks(retest, contract, policy)
    negative_checks(retest, contract, policy)
    reference_checks()

    failed = [c for c in CHECKS if not c[1]]
    for name, ok, detail in CHECKS:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f'  [{detail}]' if detail and not ok else ''))
    print(f'\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks pass')
    if failed:
        print('NOT READY TO DISPATCH')
        return 1
    print('READY TO DISPATCH')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
