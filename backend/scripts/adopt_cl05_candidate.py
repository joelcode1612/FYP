"""Task 3 — supersede the authored rule, adopt the validated CL-05 candidate.

`rd_rules_one_active_per_question` allows one ACTIVE rule per question, so the
authored REF-A5-1 rule has to be retired before the cloud candidate can hold the
slot. Retired, not deleted: `supersede` moves the row to SUPERSEDED and writes an
event, which is the CP-ARD-43 precedent and keeps the earlier adoption readable.

Nothing here weakens a constraint. The one-active-rule index stays, the transition
check still runs, and the historical rows are untouched apart from their status.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/adopt_cl05_candidate.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from uuid import UUID

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))


def _load_profile() -> None:
    path = BACKEND / 'var/e2e/pg18/app_pg18.env'
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())


_load_profile()

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

FIXTURE_OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
FIXTURE_M2 = '8244699e-36d1-4274-abde-45a6f89c94bc'

#: The authored rule holding the slot, and the cloud candidate that replaces it.
AUTHORED_CANDIDATE = '07f8c977-a4e0-4bf4-b568-29953bcf600f'
CLOUD_CANDIDATE = '55818bea-a9be-4f67-9faf-3061d49390cf'
RETIRE_RECEIPT = 'RETIRED-FOR-CLOUD-CL-05'
ADOPTION_RECEIPT = 'TESTONLY-CL05-20261129'


def main() -> int:
    from sitewise.db.m2_session import m2_session_for
    from sitewise.project1 import routing_design_binding as binding_resolver
    from sitewise.project1 import routing_design_store as store

    actor = f'user:{FIXTURE_OWNER}'
    engine = create_engine(os.environ['DATABASE_URL'], future=True)
    try:
        with Session(engine) as session:
            # -- what is actually there --------------------------------------
            rows = session.execute(text(
                'SELECT id, candidate_id, status, question_id, reference_rule_id '
                '  FROM project1.routing_design_candidates '
                ' WHERE id IN (CAST(:a AS uuid), CAST(:b AS uuid))'),
                {'a': AUTHORED_CANDIDATE, 'b': CLOUD_CANDIDATE}).mappings().all()
            for row in rows:
                print(f"  {row['candidate_id']:18s} {row['status']:12s} "
                      f"ref={row['reference_rule_id']} q={row['question_id']}")

            cloud = next(r for r in rows if r['candidate_id'] == 'CLOUD-CL-05')
            if cloud['status'] == store.STATUS_ADOPTED:
                print('CL-05 is already adopted; nothing to do')
                return 0

            # -- retire the authored rule ------------------------------------
            authored = next(r for r in rows if r['candidate_id'] == 'TESTONLY-ARD-AQ5')
            if authored['status'] == store.STATUS_ADOPTED:
                store.supersede(session, AUTHORED_CANDIDATE, actor=actor,
                                receipt=RETIRE_RECEIPT)
                session.commit()
                print('superseded the authored rule; its row and events are kept')

            # -- adopt the cloud candidate ------------------------------------
            if cloud['status'] == store.STATUS_CANDIDATE:
                store.begin_review(session, CLOUD_CANDIDATE, actor=actor)
            candidate = store._load(session, CLOUD_CANDIDATE)
            with m2_session_for(UUID(FIXTURE_OWNER)) as m2:
                assessment = binding_resolver.load_assessment(
                    m2, assessment_id=UUID(FIXTURE_M2), owner_user_id=UUID(FIXTURE_OWNER))
                binding = binding_resolver.resolve(m2, assessment=assessment,
                                                   candidate=candidate)
            missing = binding_resolver.unresolved(binding)
            if missing:
                raise SystemExit(f'binding unresolved: {missing}')
            store.adopt(session, CLOUD_CANDIDATE, actor=actor,
                        receipt=ADOPTION_RECEIPT, binding=binding,
                        stimulus_versions=binding_resolver.stimulus_versions(candidate),
                        test_only=True,
                        replaces='d23a9227-9eaf-4b75-815f-03316fa08634')
            session.commit()

            rule = session.execute(text(
                "SELECT id, candidate_id, status FROM project1.routing_design_rules "
                "WHERE question_id = :q AND status = 'ACTIVE'"),
                {'q': 'a5a5a5a5-0000-4000-8000-000000000051'}).mappings().all()
            print('\nACTIVE rule(s) on the A5 question:')
            for row in rule:
                print(f"  rule {str(row['id'])[:8]}  candidate {str(row['candidate_id'])[:8]}")
            return 0
    finally:
        engine.dispose()


if __name__ == '__main__':
    raise SystemExit(main())
