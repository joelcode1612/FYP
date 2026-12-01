"""Backfill: run the server's own objective-resolution step for one admission.

Why this exists: approval now resolves the objective automatically, inside the
decision request. The approval on this assessment was recorded *before* that step
existed, so its admission has no objective row. This calls the same resolver the
route calls (``_resolve_admitted_objective``), which re-verifies every identity
against the current confirmation before writing anything.

It does not approve, decide or authorise anything: the admission was written by
the owner's own approval.
"""
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sitewise.core.config import settings

url = settings.database_url
if 'project1_pg18_migrated_tests' not in url:
    raise SystemExit(f'Refusing to write: unexpected database {url.split("/")[-1]!r}')
print('database:', url.rsplit('/', 1)[-1])

from sitewise.api.v1.project1_objective_proposals import _resolve_admitted_objective

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ADMISSION = UUID('c303394d-9adb-48cc-9b0e-cc3b4cd9e969')

result = _resolve_admitted_objective(actor_id=ACTOR, admission_id=ADMISSION)
for key, value in result.items():
    print(f'{key:>18}: {value}')
