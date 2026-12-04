"""One authorised live EE-01 explanation dispatch.

Run once. It reserves a ledger attempt, dispatches through the governed runner
and prints the provider facts. It refuses to run twice: the ledger's attempt
budget is one, so a second invocation fails before dispatch.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from uuid import UUID

sys.path.insert(0, 'src')

from sqlalchemy import create_engine

from sitewise.core.config import (provider_cost_ceiling_usd,
                                  provider_timeout_seconds,
                                  provider_max_tokens, settings)
from sitewise.project1 import explanation_live as live
from sitewise.project1 import provider as provider_module
from sitewise.project1.explanation_registry import load_registry
from sitewise.project1.provider import TokenHarbor
from sitewise.project1.runs import ensure_run

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')  # the signed-in owner
ASSESSMENT = UUID('df15adf3-be2c-4751-86aa-78fda663cf93')
REVISION = 25
SNAPSHOT = UUID('47bae3eb-7f0d-4345-b1f4-87478ab7b18a')
SOURCE_FP = '4c0029457b71a0c5ffe54fe66b61b21561a7f236e362a57e80c1149606f7c3c9'
CONTEXT = '137a174c26e08807c26b1cc4841882ff1924be569e7e53d1b4cd7ad283cce7ae'
RECEIPT = 'operator-consent:2026-12-02T20:56+08:00:retry-1:explanation:Q05:47bae3eb'

out_path = os.path.join(os.path.dirname(__file__), 'live_dispatch_result.json')

engine = create_engine(
    settings.project1_runtime_database_url.get_secret_value(),
    hide_parameters=True, pool_pre_ping=True)

run_id = ensure_run(engine, ACTOR, ASSESSMENT, REVISION, SOURCE_FP,
                    prompt_key='EXPLANATION')
print('run_id', run_id)

provider = TokenHarbor(
    settings.tokenharbor_api_key,
    enabled=True,
    structured_mode=settings.tokenharbor_structured_mode,
    timeout=provider_timeout_seconds(),
    identity_exception=settings.tokenharbor_model_identity_exception)

dispatch = live.prepare_dispatch(
    engine=engine, actor_id=ACTOR, run_id=run_id,
    operator_receipt=RECEIPT, source_fingerprint=SOURCE_FP,
    entry=load_registry().question('Q05'), provider=provider, attempt_slot=2)

packet = {
    'task_mode': 'CLAIM_EXPLANATION',
    'context_id': CONTEXT,
    'assessment_id': str(ASSESSMENT),
    'campaign_id': 'de3121ff-8e96-46dc-9330-1cc438b143a5',
    'cohort_id': None,
    'snapshot_id': str(SNAPSHOT),
    'snapshot_hash': SOURCE_FP,
    'measurement_ruleset_id': 'P3-01C-VNEXT-0.6.1-CUST-REC',
    'reference_universe': ['Q05'],
    'report_admission_references': [],
    'authorized_claims': [],
    'schema_version': 'ee01-explanation-request/1',
    'source_fingerprint': SOURCE_FP,
}

started = time.monotonic()
try:
    candidate = dispatch(packet)
    error = None
    # Capture the provider facts immediately: a serialisation bug must not be
    # able to discard a paid response again.
    receipt = dispatch.last_execution
    with open(out_path + '.receipt.json', 'w', encoding='utf-8') as fh:
        json.dump({'receipt': receipt, 'candidate': (
            candidate.model_dump() if hasattr(candidate, 'model_dump') else candidate)},
            fh, indent=2, ensure_ascii=False, default=str)
except Exception as exc:  # recorded, not swallowed
    candidate = None
    error = f'{type(exc).__name__}: {exc}'
elapsed = round(time.monotonic() - started, 3)

result = {
    'dispatched_at': datetime.now(timezone.utc).isoformat(),
    'run_id': str(run_id),
    'attempt': dispatch.last_execution,
    'duration_seconds': elapsed,
    'model_configured': provider_module.MODEL,
    'max_output_tokens': provider_max_tokens(),
    'timeout_seconds': provider_timeout_seconds(),
    'cost_ceiling_usd': provider_cost_ceiling_usd(),
    'error': error,
    'candidate': (candidate.model_dump() if hasattr(candidate, 'model_dump')
                  else candidate) if candidate is not None else None,
}
with open(out_path, 'w', encoding='utf-8') as fh:
    json.dump(result, fh, indent=2, ensure_ascii=False, default=str)
print(json.dumps({k: v for k, v in result.items() if k != 'candidate'},
                 indent=2, ensure_ascii=False, default=str))
