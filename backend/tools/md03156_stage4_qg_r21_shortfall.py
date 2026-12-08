"""Dispatch only the remaining shortfall for confirmation 7287b560."""
from __future__ import annotations

from uuid import UUID, uuid4

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.provider import MODEL
from sitewise.services import legacy_qg_generation, qg_v7_execution
from sitewise.services.qg_generation_status import read

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CID = UUID('7287b560-82fa-4183-85e2-1a2f186c3cca')
CTX = UUID('5c3cefaf-0f14-5f98-9489-51fd5b2fbcf6')
REVISION = 21
TOKENS = 8000


def main() -> int:
    engine = get_m2_engine()
    legacy_qg_generation.MAX_CONCURRENCY = 1
    status = read(engine, actor_id=OWNER, assessment_id=AID,
                  confirmation_id=CID, context_id=CTX)
    counts = {b['objective_id']: b['shortfall']
              for b in status['yield']['by_objective'] if b['shortfall'] > 0}
    if not counts:
        print('nothing to dispatch; persisted', status['yield']['persisted'])
        return 0
    objs = list(counts)
    quantity = sum(counts.values())
    purposes = {o: ['VALIDATION'] * counts[o] for o in objs}
    unknown = sorted(a['authorization_id'] for a in status['attempts']
                     if a.get('reason') in ('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
                                            'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN',
                                            'PROVIDER_TIMEOUT'))
    recovery = {}
    if unknown:
        recovery['recovery_acknowledgement'] = {
            'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
            'owner_user_id': str(OWNER), 'assessment_id': str(AID),
            'confirmation_id': str(CID), 'context_id': str(CTX),
            'revision': REVISION, 'authorization_ids': unknown,
            'cumulative_dispatch_ceiling': 45}
    print('shortfall', counts, 'unknown', len(unknown), flush=True)

    preview = qg_v7_execution.prepare(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=objs,
        quantity=quantity, question_counts=counts, request_purposes=purposes,
        output_token_limit=TOKENS, **recovery)
    granted = qg_v7_execution.grant(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=objs,
        quantity=quantity, model=MODEL, manifest_sha256=preview['manifest_sha256'],
        granted=True, request_id=uuid4(), question_counts=counts,
        request_purposes=purposes, output_token_limit=TOKENS, **recovery)
    consent_ids = granted.get('consent_ids') or []
    result = legacy_qg_generation.generate(
        engine, actor_id=OWNER, assessment_id=AID, confirmation_id=CID,
        context_id=CTX, objective_ids=objs, quantity=quantity, model=MODEL,
        consent_id=consent_ids[0] if consent_ids else None,
        question_counts=counts, request_purposes=purposes,
        output_token_limit=TOKENS, recovery_rounds=2)
    print('GENERATED', result.get('generated_count'), 'shortfall',
          result.get('shortfall'), flush=True)
    for q in result.get('questions') or []:
        print(' -', q.get('objective_id'), '|', (q.get('stem') or '')[:80], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
