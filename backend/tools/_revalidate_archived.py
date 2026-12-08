"""Re-validate archived v2 candidates against the corrected rules.

No provider call. Proves whether a refusal was a real defect in the model's
output or an over-strict guard, before any retry spends quota.
"""
from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.ee01_explanation_service import Ee01ExplanationService, _numbers_in
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.project1.explanation_context import build_context
from sitewise.project1.explanation_execution import validate_authoritative
from sitewise.project1.explanation_technical import (ENTREPRENEUR_PROMPT_VERSION_V2,
                                                     entrepreneur_allowance,
                                                     entrepreneur_baseline)
from sitewise.project1.response_accounting import build_accounting
from sitewise.project1.contracts import no_authority
from sitewise.project1.explanation_contracts import ExplanationOutput
from sitewise.db.m2_session import get_m2_engine

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'reports/md03156_eval_20261206/explanations_entrepreneur_v2'
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')

TARGETS = {
    'v7:bf8499fc-97c1-5b8f-b6e2-5cb614c83919': 'bf8499fc-97c1-5b8f-b6e2-5cb614c83919',
    'v7:97e5c361-aa08-522f-bfa1-cf70659d43ab': '97e5c361-aa08-522f-bfa1-cf70659d43ab',
    'v7:75478fe4-0ec9-538d-a5ab-5afecc6c6678': '75478fe4-0ec9-538d-a5ab-5afecc6c6678',
}


def main() -> int:
    measurements = json.loads((ROOT / 'reports/md03156_eval_20261206/EE01_MEASUREMENT.json').read_text())
    ee = Ee01Service(get_execution().engine,
                     SyntheticPreviewAuthorization(RUN, developer_user_id=OWNER))
    with get_m2_engine().connect() as c:
        release = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                            {'r': UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')}).mappings().one()
        assignment = release['manifest_json']['assignment']
    bcb = None
    with get_m2_engine().connect() as c:
        row = c.execute(text(
            "SELECT * FROM public.m2_business_contexts WHERE assessment_id=:a "
            "AND lifecycle_status='PERSISTED' ORDER BY created_at DESC LIMIT 1"),
            {'a': ASSESSMENT}).mappings().one_or_none()
        bcb = dict(row) if row else None
    with get_m2_engine().connect() as c:
        decisions = c.execute(text(
            'SELECT DISTINCT ON (question_row_id) * FROM public.m2_qg_v7_pool_decisions '
            'WHERE assessment_id=:a ORDER BY question_row_id, event_no DESC'),
            {'a': ASSESSMENT}).mappings().all()
    expectations = {'v7:' + str(d['question_row_id']): dict(d) for d in decisions}

    for snap in measurements['snapshots']:
        qid = snap['question_id']
        if qid not in TARGETS:
            continue
        sid = UUID(snap['snapshot_id'])
        item = next(q for q in release['manifest_json']['questions'] if q['id'] == qid)
        chart = ee.dynamic_chart(OWNER, ASSESSMENT, CAMPAIGN, sid)
        event = expectations[qid]
        context = build_context(assignment=assignment, release_id=str(release['id']),
                                manifest_hash=release['manifest_hash'],
                                campaign_id=str(CAMPAIGN),
                                question={**item, 'source_question_sha256':
                                          event.get('current_question_sha256')
                                          or event['question_sha256']},
                                expectation=event, bcb=bcb, snapshot=chart['snapshot'],
                                chart_spec=chart['spec'])
        with get_m2_engine().connect() as c:
            accounting = build_accounting(c, campaign_id=CAMPAIGN, slot_id=qid,
                                          question=item, snapshot=chart['snapshot'])
        service = Ee01ExplanationService(
            ee, technical_interpretation=True,
            authorized_prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2,
            explanation_context=context, entrepreneur_concept=None,
            entrepreneur_accounting=accounting)
        readback = ee.report_readback(OWNER, ASSESSMENT, CAMPAIGN, sid)
        _, registry, question, packet = service.prepare(
            OWNER, ASSESSMENT, CAMPAIGN, sid, task_mode='CLAIM_EXPLANATION',
            context_hash=readback['context_hash'], question_id=qid)

        raw = json.loads((BASE / f'{TARGETS[qid]}.provider-response.json').read_text())
        body = json.loads(raw['choices'][0]['message']['content'])
        candidate = ExplanationOutput(**{k: body[k] for k in body if k in ExplanationOutput.model_fields})
        own = (service._own_tokens(packet, question) | set(packet['approved_response_labels'])
               | {context['comparison']['state']})
        checks = validate_authoritative(
            candidate, packet=packet, baseline=entrepreneur_baseline(packet),
            effective_state='TECHNICAL_TEST_AUTHORIZED',
            allowed_claim_ids={packet['technical_interpretation']['claim_id']},
            allowed_numbers=_numbers_in(packet), own_tokens=own,
            registry_literals=entrepreneur_allowance(packet),
            prompt_version=ENTREPRENEUR_PROMPT_VERSION_V2, authority_markers=no_authority())
        failed = [f.as_record() for f in checks if not f.passed]
        print(qid[:14], 'PASS' if not failed else 'FAIL', failed or '')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
