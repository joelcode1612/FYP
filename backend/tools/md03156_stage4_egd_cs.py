"""Build and adopt the EGD-CS ready-set execution policy for the confirmed pool.

The readiness contract requires two things this supplies:

  * an approved evidence catalogue -- one evidence requirement per permanent
    objective, each mapped to the confirmed questions that measure it, with the
    substantive codes that count towards the denominator;
  * an adopted exact-release execution policy bound to this revision's pool.

``hard_dependencies`` is empty on purpose. The Adaptive Routing LLM abstained on
all ten questions, so the compiled design has no conditional edge and the policy
declares no dependency. A priority mode is still declared so the ready set is
ordered deterministically rather than left implicit.
"""
from __future__ import annotations

import json
from dataclasses import asdict, replace
from uuid import UUID

import psycopg2
from sqlalchemy.orm import Session

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.routing_design_engine import (
    AuthorizedTerminalPolicy, EvidenceMapping, EvidenceRequirement,
    ReadyQuestionRule, ReadySetPolicy, evidence_catalogue_digest,
)
from sitewise.services import confirmed_routing_policy as rp

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CID = '7287b560-82fa-4183-85e2-1a2f186c3cca'
CTX = '5c3cefaf-0f14-5f98-9489-51fd5b2fbcf6'
REVISION = 21
DSN = 'postgresql://postgres:123456@localhost:5432/Final_Location_Analysis'
RECEIPT = 'Owner reviewed the EGD-CS evidence catalogue against the confirmed pool'

POPULATION = ('Nearby residents of the area around selected property MD-03156, '
              'Permas Jaya, Johor; segment membership self-reported at sampling.')


def confirmed_pool():
    """Every APPROVED question of this confirmation, with its measurement rules."""
    con = psycopg2.connect(DSN)
    try:
        cur = con.cursor()
        cur.execute('''SELECT question_row_id, objective_id, question_json
                       FROM public.m2_qg_v7_questions
                       WHERE assessment_id=%s AND confirmation_id=%s
                         AND state='APPROVED'
                       ORDER BY objective_id, created_at''',
                    (str(AID), CID))
        rows = []
        for qid, objective, body in cur.fetchall():
            body = json.loads(body) if isinstance(body, str) else body
            rules = (body.get('measurement_rules') or {})
            rows.append({
                'question_id': 'v7:' + str(qid),
                'objective_id': objective,
                'obligation': body.get('obligation') or 'OPTIONAL',
                'substantive': list(rules.get('denominator_codes') or []),
            })
        return rows
    finally:
        con.close()


def objective_constructs():
    con = psycopg2.connect(DSN)
    try:
        cur = con.cursor()
        cur.execute('SELECT canonical_body FROM public.m2_business_contexts '
                    'WHERE context_id=%s', (CTX,))
        packet = json.loads(cur.fetchone()[0])
        return {o['id']: o for o in packet.get('objective_definitions') or []}
    finally:
        con.close()


def build_policy(questions, objectives):
    objective_ids = sorted({q['objective_id'] for q in questions})
    requirements = tuple(
        EvidenceRequirement(
            requirement_id='EV_' + oid,
            construct=(objectives.get(oid) or {}).get('definition') or oid,
            population=POPULATION,
            mandatory=True)
        for oid in objective_ids)
    mappings = tuple(
        EvidenceMapping(question_id=q['question_id'],
                        requirement_id='EV_' + q['objective_id'],
                        substantive_codes=tuple(q['substantive']),
                        approval_ref=RECEIPT)
        for q in questions)
    rules = tuple(
        # ``item_obligation`` uses the ready-set vocabulary, not the question's
        # own OPTIONAL/REQUIRED field. Every confirmed question here is asked of
        # any respondent it applies to, which is ASK_WHEN_APPLICABLE; a required
        # question is also only representable as ASK_WHEN_APPLICABLE.
        ReadyQuestionRule(question_id=q['question_id'],
                          item_obligation='ASK_WHEN_APPLICABLE',
                          priority=None)
        for q in questions)
    policy = ReadySetPolicy(
        version='egd-cs-policy/1',
        selection_policy_id='CONFIRMED_POOL_ORDER/1',
        stopping_policy_id='ALL_APPLICABLE_RESOLVED/1',
        catalogue_id='MD03156-CONFIRMED-POOL',
        catalogue_version='1',
        catalogue_digest='pending',
        catalogue_approval_ref=RECEIPT,
        requirements=requirements,
        mappings=mappings,
        question_rules=rules,
        hard_dependencies=(),
        priority_mode='DISABLED',
        # Four objectives are measured by two confirmed questions each. Declaring
        # them equivalent is an owner scientific judgement: either question
        # supplies the same evidence requirement, and neither is a substitute for
        # the other objective's evidence.
        equivalence_approval_refs=tuple(
            ('EV_' + oid, 'Owner approved both confirmed measures of ' + oid
             + ' as equivalent evidence for that requirement')
            for oid in objective_ids
            if sum(1 for q in questions if q['objective_id'] == oid) > 1))
    # ``replace`` keeps the nested EvidenceRequirement/EvidenceMapping/
    # ReadyQuestionRule objects intact. Rebuilding from ``asdict`` would store
    # plain dicts there and the policy integrity check refuses a mapping that is
    # not an EvidenceMapping.
    return replace(policy, catalogue_digest=evidence_catalogue_digest(policy))


def main() -> int:
    engine = get_m2_engine()
    questions = confirmed_pool()
    objectives = objective_constructs()
    policy = build_policy(questions, objectives)
    print('questions', len(questions), 'requirements', len(policy.requirements),
          'mappings', len(policy.mappings))
    print('catalogue_digest', policy.catalogue_digest[:16])

    # The compiled design already terminates at its own NORMAL_COMPLETE node
    # (POOL_COMPLETE). Supplying a second terminal policy here would add a node
    # that no transition points at, which the reachability check refuses.
    terminals = []
    with Session(engine) as session:
        try:
            prepared = rp.prepare_execution_policy(
                session, engine, actor_id=OWNER, assessment_id=AID,
                expected_revision=REVISION, policy=asdict(policy),
                terminal_policies=terminals, receipt=RECEIPT)
            session.commit()
        except Exception as exc:  # noqa: BLE001 - report the contract refusal
            session.rollback()
            print('PREPARE REFUSED:', type(exc).__name__, exc)
            return 1
    print('prepared manifest', prepared['manifest_sha256'][:16],
          'adopted', prepared['adopted'])

    with Session(engine) as session:
        try:
            adopted = rp.adopt_execution_policy(
                session, engine, actor_id=OWNER, assessment_id=AID,
                expected_revision=REVISION,
                manifest_sha256=prepared['manifest_sha256'],
                approve_evidence_catalogue=True, receipt=RECEIPT)
            session.commit()
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            print('ADOPT REFUSED:', type(exc).__name__, exc)
            return 1
    print('ADOPTED', json.dumps(adopted, default=str))

    with Session(engine) as session:
        ready = rp.execution_contract_readiness(
            session, engine, actor_id=OWNER, assessment_id=AID,
            expected_revision=REVISION)
    print('readiness blockers:', ready['blockers'])
    print('ready_set_policy_adopted:', ready['ready_set_policy_adopted'])
    print('future_compilation_mode:', ready['future_compilation_mode'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
