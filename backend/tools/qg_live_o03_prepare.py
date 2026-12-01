"""Freeze the QG-LIVE-O03-01 input snapshot and print both model prompts.

No provider call, no database write. Produces the artifacts CP03–CP05 require:
the retrieved BCB values, the frozen input and its digest, and the exact system
and user prompts both models will receive.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_v7 import Output, PROMPT_KEY  # noqa: E402
from sitewise.project1.qg_v7_input import build_input  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
ASSESSMENT = 'df15adf3-be2c-4751-86aa-78fda663cf93'
OBJECTIVE = 'O03'
REQUESTED = 10
OUT = os.path.join(os.path.dirname(__file__), '..', '..', 'deliverables', 'QG_LIVE_O03_01')


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def main() -> int:
    os.makedirs(OUT, exist_ok=True)
    engine = create_engine(_url(), future=True)
    source, provenance = build_input(
        engine, actor_id=ACTOR, assessment_id=ASSESSMENT, bank='customer',
        candidate_pool_cap=20, requested_count=REQUESTED,
        objective_ids=[OBJECTIVE])
    payload = source.model_dump(mode='json', by_alias=True)
    frozen = json.dumps(payload, indent=1, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(frozen.encode('utf-8')).hexdigest()

    with open(os.path.join(OUT, 'frozen.input.json'), 'w', encoding='utf-8') as handle:
        handle.write(frozen)

    prompt = PROMPTS[PROMPT_KEY]
    schema = Output.model_json_schema()
    messages = prompt.messages(payload, schema)
    with open(os.path.join(OUT, 'prompts.json'), 'w', encoding='utf-8') as handle:
        json.dump({'prompt_key': PROMPT_KEY, 'prompt_version': prompt.version,
                   'prompt_sha256': prompt.fingerprint,
                   'input_digest': digest, 'messages': messages,
                   'output_schema': schema}, handle, indent=1, ensure_ascii=False)

    objective = next(o for o in source.objectives if o.objective_id == OBJECTIVE)
    offer = source.offer
    report = {
        'assessment_id': ASSESSMENT,
        'confirmation_id': provenance['confirmation_id'],
        'revision': provenance['revision'],
        'context_id': provenance['context_id'],
        'bcb_fingerprint': provenance['bcb_fingerprint'],
        'bcb_schema': provenance['bcb_schema'],
        'bcb_builder': provenance['bcb_builder'],
        'o03': {
            'construct': objective.construct_name,
            'authorized': objective.objective_authorized,
            'revalidated': objective.applicability_revalidated,
            'measurement_ready': objective.measurement_ready,
            'eligible': objective.eligible(),
            'requirements': list(objective.measurement_requirements),
            'decision_ref': objective.decision_ref,
        },
        'offer': {term: (getattr(offer, term).value if getattr(offer, term) else None)
                  for term in ('product', 'portion', 'price', 'service', 'charges')},
        'offer_missing': provenance['offer_terms_missing'],
        'data_conflicts': provenance['data_conflicts'],
        'bank': provenance['bank_meta'],
        'baseline_questions': len(payload['existing_questions']),
        'facts': len(payload['confirmed_bcb']),
        'requested_count': payload['policy']['requested_count'],
        'selected_objective_ids': payload['policy']['selected_objective_ids'],
        'candidate_pool_cap': payload['policy']['candidate_pool_cap'],
        'input_digest': digest,
        'prompt_sha256': prompt.fingerprint,
        'system_prompt_chars': len(messages[0]['content']),
        'user_prompt_chars': len(messages[-1]['content']),
        'request_bytes': len(json.dumps({'model': 'x', 'messages': messages}).encode()),
    }
    with open(os.path.join(OUT, 'cp03-cp05-preparation.json'), 'w', encoding='utf-8') as handle:
        json.dump(report, handle, indent=1, ensure_ascii=False)
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
