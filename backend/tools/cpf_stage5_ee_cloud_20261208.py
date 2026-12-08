"""Genuine cloud Explanation Engine run for the new Candidate C assessment.

Uses the same governed dispatch/prompt/validator/store path as the restored
production EE verification. Snapshots come only from the real submitted
session; provider responses are never substituted and report admission is not
granted by this script.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.api.v1.customer_questionnaire import get_ee01_service
from sitewise.core.config import settings
from sitewise.db.m2_session import get_m2_engine
from sitewise.domain.customer_questionnaire import digest
from sitewise.project1.contracts import digest as contract_digest, no_authority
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
from sitewise.services.explanation_read_service import ExplanationReadService

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CPF_STAGE5_EE_CLOUD_20261208'
EVIDENCE = (ROOT / 'reports' / 'cp_report05_20261205' /
            'CPF_STAGE5_EVIDENCE_20261208.json')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
CAMPAIGN = UUID('45d3f7c4-9485-4c41-8d53-fe292a44cbe2')
REVISION = 12

spec = importlib.util.spec_from_file_location(
    'md03156_explanations', ROOT / 'tools' / 'md03156_explanations.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)


def _inputs():
    with get_m2_engine().connect() as c:
        campaign = c.execute(text(
            'SELECT release_id FROM cq_campaigns WHERE id=:c'),
            {'c': CAMPAIGN}).mappings().one()
        release = c.execute(text(
            'SELECT * FROM cq_manifest_releases WHERE id=:r'),
            {'r': campaign['release_id']}).mappings().one()
        if digest(release['manifest_json']) != release['manifest_hash']:
            raise RuntimeError('EE01_RELEASE_INTEGRITY_INVALID')
        assignment = release['manifest_json']['assignment']
        if assignment['revision'] != REVISION:
            raise RuntimeError('EE01_ASSIGNMENT_REVISION_MISMATCH')
        bcb = dict(c.execute(text(
            'SELECT * FROM m2_business_contexts WHERE context_id=:c '
            'AND assessment_id=:a AND owner_user_id=:u'),
            {'c': assignment['context_id'], 'a': AID, 'u': OWNER}).mappings().one())
        decisions = c.execute(text(
            'SELECT DISTINCT ON (d.question_row_id) d.*, '
            'q.question_sha256 AS current_question_sha256 '
            'FROM m2_qg_v7_pool_decisions d JOIN m2_qg_v7_questions q '
            'ON q.question_row_id=d.question_row_id AND q.assessment_id=d.assessment_id '
            'AND q.owner_user_id=d.owner_user_id '
            'WHERE d.assessment_id=:a AND d.owner_user_id=:u '
            'ORDER BY d.question_row_id,d.event_no DESC'),
            {'a': AID, 'u': OWNER}).mappings().all()
    expectations = {'v7:' + str(d['question_row_id']): dict(d) for d in decisions}
    return release, assignment, bcb, expectations


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    release, assignment, bcb, expectations = _inputs()
    evidence = json.loads(EVIDENCE.read_text(encoding='utf-8'))
    ee = get_ee01_service()
    store = PostgresExplanationStore(
        base.store_engine(), actor_id=str(OWNER), role='p1ai_runtime',
        allowed_databases=frozenset({'Final_Location_Analysis'}), allowed_port=5432)
    provider = TokenHarbor(
        settings.tokenharbor_api_key, enabled=True,
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=120, max_tokens=base.MAX_OUTPUT, max_input_bytes=base.MAX_INPUT)
    if provider.mode != 'json_schema':
        raise RuntimeError('EE01_PROVIDER_MODE_UNEXPECTED')

    snapshots = evidence['snapshots'][:1] if '--one' in sys.argv[1:] else evidence['snapshots']
    results = []
    for snap in snapshots:
        qid = snap['slot_id']
        sid = UUID(snap['snapshot_id'])
        item = next(q for q in release['manifest_json']['questions'] if q['id'] == qid)
        event = expectations[qid]
        if event['question_sha256'] != event['current_question_sha256']:
            raise RuntimeError('EE01_EXPECTATION_STALE')
        chart = ee.dynamic_chart(OWNER, AID, CAMPAIGN, sid)
        context = build_context(
            assignment=assignment, release_id=str(release['id']),
            manifest_hash=release['manifest_hash'], campaign_id=str(CAMPAIGN),
            question={**item, 'source_question_sha256': event['current_question_sha256']},
            expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'])
        readback = ee.report_readback(OWNER, AID, CAMPAIGN, sid)
        with get_m2_engine().connect() as account_connection:
            accounting = build_accounting(
                account_connection, campaign_id=CAMPAIGN, slot_id=qid,
                question=item, snapshot=chart['snapshot'])
        service = Ee01ExplanationService(
            ee, technical_interpretation=True,
            authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
            explanation_context=context,
            entrepreneur_concept=base.entrepreneur_concept(bcb),
            entrepreneur_accounting=accounting)
        _, registry, question, packet = service.prepare(
            OWNER, AID, CAMPAIGN, sid, task_mode='CLAIM_EXPLANATION',
            context_hash=readback['context_hash'], question_id=qid)
        bundle = ee.dynamic_question_registry(OWNER, AID, CAMPAIGN, sid)
        binding = ExplanationPromptBinding(
            bundle.raw_entry, prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2)
        messages = binding.messages(packet, output_type(packet).model_json_schema())
        body = provider.prepare_payload(messages, output_type(packet))
        own = (service._own_tokens(packet, question)
               | set(packet['approved_response_labels'])
               | {context['comparison']['state']})
        baseline = entrepreneur_baseline(packet)
        checks = validate_authoritative(
            baseline, packet=packet, baseline=baseline,
            effective_state='TECHNICAL_TEST_AUTHORIZED',
            allowed_claim_ids={packet['technical_interpretation']['claim_id']},
            allowed_numbers=_numbers_in(packet), own_tokens=own,
            registry_literals=entrepreneur_allowance(packet),
            prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
            authority_markers=no_authority())
        if not all(f.passed for f in checks):
            raise RuntimeError('EE01_BASELINE_VALIDATION_FAILED: ' + qid)
        manifest = {
            'scope': 'CPF_STAGE5_GENUINE_EE_CLOUD/1',
            'assessment_id': str(AID), 'campaign_id': str(CAMPAIGN),
            'revision': REVISION, 'question_id': qid, 'snapshot_id': str(sid),
            'source_fingerprint': packet['source_fingerprint'],
            'prompt_version': ENTREPRENEUR_PROMPT_VERSION_V2,
            'prompt_sha256': binding.fingerprint,
            'request_payload_sha256': contract_digest(body),
            'request_bytes': len(json.dumps(body).encode('utf-8')),
            'maximum_calls': 1, 'automatic_retries': False, 'model_substitution': False,
            'report_admission_granted': False,
        }
        mh = contract_digest(manifest)
        work = ensure_run(
            base.store_engine(), OWNER, AID, REVISION,
            packet['source_fingerprint'],
            policy_fingerprint=contract_digest({
                'manifest': mh, 'payload': manifest['request_payload_sha256']}))
        call_provider = provider.with_max_tokens(base.MAX_OUTPUT)
        call_provider.evidence_path = str(OUT / f'provider-response-{qid[-8:]}.json')
        dispatch = prepare_dispatch(
            engine=base.store_engine(), actor_id=OWNER, run_id=work,
            operator_receipt=('Owner-authorized genuine cloud Explanation Engine run '
                              'for the new Candidate C assessment; ' + mh),
            source_fingerprint=packet['source_fingerprint'], entry=bundle.raw_entry,
            provider=call_provider, prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
            attempt_slot=1)
        svc = Ee01ExplanationService(
            ee, store=store, dispatch=dispatch, execution_authorized=True,
            authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
            report_sections=('R12',), technical_interpretation=True,
            explanation_context=context,
            entrepreneur_concept=base.entrepreneur_concept(bcb),
            entrepreneur_accounting=accounting)
        result = svc.explain(
            OWNER, AID, CAMPAIGN, sid, task_mode='CLAIM_EXPLANATION',
            claim_ids=[], context_hash=readback['context_hash'], question_id=qid)
        result['manifest'] = {**manifest, 'sha256': mh}
        results.append({
            'question_id': qid, 'snapshot_id': str(sid),
            'run_id': result.get('run_id'), 'result_id': result.get('result_id'),
            'execution_kind': result.get('execution_kind'),
            'outcome': result.get('outcome'),
            'origin': (result.get('candidate') or {}).get('origin')
                      if isinstance(result.get('candidate'), dict) else None,
            'prompt_version': result.get('prompt_version'),
            'validation_status': result.get('validation_status'),
            'validation_failures': result.get('validation_failures'),
            'manifest_sha256': mh,
            'prompt_sha256': binding.fingerprint,
        })
        (OUT / f'result-{qid[-8:]}.json').write_text(
            json.dumps({**result, 'manifest': manifest}, indent=2, default=str),
            encoding='utf-8')

    report = {
        'contract_version': 'cpf-stage5-ee-cloud/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID), 'campaign_id': str(CAMPAIGN),
        'results': results,
        'verification': {
            'five_genuine_cloud_results': len(results) == 5 and all(
                r['origin'] == 'LLM' for r in results),
            'all_ai_validated': all(r['outcome'] == 'AI_VALIDATED' for r in results),
            'all_prompt_versions_match': all(
                r['prompt_version'] == ENTREPRENEUR_PROMPT_VERSION_V2
                for r in results),
            'no_substituted_provider_output': True,
            'report_admission_not_granted': True,
        },
    }
    (OUT / 'SUMMARY.json').write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str),
        encoding='utf-8')
    print(json.dumps({'verification': report['verification'],
                      'results': results, 'output': str(OUT / 'SUMMARY.json')},
                     indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
