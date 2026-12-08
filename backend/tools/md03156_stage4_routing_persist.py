"""Persist the routing-design abstentions and record them as independent questions.

The Adaptive Routing LLM proposed no conditional dependency for any of the ten
confirmed questions; it abstained on each with INDEPENDENT_QUESTION. That is a
scientific result, not a failure: the pool has no supported branching, and
inventing one would be worse than recording independence. Each abstention is
persisted, moved to review, and confirmed as independent by the owner.
"""
from __future__ import annotations

import json
from uuid import UUID

from sqlalchemy.orm import Session

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1 import routing_design_store as store
from sitewise.services import confirmed_routing_policy as rp

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
REVISION = 21
RESULT = ('var/llm_campaign/confirmed_pool/'
          '626e0714-8f64-54cd-b605-74316d2d36bf.result.json')
RECEIPT = 'Owner confirmed the routing abstention for this question'


def main() -> int:
    engine = get_m2_engine()
    record = json.loads(open(RESULT, encoding='utf-8').read())

    with Session(engine) as session:
        ids = store.record_admitted(session, record)
        session.commit()
    print('admitted candidates:', len(ids), flush=True)

    actor = 'user:' + str(OWNER)
    with Session(engine) as session:
        for candidate_id in ids:
            store.begin_review(session, candidate_id, actor=actor, receipt=RECEIPT)
        session.commit()
    print('moved to UNDER_REVIEW', flush=True)

    confirmed = 0
    with Session(engine) as session:
        for candidate_id in ids:
            try:
                rp.confirm_independent(
                    session, engine, actor_id=OWNER, assessment_id=AID,
                    candidate_id=candidate_id, expected_revision=REVISION,
                    receipt=RECEIPT)
                confirmed += 1
            except Exception as exc:  # noqa: BLE001 - report the refusal verbatim
                print('  skip', candidate_id, type(exc).__name__, exc)
        session.commit()
    print('independence confirmed:', confirmed, flush=True)

    with Session(engine) as session:
        bundle = rp.assemble(session, engine, actor_id=OWNER, assessment_id=AID,
                             expected_revision=REVISION, include_execution_policy=False)
    print('assemble ready:', bundle['ready'])
    if not bundle['ready']:
        print('blockers:', json.dumps(bundle['blockers'], default=str)[:800])
        return 1
    design = bundle['bundle']['design']
    print('design version:', design.get('version'))
    print('questions:', len(design.get('questions') or []))
    print('transitions:', len(design.get('transitions') or []))
    print('conditional transitions:',
          sum(1 for t in design.get('transitions') or [] if t.get('conditions')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
