"""Show the timeout each dispatch path actually receives.

CP-B02 correction: the deployment-wide default and the question-generation
budget are two different numbers now.  The default keeps the adopted 180 s value
(adaptive routing and the explanation service have their own consumers), while
QG uses its own budget so an unrelated deployment change cannot silently re-price
every questionnaire generation.

The assertions below therefore check the *relationships* that must hold rather
than a single magic number, which is what let the previous version of this audit
go stale the moment the QG budget moved.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend' / 'src'))

from sitewise.core import config as core_config
from sitewise.core.config import settings, provider_timeout_seconds
from sitewise.services import qg_v7_execution
from sitewise.project1 import runs as project1_runs
from sitewise.project1 import provider as provider_module

print('deployment default (env)     :', settings.tokenharbor_timeout_seconds)
print('effective (clamped)          :', provider_timeout_seconds())
print('ceiling                      :', core_config.MAX_TOKENHARBOR_TIMEOUT_SECONDS)
print('QG-specific configured       :', settings.qg_timeout_seconds)
print('QG effective (clamped)       :', core_config.qg_provider_timeout_seconds())
print()
print('QG V7 execution_limits      :', qg_v7_execution.execution_limits()['timeout_seconds'])
print('QG V7 envelope_limits       :', qg_v7_execution.envelope_limits(
    initial_calls=9)['timeout_seconds'])
print('project1.runs reported      :', project1_runs.provider_timeout_seconds())
print('in-flight grace (runs)      :', project1_runs.in_flight_grace())

# The manifest is what consent binds to, so the number that matters is the one
# inside execution_limits.  A disclosure that disagrees with the enforcement is
# worse than no disclosure, so it must equal the QG budget exactly.
m = qg_v7_execution.execution_limits(output_token_limit=4000)
assert m['timeout_seconds'] == core_config.qg_provider_timeout_seconds(), m
assert m['timeout_seconds'] == settings.qg_timeout_seconds, m
print('\nmanifest/consent-bound timeout equals the QG budget:', m['timeout_seconds'])

# Never above the adopted ceiling, whatever the environment says.
assert m['timeout_seconds'] <= core_config.MAX_TOKENHARBOR_TIMEOUT_SECONDS
print('QG budget within the adopted ceiling               :', True)

# The adapter the QG path builds must carry the disclosed value.
adapter = provider_module.TokenHarbor(
    settings.tokenharbor_api_key, enabled=True, model=settings.qg_model,
    structured_mode=settings.tokenharbor_structured_mode,
    timeout=m['timeout_seconds'],
    identity_exception=settings.tokenharbor_model_identity_exception,
    max_tokens=m['maximum_output_tokens'])
assert adapter.timeout == m['timeout_seconds'], (adapter.timeout, m['timeout_seconds'])
print('adapter timeout equals the disclosed manifest value:', adapter.timeout)
print('adapter model                                      :', adapter.model)
print('adapter max_tokens                                 :', adapter.effective_max_tokens())

# A backup sibling must inherit the same budget: a fallback that changed the
# timeout would be a second provider with its own unstated configuration.
sibling = adapter.with_model(settings.tokenharbor_fallback_model)
assert sibling.timeout == adapter.timeout
assert sibling.effective_max_tokens() == adapter.effective_max_tokens()
print('backup sibling shares timeout and cap              :',
      sibling.timeout, sibling.effective_max_tokens(), sibling.model)

# Semantics note, asserted so nobody reads this number as a wall-clock cap:
# ``complete`` bounds per-read inactivity and the phases around the stream, not
# the total call duration.  Observed QG durations reach 77 s at a 30 s budget.
print('\nNOTE: the value bounds per-read inactivity, not total call duration.')
