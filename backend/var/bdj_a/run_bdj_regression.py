"""Regression sweep for the BDJ surface after the Approach B / shared changes."""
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
    'tests/project1/test_bdj_approach_b.py',
    'tests/project1/test_bdj_fallback.py',
    'tests/project1/test_bdj_m2v1_rules.py',
    'tests/project1/test_bdj_discovery_candidate.py',
    'tests/project1/test_bdj_source_request_completeness.py',
    'tests/project1/test_bdj_finding_reference_projection.py',
    'tests/project1/test_measurement_policy.py',
    'tests/project1/test_objective_admission_policy.py',
    '-q', '--no-header', '-p', 'no:cacheprovider', '--tb=line',
]))
