"""Read-only probe for the Stage 4 503 (BDJ_OBJECTIVE_CONTRACT_NOT_SELECTED).

Loads the real pg18 profile environment, mounts the real ``sitewise.main:app``
in-process and calls four routes as the assessment owner. It overrides only the
authentication dependency -- the application has no development auth bypass and
this script does not add one: the override lives inside this process and is
never mounted on a server.

No writes. No provider call.

    backend/.venv/Scripts/python.exe backend/var/tmp/stage4_503_probe.py
    backend/.venv/Scripts/python.exe backend/var/tmp/stage4_503_probe.py --contract findings
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import uuid

BACKEND = pathlib.Path(__file__).resolve().parents[2]
ASSESSMENT = '15ad0136-6b51-4ce7-aeb8-762f7db41119'
REVISION = 37
CONTEXT = '3983b3c5-0a29-58e1-aafe-3b4f0491dd93'
CONFIRMATION = 'b2fffe21-d77a-4cd5-b54a-c475eee8dd66'
OWNER = uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')


def load_env() -> None:
    path = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        os.environ[key.strip()] = value.strip()


def main(argv: list[str]) -> int:
    load_env()
    forced = None
    if '--contract' in argv:
        forced = argv[argv.index('--contract') + 1]
        os.environ['PROJECT1_BDJ_CONTRACT'] = forced
    sys.path.insert(0, str(BACKEND / 'src'))

    from sitewise.core.config import settings, selected_bdj_contract
    print('PROJECT1_BDJ_CONTRACT (effective) :', settings.project1_bdj_contract,
          '| selected_bdj_contract():', selected_bdj_contract())

    from fastapi.testclient import TestClient

    from sitewise.db.models.user import User
    from sitewise.dependencies import AuthenticatedUser, get_active_user
    from sitewise.main import app

    profile = User(user_id=OWNER, email='tabhello1612@gmail.com',
                   role='entrepreneur', account_status='active')
    actor = AuthenticatedUser(token=None, profile=profile)
    app.dependency_overrides[get_active_user] = lambda: actor
    client = TestClient(app)

    base = '/api/v1/project1-workflow/assessments/' + ASSESSMENT
    m2 = '/api/v1/m2/assessments/' + ASSESSMENT

    calls = [
        ('GET objective-proposals  <-- the failing call',
         f'{base}/objective-proposals?expected_revision={REVISION}&context_id={CONTEXT}'),
        ('GET qg-v7/objectives  (canonical registry)',
         f'{m2}/qg-v7/objectives?confirmation_id={CONFIRMATION}&context_id={CONTEXT}'),
        ('GET qg-v7/selection  (current question pool)',
         f'{m2}/qg-v7/selection'),
        ('GET confirmed-question-pool',
         f'{base}/confirmed-question-pool?expected_revision={REVISION}'
         f'&confirmation_id={CONFIRMATION}'),
        ('GET qg-candidates',
         f'{m2}/qg-candidates'),
    ]

    for label, url in calls:
        print(f'\n{label}')
        try:
            response = client.get(url)
        except Exception as exc:  # noqa: BLE001 - a probe reports, never raises
            print(f'  RAISED {type(exc).__name__}: {exc}')
            continue
        print(f'  HTTP {response.status_code}')
        try:
            body = response.json()
        except Exception:  # noqa: BLE001
            print('  <non-json>', response.text[:200])
            continue
        if isinstance(body, dict) and isinstance(body.get('detail'), dict):
            print('  detail:', json.dumps(body['detail'], ensure_ascii=False))
            continue
        if isinstance(body, dict):
            counts = {k: len(v) for k, v in body.items() if isinstance(v, list)
                      and k in ('objectives', 'questions', 'proposals',
                                'candidates', 'excluded', 'v7_excluded')}
            print('  counts:', json.dumps(counts))
            for key in ('objectives', 'proposals'):
                for row in (body.get(key) or [])[:8]:
                    if key == 'objectives':
                        print('   -', row.get('objective_id'), row.get('name'),
                              'approved=', row.get('approved'),
                              'eligible=', row.get('eligible'),
                              'hold=', row.get('hold_reason'))
                    else:
                        print('   -', str(row.get('proposal_id'))[:8],
                              row.get('review_state'))
            if 'generation' in body:
                gen = body['generation']
                print('   generation:', json.dumps(
                    {k: gen.get(k) for k in ('eligible', 'reason', 'approved',
                                             'pending', 'remaining')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
