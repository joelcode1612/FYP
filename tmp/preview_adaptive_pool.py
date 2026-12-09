"""Read-only proof that the 10-question pool produces governed applicability.

Builds the confirmed-pool context from the seven confirmed questions plus the
three newly generated ones, then derives the governed Boolean facts and the AR
packet exactly as the adaptive path does. Nothing is written: this only shows
whether the owner-approved applicability contract resolves against the real
answer codes before anyone confirms the new questions.
"""
import json

import psycopg2

from sitewise.project1.routing_design_context import build_confirmed_pool_context
from sitewise.services.adaptive_full_pool_ar import (
    derive_application_derived_facts,
    build_application_full_pool_prompt,
    build_application_plan,
)
from sitewise.services.v7_question_selection import _server_owned_plan

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
NEW = ['83115457-55fd-5bc2-8c22-f11ebc494105',
       '9fa760b7-85c3-5692-b52e-4faa543a9ebd',
       '9dd49272-803b-58d3-b12f-974e78a1266b']


def rows():
    conn = psycopg2.connect(host='localhost', port=5432, dbname='Final_Location_Analysis',
                            user='postgres', password='123456')
    cur = conn.cursor()
    cur.execute("""
        SELECT q.question_row_id, q.objective_id, q.question_json, r.receipt_json
        FROM public.m2_qg_v7_questions q
        LEFT JOIN public.m2_qg_v7_runs r ON r.run_id = q.run_id
        WHERE q.assessment_id = %s AND q.state <> 'REJECTED'
    """, (ASSESSMENT,))
    return {str(qid): {'question_row_id': qid, 'objective_id': oid,
                       'question_json': body, 'receipt_json': receipt}
            for qid, oid, body, receipt in cur.fetchall()}


def main():
    confirmed = []
    conn = psycopg2.connect(host='localhost', port=5432, dbname='Final_Location_Analysis',
                            user='postgres', password='123456')
    cur = conn.cursor()
    cur.execute("""SELECT DISTINCT question_row_id FROM public.m2_qg_v7_pool_decisions
                   WHERE assessment_id=%s AND action IN ('CONFIRM','SELECT')""",
                (ASSESSMENT,))
    confirmed = [str(r[0]) for r in cur.fetchall()]
    allrows = rows()
    pool = {'contract': 'sitewise-confirmed-question-pool/1',
            'assessment_id': ASSESSMENT,
            'confirmation_id': '587afcf9-3703-430f-a88b-c62c32058719',
            'assessment_revision': 14,
            'context_packet_hash': 'b7988a9accaa4cd1e7c80d919c016a86ade6202c9787e3caeb93a9c527af3b5a',
            'questions': []}
    for qid in confirmed + NEW:
        row = allrows[qid]
        pool['questions'].append({
            'candidate_id': 'v7:' + qid,
            'objective_id': row['objective_id'],
            'accepted_for_questionnaire': True,
            'selection_confirmed': True,
            'v7_question': row['question_json'],
            'server_owned_plan': _server_owned_plan(row),
        })
    print('pool size', len(pool['questions']),
          '| conditional roles',
          sum(1 for q in pool['questions']
              if (q['server_owned_plan'] or {}).get('measurement_role') == 'CONDITIONAL_FOLLOW_UP'))
    facts, metadata = derive_application_derived_facts(pool)
    for fact in facts:
        print('FACT', fact.fact_id, fact.source_question_id)
        print('   true', fact.true_codes, 'of', fact.resolution_codes)
    for meta in metadata:
        print('META', meta['follow_up_question_id'], '<-', meta['source_question_id'],
              meta['true_codes'])
    context = build_confirmed_pool_context(pool)
    plan = build_application_plan(pool)
    print('plan summary', json.dumps(plan['summary']))
    packet = build_application_full_pool_prompt(pool)
    print('packet', json.dumps({
        'prompt_version': packet['prompt_version'],
        'no_conditional_relationships': packet.get('no_conditional_relationships'),
        'derived_fact_count': len(packet.get('derived_facts') or []),
        'request_bytes': len(json.dumps(packet['messages']).encode()),
        'max_proposals': packet['prompt_body']['response_schema']['properties']['proposals'].get('maxItems'),
        'condition_fact_ids': packet.get('condition_fact_ids'),
        'strict_dependencies': packet.get('strict_dependencies'),
    }, indent=1))


if __name__ == '__main__':
    main()
