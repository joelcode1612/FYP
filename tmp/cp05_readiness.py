"""CP05 — can readiness be derived for a dynamic (v7) composition?"""
import json
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.project1 import questionnaire_readiness
from sitewise.services import questionnaire_composition as composition

M2 = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REV = 14
CONF = UUID('587afcf9-3703-430f-a88b-c62c32058719')


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


with routing_session_for(str(OWNER), write=False) as s:
    bundle = api.confirmed_pool_policy(M2, REV, _User(OWNER), s, Response())['bundle']

pool = {'questions': [], 'fixed_items': []}
for q in bundle['design']['questions']:
    pool['questions'].append({'question_id': q['question_id'], 'v7_question': True})

# The real pool is what the endpoint builds; reuse it so the document matches.
from sitewise.services.assessment_progress import _build_pool  # noqa: E402
from sitewise.db.m2_session import m2_session_for  # noqa: E402

with m2_session_for(OWNER) as session:
    real_pool = _build_pool(session, assessment_id=M2, actor_id=OWNER, revision=REV,
                            confirmation_id=CONF)

composed = composition.compose_confirmed_dynamic(real_pool, revision=REV, confirmation_id=CONF)
print('counts:', json.dumps(composed.get('counts')))
print('items:', len(composed.get('items') or []))
print('placeholder readiness:', json.dumps(composed.get('publication_readiness')))
try:
    report = questionnaire_readiness.derive(
        composed=composed,
        admitted_objective_count=composed.get('admitted_objective_count') or 0,
        publication_authorized=False,
    )
    print('derive OK')
    print('  ready_for_publication:', report['ready_for_publication'])
    print('  questionnaire_available:', report['questionnaire_available'])
    print('  composition_blockers:', report['composition_blockers'])
    for r in report['requirements']:
        print('   ', r['code'], r['status'], '|', r.get('missing'))
except Exception as exc:
    print('derive FAILED:', type(exc).__name__, exc)
