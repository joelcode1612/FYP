"""Assemble the five scenario samples, verbatim, for owner review.

Reads only. The prose is the model's own text exactly as returned and validated:
the previous version from the archived provider response, the new version from
the persisted readback the report renders. Nothing is rewritten or shortened.
"""
from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.api.v1.customer_questionnaire import build_question_charts, get_ee01_service
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.explanation_store import PostgresExplanationStore

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('c019c67f-1bb9-4df1-8abe-09caa1b38912')
M2 = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / 'reports/md03156_eval_20261206/explanations'
NEW = ROOT / 'reports/md03156_eval_20261206/explanations_entrepreneur'
OUT = ROOT / 'reports/md03156_eval_20261206/FIVE_SCENARIO_SAMPLES.json'

SCENARIOS = [
    ('O01', 'v7:90fdecf5-01f6-5482-afeb-ca67f11feca1'),
    ('O02', 'v7:bf8499fc-97c1-5b8f-b6e2-5cb614c83919'),
    ('O03', 'v7:82a39f6c-c950-5bb4-b380-9837c0a50662'),
    ('O04', 'v7:ea9e68c6-ab3f-5c4a-9b50-2ae4e1a2f7c3'),
    ('O05', 'v7:e0ab22b0-2e4e-5679-ab34-f4d0d3ee3183'),
]
FIELDS = ('headline', 'observation_interpretation', 'research_interpretation',
          'planning_implication', 'summary', 'limitations')


class _User:
    user_id = OWNER
    email = 'probe@local'
    role = 'ENTREPRENEUR'


def _store() -> PostgresExplanationStore:
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sitewise.core.config import settings
    url = make_url(settings.explanation_store_database_url.get_secret_value())
    opts = dict(url.query)
    if 'options' in opts:
        rest = opts['options'].replace('-c default_transaction_read_only=on', '').strip()
        opts['options'] = rest if rest else None
        opts = {k: v for k, v in opts.items() if v is not None}
    engine = create_engine(url.set(query=opts), hide_parameters=True, pool_pre_ping=True)
    return PostgresExplanationStore(engine, actor_id=str(OWNER), role='p1ai_runtime',
                                    allowed_databases=frozenset({'Final_Location_Analysis'}),
                                    allowed_port=5432)


def _history(store, qid: str, snapshot_id: str) -> list[dict]:
    rows = store.history(assessment_id=str(M2), snapshot_id=str(snapshot_id),
                         question_id=qid)
    out = []
    for r in rows:
        out.append({'prompt_version': r.prompt_version,
                    'validation_status': r.validation_status,
                    'rules': list(r.validation_rules),
                    'failures': [dict(f) for f in r.validation_failures],
                    'audit_gap': list(getattr(r, 'audit_gap', []) or []),
                    'model_returned': r.model_returned,
                    'execution_kind': r.execution_kind,
                    'outcome': r.outcome,
                    'attempt_no': r.attempt_no,
                    'created_at': str(r.created_at),
                    'is_current': bool(getattr(r, 'is_current', False))})
    return out


def _old(qid: str) -> dict:
    stem = qid.split(':', 1)[1]
    raw = json.loads((OLD / f'{stem}.provider-response.json').read_text())
    body = json.loads(raw['choices'][0]['message']['content'])
    return {'model': raw.get('model'), 'usage': raw.get('usage'),
            'fields': {k: body.get(k) for k in FIELDS},
            'raw_field_keys': sorted(body.keys())}


def _attempts(qid: str) -> list[dict]:
    stem = qid.split(':', 1)[1]
    out = []
    for path in sorted(NEW.glob(f'{stem}.attempt*.result.json')):
        d = json.loads(path.read_text())
        out.append({'file': path.name, 'code': d.get('code') or 'VALID',
                    'error': d.get('error')})
    return out


def _readback(qid: str) -> dict:
    stem = qid.split(':', 1)[1]
    d = json.loads((NEW / f'{stem}.result.json').read_text())
    return d.get('database_readback') or {}


def _rationale() -> dict:
    with get_m2_engine().connect() as c:
        rows = c.execute(text(
            'SELECT DISTINCT ON (question_row_id) question_row_id, action, '
            'expected_option_codes, rationale FROM public.m2_qg_v7_pool_decisions '
            'WHERE assessment_id=:a AND owner_user_id=:u ORDER BY question_row_id, '
            'event_no DESC'), {'a': M2, 'u': OWNER}).mappings().all()
    return {str(r['question_row_id']): dict(r) for r in rows}


def main() -> int:
    payload = build_question_charts(
        get_ee01_service(), _User(), ASSESSMENT, resolve_m2=lambda: str(M2))
    rows = {r['question_id']: r for r in payload.get('questions') or []}
    rationale = _rationale()
    store = _store()
    bundle = []
    for objective, qid in SCENARIOS:
        row = rows[qid]
        ent = row['entrepreneur_explanation']
        comp = ent['comparison']
        spec = row.get('spec') or {}
        labels = {o['code']: o['label'] for o in spec.get('options') or []}
        rb = _readback(qid)
        event = rationale.get(qid.split(':', 1)[1], {})
        bundle.append({
            'objective': objective,
            'objective_purpose': ent['objective'].get('purpose'),
            'question_id': qid,
            'question_version': ent['bindings'].get('question_version'),
            'wording': row['title'],
            'response_kind': row.get('response_kind'),
            'construct_id': row.get('construct_id'),
            'options': [{'code': o['code'], 'label': o['label'], 'count': o['count'],
                         'percentage': o.get('percentage')}
                        for o in spec.get('options') or []],
            'measurement': comp['measurement'],
            'denominator_v': comp['measurement']['V'],
            'comparison_state': comp['state'],
            'comparison_criterion': comp['criterion'],
            'expected_codes': comp['expected_codes'],
            'expected_labels': [labels.get(c, c) for c in comp['expected_codes']],
            'expectation_rationale': event.get('rationale'),
            'expectation_action': event.get('action'),
            'concept': ent['concept'],
            'old_prompt_version': 'EE01-CONTEXT-AWARE-1-CAND',
            'old': _old(qid),
            'new_prompt_version': ent['execution'].get('prompt_version'),
            'new': {k: ent['sections'].get(k) for k in
                    ('finding', 'observation', 'expectation', 'implication',
                     'summary', 'limitations')},
            'new_execution': ent['execution'],
            'validation': {
                'status': rb.get('validation_status'),
                'rules': rb.get('validation_rules'),
                'failures': rb.get('validation_failures'),
                'audit_gap': rb.get('audit_gap'),
                'outcome': rb.get('outcome'),
                'execution_kind': rb.get('execution_kind'),
                'model_requested': rb.get('model_requested'),
                'model_returned': rb.get('model_returned'),
                'prompt_sha256': rb.get('prompt_sha256'),
                'request_sha256': rb.get('request_sha256'),
                'attempt_no': rb.get('attempt_no'),
                'admitted': rb.get('admitted'),
                'attempts': _attempts(qid),
            },
            'context_hash': ent['context_hash'],
            'contract_version': ent['contract_version'],
            'history': _history(store, qid, ent['bindings']['snapshot_id']),
        })
        print(f"{objective} {qid[:14]} state={comp['state']} V={comp['measurement']['V']} "
              f"attempts={len(bundle[-1]['validation']['attempts'])}")
    OUT.write_text(json.dumps(bundle, indent=1, ensure_ascii=False))
    print('wrote', OUT)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
