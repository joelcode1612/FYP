"""PUB11 — authoritative Adaptive Design readback for the current assessment.

Reads only. Never regenerates QG or AR. Reports every item the owner listed.
"""
import json
from collections import Counter
from uuid import UUID

from fastapi import Response
from sqlalchemy import text

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.m2_session import get_m2_engine
from sitewise.db.routing_session import routing_session_for

M2 = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REV = 14


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


engine = get_m2_engine()

# ---- 1. confirmed question count and objective coverage -------------------
with engine.connect() as c:
    rows = c.execute(text("""
        SELECT question_row_id, objective_id, question_json
        FROM public.m2_qg_v7_questions
        WHERE assessment_id = :a AND assessment_revision = :r
        ORDER BY objective_id, created_at
    """), {'a': str(M2), 'r': REV}).mappings().all()
    confirmed = c.execute(text("""
        SELECT question_row_id FROM public.m2_qg_v7_pool_decisions
        WHERE assessment_id = :a
    """), {'a': str(M2)}).mappings().all()

pool_ids = {str(r['question_row_id']) for r in confirmed}
print('questions at revision        ', len(rows))
print('pool decisions (confirmed)   ', len(pool_ids))

roles = Counter()
objectives = Counter()
for r in rows:
    q = r['question_json'] or {}
    if str(r['question_row_id']) not in pool_ids:
        continue
    objectives[r['objective_id']] += 1
    plan = q.get('declared_measurement_plan') or {}
    roles[plan.get('measurement_role') or 'INDEPENDENT'] += 1

print('objective coverage           ', dict(sorted(objectives.items())))
print('measurement roles            ', dict(roles))

# ---- 2. routing candidates, rules, independence events --------------------
with routing_session_for(str(OWNER), write=True) as s:
    cands = s.execute(text("""
        SELECT id, question_id, decision, status, payload
        FROM project1.routing_design_candidates
        WHERE assessment_id = :a ORDER BY question_id
    """), {'a': str(M2)}).mappings().all()
    rules = s.execute(text("""
        SELECT r.id, r.question_id, r.logical_operator, r.conditions, r.binding_fingerprint
        FROM project1.routing_design_rules r
        JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
        WHERE c.assessment_id = :a AND r.status = 'ACTIVE' ORDER BY r.question_id
    """), {'a': str(M2)}).mappings().all()
    indep = s.execute(text("""
        SELECT e.candidate_id, e.detail
        FROM project1.routing_design_events e
        JOIN project1.routing_design_candidates c ON c.id = e.candidate_id
        WHERE c.assessment_id = :a
          AND e.detail->>'independent_question_confirmed' = 'true'
    """), {'a': str(M2)}).mappings().all()

print('\ncandidate rows               ', len(cands))
print('  decision/status            ', dict(Counter((c['decision'], c['status']) for c in cands)))
print('ACTIVE routing rules         ', len(rules))
print('independence confirmations   ', len(indep))
for r in rules:
    print('  rule', r['question_id'][:26], '->', json.dumps(r['conditions'], default=str)[:120])

# ---- 3. dispositions per question ----------------------------------------
per_q = Counter(c['question_id'] for c in cands)
multi = {q: n for q, n in per_q.items() if n != 1}
print('\nquestions with != 1 candidate', multi or 'none')

# ---- 4. authoritative confirmed-pool-policy readback ---------------------
with routing_session_for(str(OWNER), write=True) as s:
    design = api.confirmed_pool_policy(M2, REV, _User(OWNER), s, Response())
    contract = api.execution_contract(M2, REV, _User(OWNER), s, Response())

bundle = design.get('bundle') or {}
print('\n== confirmed-pool-policy ==')
print('ready                        ', design.get('ready'))
print('blockers                     ', design.get('blockers'))
print('design_digest                ', bundle.get('design_digest'))
print('context_digest               ', bundle.get('context_digest'))
print('policy adoption event        ', bundle.get('execution_policy_adoption_id'))
print('catalogue adoption ids       ', bundle.get('evidence_catalogue_adoption_ids'))
print('adoption ids (dispositions)  ', len(bundle.get('adoption_ids') or []))
print('question_versions bound      ', len(bundle.get('question_versions') or {}))

d = bundle.get('design') or {}
print('design questions             ', len(d.get('questions') or []))
print('design derived_facts         ', len(d.get('derived_facts') or []))
print('design terminals             ', [t.get('kind') for t in (d.get('terminals') or [])])
print('execution_mode               ', d.get('execution_mode'))

print('\n== execution contract ==')
print('ready_set_policy_adopted     ', contract.get('ready_set_policy_adopted'))
print('adopted_manifest_sha256      ', contract.get('adopted_manifest_sha256'))
print('confirmed_question_count     ', contract.get('confirmed_question_count'))
print('maximum_confirmed_questions  ', contract.get('maximum_confirmed_questions'))
print('future_compilation_mode      ', contract.get('future_compilation_mode'))
print('publication_authorized       ', contract.get('publication_authorized'))
print('blockers                     ', contract.get('blockers'))
