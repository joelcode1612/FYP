"""Read back the persisted context-aware explanations and verify their binding.

No provider calls and no writes: this only re-derives each question's execution
context and reads the stored result through the report-facing service.
"""
from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from sitewise.core.config import settings
from sitewise.api.v1.synthetic_execution import get_execution
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization
from sitewise.services.explanation_read_service import ExplanationReadService
from sitewise.project1.explanation_store import PostgresExplanationStore
from sitewise.project1.explanation_context import build_context
from sitewise.project1.contracts import digest
from sitewise.domain.customer_questionnaire import digest as release_digest
from sitewise.db.m2_session import get_m2_engine

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/md03156_eval_20261206' / 'explanations'
RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RELEASE = UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')


def store_engine():
    url = make_url(settings.explanation_store_database_url.get_secret_value())
    opts = dict(url.query)
    if 'options' in opts:
        rest = opts['options'].replace('-c default_transaction_read_only=on', '').strip()
        if rest:
            opts['options'] = rest
        else:
            opts.pop('options')
    return create_engine(url.set(query=opts), hide_parameters=True, pool_pre_ping=True)


def main() -> int:
    with get_m2_engine().connect() as c:
        release = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                            {'r': RELEASE}).mappings().one()
        assert release_digest(release['manifest_json']) == release['manifest_hash']
        assignment = release['manifest_json']['assignment']
        bcb = dict(c.execute(text('SELECT * FROM m2_business_contexts WHERE context_id=:c '
                                  'AND assessment_id=:a AND owner_user_id=:u'),
                             {'c': assignment['context_id'], 'a': ASSESSMENT, 'u': OWNER}).mappings().one())
        decisions = c.execute(text(
            'SELECT DISTINCT ON (d.question_row_id) d.*, q.question_sha256 AS current_question_sha256 '
            'FROM m2_qg_v7_pool_decisions d JOIN m2_qg_v7_questions q ON q.question_row_id=d.question_row_id '
            'AND q.assessment_id=d.assessment_id AND q.owner_user_id=d.owner_user_id '
            'WHERE d.assessment_id=:a AND d.owner_user_id=:u ORDER BY d.question_row_id,d.event_no DESC'),
            {'a': ASSESSMENT, 'u': OWNER}).mappings().all()
    expectations = {'v7:' + str(d['question_row_id']): dict(d) for d in decisions}

    ee = Ee01Service(get_execution().engine, SyntheticPreviewAuthorization(RUN, developer_user_id=OWNER))
    store = PostgresExplanationStore(store_engine(), actor_id=str(OWNER), role='p1ai_runtime',
                                     allowed_databases=frozenset({'Final_Location_Analysis'}),
                                     allowed_port=5432)
    reader = ExplanationReadService(ee, store)
    measurements = json.loads((ROOT / 'reports/md03156_eval_20261206/EE01_MEASUREMENT.json').read_text())

    rows = []
    for snap in measurements['snapshots']:
        qid = snap['question_id']
        sid = UUID(snap['snapshot_id'])
        item = next(q for q in release['manifest_json']['questions'] if q['id'] == qid)
        chart = ee.dynamic_chart(OWNER, ASSESSMENT, CAMPAIGN, sid)
        event = expectations[qid]
        context = build_context(assignment=assignment, release_id=str(release['id']),
                                manifest_hash=release['manifest_hash'], campaign_id=str(CAMPAIGN),
                                question={**item, 'source_question_sha256': event['current_question_sha256']},
                                expectation=event, bcb=bcb, snapshot=chart['snapshot'], chart_spec=chart['spec'])
        readback = ee.report_readback(OWNER, ASSESSMENT, CAMPAIGN, sid)
        result = reader.read(OWNER, ASSESSMENT, CAMPAIGN, sid, qid,
                             expected_context_hash=readback['context_hash'],
                             explanation_context=context)
        rows.append({'question_id': qid, 'comparison': context['comparison']['state'],
                     'result_id': result.get('result_id'),
                     'execution_kind': result.get('execution_kind'),
                     'outcome': result.get('outcome'),
                     'validation_status': result.get('validation_status'),
                     'prompt_version': result.get('prompt_version'),
                     'narrative': result.get('narrative') or result.get('findings'),
                     'readback': result})
        print(f"{qid[:14]} {result.get('execution_kind')} {result.get('outcome')} "
              f"{result.get('validation_status')} id={result.get('result_id')}", flush=True)

    (OUT / 'READBACK.json').write_text(json.dumps(rows, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'read': len(rows),
                      'ai_validated': sum(1 for r in rows if r['outcome'] == 'AI_VALIDATED'),
                      'valid': sum(1 for r in rows if r['validation_status'] == 'valid')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
