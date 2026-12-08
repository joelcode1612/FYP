"""CP-02 controlled genuine-cloud Explanation Engine verification.

Uses the existing MD-03156 synthetic authorization, release, prompt binding,
provider ledger and append-only result store. A fresh measurement snapshot is
built through Ee01Service so the source fingerprint is new; the configured
TokenHarbor provider is called once through prepare_dispatch. This is controlled
verification, not a customer-demand finding.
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
MODULE_PATH = ROOT / 'tools' / 'md03156_explanations.py'
spec = importlib.util.spec_from_file_location('md03156_explanations', MODULE_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CP02_EE_CLOUD_CONTROLLED_20261208'
QID = 'v7:3e395f95-dcec-5483-bef0-6d6386c0fe0f'
OWNER = base.OWNER
ASSESSMENT = base.ASSESSMENT
CAMPAIGN = base.CAMPAIGN
REVISION = base.REVISION


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    release, assignment, bcb, expectations = base.inputs()
    ee = Ee01Service(
        get_execution().engine,
        SyntheticPreviewAuthorization(base.RUN, developer_user_id=OWNER),
    )
    store = PostgresExplanationStore(
        base.store_engine(), actor_id=str(OWNER), role='p1ai_runtime',
        allowed_databases=frozenset({'Final_Location_Analysis'}), allowed_port=5432,
    )
    provider = TokenHarbor(
        settings.tokenharbor_api_key, enabled=True,
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=120, max_tokens=base.MAX_OUTPUT, max_input_bytes=base.MAX_INPUT,
    )
    assert provider.mode == 'json_schema'

    snapshot = ee.build_diagnostic(
        OWNER, ASSESSMENT, CAMPAIGN, QID, datetime.now(timezone.utc),
        'ACCEPTED_EFFECTIVE_DIAGNOSTIC',
    )
    chart = ee.dynamic_chart(OWNER, ASSESSMENT, CAMPAIGN, UUID(snapshot['id']))
    event = expectations[QID]
    assert event['question_sha256'] == event['current_question_sha256']
    item = next(q for q in release['manifest_json']['questions'] if q['id'] == QID)
    context = build_context(
        assignment=assignment, release_id=str(release['id']),
        manifest_hash=release['manifest_hash'], campaign_id=str(CAMPAIGN),
        question={**item, 'source_question_sha256': event['current_question_sha256']},
        expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'],
    )
    readback = ee.report_readback(OWNER, ASSESSMENT, CAMPAIGN, UUID(snapshot['id']))
    with base.get_m2_engine().connect() as account_connection:
        accounting = build_accounting(
            account_connection, campaign_id=CAMPAIGN, slot_id=QID,
            question=item, snapshot=chart['snapshot'],
        )
    service = Ee01ExplanationService(
        ee, technical_interpretation=True,
        authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        explanation_context=context, entrepreneur_concept=base.entrepreneur_concept(bcb),
        entrepreneur_accounting=accounting,
    )
    _, registry, question, packet = service.prepare(
        OWNER, ASSESSMENT, CAMPAIGN, UUID(snapshot['id']),
        task_mode='CLAIM_EXPLANATION', context_hash=readback['context_hash'],
        question_id=QID,
    )
    bundle = ee.dynamic_question_registry(
        OWNER, ASSESSMENT, CAMPAIGN, UUID(snapshot['id']),
    )
    binding = ExplanationPromptBinding(bundle.raw_entry,
                                       prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2)
    messages = binding.messages(packet, output_type(packet).model_json_schema())
    body = provider.prepare_payload(messages, output_type(packet))
    own = (service._own_tokens(packet, question)
           | set(packet['approved_response_labels'])
           | {context['comparison']['state']})
    checks = validate_authoritative(
        entrepreneur_baseline(packet), packet=packet,
        baseline=entrepreneur_baseline(packet),
        effective_state='TECHNICAL_TEST_AUTHORIZED',
        allowed_claim_ids={packet['technical_interpretation']['claim_id']},
        allowed_numbers=_numbers_in(packet), own_tokens=own,
        registry_literals=entrepreneur_allowance(packet),
        prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        authority_markers=no_authority(),
    )
    assert all(f.passed for f in checks), [f.as_record() for f in checks if not f.passed]

    manifest = {
        'scope': 'CP02_CONTROLLED_EE_CLOUD_VERIFICATION/1',
        'assessment_id': str(ASSESSMENT), 'campaign_id': str(CAMPAIGN),
        'synthetic_run_id': str(base.RUN), 'revision': REVISION,
        'question_id': QID, 'snapshot_id': str(snapshot['id']),
        'source_fingerprint': packet['source_fingerprint'],
        'prompt_version': ENTREPRENEUR_PROMPT_VERSION_V2,
        'prompt_sha256': binding.fingerprint,
        'request_payload_sha256': digest(body),
        'request_bytes': len(json.dumps(body).encode('utf-8')),
        'maximum_calls': 1, 'automatic_retries': False, 'model_substitution': False,
        'controlled_verification_not_customer_demand': True,
    }
    (OUT / 'EXECUTION_MANIFEST.json').write_text(
        json.dumps({'manifest': manifest, 'sha256': digest(manifest)}, indent=2),
        encoding='utf-8',
    )

    work = ensure_run(
        base.store_engine(), OWNER, ASSESSMENT, REVISION,
        packet['source_fingerprint'],
        policy_fingerprint=digest({
            'manifest': digest(manifest),
            'payload': manifest['request_payload_sha256'],
        }),
    )
    call_provider = provider.with_max_tokens(base.MAX_OUTPUT)
    call_provider.evidence_path = str(OUT / 'provider-response.json')
    dispatch = prepare_dispatch(
        engine=base.store_engine(), actor_id=OWNER, run_id=work,
        operator_receipt=('Owner-authorized CP-02 controlled Explanation Engine verification; '
                          + digest(manifest)),
        source_fingerprint=packet['source_fingerprint'], entry=bundle.raw_entry,
        provider=call_provider, prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        attempt_slot=1,
    )
    svc = Ee01ExplanationService(
        ee, store=store, dispatch=dispatch, execution_authorized=True,
        authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        report_sections=('R12',), technical_interpretation=True,
        explanation_context=context, entrepreneur_concept=base.entrepreneur_concept(bcb),
        entrepreneur_accounting=accounting,
    )
    result = svc.explain(
        OWNER, ASSESSMENT, CAMPAIGN, UUID(snapshot['id']),
        task_mode='CLAIM_EXPLANATION', claim_ids=[],
        context_hash=readback['context_hash'], question_id=QID,
    )
    try:
        result['database_readback'] = ExplanationReadService(ee, store).read(
            OWNER, ASSESSMENT, CAMPAIGN, UUID(snapshot['id']), QID,
            expected_context_hash=readback['context_hash'],
            explanation_context=context,
        )
    except Exception as exc:  # noqa: BLE001 - record, never discard the result
        result['database_readback_error'] = {
            'error': type(exc).__name__, 'code': str(exc),
        }
    (OUT / 'RESULT.json').write_text(json.dumps(result, indent=2, default=str),
                                     encoding='utf-8')
    print(json.dumps({
        'snapshot_id': str(snapshot['id']),
        'run_id': result.get('run_id'),
        'attempt_no': result.get('attempt_no'),
        'result_id': result.get('result_id'),
        'execution_kind': result.get('execution_kind'),
        'outcome': result.get('outcome'),
        'origin': (result.get('candidate') or {}).get('origin'),
        'prompt_version': result.get('prompt_version'),
        'validation_status': result.get('validation_status'),
    }, default=str), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
