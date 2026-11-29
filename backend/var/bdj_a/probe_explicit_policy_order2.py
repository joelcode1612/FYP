"""Locate the exact precondition chain in front of the policy check.

v1 showed the first refusal is BDJ_RULE_ADOPTION_REQUIRED, from
``resolve_deterministic_ruleset`` -- which runs *before* the policy is resolved.
This probe supplies the rules adoption the deployed environment carries, so the
question becomes: with adoption satisfied, does the policy check come next, or
is there further database work in between?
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

# The adoption the deployed environment carries, read from its own env file.
dep = (BACKEND / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8')
for line in dep.splitlines():
    line = line.strip()
    if line.startswith('PROJECT1_RULES_M2V2_'):
        key, _, value = line.partition('=')
        os.environ[key.strip()] = value.strip()

from sitewise.core.config import settings
from sitewise.project1 import bdj_policy
from sitewise.project1.model_assisted import run_deterministic
from sitewise.project1.ruleset_resolver import resolve_deterministic_ruleset

print('m2v2 version  :', settings.project1_rules_m2v2_version)
print('m2v2 sha256   :', (settings.project1_rules_m2v2_sha256 or '')[:16])
binding = resolve_deterministic_ruleset('M2V2-20261122-1')
print('binding       :', binding.version, '|', binding.sha256[:16])
print('active policy :', bdj_policy.active())
try:
    run_deterministic(packet={'instrument_version': 'M2V2-20261122-1'},
                      actor_id=None, runtime_engine=None,
                      current_fingerprint=lambda: 'x' * 64)
except Exception as exc:
    print('next refusal  :', type(exc).__name__, '|', exc)
else:
    print('next refusal  : NONE -- reached the database')
