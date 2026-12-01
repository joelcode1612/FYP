"""Controlled live evaluation of the registered QG V7 Draft 02 prompt.

Provider:  tokenharbor  (https://tokenharbor.ai/v1/chat/completions)
Model:     deepseek-v4.1-flash-1017  (provider.MODEL; the QG fallback model is
           disabled by owner decision 2026-11-30, so exactly one identity may serve)

Preflight (default) is read-only: it builds the envelope from the database and
prints what *would* be dispatched. Nothing leaves the machine.

Execution requires all three of:
    --execute
    --confirm-provider tokenharbor
    --confirm-model deepseek-v4.1-flash-1017

and is refused without them, because a live call spends real money and puts real
business text in front of a third party. No database write happens here: the
migration that stores V7 questions is a separate, unapplied approval.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.core import config as core_config  # noqa: E402
from sitewise.project1 import provider as provider_module  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld, canonical, digest  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_v7 import CandidateService, Input, Output, PROMPT_KEY  # noqa: E402
from sitewise.project1.qg_v7_input import INPUT_VERSION, build_input  # noqa: E402

PROVIDER = 'tokenharbor'
MODEL = provider_module.MODEL


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def preflight(assessment_id: str, actor: str) -> tuple[Input, dict, dict]:
    engine = create_engine(_url(), future=True)
    source, provenance = build_input(engine, actor_id=actor, assessment_id=assessment_id)
    prompt = PROMPTS[PROMPT_KEY]
    facts = {
        'provider': PROVIDER,
        'model': MODEL,
        'endpoint': provider_module.ENDPOINT,
        'prompt_key': PROMPT_KEY,
        'prompt_version': prompt.version,
        'prompt_sha256': prompt.fingerprint,
        'input_sha256': digest(source.model_dump(mode='json', by_alias=True)),
        'input_adapter': INPUT_VERSION,
        'max_tokens': core_config.provider_max_tokens(),
        'cost_ceiling_usd': core_config.provider_cost_ceiling_usd(),
        'eligible_objectives': provenance['eligible_objectives'],
        'bank_items': provenance['bank_items'],
        'offer_terms_missing': provenance['offer_terms_missing'],
        'provider_configured': core_config.tokenharbor_available(),
    }
    return source, provenance, facts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('assessment_id')
    parser.add_argument('--actor', default='32ef694a-69b0-4863-a77f-b9cf6c056b56')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--confirm-provider')
    parser.add_argument('--confirm-model')
    parser.add_argument('--authorization-id')
    args = parser.parse_args(argv)

    source, provenance, facts = preflight(args.assessment_id, args.actor)
    print(json.dumps({'preflight': facts}, indent=1))

    if not args.execute:
        print('\nPREFLIGHT ONLY — no provider call, no database write.')
        return 0

    if args.confirm_provider != PROVIDER or args.confirm_model != MODEL:
        raise SystemExit(
            'REFUSED: --confirm-provider must be %r and --confirm-model must be %r '
            '(the adopted QG identity).' % (PROVIDER, MODEL))
    if not args.authorization_id:
        raise SystemExit('REFUSED: a governed run needs --authorization-id '
                         '(single-use, exact-bound). No ungoverned call is made.')
    if not core_config.tokenharbor_available():
        raise SystemExit('REFUSED: provider credential is not configured.')

    prompt = PROMPTS[PROMPT_KEY]
    messages = prompt.messages(source.model_dump(mode='json', by_alias=True),
                               Output.model_json_schema())
    adapter = provider_module.TokenHarbor(
        core_config.settings.tokenharbor_api_key,
        enabled=True,
        structured_mode=core_config.settings.tokenharbor_structured_mode,
        timeout=core_config.provider_timeout_seconds(),
        identity_exception=core_config.settings.tokenharbor_model_identity_exception,
        model=MODEL,
        max_tokens=core_config.provider_max_tokens(),
    )
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    outdir = os.path.join(os.path.dirname(__file__), '..', 'var', 'qg_v7_live', stamp)
    os.makedirs(outdir, exist_ok=True)
    receipt = {'provider': PROVIDER, 'model_requested': MODEL, 'started_at': stamp,
               'assessment_id': args.assessment_id, 'authorization_id': args.authorization_id,
               'preflight': facts}
    try:
        result = adapter.complete(messages, Output)
        raw = result.model_dump(mode='json') if hasattr(result, 'model_dump') else result
        receipt['execution'] = adapter.last_execution
        receipt['identity'] = adapter.last_identity
        service = CandidateService()
        validated = service.evaluate(source=source, expected_binding=source.binding,
                                     raw_output=raw)
        receipt['validation'] = {k: validated[k] for k in
                                 ('output_fingerprint', 'input_fingerprint',
                                  'semantic_review', 'scientific_acceptance',
                                  'fielding_authorized', 'persistence_status')}
        receipt['output'] = validated['output']
        receipt['outcome'] = 'VALIDATED'
    except WorkflowHeld as exc:
        receipt['outcome'] = 'REFUSED'
        receipt['refusal'] = str(exc)
        receipt['execution'] = adapter.last_execution
    except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
        receipt['outcome'] = 'ERROR'
        receipt['error_type'] = type(exc).__name__
        receipt['execution'] = adapter.last_execution

    path = os.path.join(outdir, 'receipt.json')
    with open(path, 'w', encoding='utf-8') as handle:
        json.dump(receipt, handle, indent=1, ensure_ascii=False)
    print(json.dumps({'outcome': receipt['outcome'], 'receipt': path,
                      'execution': receipt.get('execution'),
                      'refusal': receipt.get('refusal')}, indent=1))
    return 0 if receipt['outcome'] == 'VALIDATED' else 1


if __name__ == '__main__':
    sys.exit(main())
