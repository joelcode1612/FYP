"""Stage 4: genuine Question Generation for the MD-03156 assessment.

prepare -> grant (owner-authorized) -> generate, through the existing QG v7
service, ledger and disclosure predicate. No direct SQL, no prompt override.
"""
from __future__ import annotations

import json
from uuid import UUID, uuid4

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.provider import MODEL
from sitewise.services import qg_v7_execution
from sitewise.services.legacy_qg_generation import generate

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CID = UUID('91f88988-8d44-44e1-9ad6-13c693164d92')
CTX = UUID('d27b01cf-f96d-5e30-9dd5-5f6c382bc167')
OBJS = ['O01', 'O02', 'O03', 'O04', 'O05', 'O06']
PURPOSES = {o: (['EXPLORATION', 'EXPLORATION'] if o == 'O03'
                else ['VALIDATION', 'VALIDATION']) for o in OBJS}
COUNTS = {o: 2 for o in OBJS}
QUANTITY = 12
TOKENS = 4000


def main() -> int:
    engine = get_m2_engine()
    preview = qg_v7_execution.prepare(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=OBJS,
        quantity=QUANTITY, question_counts=COUNTS, request_purposes=PURPOSES,
        output_token_limit=TOKENS)
    print('manifest_sha256', preview['manifest_sha256'], flush=True)

    granted = qg_v7_execution.grant(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=OBJS,
        quantity=QUANTITY, model=MODEL, manifest_sha256=preview['manifest_sha256'],
        granted=True, request_id=uuid4(), question_counts=COUNTS,
        request_purposes=PURPOSES, output_token_limit=TOKENS)
    consent_ids = granted.get('consent_ids') or []
    print('consent slots', len(consent_ids), flush=True)

    result = generate(
        engine, actor_id=OWNER, assessment_id=AID, confirmation_id=CID,
        context_id=CTX, objective_ids=OBJS, quantity=QUANTITY, model=MODEL,
        consent_id=consent_ids[0] if consent_ids else None,
        question_counts=COUNTS, request_purposes=PURPOSES,
        output_token_limit=TOKENS)
    print('GENERATE_RESULT', json.dumps(result, default=str)[:4000], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
