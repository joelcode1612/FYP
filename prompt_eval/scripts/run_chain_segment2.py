"""CP-PE-CHAIN segment 2 -- approval fixture -> QG, starting from a validated objective.

Segment 1 (``run_chain.py``) reached hop 3 and stopped: the objective the model
produced was refused with ``BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING`` because
``M2V2-08`` is not in ``SUPPORTING_LITERALS``. That refusal is a result, and it is
recorded rather than worked around.

To still demonstrate the third model boundary, this script starts from an
objective the validator *did* accept in the standalone grid
(``obj_undecided_area``, V8), applies the same fixture approval, and dispatches
QG. The seam between the two segments is stated in every record.
"""
from __future__ import annotations

import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'prompt_eval'))

import fixtures  # noqa: E402
from sitewise.core.config import settings  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.disclosure import QG_SCHEMA_VERSION  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.provider import MODEL, TokenHarbor  # noqa: E402
from sitewise.project1.qg_contract import CONTRACT_VERSION, ConfirmedFacts  # noqa: E402
from sitewise.project1.qg_fixed_options import (  # noqa: E402
    FixedOptionCandidate, validate_fixed_candidate)
import run_chain as chain  # noqa: E402

OUT = ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128'
OBJECTIVE_RECORDS = OUT / '04b_OBJECTIVE_DESIGNER_RECORDS.jsonl'
SOURCE_CASE = 'obj_undecided_area'
ARM = 'v8'
SUPPORTED = frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                       'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE'})


def main() -> int:
    key = settings.tokenharbor_api_key
    if not key.get_secret_value():
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2
    provider = TokenHarbor(key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode,
                           timeout=chain.TIMEOUT_SECONDS, model=MODEL)

    rows = [json.loads(line) for line in io.open(OBJECTIVE_RECORDS, encoding='utf-8')
            if line.strip()]
    record = [r for r in rows if r['arm'] == ARM
              and r['test_case_id'] == SOURCE_CASE][0]
    body = json.loads(record['raw_response'])
    proposal = (body.get('recommendations') or [{}])[0]
    objective = proposal.get('research_objective')
    if not objective:
        print('no accepted objective to continue from')
        return 1

    hops = [
        {'hop': 3, 'name': 'BDJ Objective Designer',
         'new_call': False, 'reused': True,
         'source_record': f'{ARM}:{SOURCE_CASE}',
         'prompt_version': record['prompt_version'],
         'prompt_fingerprint': record['prompt_fingerprint'],
         'validation': record['validation'],
         'approved_objective': objective,
         'seam': ('segment 2 starts here because segment 1 stopped at hop 3 on a '
                  'validator refusal (BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING); this '
                  'objective is the accepted output of a separate, recorded run')},
        {'hop': 4, 'name': 'Approval', 'new_call': False,
         'authority': 'FIXTURE_SIMULATION', 'grants': 'nothing',
         'note': ('Isolated test fixture standing in for an entrepreneur decision. '
                  'Not an approval record, not written to any table, authorises no '
                  'fielding.')},
    ]

    facts = fixtures._facts()  # noqa: SLF001
    facts['objective_text'] = objective
    facts['uncertainty_text'] = proposal.get('problem') or proposal.get('reason')
    facts_obj = ConfirmedFacts.model_validate(facts)
    packet = {'contract_version': CONTRACT_VERSION,
              'schema_version': QG_SCHEMA_VERSION,
              'source_fingerprint': facts_obj.fingerprint,
              'confirmed_facts': facts_obj.model_dump(),
              'field_authority': {'proposed_fields_are_candidates': True,
                                  'confirmed_fields_are_facts': True,
                                  'scientifically_adopted': False,
                                  'fielding_authorized': False}}

    record, raw = chain.call(provider, PROMPTS['QG_FIXED_OPTION_V5'], packet,
                             FixedOptionCandidate, 5, 'chain-segment-2',
                             {'added': 'objective_text from the accepted proposal; '
                                       'uncertainty_text from its problem statement'})
    if raw is None:
        hops.append(record)
        chain._write(hops)  # noqa: SLF001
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

    path = OUT / '06_CHAIN_SEGMENT2_RECORDS.jsonl'
    with io.open(path, 'w', encoding='utf-8', newline='\n') as sink:
        for hop in hops:
            sink.write(json.dumps(hop, ensure_ascii=False, default=str) + '\n')
    for hop in hops:
        print(hop['hop'], hop.get('name', ''),
              (hop.get('validation') or {}).get('result', ''))
    print('wrote', path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
