"""CP-02 follow-up: governed genuine-cloud EE retry after validator correction.

The original CP-02 attempt was rejected by EXPLANATION_ENTREPRENEUR_COUNT_MISMATCH
because the forward-only option-count guard bound "4 of 56 recording Choice B"
to the preceding option label. The guard now skips a count that explicitly
introduces a different published option. This script does NOT reuse or rewrite
the rejected provider response: it builds a fresh diagnostic snapshot and makes
a new genuine TokenHarbor call through the same governed ledger/validator/store.
"""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.core.config import settings
from sitewise.project1.contracts import digest, no_authority
from sitewise.project1.explanation_context import build_context
from sitewise.project1.explanation_execution import validate_authoritative
from sitewise.project1.explanation_live import ExplanationPromptBinding, prepare_dispatch
from sitewise.project1.explanation_store import PostgresExplanationStore
from sitewise.project1.explanation_technical import (
    ENTREPRENEUR_PROMPT_VERSION_V2, entrepreneur_allowance, entrepreneur_baseline,
    output_type,
)
from sitewise.project1.provider import TokenHarbor
from sitewise.project1.response_accounting import build_accounting
from sitewise.project1.runs import ensure_run
from sitewise.services.ee01_explanation_service import Ee01ExplanationService, _numbers_in
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.explanation_read_service import ExplanationReadService
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load('md03156_explanations', ROOT / 'tools' / 'md03156_explanations.py')
cp02 = _load('cp02_ee_cloud_controlled', ROOT / 'tools' / 'cp02_ee_cloud_controlled_20261208.py')
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CP02F_EE_CLOUD_RETRY_20261208'


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    release, assignment, bcb, expectations = base.inputs()
    ee = Ee01Service(get_execution().engine,
                     SyntheticPreviewAuthorization(base.RUN, developer_user_id=base.OWNER))
    store = PostgresExplanationStore(
        base.store_engine(), actor_id=str(base.OWNER), role='p1ai_runtime',
        allowed_databases=frozenset({'Final_Location_Analysis'}), allowed_port=5432)
    provider = TokenHarbor(
        settings.tokenharbor_api_key, enabled=True,
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=120, max_tokens=base.MAX_OUTPUT, max_input_bytes=base.MAX_INPUT)
    assert provider.mode == 'json_schema'

    snapshot = ee.build_diagnostic(
        base.OWNER, base.ASSESSMENT, base.CAMPAIGN, cp02.QID,
        datetime.now(timezone.utc), 'ACCEPTED_EFFECTIVE_DIAGNOSTIC')
    chart = ee.dynamic_chart(base.OWNER, base.ASSESSMENT, base.CAMPAIGN, UUID(snapshot['id']))
    qid = cp02.QID
    event = expectations[qid]
    assert event['question_sha256'] == event['current_question_sha256']
    item = next(q for q in release['manifest_json']['questions'] if q['id'] == qid)
    context = build_context(
        assignment=assignment, release_id=str(release['id']),
        manifest_hash=release['manifest_hash'], campaign_id=str(base.CAMPAIGN),
        question={**item, 'source_question_sha256': event['current_question_sha256']},
        expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'])
    readback = ee.report_readback(base.OWNER, base.ASSESSMENT, base.CAMPAIGN, UUID(snapshot['id']))
    with base.get_m2_engine().connect() as account_connection:
        accounting = build_accounting(account_connection, campaign_id=base.CAMPAIGN,
                                      slot_id=qid, question=item, snapshot=chart['snapshot'])
    service = Ee01ExplanationService(
        ee, technical_interpretation=True,
        authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        explanation_context=context, entrepreneur_concept=base.entrepreneur_concept(bcb),
        entrepreneur_accounting=accounting)
    _, registry, question, packet = service.prepare(
        base.OWNER, base.ASSESSMENT, base.CAMPAIGN, UUID(snapshot['id']),
        task_mode='CLAIM_EXPLANATION', context_hash=readback['context_hash'], question_id=qid)
    bundle = ee.dynamic_question_registry(base.OWNER, base.ASSESSMENT, base.CAMPAIGN,
                                          UUID(snapshot['id']))
    binding = ExplanationPromptBinding(bundle.raw_entry,
                                       prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2)
    messages = binding.messages(packet, output_type(packet).model_json_schema())
    body = provider.prepare_payload(messages, output_type(packet))
    own = (service._own_tokens(packet, question) | set(packet['approved_response_labels'])
           | {context['comparison']['state']})
    baseline = entrepreneur_baseline(packet)
    checks = validate_authoritative(
        baseline, packet=packet, baseline=baseline,
        effective_state='TECHNICAL_TEST_AUTHORIZED',
        allowed_claim_ids={packet['technical_interpretation']['claim_id']},
        allowed_numbers=_numbers_in(packet), own_tokens=own,
        registry_literals=entrepreneur_allowance(packet),
        prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2, authority_markers=no_authority())
    assert all(f.passed for f in checks), [f.as_record() for f in checks if not f.passed]

    manifest = {
        'scope': 'CP02F_CONTROLLED_EE_CLOUD_RETRY_AFTER_VALIDATOR_CORRECTION/1',
        'assessment_id': str(base.ASSESSMENT), 'campaign_id': str(base.CAMPAIGN),
        'synthetic_run_id': str(base.RUN), 'revision': base.REVISION,
        'question_id': qid, 'snapshot_id': str(snapshot['id']),
        'source_fingerprint': packet['source_fingerprint'],
        'prompt_version': ENTREPRENEUR_PROMPT_VERSION_V2,
        'prompt_sha256': binding.fingerprint,
        'request_payload_sha256': digest(body),
        'request_bytes': len(json.dumps(body).encode('utf-8')),
        'maximum_calls': 1, 'automatic_retries': False, 'model_substitution': False,
        'original_failed_snapshot_id': '31fcdfab-a874-4899-96ed-c5ba4667d7c1',
        'original_failure_code': 'EXPLANATION_ENTREPRENEUR_COUNT_MISMATCH',
        'validator_correction': 'A count followed by an explicit reporting verb and a '
                                'different published option label binds to that later label.',
        'controlled_verification_not_customer_demand': True,
    }
    mh = digest(manifest)
    (OUT / 'EXECUTION_MANIFEST.json').write_text(
        json.dumps({'manifest': manifest, 'sha256': mh}, indent=2), encoding='utf-8')
    work = ensure_run(base.store_engine(), base.OWNER, base.ASSESSMENT, base.REVISION,
                      packet['source_fingerprint'],
                      policy_fingerprint=digest({'manifest': mh,
                                                 'payload': manifest['request_payload_sha256']}))
    call_provider = provider.with_max_tokens(base.MAX_OUTPUT)
    call_provider.evidence_path = str(OUT / 'provider-response.json')
    dispatch = prepare_dispatch(
        engine=base.store_engine(), actor_id=base.OWNER, run_id=work,
        operator_receipt=('Owner-authorized CP-02 follow-up governed Explanation Engine retry; '
                          + mh),
        source_fingerprint=packet['source_fingerprint'], entry=bundle.raw_entry,
        provider=call_provider, prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2, attempt_slot=1)
    svc = Ee01ExplanationService(
        ee, store=store, dispatch=dispatch, execution_authorized=True,
        authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        report_sections=('R12',), technical_interpretation=True,
        explanation_context=context, entrepreneur_concept=base.entrepreneur_concept(bcb),
        entrepreneur_accounting=accounting)
    result = svc.explain(base.OWNER, base.ASSESSMENT, base.CAMPAIGN, UUID(snapshot['id']),
                         task_mode='CLAIM_EXPLANATION', claim_ids=[],
                         context_hash=readback['context_hash'], question_id=qid)
    try:
        result['database_readback'] = ExplanationReadService(ee, store).read(
            base.OWNER, base.ASSESSMENT, base.CAMPAIGN, UUID(snapshot['id']), qid,
            expected_context_hash=readback['context_hash'], explanation_context=context)
    except Exception as exc:  # noqa: BLE001 - record, never discard the result
        result['database_readback_error'] = {'error': type(exc).__name__, 'code': str(exc)}
    result['prior_failure'] = {
        'snapshot_id': manifest['original_failed_snapshot_id'],
        'code': manifest['original_failure_code'],
        'evidence': str(ROOT / 'reports' / 'cp_report05_20261205' /
                        'CP02_EE_CLOUD_CONTROLLED_RESULT_20261208.json'),
    }
    (OUT / 'RESULT.json').write_text(json.dumps(result, indent=2, default=str), encoding='utf-8')
    print(json.dumps({
        'snapshot_id': str(snapshot['id']),
        'run_id': result.get('run_id'),
        'attempt_no': result.get('attempt_no'),
        'result_id': result.get('result_id'),
        'execution_kind': result.get('execution_kind'),
        'outcome': result.get('outcome'),
        'origin': (result.get('candidate') or {}).get('origin')
                  if isinstance(result.get('candidate'), dict) else None,
        'prompt_version': result.get('prompt_version'),
        'validation_status': result.get('validation_status'),
        'validation_failures': result.get('validation_failures'),
        'output': str(OUT / 'RESULT.json'),
    }, indent=2, default=str), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
