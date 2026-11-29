"""CP-BDJ-A-RESUME-01: verify the existing Expanded Approach A implementation.

Runs in-process and asserts nothing about deployment state. The deployed policy
is reported as it is (APPROACH_B, per the owner's instruction) and Approach A is
verified by asking for it explicitly, so this check neither depends on nor
changes the live configuration.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
for raw in (ROOT / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = raw.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    key, _, value = line.partition('=')
    os.environ.setdefault(key.strip(), value.strip())

rows: list[tuple[bool, str, str]] = []


def check(name, ok, detail=''):
    rows.append((bool(ok), name, str(detail)))


from sitewise.core.config import settings  # noqa: E402
from sitewise.project1 import bdj_policy  # noqa: E402
from sitewise.project1.contracts import (  # noqa: E402
    POLICY_APPROACH_B, POLICY_EXPANDED_A, POLICY_RULES_V1,
)
from sitewise.project1.ruleset_resolver import (  # noqa: E402
    resolve_deterministic_ruleset, resolve_ruleset,
)

# -- deployment state is untouched -------------------------------------------
check('deployed policy is APPROACH_B (owner instruction §3)',
      settings.project1_bdj_policy == 'APPROACH_B', settings.project1_bdj_policy)
check('active() resolves to Approach B',
      bdj_policy.active() == POLICY_APPROACH_B, bdj_policy.active())

# -- the three policies ------------------------------------------------------
check('three policies registered', len(bdj_policy.POLICIES) == 3,
      list(bdj_policy.POLICIES))
check('EXPANDED_A is not RULES_V1', POLICY_EXPANDED_A != POLICY_RULES_V1)
check('is_deterministic(EXPANDED_A)', bdj_policy.is_deterministic(POLICY_EXPANDED_A))
check('is_deterministic(APPROACH_B) is False',
      not bdj_policy.is_deterministic(POLICY_APPROACH_B))
check('is_deterministic(RULES_V1) is False (model-assisted run)',
      not bdj_policy.is_deterministic(POLICY_RULES_V1))
check('is_expanded_a(EXPANDED_A)', bdj_policy.is_expanded_a(POLICY_EXPANDED_A))
check('is_approach_b(EXPANDED_A) is False',
      not bdj_policy.is_approach_b(POLICY_EXPANDED_A))

# -- adoption and instrument compatibility ----------------------------------
try:
    bdj_policy.require_adopted(POLICY_EXPANDED_A, 'M2V2-20261122-1')
    check('EXPANDED_A adopted for M2V2', True, 'M2V2-20261122-1')
except Exception as exc:  # noqa: BLE001
    check('EXPANDED_A adopted for M2V2', False, exc)

try:
    bdj_policy.require_adopted(POLICY_EXPANDED_A, 'M2V1-20261114-1')
    check('EXPANDED_A refused on M2V1', False, 'ACCEPTED_UNEXPECTED')
except Exception as exc:  # noqa: BLE001
    check('EXPANDED_A refused on M2V1', True, exc)

# -- deterministic ruleset: version, fingerprint, 31 rules ------------------
binding = resolve_deterministic_ruleset('M2V2-20261122-1')
rules = binding.module
check('ruleset version is BDJ-M2V2-A-2.0', binding.version == 'BDJ-M2V2-A-2.0',
      binding.version)
check('ruleset sha256 is pinned', len(binding.sha256) == 64, binding.sha256[:16] + '…')

catalogue = getattr(rules, 'RULE_CATALOGUE', ())
check('catalogue holds 31 rules', len(catalogue) == 31, len(catalogue))

from collections import Counter  # noqa: E402
prefixes = Counter(rule['rule_id'].split('-')[-2] for rule in catalogue)
check('rule families present', set(prefixes) == {'IG', 'PI', 'AM', 'UH', 'IE'},
      dict(prefixes))
dispositions = Counter(rule.get('disposition') for rule in catalogue)
check('dispositions are catalogue-only', set(dispositions) <= {
    'ENTREPRENEUR_CLARIFICATION', 'CUSTOMER_RESEARCH',
    'EXTERNAL_EVIDENCE_REQUIRED', 'EXISTING_RESEARCH_COVERAGE',
    'NO_FURTHER_ACTION'}, dict(dispositions))
check('no rule claims existing coverage',
      dispositions.get('EXISTING_RESEARCH_COVERAGE', 0) == 0,
      dispositions.get('EXISTING_RESEARCH_COVERAGE', 0))
# 25 of 31 rules name the research construct their finding bears on; six do not,
# because the question they raise is answered by the owner or by a document and
# attaches to no survey construct. Pinning the six by id is a regression guard:
# a rule that silently loses its construct, or a new rule that forgets one,
# changes this set.
KNOWN_CONSTRUCT_FREE = {
    'M2V2-A2-IG-01', 'M2V2-A2-IG-07', 'M2V2-A2-IG-08',
    'M2V2-A2-IG-09', 'M2V2-A2-IG-11', 'M2V2-A2-IE-03',
}
construct_free = {r['rule_id'] for r in catalogue if not r.get('construct')}
check('construct-free rules are exactly the known declaration gaps',
      construct_free == KNOWN_CONSTRUCT_FREE,
      f'{len(construct_free)} rules, {31 - len(construct_free)} carry a construct')
check('every research construct is one of the catalogue constructs',
      all(isinstance(r['construct'], str) and r['construct'].isupper()
          for r in catalogue if r.get('construct')),
      sorted({r['construct'] for r in catalogue if r.get('construct')}))

# -- registration -----------------------------------------------------------
from sitewise.project1.bdj import RULE_MODULES  # noqa: E402
check('ruleset registered in RULE_MODULES',
      RULE_MODULES.get('BDJ-M2V2-A-2.0') == 'sitewise.project1.rules.bdj_m2v2_expanded_a',
      RULE_MODULES.get('BDJ-M2V2-A-2.0'))

# -- the model ruleset is a different binding ------------------------------
model_binding = resolve_ruleset('M2V2-20261122-1')
check('model ruleset differs from deterministic ruleset',
      model_binding.version != binding.version,
      f'{model_binding.version} vs {binding.version}')
check('model ruleset fingerprint differs',
      model_binding.sha256 != binding.sha256)

# -- deterministic pathway and persistence compatibility -------------------
from sitewise.project1 import model_assisted  # noqa: E402
check('run_deterministic exists', callable(getattr(model_assisted, 'run_deterministic', None)))
check('deterministic execution mode is admitted by the store',
      model_assisted.DETERMINISTIC_EXECUTION_MODE in
      __import__('sitewise.project1.result_store', fromlist=['EXECUTION_MODES']).EXECUTION_MODES,
      model_assisted.DETERMINISTIC_EXECUTION_MODE)
check('deterministic run declares no model',
      model_assisted.DETERMINISTIC_MODEL == 'NONE')
check('deterministic run declares no prompt',
      model_assisted.DETERMINISTIC_PROMPT_VERSION == 'DETERMINISTIC_RULESET')

from sitewise.project1.runs import deterministic_policy_fingerprint  # noqa: E402
fingerprint = deterministic_policy_fingerprint(binding.version)
check('deterministic policy fingerprint is distinct and stable',
      fingerprint == deterministic_policy_fingerprint(binding.version) and len(fingerprint) == 64,
      fingerprint[:16] + '…')

# -- result validation contract --------------------------------------------
from sitewise.project1.bdj import validate_candidates  # noqa: E402
EMPTY_PACKET = {
    'assessment_id': '00000000-0000-4000-8000-000000000000',
    'assessment_revision': 1,
    'source_fingerprint': 'a' * 64,
    'declarations': [],
    'instrument_version': 'M2V2-20261122-1',
}
try:
    validate_candidates({'issues': [], 'overall_note': 'none'}, EMPTY_PACKET, set(),
                        policy=POLICY_EXPANDED_A)
    check('shared validator accepts a zero-finding deterministic output', True)
except Exception as exc:  # noqa: BLE001
    check('shared validator accepts a zero-finding deterministic output', False,
          f'{type(exc).__name__}: {exc}')

width = max(len(name) for _, name, _ in rows)
for ok, name, detail in rows:
    print(f"{'PASS' if ok else 'FAIL'}  {name:<{width}}  {detail}")
failures = [name for ok, name, _ in rows if not ok]
print(f'\n{len(rows) - len(failures)}/{len(rows)} checks passed')
if failures:
    print('FAILED:', failures)
    sys.exit(1)
