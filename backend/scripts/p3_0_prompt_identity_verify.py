"""Owner decision 3 — verify the already-registered QG explanation prompt.

The Owner's instruction was "Verify the previously registered prompt before
adoption: Verify first". This script performs only that verification. It does
not adopt the prompt, does not register anything new, does not touch the attempt
ledger and cannot reach a provider — it imports the prompt module, recomputes
both identities from source, and compares them with their pins.

Why two identities rather than one
----------------------------------
``qg_explanation_prompt`` pins two values that answer different questions:

* ``EXPECTED_PROMPT_SHA256`` — sha256 of ``INSTRUCTION`` alone. "Is this the text
  that was reviewed?"
* ``EXPECTED_REGISTRY_FINGERPRINT`` — ``Prompt.fingerprint`` over version, role,
  instruction and examples. "Is this the prompt the dispatcher would actually
  send?"

Checking only the first would pass a prompt whose role text drifted. Checking
only the second would pass a registry entry that had drifted together with its
own pin, which is why ``is_registered()`` also asserts that the registered
instruction *is* this instruction, byte for byte.

Exit code is 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from sitewise.project1 import qg_explanation_prompt as qp  # noqa: E402
from sitewise.project1 import ledger  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    entry = PROMPTS.get('QG_EXPLANATION')
    actual_sha = qp.prompt_sha256()
    actual_fp = qp.registry_fingerprint()

    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str) -> None:
        checks.append({'check': name, 'pass': bool(ok), 'detail': detail})

    check('registry_entry_present', entry is not None,
          'PROMPTS["QG_EXPLANATION"] is ' +
          ('present' if entry is not None else 'ABSENT'))
    check('instruction_sha_matches_pin', actual_sha == qp.EXPECTED_PROMPT_SHA256,
          'computed ' + actual_sha + ' vs pinned ' + qp.EXPECTED_PROMPT_SHA256)
    check('registry_fingerprint_matches_pin',
          actual_fp == qp.EXPECTED_REGISTRY_FINGERPRINT,
          'computed ' + str(actual_fp) + ' vs pinned ' +
          qp.EXPECTED_REGISTRY_FINGERPRINT)

    if entry is not None:
        check('registered_version_matches_module', entry.version == qp.PROMPT_VERSION,
              'registry ' + repr(entry.version) + ' vs module ' +
              repr(qp.PROMPT_VERSION))
        check('registered_instruction_is_module_instruction',
              entry.instruction == qp.INSTRUCTION,
              'byte-identical' if entry.instruction == qp.INSTRUCTION
              else 'registry text differs from module text')
        check('registered_role_matches_module', entry.role == qp.ROLE,
              'role text ' + ('matches' if entry.role == qp.ROLE else 'DIFFERS'))

    check('is_registered_returns_true', qp.is_registered(),
          'is_registered() = ' + repr(qp.is_registered()))

    # The prompt must remain unable to dispatch on its own. This is a property of
    # the module, not of the registry, and it is what makes "registered" different
    # from "authorised".
    source = (ROOT / 'src' / 'sitewise' / 'project1' /
              'qg_explanation_prompt.py').read_text(encoding='utf-8')
    forbidden = [token for token in ('httpx', 'requests', 'openai', 'anthropic',
                                     'urllib.request')
                 if token in source]
    check('module_imports_no_provider_client', not forbidden,
          'no provider client imported' if not forbidden
          else 'imports: ' + ', '.join(forbidden))

    stage_registered = qp.INTENDED_STAGE in ledger._ALLOWED_STAGES
    check('intended_stage_registration_observed', True,
          'INTENDED_STAGE=' + qp.INTENDED_STAGE + ' is ' +
          ('registered' if stage_registered else 'NOT registered') +
          ' in ledger._ALLOWED_STAGES (recorded, not asserted: registration is '
          'Owner decision 2 and is tracked separately)')

    passed = sum(1 for c in checks if c['pass'])
    report = {
        'report': 'p3_0-prompt-identity-verify/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'owner_decision': 'decision 3 — Verify first',
        'prompt_version': qp.PROMPT_VERSION,
        'request_schema_version': qp.REQUEST_SCHEMA_VERSION,
        'output_schema_version': qp.OUTPUT_SCHEMA_VERSION,
        'intended_stage': qp.INTENDED_STAGE,
        'instruction_sha256': actual_sha,
        'expected_instruction_sha256': qp.EXPECTED_PROMPT_SHA256,
        'registry_fingerprint': actual_fp,
        'expected_registry_fingerprint': qp.EXPECTED_REGISTRY_FINGERPRINT,
        'instruction_characters': len(qp.INSTRUCTION),
        'provider_calls': 0,
        'ledger_rows_written': 0,
        'checks': checks,
        'passed': passed,
        'total': len(checks),
        'verified': passed == len(checks),
    }

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2), encoding='utf-8')

    for c in checks:
        print(('PASS  ' if c['pass'] else 'FAIL  ') + c['check'] + ' — ' + c['detail'])
    print('\n' + str(passed) + '/' + str(len(checks)) + ' checks pass')
    print('prompt=' + qp.PROMPT_VERSION + ' sha=' + actual_sha)
    print('fingerprint=' + str(actual_fp))
    return 0 if report['verified'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
