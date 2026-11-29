"""Run the BDJ fallback coordinator suite against the disposable cluster.

The coordinator needs no database, but importing the project's modules resolves
settings, so the disposable clone is named here rather than the protected one.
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
    'tests/project1/test_bdj_fallback.py',
    '-q', '--no-header', '-p', 'no:cacheprovider', '--tb=short',
]))
