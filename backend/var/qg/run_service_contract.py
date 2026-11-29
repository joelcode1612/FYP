"""Run the QG service/contract modules that encoded the old admission hold."""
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
    'tests/project1/test_direct_qg_service.py',
    'tests/project1/test_qg_fixed_options.py',
    'tests/project1/test_objective_admission_policy.py',
    '-q', '--no-header', '-p', 'no:cacheprovider', '--tb=line',
]))
