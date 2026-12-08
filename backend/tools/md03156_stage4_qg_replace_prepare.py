"""Dry-run the two replacement dispatches (O02, O06). Consumes no provider quota."""
from __future__ import annotations

import json
from uuid import UUID

from sitewise.db.m2_session import get_m2_engine
from sitewise.services import qg_v7_execution

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
TOKENS = 8000

COUNTS = {'O02': 1, 'O06': 1}
PURPOSES = {'O02': ['VALIDATION'], 'O06': ['EXPLORATION']}


def main() -> int:
    engine = get_m2_engine()
    objs = list(COUNTS)
    quantity = sum(COUNTS.values())
    try:
        preview = qg_v7_execution.prepare(
            engine, actor_id=OWNER, assessment_id=AID, objective_ids=objs,
            quantity=quantity, question_counts=COUNTS, request_purposes=PURPOSES,
            output_token_limit=TOKENS)
    except Exception as exc:  # noqa: BLE001 - report the contract refusal verbatim
        print('PREPARE REFUSED:', type(exc).__name__, exc)
        return 1
    print('PREPARE OK')
    for key in ('manifest_sha256', 'quantity', 'objective_ids', 'question_counts',
                'request_purposes', 'cumulative_dispatch_ceiling'):
        if key in preview:
            print(f'  {key}: {preview[key]}')
    plan = preview.get('plan') or preview.get('requests') or []
    print('  planned requests:', len(plan))
    for req in plan if isinstance(plan, list) else []:
        print('   -', json.dumps(req, ensure_ascii=False)[:220])
    print('\nFULL MANIFEST KEYS:', sorted(preview.keys()))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
