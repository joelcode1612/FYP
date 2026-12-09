"""Confirm the three newly generated measurements into the existing pool.

The pool is confirmed as a complete replacement through the existing function, so
every existing confirmation is re-validated together with the new questions and
nothing is appended behind the owner's back. The expected pool fingerprint is
computed from the current confirmed events, which is what makes a concurrent
change refuse rather than overwrite.

Usage::

    python tmp/confirm_pool.py --dry-run
    python tmp/confirm_pool.py --apply
"""
import json
import sys

from sqlalchemy import text

from sitewise.db.session import engine
from sitewise.services import v7_question_selection as selection

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
NEW = ['83115457-55fd-5bc2-8c22-f11ebc494105',   # O03 exploration recovery
       '9fa760b7-85c3-5692-b52e-4faa543a9ebd',   # O05 comfortable seating
       '9dd49272-803b-58d3-b12f-974e78a1266b']   # O05 quick collection

# The owner's expectation of what respondents will choose, recorded by the owner
# for these three questions. Entrepreneur-only metadata: never a respondent
# answer and never read by a CQ/EE-01 calculation. It is a required part of the
# approval act, so it is supplied here explicitly rather than inferred.
EXPECTED = {
    '9fa760b7-85c3-5692-b52e-4faa543a9ebd': ['VERY_IMPORTANT'],
    '9dd49272-803b-58d3-b12f-974e78a1266b': ['VERY_IMPORTANT'],
    '83115457-55fd-5bc2-8c22-f11ebc494105': ['ITEM_PRICE', 'MEAL_TOTAL', 'EXTRA_CHARGES'],
}


def main(apply: bool):
    source, p = selection.current(engine, actor_id=OWNER, assessment_id=ASSESSMENT)
    with engine.connect() as conn:
        selection._bind(conn, OWNER)
        events = selection.events(conn, ASSESSMENT)
        confirmed = [{'question_id': qid,
                      'expected_option_codes': list(row['expected_option_codes'])}
                     for qid, row in events.items()
                     if row['action'] == 'CONFIRM'
                     and row['assessment_revision'] == p['revision']
                     and str(row['confirmation_id']) == str(p['confirmation_id'])
                     and row['context_packet_hash'] == p['bcb_fingerprint']]
        bodies = conn.execute(text("""
            SELECT question_row_id, question_json FROM public.m2_qg_v7_questions
             WHERE assessment_id=CAST(:a AS uuid)
               AND question_row_id = ANY(CAST(:ids AS uuid[]))
        """), {'a': ASSESSMENT, 'ids': NEW}).mappings().all()
    for row in bodies:
        qid = str(row['question_row_id'])
        codes = EXPECTED[qid]
        available = {o['code'] for o in (row['question_json'] or {}).get('options', [])}
        missing = [c for c in codes if c not in available]
        if missing:
            raise SystemExit(f'{qid}: expected codes not in the question: {missing}')
        confirmed.append({'question_id': 'v7:' + qid,
                          'expected_option_codes': codes})
    payload = {
        'confirmation_id': p['confirmation_id'],
        'expected_revision': p['revision'],
        'expected_bcb_fingerprint': p['bcb_fingerprint'],
        'expected_pool_fingerprint': selection.pool_fingerprint(events, p),
        'questions': confirmed,
    }
    print(json.dumps({'question_count': len(confirmed),
                      'existing': len(confirmed) - len(bodies),
                      'new': len(bodies),
                      'revision': p['revision'],
                      'pool_fingerprint': payload['expected_pool_fingerprint'][:16]}, indent=1))
    if not apply:
        return 0
    # An approval and an intention are one act: the question must be APPROVED
    # before the pool can confirm it, and the intention above is recorded in the
    # same owner action rather than reconstructed later.
    from sitewise.project1 import qg_v7_store
    approved = []
    for qid in NEW:
        try:
            row = qg_v7_store.decide(
                engine, actor_id=OWNER, question_row_id=qid, decision='APPROVED',
                note=('Owner approval of this generated measurement after review of its '
                      'construct, options and declared measurement role. The owner recorded '
                      'the expected respondent answer with the approval. No fielding or '
                      'scientific authority is granted.'),
                assessment_id=ASSESSMENT)
        except Exception as exc:
            print(json.dumps({'approval_refused': qid, 'error': str(exc),
                              'detail': getattr(exc, 'detail', None)}, default=str))
            return 3
        approved.append({'question_id': qid, 'state': row['state']})
    print(json.dumps({'approved': approved}, indent=1))
    try:
        result = selection.confirm_pool(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                        **payload)
    except Exception as exc:
        detail = getattr(exc, 'detail', None)
        print(json.dumps({'refused': str(exc), 'detail': detail}, indent=1, default=str)[:3000])
        return 2
    print(json.dumps(result, indent=1, default=str)[:2000])
    return 0


if __name__ == '__main__':
    sys.exit(main('--apply' in sys.argv))
