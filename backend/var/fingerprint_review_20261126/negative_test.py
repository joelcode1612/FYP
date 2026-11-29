"""READ-ONLY review harness: is the T3-04 source fingerprint load-bearing?

Three experiments, none of which writes anything:

1. ``decide()`` with three inputs that differ ONLY in ``expected['source_fingerprint']``.
   Shows whether every other control passes without a fingerprint, and whether the
   fingerprint alone discriminates.
2. Live evaluation of the real assessment (``ce6a2e15`` / ``1ec3e873``) with an
   empty ``expected``, to show what T3-04 reports on this cluster today.
3. Projection content sensitivity: change one declaration value in memory and
   recompute the digest. Shows the fingerprint tracks content -- and that anyone
   who can change the content can recompute the fingerprint, because it is an
   unkeyed sha256.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from uuid import UUID, uuid4

BACKEND = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1.contracts import digest  # noqa: E402
from sitewise.services import stage3_completion  # noqa: E402

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
MARKET = UUID('ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137')
M2 = UUID('1ec3e873-265d-4c45-a4ed-1a121bfd66c5')

GOOD = 'a' * 64
OTHER = 'b' * 64


def records(fingerprint_in_evaluation: str, expected: dict) -> dict:
    """One synthetic, fully-satisfied Stage 3 record set.

    Every field is a literal. Only ``expected`` changes between cases, which is
    the whole point: the comparison isolates one control.
    """
    confirmation_id, context_id, run_id, result_id = (uuid4() for _ in range(4))
    objective_id = uuid4()
    return {
        'subject': {'marketplace_assessment_id': MARKET, 'm2_assessment_id': M2,
                    'actor_id': ACTOR},
        'assessment': {'assessment_id': MARKET, 'user_id': ACTOR},
        'm2': {'id': M2, 'owner_user_id': ACTOR, 'revision': 5, 'confirmed_revision': 5},
        'link': {'marketplace_assessment_id': MARKET, 'm2_assessment_id': M2,
                 'user_id': ACTOR},
        'confirmation': {'id': confirmation_id, 'assessment_revision': 5,
                         'actor_user_id': ACTOR, 'snapshot_digest': GOOD},
        'context': {'context_id': context_id, 'confirmation_id': confirmation_id,
                    'assessment_revision': 5, 'snapshot_digest': GOOD,
                    'packet_hash': GOOD, 'lifecycle_status': 'PERSISTED',
                    'owner_user_id': ACTOR},
        'evaluations': [{
            'result_id': result_id, 'run_id': run_id, 'attempt_no': 1,
            'assessment_revision': 5,
            'source_fingerprint': fingerprint_in_evaluation,
            'ruleset_version': 'RULESET-1', 'prompt_version': 'PROMPT-1',
            'execution_outcome': 'VALIDATED_OUTPUT', 'validation_status': 'VALID',
            'finding_authority': 'CANDIDATE_ONLY', 'finding_count': 0,
            'execution_mode': 'LIVE', 'provider_dispatched': True,
            'result_payload': {'context_id': str(context_id)}, 'created_at': None,
        }],
        'authorizations': [{'id': uuid4(), 'consumed_at': 'now',
                            'consumed_run_id': run_id, 'receipt': {},
                            'expires_at': None}],
        'proposals': [], 'decisions': {}, 'admissions': {},
        'research_intention': {
            'M2V2-09': {'answer_state': 'ANSWERED', 'value': ['O1']},
            'M2V2-10': {'value': 'O1'},
            'M2V2-11': {'value': 'DECIDED'},
        },
        'objectives': [{'id': str(objective_id), 'priority': 'O1', 'verified': True}],
        'ledger_readable': True,
        'expected': expected,
    }


def show(label: str, verdict: dict) -> None:
    print(f'\n--- {label} ---')
    for code in stage3_completion.PREDICATES:
        p = verdict['predicates'][code]
        print(f"  {code}  {'PASS' if p['satisfied'] else 'FAIL'}  {p['reason']}")
    print(f"  complete={verdict['complete']}")
    t4 = verdict['predicates']['T3-04']['evidence']
    print(f"  T3-04 stored={str(t4.get('source_fingerprint'))[:12]}… "
          f"current={str(t4.get('current_source_fingerprint'))[:12]}…")


def experiment_1() -> None:
    print('=' * 74)
    print('EXPERIMENT 1 - pure decide(): identical records, different expected')
    print('=' * 74)
    show('A. expected = matching fingerprint (all controls hold)',
         stage3_completion.decide(records(GOOD, {'source_fingerprint': GOOD})))
    show('B. expected = non-matching fingerprint (same records, nothing else changed)',
         stage3_completion.decide(records(GOOD, {'source_fingerprint': OTHER})))
    show('C. expected = {} (DD-122 as it was wired before the fix)',
         stage3_completion.decide(records(GOOD, {})))


def experiment_2() -> None:
    import psycopg2

    print('\n' + '=' * 74)
    print('EXPERIMENT 2 - live, read-only evaluation of ce6a2e15 / 1ec3e873')
    print('=' * 74)
    from psycopg2.extras import register_uuid

    register_uuid()
    conn = psycopg2.connect(host='127.0.0.1', port=5544, user='postgres',
                            password='p1_pg18_dev_only_5544',
                            dbname='project1_pg18_migrated_tests')
    conn.set_session(readonly=True)
    cur = conn.cursor()
    cur.execute('select revision, confirmed_revision from public.m2_assessments where id=%s',
                (str(M2),))
    revision, confirmed = cur.fetchone()
    print(f'  m2 revision={revision} confirmed_revision={confirmed}')
    cur.execute('select count(*) from project1_ai.bdj_results where assessment_id=%s',
                (str(M2),))
    print(f'  project1_ai.bdj_results rows for this assessment: {cur.fetchone()[0]}')
    verdict = stage3_completion.evaluate(
        cur, marketplace_assessment_id=MARKET, m2_assessment_id=M2, actor_id=ACTOR,
        assessment={'assessment_id': MARKET, 'user_id': ACTOR}, link=None,
        expected={})
    conn.rollback()
    show('live verdict with expected={}', verdict)
    conn.close()


def experiment_3() -> None:
    import psycopg2
    from sitewise.project1.projection import M2SourceProjection
    from sitewise.repositories.m2_repository import SqlModelM2Repository
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    print('\n' + '=' * 74)
    print('EXPERIMENT 3 - projection content sensitivity / recomputability')
    print('=' * 74)
    engine = create_engine(
        'postgresql+psycopg2://postgres:p1_pg18_dev_only_5544@127.0.0.1:5544/'
        'project1_pg18_migrated_tests')
    with Session(engine) as session:
        packet = M2SourceProjection(SqlModelM2Repository(session)).read(
            M2, ACTOR, 24, read_only=True)
        session.rollback()
    content = {k: v for k, v in packet.items() if k != 'source_fingerprint'}
    original = digest(content)
    print(f'  declarations={len(content.get("declarations", []))}')
    print(f'  recorded fingerprint : {content and packet.get("source_fingerprint")}')
    print(f'  recomputed           : {original}')
    print(f'  matches              : {packet.get("source_fingerprint") == original}')

    tampered = json.loads(json.dumps(content))
    if tampered['declarations']:
        first = tampered['declarations'][0]
        first['value'] = ['TAMPERED']
        print(f'  after changing one declaration value, digest = {digest(tampered)}')
        print('  -> the digest moves with content, and any writer of content can '
              'recompute it (unkeyed sha256, no secret).')


def experiment_4() -> None:
    """The progress path omits ruleset/prompt, so supersession is not checked."""
    print('\n' + '=' * 74)
    print('EXPERIMENT 4 - does the progress path check ruleset supersession?')
    print('=' * 74)
    progress = records(GOOD, {'source_fingerprint': GOOD})
    progress['evaluations'][0]['ruleset_version'] = 'SUPERSEDED-0'
    progress['evaluations'][0]['prompt_version'] = 'SUPERSEDED-0'
    show('D. expected carries ONLY source_fingerprint (what _attach_stage3 passes)',
         stage3_completion.decide(progress))

    explicit = records(GOOD, {'source_fingerprint': GOOD,
                              'ruleset_version': 'ADOPTED-1',
                              'prompt_version': 'ADOPTED-1'})
    explicit['evaluations'][0]['ruleset_version'] = 'SUPERSEDED-0'
    explicit['evaluations'][0]['prompt_version'] = 'SUPERSEDED-0'
    show('E. same evaluation, expected also carries the adopted versions',
         stage3_completion.decide(explicit))


if __name__ == '__main__':
    experiment_1()
    try:
        experiment_2()
    except Exception as exc:  # noqa: BLE001
        print(f'  EXPERIMENT 2 could not run: {exc}')
    try:
        experiment_3()
    except Exception as exc:  # noqa: BLE001
        print(f'  EXPERIMENT 3 could not run: {exc}')
    experiment_4()
