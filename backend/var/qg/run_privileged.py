"""Run the QG database tests with the disposable cluster's own principal.

The test modules build their engine as `postgres` on 5433 (see
`test_qg_consent_store._engine`). Tests that go through `settings` must use the
same principal, otherwise they connect as the non-privileged `sitewise_e2e`,
whose RLS policy correctly refuses seed writes to `m2_instrument_versions`.
That is a fixture-configuration mismatch, not a defect and not a reason to
disable RLS: the disposable clone's superuser already bypasses RLS by design
(verified: rolsuper=True, rolbypassrls=True, no FORCE ROW LEVEL SECURITY).
"""
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
env = (BACKEND / '.env').read_text(encoding='utf-8', errors='replace')
url = re.search(r'^DATABASE_URL=(.*)$', env, re.M).group(1).strip()
password = re.match(r'^[^:]+://[^:]+:([^@]+)@', url).group(1)
os.environ['DATABASE_URL'] = (
    f'postgresql+psycopg2://postgres:{password}@127.0.0.1:5433/project1_workflow_tests')

import pytest  # noqa: E402

sys.exit(pytest.main([
    'tests/project1/test_qg_consent_store.py',
    'tests/project1/test_qg_iteration.py',
    'tests/api/test_qg_candidate_api.py',
    '-q', '--no-header', '-p', 'no:cacheprovider',
]))
