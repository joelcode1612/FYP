"""Adopt exactly one current owner routing disposition per confirmed question.

Scope is deliberately narrow: only candidates bound to the *current* confirmed-pool
context digest are touched. The ten superseded rows recorded against the former
ten-question pool are left exactly as they are, so the historical design stays
readable against the authority it ran under.

Calls the production route functions themselves (begin_review, adopt,
confirm_independent_question), so every check the HTTP surface performs --
revision currency, binding resolution, whole-pool candidate re-validation,
independence eligibility -- runs unchanged.

Usage::

    python tmp/adopt_current_dispositions.py --dry-run
    python tmp/adopt_current_dispositions.py --apply
"""
import json
import sys
from uuid import UUID

from fastapi import Response
from sqlalchemy import text

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for
from sitewise.services.confirmed_routing_policy import _pool
from sitewise.db.m2_session import get_m2_engine

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14
CURRENT_DIGEST = 'e22c5b006c7a0a8361d6c2c9c80b97a0b249ea72cae73a386a165ec55ac49b73'

REVIEW_RECEIPT = ('Acceptance 2026-12-09: proposal read against the eleven-question confirmed '
                  'pool and its derived applicability facts; structural validation accepted.')
ADOPT_RECEIPT = ('Acceptance 2026-12-09: adopt the validator-accepted conditional rule for the '
                 'confirmed follow-up. Draft routing only; no publication or fielding.')
INDEPENDENT_RECEIPT = ('Acceptance 2026-12-09: confirm the owner independence event for this '
                       'confirmed question. No conditional dependency is applicable.')


class _User:
    """Only ``user_id`` is read by these routes."""

    def __init__(self, user_id):
        self.user_id = user_id


def _rows(session):
    return [dict(r) for r in session.execute(text("""
        SELECT id, candidate_id, decision, status, question_id, question_version,
               payload->>'abstention_code' AS abstention_code
          FROM project1.routing_design_candidates
         WHERE assessment_id = CAST(:a AS uuid)
           AND context_digest = :c
         ORDER BY decision, question_id
    """), {'a': str(ASSESSMENT), 'c': CURRENT_DIGEST}).mappings().all()]


def _active_rules(session):
    """The rule currently holding each question's one-active slot.

    A confirmed-pool change leaves the predecessor rule ACTIVE but unreachable
    (the assembler filters candidates by context digest first). The store's
    ``replaces`` contract retires exactly that rule in the adopting transaction,
    which is the only supported way to hand the slot to the current design.
    """
    return {str(r['question_id']): str(r['id']) for r in session.execute(text("""
        SELECT id, question_id FROM project1.routing_design_rules
         WHERE assessment_id = CAST(:a AS uuid) AND status = 'ACTIVE'
    """), {'a': str(ASSESSMENT)}).mappings().all()}


def main(argv):
    apply = '--apply' in argv
    user = _User(OWNER)
    with routing_session_for(str(OWNER), write=True) as session:
        context, _pool_record = _pool(get_m2_engine(), OWNER, ASSESSMENT, REVISION)
        if context.digest() != CURRENT_DIGEST:
            print(json.dumps({'refused': 'CONTEXT_DIGEST_MOVED',
                              'current': context.digest(),
                              'expected': CURRENT_DIGEST}, indent=1))
            return 3
        rows = _rows(session)
        plan = {
            'context_digest': CURRENT_DIGEST,
            'confirmed_questions': len(context.questions),
            'candidates': len(rows),
            'adopt': [{'candidate_id': r['candidate_id'], 'question_id': r['question_id'],
                       'status': r['status']} for r in rows if r['decision'] == 'PROPOSE'],
            'confirm_independent': [{'candidate_id': r['candidate_id'],
                                     'question_id': r['question_id'],
                                     'status': r['status']} for r in rows
                                    if r['decision'] == 'ABSTAIN_NEEDS_REVIEW'],
        }
        print(json.dumps(plan, indent=1))
        if len(rows) != len(context.questions):
            print(json.dumps({'refused': 'DISPOSITION_COUNT_MISMATCH',
                              'candidates': len(rows),
                              'questions': len(context.questions)}, indent=1))
            return 4
        if not apply:
            return 0

        done = []
        active = _active_rules(session)
        for row in rows:
            candidate_id = UUID(str(row['id']))
            try:
                if row['decision'] == 'PROPOSE':
                    if row['status'] == 'CANDIDATE':
                        api.begin_review(ASSESSMENT, candidate_id,
                                         api.ReviewRequest(receipt=REVIEW_RECEIPT,
                                                           semantic_verdict='VALID'),
                                         user, session)
                    predecessor = active.get(str(row['question_id']))
                    adopted = api.adopt(
                        ASSESSMENT, candidate_id,
                        api.AdoptionRequest(expected_revision=REVISION,
                                            receipt=ADOPT_RECEIPT, test_only=False,
                                            replaces=(UUID(predecessor)
                                                      if predecessor else None)),
                        user, session)
                    done.append({'question_id': row['question_id'], 'step': 'adopted',
                                 'candidate_id': row['candidate_id'],
                                 'rule_id': str(adopted.get('rule_id')),
                                 'superseded_rule_id': predecessor})
                else:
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
                    done.append({'question_id': row['question_id'], 'step': 'independent',
                                 'candidate_id': row['candidate_id'],
                                 'independence_event_id': (result or {}).get(
                                     'confirmation_event_id')})
            except Exception as exc:  # noqa: BLE001
                session.rollback()
                detail = getattr(exc, 'detail', None) or str(exc)
                print(json.dumps({'stopped_at': row['question_id'],
                                  'candidate_id': row['candidate_id'],
                                  'error': str(detail)[:1500]}, indent=1, default=str))
                return 2
        session.commit()
    print(json.dumps({'recorded': done}, indent=1, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
