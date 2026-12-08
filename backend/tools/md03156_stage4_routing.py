"""Adaptive Routing LLM over the confirmed 10-question pool (EGD-CS design).

One owner-consented call proposes routing dependencies for the entire confirmed
pool. The result is a DRAFT: nothing is adopted and nothing is fielded here.
"""
from __future__ import annotations

import json
from uuid import UUID, uuid4

from sitewise.db.m2_session import get_m2_engine
from sitewise.services import routing_pool_integration as rpi

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
REVISION = 21


def main() -> int:
    engine = get_m2_engine()
    preview = rpi.execution_preview(engine, actor_id=OWNER, assessment_id=AID,
                                   expected_revision=REVISION)
    if not preview['ready_for_consent']:
        print('NOT READY:', preview.get('blockers'))
        return 1
    print('manifest', preview['manifest_sha256'][:16], 'bytes',
          preview['serialized_request_bytes'], flush=True)

    grant = rpi.grant_execution(
        engine, actor_id=OWNER, assessment_id=AID, expected_revision=REVISION,
        manifest_sha256=preview['manifest_sha256'], granted=True,
        request_id=uuid4())
    auth_id = grant['authorization_id']
    print('authorization', auth_id, 'already_recorded', grant.get('already_recorded'),
          flush=True)

    result = rpi.execute(engine, actor_id=OWNER, assessment_id=AID,
                         authorization_id=auth_id)
    print('EXECUTED')
    print(json.dumps(result, indent=2, default=str)[:4000])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
