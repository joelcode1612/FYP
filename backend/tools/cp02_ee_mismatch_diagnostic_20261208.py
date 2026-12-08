"""Offline diagnosis of CP-02 EXPLANATION_ENTREPRENEUR_COUNT_MISMATCH.

Rebuilds the exact server-held packet for theCP-02 controlled snapshot, parses
the already persisted provider response, and runs the same governed validator.
No provider call and no modification of the provider answer or historical hash.
"""
from __future__ import annotations

import importlib.util
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.project1.contracts import no_authority
from sitewise.project1.explanation_context import build_context
from sitewise.project1.explanation_execution import validate_authoritative
from sitewise.project1.explanation_live import ExplanationPromptBinding
from sitewise.project1.explanation_technical import (
    ENTREPRENEUR_PROMPT_VERSION_V2,
    entrepreneur_allowance,
    entrepreneur_baseline,
    output_type,
)
from sitewise.project1.provider import TokenHarbor
from sitewise.project1.response_accounting import build_accounting
from sitewise.services.ee01_explanation_service import Ee01ExplanationService, _numbers_in
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization

ROOT = Path(__file__).resolve().parents[1]
BASE_PATH = ROOT / 'tools' / 'md03156_explanations.py'
CP02_PATH = ROOT / 'tools' / 'cp02_ee_cloud_controlled_20261208.py'
EVIDENCE = ROOT / 'reports' / 'cp_report05_20261205' / 'CP02_EE_CLOUD_CONTROLLED_20261208'
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CP02_EE_MISMATCH_DIAGNOSTIC_20261208.json')


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load('md03156_explanations', BASE_PATH)
cp02 = _load('cp02_ee_cloud_controlled', CP02_PATH)


def main() -> int:
    release, assignment, bcb, expectations = base.inputs()
    ee = Ee01Service(get_execution().engine,
                     SyntheticPreviewAuthorization(base.RUN, developer_user_id=base.OWNER))
    snapshot_id = UUID('31fcdfab-a874-4899-96ed-c5ba4667d7c1')
    chart = ee.dynamic_chart(base.OWNER, base.ASSESSMENT, base.CAMPAIGN, snapshot_id)
    qid = cp02.QID
    event = expectations[qid]
    item = next(q for q in release['manifest_json']['questions'] if q['id'] == qid)
    context = build_context(
        assignment=assignment, release_id=str(release['id']),
        manifest_hash=release['manifest_hash'], campaign_id=str(base.CAMPAIGN),
        question={**item, 'source_question_sha256': event['current_question_sha256']},
        expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'])
    readback = ee.report_readback(base.OWNER, base.ASSESSMENT, base.CAMPAIGN, snapshot_id)
    with base.get_m2_engine().connect() as conn:
        accounting = build_accounting(conn, campaign_id=base.CAMPAIGN, slot_id=qid,
                                      question=item, snapshot=chart['snapshot'])
    service = Ee01ExplanationService(
        ee, technical_interpretation=True,
        authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        explanation_context=context, entrepreneur_concept=base.entrepreneur_concept(bcb),
        entrepreneur_accounting=accounting)
    _, registry, question, packet = service.prepare(
        base.OWNER, base.ASSESSMENT, base.CAMPAIGN, snapshot_id,
        task_mode='CLAIM_EXPLANATION', context_hash=readback['context_hash'], question_id=qid)

    raw = json.loads((EVIDENCE / 'provider-response.json').read_text(encoding='utf-8'))
    candidate = output_type(packet).model_validate(json.loads(raw['choices'][0]['message']['content']))
    own = (service._own_tokens(packet, question)
           | set(packet['approved_response_labels']) | {context['comparison']['state']})
    baseline = entrepreneur_baseline(packet)
    findings = validate_authoritative(
        candidate, packet=packet, baseline=baseline,
        effective_state='TECHNICAL_TEST_AUTHORIZED',
        allowed_claim_ids={packet['technical_interpretation']['claim_id']},
        allowed_numbers=_numbers_in(packet), own_tokens=own,
        registry_literals=entrepreneur_allowance(packet),
        prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
        authority_markers=no_authority())
    failed = [f.as_record() for f in findings if not f.passed]

    prose = ' '.join(str(getattr(candidate, key) or '')
                     for key in ('headline', 'observation_interpretation',
                                 'research_interpretation', 'planning_implication',
                                 'limitations', 'summary'))
    t = packet['entrepreneur_interpretation']
    pair_matches = []
    for option in t['options']:
        label = re.escape(option['label'])
        for match in re.finditer(label + r'[^.]{0,60}?\b(\d+)\s+of\s+(\d+)\b', prose):
            pair_matches.append({
                'label': option['label'], 'expected_count': option['count'],
                'expected_v': t['funnel']['V'], 'stated_count': int(match.group(1)),
                'stated_base': int(match.group(2)), 'match': match.group(0),
            })
    report = {
        'contract_version': 'cp02-ee-mismatch-diagnostic/1',
        'snapshot_id': str(snapshot_id),
        'question_id': qid,
        'prompt_version': ENTREPRENEUR_PROMPT_VERSION_V2,
        'source_fingerprint': packet.get('source_fingerprint'),
        'context_hash': readback['context_hash'],
        'failed_findings': failed,
        'server_options': t['options'],
        'server_funnel': t['funnel'],
        'response_accounting': t.get('response_accounting'),
        'pair_matches': pair_matches,
        'provider_candidate': candidate.model_dump(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str),
                   encoding='utf-8')
    print(json.dumps({
        'failed_findings': failed,
        'pair_matches': pair_matches,
        'output': str(OUT),
    }, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
