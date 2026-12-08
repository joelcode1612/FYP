"""Final QG recovery round: six remaining questions, one dispatch at a time."""
from __future__ import annotations

from uuid import UUID, uuid4

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.provider import MODEL
from sitewise.services import legacy_qg_generation, qg_v7_execution
from sitewise.services.qg_generation_status import read

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CID = UUID('91f88988-8d44-44e1-9ad6-13c693164d92')
CTX = UUID('d27b01cf-f96d-5e30-9dd5-5f6c382bc167')
COUNTS = {'O01': 2, 'O03': 1, 'O05': 1, 'O06': 2}
OBJS = list(COUNTS)
PURPOSES = {o: (['VALIDATION'] * COUNTS[o] if o in ('O01', 'O05')
                else ['EXPLORATION'] * COUNTS[o]) for o in OBJS}
QUANTITY = sum(COUNTS.values())
TOKENS = 8000
REVISION = 20


def main() -> int:
    engine = get_m2_engine()
    legacy_qg_generation.MAX_CONCURRENCY = 1

    status = read(engine, actor_id=OWNER, assessment_id=AID,
                  confirmation_id=CID, context_id=CTX)
    unknown = sorted(a['authorization_id'] for a in status['attempts']
                     if a.get('reason') in ('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
                                            'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN',
                                            'PROVIDER_TIMEOUT'))
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'owner_user_id': str(OWNER), 'assessment_id': str(AID),
           'confirmation_id': str(CID), 'context_id': str(CTX),
           'revision': REVISION, 'authorization_ids': unknown,
           'cumulative_dispatch_ceiling': 45}
    print('unknown', len(unknown), 'requesting', QUANTITY, flush=True)

    preview = qg_v7_execution.prepare(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=OBJS,
        quantity=QUANTITY, question_counts=COUNTS, request_purposes=PURPOSES,
        output_token_limit=TOKENS, recovery_acknowledgement=ack)
    print('manifest', preview['manifest_sha256'], flush=True)

    granted = qg_v7_execution.grant(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=OBJS,
        quantity=QUANTITY, model=MODEL, manifest_sha256=preview['manifest_sha256'],
        granted=True, request_id=uuid4(), question_counts=COUNTS,
        request_purposes=PURPOSES, output_token_limit=TOKENS,
        recovery_acknowledgement=ack)
    consent_ids = granted.get('consent_ids') or []

    result = legacy_qg_generation.generate(
        engine, actor_id=OWNER, assessment_id=AID, confirmation_id=CID,
        context_id=CTX, objective_ids=OBJS, quantity=QUANTITY, model=MODEL,
        consent_id=consent_ids[0] if consent_ids else None,
        question_counts=COUNTS, request_purposes=PURPOSES,
        output_token_limit=TOKENS, recovery_rounds=2)
    print('GENERATED', result.get('generated_count'), 'shortfall',
          result.get('shortfall'), flush=True)
    for q in result.get('questions') or []:
        print(' -', q.get('objective_id'), '|', (q.get('stem') or '')[:80], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
