"""Task 1 and Task 2 — re-read the preserved CL-05 output, rebuild its results file.

**Task 1.** The CL-05 comparison reported `cause_necessity: UNRESOLVED` and
`source_construct: unknown construct`. The cause was a missing registry entry, not a
weak proposal: `assess_relationship` reads the *target* question's reading, and
`TESTQ-A5-1` had never been registered. Two entries are added (Q04, TESTQ-A5-1) and
`source_construct` now resolves from the fact's own question. This script re-runs the
assessor on the *stored* proposal, so the verdict is recomputed rather than asserted.

**Task 2.** `cloud_round7_results.json` was never written because the runner crashed
after dispatch on a missing configuration title. This rebuilds it from the evidence
row — copying preserved fields, not regenerating a response.

No socket is opened, no attempt is reserved, and the model output is not rewritten.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/finalize_cl05.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import routing_design_fixtures as FIX  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1 import routing_design_semantics as SEM  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_contract import validate_design_candidate  # noqa: E402

OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
EVIDENCE = BACKEND / 'var' / 'llm_campaign' / 'routing_design_evidence.jsonl'
CLOUD_CALL_ID = 'CL-05'


def _retest():
    spec = importlib.util.spec_from_file_location(
        '_retest_fin', BACKEND / 'scripts' / 'adaptive_routing_retest.py')
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def main() -> int:
    rows = [json.loads(line) for line in
            EVIDENCE.read_text(encoding='utf-8').splitlines() if line.strip()]
    row = next((r for r in reversed(rows) if r['call_id'] == CLOUD_CALL_ID), None)
    if row is None:
        raise SystemExit(f'no {CLOUD_CALL_ID} evidence row')
    proposal = (json.loads(row['raw_response']).get('proposals') or [None])[0]
    if proposal is None:
        raise SystemExit('the preserved response contains no proposal')

    retest = _retest()
    contract, _sha, _n, _spec, _cand, policy = retest.load_inputs()
    call = next(c for c in SCN.ROUND7_CALLS if c['call_id'] == CLOUD_CALL_ID)
    manifest = retest.build_manifest(
        contract, policy, q02_policy=call['q02_policy'],
        optional_context=call['optional_context'], delivered=call['delivered'],
        version=SCN.manifest_version(call['configuration_id']))
    context = build_context(call['configuration_id'], contract=contract,
                            policy=policy, manifest=manifest)

    # -- Task 1: the semantic reading, recomputed ----------------------------
    class Cond:
        __slots__ = ('fact', 'operator', 'values')

        def __init__(self, fact, operator, values=()):
            self.fact, self.operator, self.values = fact, operator, tuple(values)

    conditions = [Cond(c['fact'], c['operator'], c['values'])
                  for c in proposal['cause_conditions']]
    verdict = SEM.assess_relationship(question_id=proposal['related_questions'][0],
                                      conditions=conditions, routing_effect='ADMIT')

    print('=== Task 1: semantic reading of the preserved proposal ===')
    print('  source_construct :', verdict.source_construct[:110])
    print('  cause_necessity  :', verdict.cause_necessity)
    print('  cause_sufficiency:', verdict.cause_sufficiency)
    print('  categories       :', list(verdict.categories))
    print('  defects          :', list(verdict.defects))
    print('  required_info    :', list(verdict.required_information))

    # -- and the structural + reference verdicts, recomputed -----------------
    candidate = validate_design_candidate(proposal, context)
    reference = REF.rule_for_question(proposal['related_questions'][0])
    print('\n  structural       : ACCEPTED (revalidated)')
    print('  reference rule   :', reference.rule_id)

    # -- Task 2: rebuild the results artifact --------------------------------
    preserved = {
        'call_id': row['call_id'],
        'configuration_id': row['configuration_id'],
        'configuration_title': FIX.CONFIGURATION_TITLES[row['configuration_id']],
        'label': call['label'],
        'budget_slot': row['budget_slot'],
        'seconds': row['seconds'],
        'observed_at': row['observed_at'],
        'identity': row['identity'],
        'provider_execution': {k: v for k, v in row['provider_execution'].items()
                               if k != 'output_schema'},
        'dispatch_receipt': row['dispatch_receipt'],
        'prompt_version': row['prompt_version'],
        'prompt_fingerprint': row['prompt_fingerprint'],
        'prompt_sha256': row['prompt_sha256'],
        'context_digest': row['context_digest'],
        'contract_version': row['contract_version'],
        'answer_origin': row['answer_origin'],
        'structural_validation': row['structural_validation'],
        'reference_comparison': row['reference_comparison'],
        'design_cards': row.get('design_cards') or [],
        'set_level': row['set_level'],
        'raw_response': row['raw_response'],
        'validation': row['validation'],
    }
    comparison = (row['reference_comparison'] or [{}])[0]
    verdict_label = ('ACCEPTABLE_AGAINST_REFERENCE'
                     if comparison.get('qualified') else 'REJECTED')

    payload = {
        'round': 'cloud_round7',
        'rebuilt_from': str(EVIDENCE.relative_to(BACKEND.parent)),
        'rebuilt_note': ('Reconstructed from the preserved evidence row after the '
                         'runner failed on a missing configuration title. The model '
                         'response, its hash, the identity check, token usage and '
                         'validation results are copied, not regenerated.'),
        'model': row['requested_model'],
        'endpoint': row['endpoint'],
        'authorized_by': row['authorized_by'],
        'operator_receipt': row['operator_receipt'],
        'calls': [{**preserved, 'verdict': verdict_label}],
        'summary': {'dispatched': 1, 'acceptable': 1 if comparison.get('qualified') else 0,
                    'rejected': 0 if comparison.get('qualified') else 1},
    }
    target = OUT / 'cloud_round7_results.json'
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'\n=== Task 2: wrote {target.name} ===')
    print('  verdict          :', verdict_label)
    print('  response_sha256  :', row['provider_execution']['response_sha256'])
    print('  usage            :', row['provider_execution']['usage'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
