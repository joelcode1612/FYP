"""Confirm the policy check precedes any database work in run_deterministic.

The handover patch claims a DB-free test can prove the explicit ``policy``
parameter by asserting the *policy* refusal. That is only true if
``require_adopted`` / ``is_deterministic`` run before ``ensure_run`` and before
the packet's assessment_id is parsed. This probe calls the unpatched function
with a packet that carries nothing but an instrument version: whatever it raises
first is the first thing it evaluates.
"""
import os, re, sys
from pathlib import Path
BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / 'src'))
env = (BACKEND / '.env').read_text(encoding='utf-8', errors='replace')
url = re.search(r'^DATABASE_URL=(.*)$', env, re.M).group(1).strip()
pw = re.match(r'^[^:]+://[^:]+:([^@]+)@', url).group(1)
os.environ['DATABASE_URL'] = f'postgresql+psycopg2://postgres:{pw}@127.0.0.1:5433/project1_workflow_tests'
os.environ.pop('PROJECT1_BDJ_POLICY', None)

from sitewise.core.config import settings
from sitewise.project1 import bdj_policy
from sitewise.project1.model_assisted import run_deterministic

print('configured policy      :', repr(settings.project1_bdj_policy))
print('active()               :', bdj_policy.active())
print('is_deterministic(active):', bdj_policy.is_deterministic(bdj_policy.active()))
try:
    run_deterministic(packet={'instrument_version': 'M2V2-20261122-1'},
                      actor_id=None, runtime_engine=None,
                      current_fingerprint=lambda: 'x' * 64)
except Exception as exc:
    print('first refusal          :', type(exc).__name__, '|', exc)
else:
    print('first refusal          : NONE -- reached the database')
import inspect
print('signature              :', str(inspect.signature(run_deterministic)))
