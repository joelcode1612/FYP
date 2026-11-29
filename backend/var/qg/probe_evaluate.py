"""Probe what ``DirectQgService.evaluate`` now returns, now that drafting is
no longer gated by respondent admission. Prints the result envelope only.
"""
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / 'tests' / 'project1'))
sys.path.insert(0, str(BACKEND / 'src'))

import test_direct_qg_service as t  # noqa: E402

svc, calls, measurement = t.service()
result = t.evaluate(svc, measurement)

out = {
    'status': result.get('status'),
    'code': result.get('code'),
    'runner_calls': calls,
    'composition': result.get('composition'),
    'respondent_admission': result.get('respondent_admission'),
    'keys': sorted(result.keys()),
}
print(json.dumps(out, indent=2, default=str))
