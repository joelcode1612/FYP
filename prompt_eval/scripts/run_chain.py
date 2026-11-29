"""CP-PE-CHAIN -- one controlled synthetic chain, with real model calls at each hop.

What is genuine and what is fixture:

* The M2 packet is the same synthetic packet Role 1 used, verified by the
  production projection verifier.
* The finding is the **actual** validated output of the Approach B run already
  recorded in ``04a_SOURCE_REVIEWER_RECORDS.jsonl``. It is re-validated here
  rather than trusted, so the chain starts from a finding the server would accept.
* The projection from finding to objective packet is the production
  ``finding_intake.build`` -- the same function ``bdj.py:422`` calls.
* The objective is a **new provider call**.
* The approval is a fixture action and is labelled as such. It is not an
  entrepreneur decision and it grants nothing.
* The question is a **new provider call** against the approved objective.

Nothing is repaired between hops. If a hop refuses, the chain records the refusal
and stops: a chain that only passes because a human patched the middle is not
evidence of anything.

Usage:
    backend/.venv/Scripts/python.exe prompt_eval/scripts/run_chain.py
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'prompt_eval'))

import fixtures  # noqa: E402
from sitewise.core.config import settings  # noqa: E402
from sitewise.project1 import finding_intake, research_coverage  # noqa: E402
from sitewise.project1.bdj import validate_candidates  # noqa: E402
from sitewise.project1.contracts import (  # noqa: E402
    POLICY_APPROACH_B, WorkflowHeld, digest)
from sitewise.project1.objective_cardinality import plan  # noqa: E402
from sitewise.project1.objective_duplicates import brief  # noqa: E402
from sitewise.project1.objective_proposal import (  # noqa: E402
    ObjectiveProposal, validate_objective_proposal)
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.provider import MODEL, TokenHarbor  # noqa: E402
from sitewise.project1.qg_contract import ConfirmedFacts  # noqa: E402
from sitewise.project1.qg_fixed_options import (  # noqa: E402
    FixedOptionCandidate, validate_fixed_candidate)
from sitewise.project1.disclosure import QG_SCHEMA_VERSION  # noqa: E402
from sitewise.project1.qg_contract import CONTRACT_VERSION  # noqa: E402
import sitewise.project1.provider as provider_module  # noqa: E402
import run_role_arms as roles  # noqa: E402

OUT = ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128'
SOURCE_RECORDS = OUT / '04a_SOURCE_REVIEWER_RECORDS.jsonl'
CASE = 'src_all_definite'
TIMEOUT_SECONDS = 90
SUPPORTED = frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                       'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE'})


def capture_raw():
    original = provider_module.strict_json
    box: dict = {}

    def wrapped(value):
        parsed = original(value)
        if isinstance(value, str):
            box['content'] = value
        return parsed

    provider_module.strict_json = wrapped
    return box


def call(provider, prompt, payload, output_type, hop, case, extra=None):
    """One governed call, recorded in the same shape as every other record."""
    schema = output_type.model_json_schema()
    messages = prompt.messages(payload, schema)
    box = capture_raw()
    started = time.monotonic()
    record = {'hop': hop, 'test_case_id': case, 'role': 'chain',
              'arm': prompt.version, 'prompt_key': prompt.version,
              'prompt_version': prompt.version,
              'prompt_fingerprint': prompt.fingerprint,
              'model_packet_sha256': digest(payload), 'model_packet': payload,
              'requested_model': MODEL, 'returned_model': None,
              'settings': {'temperature': 0, 'timeout_seconds': TIMEOUT_SECONDS,
                           'structured_mode': provider.mode,
                           'max_tokens': settings.tokenharbor_max_tokens,
                           'attempts': 1, 'retries': 0,
                           'output_schema': output_type.__name__},
              'request_sha256': digest({'messages': messages, 'model': MODEL,
                                        'schema': schema, 'mode': provider.mode}),
              'intervention': extra}
    try:
        raw = provider.complete(messages, output_type)
        record['raw_response'] = box.get('content')
        record['parsed_response'] = raw
        record['provider_execution'] = provider.last_execution
        record['identity'] = provider.last_identity
        record['returned_model'] = (provider.last_execution or {}).get('model_returned')
        record['seconds'] = round(time.monotonic() - started, 3)
        return record, raw
    except WorkflowHeld as exc:
        record['raw_response'] = box.get('content')
        record['validation'] = {'result': 'FAIL', 'code': str(exc)}
        record['provider_execution'] = provider.last_execution
        record['seconds'] = round(time.monotonic() - started, 3)
        return record, None


def main() -> int:
    key = settings.tokenharbor_api_key
    if not key.get_secret_value():
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2
    provider = TokenHarbor(key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode,
                           timeout=TIMEOUT_SECONDS, model=MODEL)

    hops = []
    case = [c for c in __import__('role_cases').source_cases() if c['id'] == CASE][0]
    packet = case['packet']

    # ---- hop 1: the recorded review, re-validated rather than trusted --------
    rows = [json.loads(line) for line in io.open(SOURCE_RECORDS, encoding='utf-8')
            if line.strip()]
    review = [r for r in rows if r['arm'] == 'approach_b'
              and r['test_case_id'] == CASE][0]
    model_packet, coverage_ids = roles.source_packet(packet, POLICY_APPROACH_B)
    body = json.loads(review['raw_response'])
    try:
        output = validate_candidates(body, packet, set(roles._catalogue(packet)),
                                     policy=POLICY_APPROACH_B,
                                     coverage_ids=coverage_ids)
        hops.append({'hop': 1, 'name': 'BDJ Source Reviewer',
                     'prompt_version': review['prompt_version'],
                     'prompt_fingerprint': review['prompt_fingerprint'],
                     'source_record': review['test_case_id'],
                     'reused': True, 'new_call': False,
                     'validation': {'result': 'PASS',
                                    'issues': len(output.issues)}})
    except WorkflowHeld as exc:
        hops.append({'hop': 1, 'validation': {'result': 'FAIL', 'code': str(exc)}})
        _write(hops)
        return 1

    findings = [i.model_dump() for i in output.issues]
    eligible = finding_intake.select(findings)
    hops.append({'hop': 2, 'name': 'Finding intake projection',
                 'function': 'finding_intake.select', 'new_call': False,
                 'findings_total': len(findings),
                 'forwarded': len(eligible),
                 'eligible_dispositions': list(finding_intake.ELIGIBLE_DISPOSITIONS),
                 'projected_fields': list(finding_intake.PROJECTED),
                 'forwarded_findings': eligible})
    if not eligible:
        hops.append({'hop': 3, 'name': 'BDJ Objective Designer', 'new_call': False,
                     'skipped': 'no CUSTOMER_RESEARCH finding was forwarded, so the '
                                'objective arm would receive an empty prior_findings '
                                'list -- exactly as it did in the standalone runs'})
        _write(hops)
        print('chain stopped at hop 2: nothing forwarded')
        return 0

    # ---- hop 3: objective generation, with the real finding in the packet ----
    objective_packet = roles.objective_packet(packet, [])
    objective_packet[finding_intake.FIELD] = finding_intake.build(findings)
    record, raw = call(provider, PROMPTS['BDJ_OBJECTIVE_M2V2_V8'], objective_packet,
                       ObjectiveProposal, 3, f'{CASE}->objective',
                       {'added': 'prior_findings populated from hop 1'})
    if raw is None:
        hops.append(record)
        _write(hops)
        return 1
    try:
        proposal = validate_objective_proposal(raw, packet, max_recommendations=1)
        record['validation'] = {'result': 'PASS',
                                'count': len(proposal.recommendations)}
    except WorkflowHeld as exc:
        record['validation'] = {'result': 'FAIL', 'code': str(exc)}
        hops.append(record)
        _write(hops)
        print('chain stopped at hop 3:', exc)
        return 0
    hops.append(record)
    if not proposal.recommendations:
        hops.append({'hop': 4, 'name': 'Approval', 'skipped': 'no proposal to approve'})
        _write(hops)
        print('chain stopped at hop 3: zero proposals')
        return 0

    chosen = proposal.recommendations[0]

    # ---- hop 4: a FIXTURE approval, labelled ---------------------------------
    hops.append({'hop': 4, 'name': 'Approval',
                 'new_call': False, 'authority': 'FIXTURE_SIMULATION',
                 'grants': 'nothing',
                 'note': ('This is an isolated test fixture standing in for an '
                          'entrepreneur decision. It is not an approval record, it '
                          'is not written to any table, and it authorises no '
                          'fielding.'),
                 'approved_objective': chosen.research_objective})

    # ---- hop 5: QG on the approved objective --------------------------------
    facts = fixtures._facts()  # noqa: SLF001 - the fixture the QG arms already use
    facts['objective_text'] = chosen.research_objective
    facts['uncertainty_text'] = chosen.problem or chosen.reason
    facts_obj = ConfirmedFacts.model_validate(facts)
    qg_packet = {'contract_version': CONTRACT_VERSION,
                 'schema_version': QG_SCHEMA_VERSION,
                 'source_fingerprint': facts_obj.fingerprint,
                 'confirmed_facts': facts_obj.model_dump(),
                 'field_authority': {'proposed_fields_are_candidates': True,
                                     'confirmed_fields_are_facts': True,
                                     'scientifically_adopted': False,
                                     'fielding_authorized': False}}
    record, raw = call(provider, PROMPTS['QG_FIXED_OPTION_V5'], qg_packet,
                       FixedOptionCandidate, 5, f'{CASE}->objective->question',
                       {'added': 'objective_text from hop 3, uncertainty_text from '
                                 'the same proposal'})
    if raw is None:
        hops.append(record)
        _write(hops)
        return 1
    try:
        candidate = validate_fixed_candidate(
            raw, facts_obj, supported_formats=SUPPORTED,
            approved_population=None, period_required=False,
            population_basis='PROPOSED_NOT_CONFIRMED')
        record['validation'] = {'result': 'PASS', 'decision': candidate.decision,
                                'question': candidate.question}
    except WorkflowHeld as exc:
        record['validation'] = {'result': 'FAIL', 'code': str(exc)}
    hops.append(record)

    _write(hops)
    for hop in hops:
        name = hop.get('name') or f"hop {hop['hop']}"
        verdict = (hop.get('validation') or {}).get('result', 'no validation')
        print(f"{hop['hop']}: {name:<26} {verdict}")
    return 0


def _write(hops) -> None:
    path = OUT / '06_CHAIN_RECORDS.jsonl'
    with io.open(path, 'w', encoding='utf-8', newline='\n') as sink:
        for hop in hops:
            sink.write(json.dumps(hop, ensure_ascii=False, default=str) + '\n')
    print(f'wrote {len(hops)} hops to {path}')


if __name__ == '__main__':
    raise SystemExit(main())
