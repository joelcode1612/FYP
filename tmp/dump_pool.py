"""Dump the confirmed pool and the adopted routing relationships as evidence."""
import json
from uuid import UUID

from sqlalchemy import text

from sitewise.db.m2_session import get_m2_engine

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')

engine = get_m2_engine()
with engine.connect() as conn:
    rows = conn.execute(text("""
        SELECT question_row_id, objective_id, temp_key, state, question_json
        FROM public.m2_qg_v7_questions
        WHERE assessment_id = :a AND assessment_revision = 14
        ORDER BY objective_id, created_at
    """), {'a': str(ASSESSMENT)}).mappings().all()

print('== confirmed pool ==', len(rows))
for row in rows:
    q = row['question_json'] or {}
    stem = (q.get('question_text') or q.get('stem') or q.get('text') or '')
    qtype = q.get('question_type') or q.get('type') or ''
    pattern = q.get('question_pattern') or q.get('pattern') or ''
    print(f"{str(row['question_row_id'])[:8]} {row['state']:10} {row['objective_id']:6} "
          f"{qtype:20} {pattern:22} {stem[:100]!r}")

with engine.connect() as conn:
    rules = conn.execute(text("""
        SELECT r.question_id, r.logical_operator, r.conditions, r.effect,
               r.binding_fingerprint
        FROM project1.routing_design_rules r
        JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
        WHERE c.assessment_id = :a AND r.status = 'ACTIVE'
        ORDER BY r.question_id
    """), {'a': str(ASSESSMENT)}).mappings().all()

print('\n== active routing rules ==', len(rules))
for rule in rules:
    print(f"{rule['question_id'][:24]:26} op={rule['logical_operator']:3} "
          f"conditions={json.dumps(rule['conditions'], default=str)} "
          f"effects={json.dumps(rule['effect'], default=str)}")
