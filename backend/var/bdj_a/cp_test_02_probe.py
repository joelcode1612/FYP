"""CP-BDJ-A-TEST-02 — in-process proof of the explicit-policy change.

Read-only with respect to ``backend/src/``. Nothing here writes a source file,
applies the patch, restarts a service, opens a socket or connects to a database.

Technique
---------
The unpatched ``run_deterministic`` has no ``policy`` parameter, so the patched
semantics are exercised by (a) importing the real module for the no-override
direction, and (b) compiling an **in-memory** copy of ``model_assisted.py`` with
the two-line diff applied, so the exact patched function runs against the real
``bdj_policy``, ``ruleset_resolver`` and ``BDJEngine``. The in-memory copy is
never written to disk.

Run:
    .venv/Scripts/python.exe var/bdj_a/cp_test_02_probe.py
"""
from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import sys
import types
from pathlib import Path
from uuid import UUID

HERE = Path(__file__).resolve()
BACKEND = HERE.parents[2]
SRC = BACKEND / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(HERE.parent))

# Fail-closed database target. Nothing below connects, but if a stray call tried
# it must not reach a live database (and never 5544).
os.environ['DATABASE_URL'] = (
    'postgresql+psycopg2://nobody:nobody@127.0.0.1:1/none')

import test_rules as R                                              # noqa: E402
from sitewise.core.config import settings                          # noqa: E402
from sitewise.project1 import bdj_policy                           # noqa: E402
from sitewise.project1.bdj import BDJEngine                        # noqa: E402
from sitewise.project1.contracts import (                          # noqa: E402
    POLICY_APPROACH_B, POLICY_EXPANDED_A, POLICY_RULES_V1,
    WorkflowHeld, digest,
)
from sitewise.project1.rules import bdj_m2v2_expanded_a as RULES   # noqa: E402
from sitewise.project1.ruleset_resolver import (                   # noqa: E402
    resolve_deterministic_ruleset,
)

# -- the real, owner-approved binding (var/e2e/pg18/app_pg18.env:249-255) ------
POLICY_PIN = 'APPROACH_B'
INSTRUMENT = 'M2V2-20261122-1'
VERSION = 'BDJ-M2V2-A-2.0'
SHA256 = ('9b570cd571b162fe469ea7b43d9e57902eee0d81febe840eab48586078e4725b')
RECEIPT = (
    'Owner directed 2026-11-27 that Approach B be replaced by expanded '
    'deterministic Approach A, recorded as APPROVED_FOR_IMPLEMENTATION for '
    'BDJ-M2V2-A-2.0 (sha256 9b570cd5...) on instrument M2V2-20261122-1 only. '
    'Deterministic evaluation only: no provider is dispatched, so no model '
    'identity, token usage or provider receipt is recorded. Every finding '
    'remains candidate-only.')

ROWS: list[tuple[bool, str, str]] = []
DETAIL: list[str] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    ROWS.append((bool(ok), name, str(detail)))


def note(text: str) -> None:
    DETAIL.append(text)


def apply_binding(*, version=VERSION, sha256=SHA256, receipt=RECEIPT,
                  policy=POLICY_PIN) -> None:
    """Set the deployment configuration in-process (no env file, no restart)."""
    settings.project1_rules_m2v2_a_version = version
    settings.project1_rules_m2v2_a_sha256 = sha256
    settings.project1_rules_m2v2_a_adoption_receipt = receipt
    settings.project1_bdj_policy = policy


class ReachedDeterministicPath(RuntimeError):
    """Sentinel: the patched function got past policy and into run provisioning."""


# -- build an in-memory patched copy of model_assisted.py ----------------------
MA_PATH = SRC / 'sitewise/project1/model_assisted.py'
source = MA_PATH.read_text(encoding='utf-8')

OLD_SIG = ("def run_deterministic(*, packet: dict, actor_id: UUID, runtime_engine,\n"
           "                      current_fingerprint: Callable[[], str]) -> dict:")
NEW_SIG = ("def run_deterministic(*, packet: dict, actor_id: UUID, runtime_engine,\n"
           "                      current_fingerprint: Callable[[], str],\n"
           "                      policy: str | None = None) -> dict:")
OLD_RESOLVE = ("    policy = bdj_policy.require_adopted(bdj_policy.active(), instrument)")
NEW_RESOLVE = ("    policy = bdj_policy.require_adopted(policy or bdj_policy.active(), instrument)")

check('current source still has exactly one run_deterministic signature',
      source.count('def run_deterministic(') == 1,
      f'count={source.count("def run_deterministic(")}')
# The identical resolution line also exists in run_model_assisted (line 376).
# The patch MUST be anchored to the run_deterministic body; a global replace
# would silently add an undefined `policy` name to run_model_assisted.
check('the resolution line is not unique file-wide (must anchor the hunk)',
      source.count(OLD_RESOLVE) == 2, f'count={source.count(OLD_RESOLVE)}')

head, sep, tail = source.partition(OLD_SIG)
assert sep and tail.count(OLD_RESOLVE) == 1
patched_source = head + NEW_SIG + tail.replace(OLD_RESOLVE, NEW_RESOLVE)
assert patched_source != source
check('the in-memory patch touches only the run_deterministic body',
      patched_source.replace(NEW_SIG, OLD_SIG).replace(
          NEW_RESOLVE, OLD_RESOLVE) == source,
      'round-trips to the original source')

PATCHED = types.ModuleType('sitewise.project1._model_assisted_cp02')
PATCHED.__file__ = str(MA_PATH)
exec(compile(patched_source, str(MA_PATH), 'exec'), PATCHED.__dict__)

sig = inspect.signature(PATCHED.run_deterministic)
check('in-memory patched signature accepts optional keyword policy',
      'policy' in sig.parameters
      and sig.parameters['policy'].default is None
      and sig.parameters['policy'].kind is inspect.Parameter.KEYWORD_ONLY,
      str(sig))


def full_packet() -> dict:
    decls = R.revision()
    for row in decls:
        row.setdefault('answer_revision', 1)
    packet = R.packet(decls)
    packet['schema_version'] = 'project1-m2v2-projection/1-candidate'
    packet['source_fingerprint'] = digest(
        {k: v for k, v in packet.items() if k != 'source_fingerprint'})
    return packet


PACKET = full_packet()


def call_patched(*, policy):
    """Invoke the patched function with a sentinel where run provisioning starts."""
    calls = {'ensure_run': 0}

    def sentinel(*a, **k):
        calls['ensure_run'] += 1
        raise ReachedDeterministicPath('ensure_run reached')

    original = PATCHED.ensure_run
    PATCHED.ensure_run = sentinel
    try:
        PATCHED.run_deterministic(
            packet=dict(PACKET), actor_id=UUID(int=0), runtime_engine=object(),
            current_fingerprint=lambda: PACKET['source_fingerprint'],
            policy=policy)
    finally:
        PATCHED.ensure_run = original
    return calls


# =============================================================================
# Direction 1 — explicit EXPANDED_A resolves deterministic and binds the ruleset
# =============================================================================
apply_binding()
binding = resolve_deterministic_ruleset(INSTRUMENT)
check('1a real deterministic binding resolves',
      binding.version == VERSION and binding.sha256 == SHA256,
      f'{binding.version} / {binding.sha256}')
check('1b binding is the real module BDJ-M2V2-A-2.0',
      binding.module is RULES and RULES.RULE_VERSION == VERSION,
      f'module={binding.module.__name__} RULE_VERSION={RULES.RULE_VERSION}')
recomputed = hashlib.sha256(
    Path(RULES.__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
check('1c recomputed file SHA-256 equals the adoption pin',
      recomputed == SHA256, recomputed)

resolved = bdj_policy.require_adopted(
    POLICY_EXPANDED_A or bdj_policy.active(), INSTRUMENT)
check('1d explicit EXPANDED_A survives resolution despite APPROACH_B pin',
      resolved == POLICY_EXPANDED_A and bdj_policy.active() == POLICY_APPROACH_B,
      f'resolved={resolved} deployment={bdj_policy.active()}')
check('1e resolved policy is deterministic and names no provider prompt',
      bdj_policy.is_deterministic(resolved)
      and bdj_policy.prompt_key_for(resolved, INSTRUMENT) is None,
      f'prompt_key={bdj_policy.prompt_key_for(resolved, INSTRUMENT)!r}')

verdict = BDJEngine(RULES, model_runner=None).review(
    dict(PACKET), recheck_current=lambda: PACKET['source_fingerprint'],
    policy=POLICY_EXPANDED_A)
cp3 = [e for e in verdict['checkpoints'] if e.get('checkpoint') == 3]
check('1f real engine dispatches the deterministic branch, no provider',
      verdict['policy'] == POLICY_EXPANDED_A
      and verdict['outcome'] == 'reviewed'
      and cp3 and cp3[0].get('outcome') == 'deterministic_no_provider',
      f'outcome={verdict["outcome"]} policy={verdict["policy"]} '
      f'cp3={cp3[0].get("outcome") if cp3 else None} '
      f'findings={len(verdict["findings"])}')
check('1g verdict carries no provider/model identity claim',
      not ({'model_returned', 'model_requested', 'provider_receipt',
            'token_count'} & set(verdict)),
      sorted({'model_returned', 'model_requested', 'provider_receipt',
              'token_count'} & set(verdict)) or 'none')

try:
    call_patched(policy=POLICY_EXPANDED_A)
except ReachedDeterministicPath:
    reached = True
except Exception as exc:                                   # noqa: BLE001
    reached = False
    note(f'direction 1 sentinel raised {type(exc).__name__}: {exc}')
check('1h patched run_deterministic proceeds past the policy gate to run provisioning',
      reached, 'reached ensure_run' if reached else 'did not reach ensure_run')

# =============================================================================
# Direction 2 — explicit APPROACH_B is refused
# =============================================================================
apply_binding()
try:
    call_patched(policy=POLICY_APPROACH_B)
except WorkflowHeld as held:
    refused = str(held)
    reached = False
except ReachedDeterministicPath:
    refused, reached = None, True
check('2a explicit APPROACH_B refused with BDJ_POLICY_NOT_DETERMINISTIC',
      refused == 'BDJ_POLICY_NOT_DETERMINISTIC', refused or 'not refused')
check('2b refusal happens before run provisioning (no DB reachable)',
      reached is False, 'ensure_run not reached' if not reached else 'reached ensure_run')

# =============================================================================
# Direction 3 — missing adoption is refused
# =============================================================================
apply_binding(version='', sha256='', receipt='')
try:
    resolve_deterministic_ruleset(INSTRUMENT)
    code = None
except WorkflowHeld as held:
    code = str(held)
check('3a missing deterministic pins refuse with BDJ_RULE_ADOPTION_REQUIRED',
      code == 'BDJ_RULE_ADOPTION_REQUIRED', code or 'not refused')
try:
    call_patched(policy=POLICY_EXPANDED_A)
    code2 = None
except WorkflowHeld as held:
    code2 = str(held)
except ReachedDeterministicPath:
    code2 = 'REACHED'
check('3b patched function propagates the adoption refusal before policy',
      code2 == 'BDJ_RULE_ADOPTION_REQUIRED', code2 or 'not refused')

# =============================================================================
# Direction 4 — incorrect ruleset fingerprint is refused
# =============================================================================
apply_binding(sha256='0' * 64)
try:
    resolve_deterministic_ruleset(INSTRUMENT)
    code = None
except WorkflowHeld as held:
    code = str(held)
check('4a wrong SHA-256 pin refuses with BDJ_RULE_FINGERPRINT_MISMATCH',
      code == 'BDJ_RULE_FINGERPRINT_MISMATCH', code or 'not refused')
try:
    call_patched(policy=POLICY_EXPANDED_A)
    code2 = None
except WorkflowHeld as held:
    code2 = str(held)
except ReachedDeterministicPath:
    code2 = 'REACHED'
check('4b patched function propagates the fingerprint refusal before policy',
      code2 == 'BDJ_RULE_FINGERPRINT_MISMATCH', code2 or 'not refused')

# =============================================================================
# Direction 5 — no explicit policy: resolution follows bdj_policy.active()
# =============================================================================
import sitewise.project1.model_assisted as REAL_MA                 # noqa: E402

apply_binding(policy=POLICY_PIN)
check('5a deployment pin reads back as APPROACH_B',
      bdj_policy.active() == POLICY_APPROACH_B, bdj_policy.active())
check('5b no-override resolution equals the deployment pin',
      bdj_policy.require_adopted(bdj_policy.active(), INSTRUMENT)
      == POLICY_APPROACH_B,
      bdj_policy.require_adopted(bdj_policy.active(), INSTRUMENT))

real_calls = {'ensure_run': 0}


def real_sentinel(*a, **k):
    real_calls['ensure_run'] += 1
    raise ReachedDeterministicPath('ensure_run reached')


orig_real_ensure = REAL_MA.ensure_run
REAL_MA.ensure_run = real_sentinel
try:
    try:
        REAL_MA.run_deterministic(
            packet=dict(PACKET), actor_id=UUID(int=0), runtime_engine=object(),
            current_fingerprint=lambda: PACKET['source_fingerprint'])
        real_code = None
    except WorkflowHeld as held:
        real_code = str(held)
    check('5c real unpatched caller with no override follows the APPROACH_B pin',
          real_code == 'BDJ_POLICY_NOT_DETERMINISTIC',
          real_code or 'not refused')

    # Control: change only the configured pin; the same call must now proceed.
    settings.project1_bdj_policy = 'EXPANDED_A'
    try:
        REAL_MA.run_deterministic(
            packet=dict(PACKET), actor_id=UUID(int=0), runtime_engine=object(),
            current_fingerprint=lambda: PACKET['source_fingerprint'])
        control = 'NOT_REACHED'
    except ReachedDeterministicPath:
        control = 'REACHED'
    except WorkflowHeld as held:
        control = f'HELD:{held}'
    check('5d same call follows the pin when it is flipped (not hardcoded)',
          control == 'REACHED', control)
finally:
    REAL_MA.ensure_run = orig_real_ensure
    apply_binding(policy=POLICY_PIN)

# =============================================================================
# Direction 6 — no client-controlled policy override exists
# =============================================================================
def calls_to(tree, name):
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            ident = getattr(fn, 'id', None) or getattr(fn, 'attr', None)
            if ident == name:
                found.append(node)
    return found


sites = []
for path in SRC.rglob('*.py'):
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (SyntaxError, UnicodeDecodeError):
        continue
    for node in calls_to(tree, 'run_deterministic'):
        kws = sorted(k.arg for k in node.keywords if k.arg)
        sites.append((str(path.relative_to(SRC)).replace('\\', '/'),
                      node.lineno, kws))
check('6a exactly one call site reaches run_deterministic',
      len(sites) == 1, sites)
check('6b that call site passes no policy keyword',
      bool(sites) and 'policy' not in sites[0][2],
      f'{sites[0][0]}:{sites[0][1]} kwargs={sites[0][2]}' if sites else 'none')

det_sites = []
for path in SRC.rglob('*.py'):
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (SyntaxError, UnicodeDecodeError):
        continue
    for node in calls_to(tree, 'execute_deterministic_source'):
        det_sites.append((str(path.relative_to(SRC)).replace('\\', '/'),
                          node.lineno,
                          sorted(k.arg for k in node.keywords if k.arg)))
check('6c execute_deterministic_source has exactly one caller',
      len(det_sites) == 1, det_sites)
check('6d that caller passes no policy keyword',
      bool(det_sites) and 'policy' not in det_sites[0][2],
      f'{det_sites[0][0]}:{det_sites[0][1]} kwargs={det_sites[0][2]}'
      if det_sites else 'none')

from sitewise.api.v1.m2 import RevisionRequest                    # noqa: E402
from pydantic import ValidationError                              # noqa: E402

check('6e request model allows only expected_revision',
      set(RevisionRequest.model_fields) == {'expected_revision'},
      sorted(RevisionRequest.model_fields))
check("6f request model is extra='forbid'",
      RevisionRequest.model_config.get('extra') == 'forbid',
      RevisionRequest.model_config.get('extra'))
try:
    RevisionRequest(expected_revision=1, policy='EXPANDED_A')
    body_rejected = False
except ValidationError:
    body_rejected = True
check('6g a body field named policy is rejected (422), not ignored',
      body_rejected, 'rejected' if body_rejected else 'accepted')

route_sig = inspect.signature(__import__(
    'sitewise.api.v1.m2', fromlist=['evaluate_bdj']).evaluate_bdj)
check('6h the route exposes no policy parameter',
      'policy' not in route_sig.parameters,
      str(list(route_sig.parameters)))

# =============================================================================
# Report
# =============================================================================
lines = list(DETAIL)
width = max(len(name) for _, name, _ in ROWS)
passed = sum(1 for ok, _, _ in ROWS if ok)
lines.append('')
for ok, name, detail in ROWS:
    lines.append(f'{"PASS" if ok else "FAIL"}  {name.ljust(width)}  {detail}')
lines.append('')
lines.append(f'{passed}/{len(ROWS)} checks passed')
lines.append('')
lines.append('binding used:')
lines.append(f'  instrument      = {INSTRUMENT}')
lines.append(f'  version         = {VERSION}')
lines.append(f'  sha256          = {SHA256}')
lines.append(f'  receipt (head)  = {RECEIPT[:80]}...')
lines.append(f'  deployment pin  = {POLICY_PIN}')

out = HERE.parent / 'cp_test_02_probe.out'
out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('\n'.join(lines))
sys.exit(0 if passed == len(ROWS) else 1)
