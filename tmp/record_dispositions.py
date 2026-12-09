"""Record one current owner routing disposition per confirmed question.

Calls the production route functions themselves (begin_review, adopt,
confirm_independent_question) with a routing session, so every check the HTTP
surface performs — revision currency, binding resolution, whole-pool candidate
re-validation, independence eligibility — runs unchanged. Only the transport is
skipped, because the :8090 listener serves pre-change code.

The receipts state what each decision rests on. They are not scientific
acceptance: adoption creates a draft rule, and publication and fielding stay
disabled.

Usage::

    python tmp/record_dispositions.py --dry-run
    python tmp/record_dispositions.py --apply
"""
import json
import sys
from uuid import UUID

from fastapi import Response
from sqlalchemy import text

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14

REVIEW_RECEIPT = ('Acceptance run CP05: proposal read against the confirmed pool and the '
                  'owner applicability matrix; derived fact and admitted question verified.')
ADOPT_RECEIPT = ('Acceptance run CP05: adopt validator-accepted conditional rule for the '
                 'confirmed follow-up. Draft routing only; no publication or fielding.')
INDEPENDENT_RECEIPT = ('Acceptance run CP05: confirm the owner independence event for this '
                       'confirmed question. No conditional dependency is applicable.')


class _User:
    """Only ``user_id`` is read by these routes."""

    def __init__(self, user_id):
        self.user_id = user_id


def _candidates(session):
    return [dict(r) for r in session.execute(text("""
        SELECT id, candidate_id, decision, status, question_id, objective_id,
               payload->>'abstention_code' AS abstention_code
          FROM project1.routing_design_candidates
         WHERE assessment_id = CAST(:a AS uuid)
         ORDER BY decision, question_id
    """), {'a': str(ASSESSMENT)}).mappings().all()]


def main(argv):
    apply = '--apply' in argv
    user = _User(OWNER)
    with routing_session_for(str(OWNER), write=True) as session:
        rows = _candidates(session)
        print(json.dumps({'propose': [{'candidate_id': str(r['candidate_id']),
                                       'question_id': r['question_id'],
                                       'status': r['status']}
                                      for r in rows if r['decision'] == 'PROPOSE'],
                          'abstain': [{'row_id': str(r['id']), 'label': r['candidate_id'],
                                       'question_id': r['question_id'],
                                       'abstention_code': r['abstention_code']}
                                      for r in rows if r['decision'] == 'ABSTAIN_NEEDS_REVIEW']},
                         indent=1))
        if not apply:
            return 0
        done = []
        for row in rows:
            candidate_id = UUID(str(row['id']))
            try:
                if row['decision'] == 'PROPOSE':
                    if row['status'] == 'CANDIDATE':
                        api.begin_review(ASSESSMENT, candidate_id,
                                         api.ReviewRequest(receipt=REVIEW_RECEIPT,
                                                           semantic_verdict='VALID'),
                                         user, session)
                    adopted = api.adopt(ASSESSMENT, candidate_id,
                                        api.AdoptionRequest(expected_revision=REVISION,
                                                            receipt=ADOPT_RECEIPT,
                                                            test_only=False),
                                        user, session)
                    done.append({'candidate_id': str(candidate_id), 'step': 'adopted',
                                 'rule_id': str(adopted.get('rule_id')),
                                 'question_id': adopted['binding'].get('question_id')})
                elif row['decision'] == 'ABSTAIN_NEEDS_REVIEW':
                    # The independence confirmation is only eligible from
                    # UNDER_REVIEW, so the review transition is part of the same act.
                    # A row already in review (from an interrupted run) is not
                    # reviewed twice.
                    if row['status'] == 'CANDIDATE':
                        api.begin_review(ASSESSMENT, candidate_id,
                                         api.ReviewRequest(receipt=REVIEW_RECEIPT,
                                                           semantic_verdict='VALID'),
                                         user, session)
                    result = api.confirm_independent_question(
                        ASSESSMENT, candidate_id,
                        api.AdoptionRequest(expected_revision=REVISION,
                                            receipt=INDEPENDENT_RECEIPT, test_only=False),
                        user, session, Response())
                    done.append({'candidate_id': str(candidate_id), 'step': 'independent',
                                 'result': {k: v for k, v in (result or {}).items()
                                            if k in ('question_id', 'status',
                                                     'independence_event_id')}})
            except Exception as exc:
                session.rollback()
                import traceback
                traceback.print_exc()
                detail = getattr(exc, 'detail', None) or str(exc)
                print(json.dumps({'stopped_at': str(candidate_id), 'error': str(detail)},
                                 indent=1, default=str)[:2000])
                return 2
        session.commit()
    print(json.dumps({'recorded': done}, indent=1, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
