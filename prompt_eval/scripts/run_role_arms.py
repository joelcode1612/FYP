"""CP-PE-00D/00E + Roles 1-2 -- dispatch the BDJ arms to the real provider.

The QG harness (``run_cloud_arms.py``) proved connectivity and the record shape.
This one covers the two BDJ roles, and it is stricter about one thing: the
packet it sends is assembled by the same code path ``bdj.py`` uses, field by
field, including the policy-dependent branches. A packet that differs from
production's would make every verdict describe a prompt nobody runs.

Per arm the packet differs, and the difference is the point:

``rules_v1``    ``{**packet, rule_catalogue}`` -- the catalogue is the findings
                vocabulary, and a finding may only cite an id the detector fired.
``approach_b``  ``{**packet, finding_categories, finding_dispositions,
                research_coverage}`` -- no catalogue at all, because the prompt
                states there is none to copy from.
``objective``   ``{**packet, rule_catalogue, research_coverage, prior_findings,
                objective_request, existing_objectives}`` -- the last three are
                policy, added after ``verify_source`` and outside the fingerprint.

Usage (from the repository root):
    backend/.venv/Scripts/python.exe prompt_eval/scripts/run_role_arms.py --role source
    backend/.venv/Scripts/python.exe prompt_eval/scripts/run_role_arms.py --role objective
"""
from __future__ import annotations

import argparse
import io
import json
import pathlib
import sys
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'prompt_eval'))

import role_cases  # noqa: E402
from sitewise.core.config import settings  # noqa: E402
from sitewise.project1 import bdj_policy, research_coverage  # noqa: E402
from sitewise.project1.bdj import validate_candidates  # noqa: E402
from sitewise.project1.contracts import (  # noqa: E402
    BDJOutput, DISPOSITIONS, POLICY_APPROACH_B, POLICY_RULES_V1, WorkflowHeld,
    digest)
from sitewise.project1.objective_cardinality import plan  # noqa: E402
from sitewise.project1.objective_duplicates import brief  # noqa: E402
from sitewise.project1.objective_proposal import (  # noqa: E402
    ObjectiveProposal, validate_objective_proposal)
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.provider import MODEL, TokenHarbor  # noqa: E402
from sitewise.project1 import finding_intake  # noqa: E402
import sitewise.project1.provider as provider_module  # noqa: E402

OUT_DIR = ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128'
TIMEOUT_SECONDS = 90
COST_CEILING_USD = 1.20

ARMS = {
    'source': {
        'rules_v1': ('BDJ_M2V2', POLICY_RULES_V1),
        'approach_b': ('BDJ_M2V2_APPROACH_B', POLICY_APPROACH_B),
    },
    'objective': {
        'v8': ('BDJ_OBJECTIVE_M2V2_V8', None),
        'v9': ('BDJ_OBJECTIVE_M2V2_V9', None),
    },
}


def _catalogue(packet: dict) -> list[str]:
    """The rule ids the registered detector fires on this packet.

    Imported directly rather than through ``load_rules`` because adoption needs
    a pinned digest and a receipt that an offline harness has no business
    holding. The module is the same one ``load_rules`` would return; what is
    missing here is the *adoption gate*, not the evaluation. A run that skipped
    the gate is labelled ``HARNESS_DIRECT_IMPORT`` in the record so no reader
    mistakes it for an adopted evaluation.
    """
    from sitewise.project1.rules import bdj_m2v2_ig_proposal
    answers = {d['item_key']: {'id': d['answer_revision_id'],
                               'answer_state': d['answer_state'],
                               'value_json': d['value']}
               for d in packet['declarations']}
    return sorted({p['rule_id']
                   for p in bdj_m2v2_ig_proposal.evaluate_candidate_issues(answers)})


def source_packet(packet: dict, policy: str) -> tuple[dict, frozenset[str]]:
    """Assemble exactly what ``BDJEngine.review`` sends for this policy."""
    allowed = _catalogue(packet)
    if bdj_policy.is_approach_b(policy):
        coverage = research_coverage.for_objective_arm(())
        model_packet = {**packet,
                        'finding_categories': list(bdj_policy.categories(policy)),
                        'finding_dispositions': list(DISPOSITIONS),
                        research_coverage.COVERAGE_FIELD: coverage}
        ids = frozenset(row['id']
                        for bucket in (research_coverage.REQUIRED,
                                       research_coverage.OPTIONAL)
                        for row in coverage[bucket])
        return model_packet, ids
    return {**packet, 'rule_catalogue': allowed}, frozenset()


def objective_packet(packet: dict, existing: list[dict]) -> dict:
    """Assemble exactly what ``BDJEngine.propose_objectives`` sends."""
    return {**packet,
            'rule_catalogue': _catalogue(packet),
            research_coverage.COVERAGE_FIELD: research_coverage.for_objective_arm(()),
            finding_intake.FIELD: finding_intake.build(()),
            'objective_request': plan(0),
            'existing_objectives': brief(existing)}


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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--role', default='source', choices=['source', 'objective'])
    parser.add_argument('--arms', default='')
    parser.add_argument('--cases', default='')
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    key = settings.tokenharbor_api_key
    if not key.get_secret_value():
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2

    provider = TokenHarbor(key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode,
                           timeout=TIMEOUT_SECONDS, model=MODEL)

    arm_table = ARMS[args.role]
    wanted = ([a.strip() for a in args.arms.split(',') if a.strip()]
              or list(arm_table))
    cases = (role_cases.source_cases() if args.role == 'source'
             else role_cases.objective_cases())
    if args.cases:
        keep = {c.strip() for c in args.cases.split(',') if c.strip()}
        cases = [c for c in cases if c['id'] in keep]

    out_path = pathlib.Path(args.out) if args.out else (
        OUT_DIR / ('04a_SOURCE_REVIEWER_RECORDS.jsonl' if args.role == 'source'
                   else '04b_OBJECTIVE_DESIGNER_RECORDS.jsonl'))
    out_path.parent.mkdir(parents=True, exist_ok=True)

    spent = 0.0
    written = 0
    with io.open(out_path, 'a', encoding='utf-8', newline='\n') as sink:
        for arm in wanted:
            prompt_key, policy = arm_table[arm]
            prompt = PROMPTS[prompt_key]
            for case in cases:
                packet = case['packet']
                if args.role == 'source':
                    payload, coverage_ids = source_packet(packet, policy)
                    output_type = BDJOutput
                else:
                    payload = objective_packet(packet, case['existing'])
                    coverage_ids = frozenset()
                    output_type = ObjectiveProposal
                schema = output_type.model_json_schema()
                messages = prompt.messages(payload, schema)
                box = capture_raw()
                started = time.monotonic()
                record = {
                    'role': args.role, 'arm': arm, 'test_case_id': case['id'],
                    'intent': case['intent'],
                    'prompt_key': prompt_key,
                    'prompt_version': prompt.version,
                    'prompt_fingerprint': prompt.fingerprint,
                    'input_packet_fingerprint': packet['source_fingerprint'],
                    'model_packet_sha256': digest(payload),
                    'model_packet': payload,
                    'requested_model': MODEL, 'returned_model': None,
                    'policy': policy,
                    'settings': {'temperature': 0, 'timeout_seconds': TIMEOUT_SECONDS,
                                 'structured_mode': provider.mode,
                                 'max_tokens': settings.tokenharbor_max_tokens,
                                 'attempts': 1, 'retries': 0,
                                 'output_schema': output_type.__name__,
                                 'catalogue_source': 'HARNESS_DIRECT_IMPORT'},
                    'request_sha256': digest({'messages': messages, 'model': MODEL,
                                              'schema': schema, 'mode': provider.mode}),
                    'expected': case['expect'],
                }
                try:
                    raw = provider.complete(messages, output_type)
                    record['raw_response'] = box.get('content')
                    record['parsed_response'] = raw
                    record['provider_execution'] = provider.last_execution
                    record['identity'] = provider.last_identity
                    try:
                        if args.role == 'source':
                            output = validate_candidates(
                                raw, packet, set(_catalogue(packet)),
                                policy=policy, coverage_ids=coverage_ids)
                            record['validation'] = {
                                'result': 'PASS',
                                'detail': {'issue_count': len(output.issues),
                                           'kinds': [i.kind for i in output.issues],
                                           'dispositions': [i.disposition
                                                            for i in output.issues],
                                           'cited': sorted({r.item_key
                                                            for i in output.issues
                                                            for r in i.source_refs})}}
                        else:
                            output = validate_objective_proposal(
                                raw, packet, max_recommendations=1)
                            record['validation'] = {
                                'result': 'PASS',
                                'detail': {
                                    'count': len(output.recommendations),
                                    'statuses': [r.recommendation_status
                                                 for r in output.recommendations],
                                    'objectives': [r.research_objective
                                                   for r in output.recommendations],
                                    'cited': sorted({ref.item_key
                                                     for r in output.recommendations
                                                     for ref in r.source_refs})}}
                    except WorkflowHeld as exc:
                        record['validation'] = {'result': 'FAIL', 'code': str(exc)}
                except WorkflowHeld as exc:
                    record['raw_response'] = box.get('content')
                    record['validation'] = {'result': 'FAIL', 'code': str(exc),
                                            'stage': 'provider'}
                    record['provider_execution'] = provider.last_execution
                except Exception:  # noqa: BLE001 - recorded, never retried
                    record['validation'] = {'result': 'FAIL',
                                            'code': 'HARNESS_EXCEPTION',
                                            'detail': traceback.format_exc(limit=2)}
                record['seconds'] = round(time.monotonic() - started, 3)
                execution = record.get('provider_execution') or {}
                record['returned_model'] = execution.get('model_returned')
                cost = execution.get('provider_reported_cost')
                if isinstance(cost, (int, float)):
                    spent += float(cost)
                record['cumulative_cost_usd'] = round(spent, 6)
                sink.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')
                sink.flush()
                written += 1
                verdict = record['validation'].get('result')
                code = record['validation'].get('code', '')
                print(f'{arm} {case["id"]:<26} {verdict:<5} {code:<38} '
                      f'{record["seconds"]:>6.1f}s  ${spent:.4f}')
                if spent > COST_CEILING_USD:
                    print(f'cost ceiling ${COST_CEILING_USD} reached; stopping.')
                    return 3
    print(f'wrote {written} records to {out_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
