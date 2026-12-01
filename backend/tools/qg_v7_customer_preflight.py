"""Objective-level eligibility matrix and generation preflight. Read only.

Builds the QG V7 envelope from the *customer* candidate bank (Q01–Q13) for one
assessment and reports, per objective, why it can or cannot generate. No provider
call, no database write.
"""
from __future__ import annotations

import json
import os
import sys

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_v7 import PROMPT_KEY  # noqa: E402
from sitewise.project1.qg_v7_input import build_input  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def matrix(assessment_id: str) -> dict:
    engine = create_engine(_url(), future=True)
    source, provenance = build_input(engine, actor_id=ACTOR,
                                     assessment_id=assessment_id, bank='customer')
    rows = []
    for objective in source.objectives:
        rows.append({
            'objective_id': objective.objective_id,
            'name': objective.name,
            'construct': objective.construct_name,
            'authorized': objective.objective_authorized,
            'revalidated': objective.applicability_revalidated,
            'measurement_ready': objective.measurement_ready,
            'exact_offer_required': objective.exact_offer_required,
            'requirements': list(objective.measurement_requirements),
            'decision_ref': objective.decision_ref,
            'eligible': objective.eligible(),
        })
    prompt = PROMPTS[PROMPT_KEY]
    payload = source.model_dump(mode='json', by_alias=True)
    return {
        'assessment_id': assessment_id,
        'binding': payload['binding'],
        'bank': provenance.get('bank_meta'),
        'offer_terms_present': provenance['offer_terms_present'],
        'offer_terms_missing': provenance['offer_terms_missing'],
        'facts': len(payload['confirmed_bcb']),
        'existing_questions': len(payload['existing_questions']),
        'objectives': rows,
        'eligible': [r['objective_id'] for r in rows if r['eligible']],
        'prompt': {'key': PROMPT_KEY, 'version': prompt.version,
                   'sha256': prompt.fingerprint},
        'input_chars': len(json.dumps(payload)),
    }


def main(argv: list[str]) -> int:
    if not argv:
        raise SystemExit(__doc__)
    out = {'assessments': [matrix(a) for a in argv]}
    print(json.dumps(out, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
