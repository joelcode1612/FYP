"""Genuine Adaptive Routing cloud call on the new Candidate C question pool.

The independent reference is computed from the persisted questions BEFORE the
provider call: a question may depend on another only when the stored question
body carries an explicit applicability rule referencing that question's codes.
No dependency is added by this script. The AR call uses the existing confirmed-
pool preview -> owner consent -> single dispatch -> validator -> store pathway.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from sitewise.db.m2_session import get_m2_engine, m2_session_for
from sitewise.db.session import engine as app_engine
from sitewise.project1 import routing_design_store
from sitewise.services import confirmed_question_pool, routing_pool_integration as routing

ROOT = Path(__file__).resolve().parents[1]
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CPF_STAGE4_AR_CLOUD_20261208.json')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
EXPECTED_REVISION = 12


def _independent_reference(engine) -> dict:
    with m2_session_for(OWNER) as session:
        pool = confirmed_question_pool.build(
            session=session, actor_id=OWNER, assessment_id=AID,
            revision=EXPECTED_REVISION)
    rows = []
    explicit_edges = []
    for q in pool['questions']:
        body = q.get('v7_question') or {}
        applicability = body.get('applicability') or []
        references = []
        for rule in applicability:
            ref = str(rule.get('question_ref') or rule.get('question_id') or '')
            codes = list(rule.get('selected_codes') or rule.get('codes') or [])
            if ref:
                references.append({'question_ref': ref, 'codes': codes})
                explicit_edges.append({'target': q['candidate_id'], **references[-1]})
        rows.append({
            'question_id': q['candidate_id'],
            'objective_id': q['objective_id'],
            'stem': body.get('stem') or q.get('question'),
            'codes': [o['code'] for o in body.get('options') or []],
            'construct': (body.get('measurement_rules') or {}).get('construct'),
            'stored_applicability': applicability,
            'reference_disposition': 'PROPOSE' if references else 'INDEPENDENT_QUESTION',
            'reference_basis': ('Persisted applicability rule(s)' if references
                                else 'No stored applicability rule references another question'),
        })
    return {
        'method': 'Explicit stored applicability references only; no semantic inference added.',
        'question_count': len(rows),
        'explicit_edges': explicit_edges,
        'questions': rows,
        'all_independent': not explicit_edges,
    }


def main() -> int:
    engine = get_m2_engine()
    reference = _independent_reference(engine)
    preview = routing.execution_preview(
        engine, actor_id=OWNER, assessment_id=AID, expected_revision=EXPECTED_REVISION)
    report = {
        'contract_version': 'cpf-stage4-ar-cloud/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID), 'owner_user_id': str(OWNER),
        'expected_revision': EXPECTED_REVISION,
        'independent_reference': reference,
        'preview': {
            'manifest_sha256': preview['manifest_sha256'],
            'ready_for_consent': preview['ready_for_consent'],
            'blockers': preview['blockers'],
            'question_count': preview['manifest']['question_count'],
            'prompt_version': preview['manifest']['prompt_version'],
            'prompt_sha256': preview['manifest']['request_prompt_sha256'],
            'serialized_request_bytes': preview['serialized_request_bytes'],
        },
        'no_local_candidate_generation': True,
        'no_provider_response_substitution': True,
    }
    if not preview['ready_for_consent']:
        report['abort'] = 'AR_NOT_READY_FOR_CONSENT'
        OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str),
                       encoding='utf-8')
        return 2

    request_id = uuid4()
    grant = routing.grant_execution(
        engine, actor_id=OWNER, assessment_id=AID,
        expected_revision=EXPECTED_REVISION,
        manifest_sha256=preview['manifest_sha256'], granted=True, request_id=request_id)
    report['owner_consent'] = grant
    result = routing.execute(engine, actor_id=OWNER, assessment_id=AID,
                             authorization_id=UUID(grant['authorization_id']))
    report['cloud_result'] = {
        'authorization_id': grant['authorization_id'],
        'prompt_sha256': result.get('prompt_sha256'),
        'model_returned': result.get('model_returned'),
        'provider_status': result.get('provider_status'),
        'structural_validation': result.get('structural_validation'),
        'parsed_response_summary': {
            'proposals': len((result.get('parsed_response') or {}).get('proposals') or []),
            'abstentions': len((result.get('parsed_response') or {}).get('abstentions') or []),
        },
        'transition_design': result.get('transition_design'),
    }
    with Session(app_engine) as session:
        ids = routing_design_store.record_admitted(session, result)
        session.commit()
    report['persistence'] = {
        'persisted_candidate_ids': [str(i) for i in ids],
        'count': len(ids), 'adopted': False, 'published': False,
    }
    dispositions = []
    for kind, key in (('PROPOSE', 'proposals'), ('ABSTAIN', 'abstentions')):
        for item in (result.get('parsed_response') or {}).get(key) or []:
            dispositions.append({
                'disposition': kind,
                'related_questions': item.get('related_questions'),
                'candidate_id': item.get('candidate_id'),
                'cause_conditions': item.get('cause_conditions'),
                'routing_effects': item.get('routing_effects'),
                'justification': (item.get('justification') or
                                  item.get('abstention_reason')),
            })
    report['dispositions'] = dispositions
    report['verification'] = {
        'genuine_provider_result': bool(result.get('parsed_response')),
        'all_dispositions_structurally_accepted': all(
            v.get('outcome') == 'ACCEPTED'
            for v in result.get('structural_validation') or []),
        'transition_design_valid': (result.get('transition_design') or {}).get('validation') == 'VALID',
        'persisted_count_matches_dispositions': len(ids) == len(dispositions),
        'independent_reference_all_independent': reference['all_independent'],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str),
                   encoding='utf-8')
    print(json.dumps({
        'verification': report['verification'],
        'dispositions': len(dispositions),
        'persisted': len(ids),
        'output': str(OUT),
    }, indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
