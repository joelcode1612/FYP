"""Run only the QG candidate API module against the disposable clone.

Same principal reasoning as ``run_privileged.py``: the module's engine is built
as ``postgres`` on 5433, so ``DATABASE_URL`` must name the same principal or the
RLS policy correctly refuses the seed writes.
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
    'tests/api/test_qg_candidate_api.py',
    '-q', '--no-header', '-p', 'no:cacheprovider', '-x', '--tb=short',
]))
