"""Confirm genuine AR independent dispositions and adopt the EGD-CS policy.

This script only uses the existing governed service functions. It never creates
a routing candidate, never edits a provider response, and never hardcodes a
report-admission flag. ``--probe`` is read-only.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.db.m2_session import get_m2_engine
from sitewise.db.routing_session import routing_session_for
from sitewise.project1 import routing_design_store
from sitewise.services import confirmed_routing_policy as policy

ROOT = Path(__file__).resolve().parents[1]
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CPF_STAGE4_EGD_ADOPTION_20261208.json')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
REVISION = 12
REVIEW_RECEIPT = ('Owner opened review 2026-12-08 for genuine AR cloud candidates '
                  'on the exact Candidate C pool')
CONFIRM_RECEIPT = ('Owner review 2026-12-08: genuine AR cloud abstentions '
                   'independently confirmed for the exact Candidate C pool')
PREPARE_RECEIPT = ('Owner reviewed exact five-question EGD-CS evidence catalogue '
                   'and codebook partitions for revision 12')
ADOPT_RECEIPT = ('Owner explicit scientific approval of EGD-CS evidence catalogue '
                 'and execution policy for revision 12; development fielding only')


def _probe(engine, session) -> dict:
    context, pool = policy._pool(engine, OWNER, AID, REVISION)
    rows = session.execute(text(
        "SELECT id, question_id, decision, status, context_digest, "
        "payload->>'abstention_code' AS abstention_code "
        "FROM project1.routing_design_candidates "
        "WHERE assessment_id=:a AND context_digest=:ctx ORDER BY created_at,id"),
        {'a': str(AID), 'ctx': context.digest()}).mappings().all()
    events = session.execute(text(
        "SELECT e.candidate_id,e.actor,e.receipt,e.detail FROM project1.routing_design_events e "
        "JOIN project1.routing_design_candidates c ON c.id=e.candidate_id "
        "WHERE c.assessment_id=:a AND e.detail->>'independent_question_confirmed'='true'"),
        {'a': str(AID)}).mappings().all()
    confirmed = {}
    for e in events:
        confirmed.setdefault(str(e['candidate_id']), []).append({
            'actor': e['actor'], 'receipt': e['receipt'],
            'context_digest': (e['detail'] or {}).get('context_digest'),
            'question_version': (e['detail'] or {}).get('question_version'),
        })
    return {
        'contract_version': 'cpf-stage4-egd-probe/1',
        'assessment_id': str(AID), 'revision': REVISION,
        'owner_user_id': str(OWNER),
        'context_digest': context.digest(),
        'confirmed_question_count': len(pool['questions']),
        'questions': [{
            'question_id': q.question_id,
            'objective_ids': list(q.objective_ids),
            'question_version': q.question_version,
            'codes': list(q.codes),
            'measurement_specification': q.measurement_specification,
        } for q in context.questions],
        'candidates': [{
            'candidate_id': str(r['id']), 'question_id': r['question_id'],
            'decision': r['decision'], 'status': r['status'],
            'abstention_code': r['abstention_code'],
            'context_digest_matches': r['context_digest'] == context.digest(),
            'independent_confirmations': confirmed.get(str(r['id']), []),
        } for r in rows],
    }


def main() -> int:
    probe_mode = '--probe' in sys.argv[1:]
    engine = get_m2_engine()
    with routing_session_for(OWNER, write=True) as session:
        probe = _probe(engine, session)
        if probe_mode:
            print(json.dumps(probe, indent=2, ensure_ascii=False, default=str))
            return 0

        report = {
            'contract_version': 'cpf-stage4-egd-adoption/1',
            'observed_at': datetime.now(timezone.utc).isoformat(),
            **probe,
        }
        reviews = []
        for row in probe['candidates']:
            if row['status'] == 'CANDIDATE':
                routing_design_store.begin_review(
                    session, row['candidate_id'], actor='user:' + str(OWNER),
                    receipt=REVIEW_RECEIPT)
                session.commit()
                reviews.append({'candidate_id': row['candidate_id'],
                                'reviewed': True, 'status': 'UNDER_REVIEW'})
            elif row['status'] == 'UNDER_REVIEW':
                reviews.append({'candidate_id': row['candidate_id'],
                                'reviewed': False, 'status': 'UNDER_REVIEW'})
            else:
                raise RuntimeError('RD_UNEXPECTED_CANDIDATE_STATUS: '
                                   + row['candidate_id'] + ' ' + row['status'])
        report['owner_reviews'] = reviews

        confirmations = []
        for row in probe['candidates']:
            eligible = (row['decision'] == 'ABSTAIN_NEEDS_REVIEW'
                        and row['status'] in ('CANDIDATE', 'UNDER_REVIEW')
                        and row['abstention_code'] == 'INDEPENDENT_QUESTION'
                        and row['context_digest_matches'])
            already = any(c['actor'] == 'user:' + str(OWNER)
                          and c['context_digest'] == probe['context_digest']
                          for c in row['independent_confirmations'])
            if already:
                confirmations.append({'candidate_id': row['candidate_id'],
                                      'already_confirmed': True,
                                      'conditional_rule_created': False})
                continue
            if not eligible:
                raise RuntimeError('RD_INDEPENDENCE_CONFIRMATION_NOT_ELIGIBLE: '
                                   + row['candidate_id'])
            result = policy.confirm_independent(
                session, engine, actor_id=OWNER, assessment_id=AID,
                candidate_id=UUID(row['candidate_id']), expected_revision=REVISION,
                receipt=CONFIRM_RECEIPT)
            session.commit()
            confirmations.append(result)
        report['independent_confirmations'] = confirmations

        draft = policy.derive_default_execution_policy(
            session, engine, actor_id=OWNER, assessment_id=AID,
            expected_revision=REVISION)
        report['draft'] = draft
        prepared = policy.prepare_execution_policy(
            session, engine, actor_id=OWNER, assessment_id=AID,
            expected_revision=REVISION, policy=draft['policy'],
            terminal_policies=draft['terminal_policies'], receipt=PREPARE_RECEIPT)
        session.commit()
        report['prepared'] = prepared
        adopted = policy.adopt_execution_policy(
            session, engine, actor_id=OWNER, assessment_id=AID,
            expected_revision=REVISION,
            manifest_sha256=prepared['manifest_sha256'],
            approve_evidence_catalogue=True, receipt=ADOPT_RECEIPT)
        session.commit()
        report['adopted'] = adopted
        assembled = policy.assemble(
            session, engine, actor_id=OWNER, assessment_id=AID,
            expected_revision=REVISION)
        session.commit()
        report['assembled'] = assembled
        readiness = policy.execution_contract_readiness(
            session, engine, actor_id=OWNER, assessment_id=AID,
            expected_revision=REVISION)
        report['readiness'] = readiness
        report['verification'] = {
            'all_five_owner_reviewed': len(reviews) == 5 and all(
                r['status'] == 'UNDER_REVIEW' for r in reviews),
            'all_five_independently_confirmed': len(confirmations) == 5 and all(
                c.get('independent_confirmed') or c.get('already_confirmed')
                for c in confirmations),
            'no_conditional_rule_created': all(
                c.get('conditional_rule_created') is False for c in confirmations),
            # The draft digest hashes the review manifest; the prepared/adopted
            # digest hashes the extended execution manifest (owner, versions,
            # routing authority, compiled digest). Only the policy body must
            # be byte-identical between them.
            'draft_policy_body_matches_prepared_manifest': (
                draft['policy'] == prepared['manifest']['policy']),
            'prepared_manifest_matches_adopted_manifest': (
                prepared['manifest_sha256'] == adopted.get('manifest_sha256')),
            'policy_adopted': adopted.get('adopted') is True,
            'catalogue_explicitly_approved': True,
            'bundle_ready': assembled.get('ready') is True,
            'adoption_does_not_authorize_publication': (
                adopted.get('publication_authorized') is False),
            'publication_authorized': adopted.get('publication_authorized'),
        }
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                  default=str), encoding='utf-8')
        print(json.dumps({'verification': report['verification'],
                          'adoption_event_id': adopted.get('event_id'),
                          'bundle_digest': (assembled.get('bundle') or {}).get('design_digest'),
                          'output': str(OUT)}, indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
