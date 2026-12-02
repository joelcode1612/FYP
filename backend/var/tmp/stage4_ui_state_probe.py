"""Stage 4 UI-state probe for marketplace assessment -> M2 1ec3e873... (read-only).

Mounts the real app with the pg18 profile environment and dumps exactly the
payloads the Stage 4 surface renders from: qg-candidates, qg-v7/selection and
confirmed-question-pool. Authentication is overridden inside this process only.
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

BACKEND = pathlib.Path(__file__).resolve().parents[2]
M2 = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
REV = 37


def load_env() -> None:
    path = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ[key.strip()] = value.strip()


def main() -> int:
    load_env()
    sys.path.insert(0, str(BACKEND / 'src'))
    from fastapi.testclient import TestClient

    from sitewise.db.models.user import User
    from sitewise.dependencies import AuthenticatedUser, get_active_user, get_current_user
    from sitewise.main import app

    owner = uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
    actor = AuthenticatedUser(token=None, profile=User(
        user_id=owner, email='tabhello1612@gmail.com', role='entrepreneur',
        account_status='active'))
    app.dependency_overrides[get_active_user] = lambda: actor
    app.dependency_overrides[get_current_user] = lambda: actor
    client = TestClient(app)

    # The binding read the page performs first: marketplace -> M2 args.
    m2 = f'/api/v1/m2/assessments/{M2}'
    wf = f'/api/v1/project1-workflow/assessments/{M2}'

    binding = client.get(f'{m2}/qg-v7/selection').json()
    print('qg-v7/selection:', binding.get('revision'), binding.get('confirmation_id'))
    print('  schema_adopted:', binding.get('schema_adopted'))
    rows = binding.get('candidates') or []
    print(f'  candidates: {len(rows)}')
    for r in rows:
        live = bool((r.get('legacy_candidate')))
        print(f"   {r['candidateId' if False else 'candidate_id'][:44]:46} "
              f"{str(r.get('objective_id')):6} "
              f"{(r.get('review') or {}).get('decision'):20} "
              f"elig={str(r.get('eligible_for_selection')):5} "
              f"sel={str(r.get('selected')):5} conf={str(r.get('selection_confirmed')):5} "
              f"LIVE={str(live):5} mode={r.get('execution_mode')} "
              f"blockers={r.get('selection_blockers')}")

    legacy = client.get(f'{m2}/qg-candidates').json()
    lrows = legacy.get('candidates') or []
    print(f'\nqg-candidates: {len(lrows)}')
    for r in lrows:
        print(f"   {str(r.get('candidate_id'))[:8]}  {str(r.get('objective_id')):10} "
              f"state={r.get('candidate_state')} mode={r.get('execution_mode')} "
              f"model={r.get('model_requested')}")

    confirmation = binding.get('confirmation_id')
    pool = client.get(
        f'{wf}/confirmed-question-pool?expected_revision={REV}'
        f'&confirmation_id={confirmation}').json()
    if isinstance(pool.get('detail'), dict):
        print('\nconfirmed-question-pool:', json.dumps(pool['detail'])[:200])
        return 0
    qs = pool.get('questions') or []
    print(f'\nconfirmed-question-pool: questions={len(qs)} '
          f'excluded={len(pool.get("excluded") or [])} '
          f'v7_excluded={len(pool.get("v7_excluded") or [])}')
    for q in qs:
        print(f"   accepted {str(q.get('candidate_id'))[:44]:46} {q.get('objective_id')}")
    for q in pool.get('v7_excluded') or []:
        print(f"   v7_excl  {str(q.get('question_id'))[:44]:46} {q.get('reasons')}")
    for q in pool.get('excluded') or []:
        print(f"   excl     {str(q.get('candidate_id'))[:44]:46} {q.get('reasons')}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
