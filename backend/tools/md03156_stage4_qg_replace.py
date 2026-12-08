"""Dispatch the two owner-approved replacements for confirmation 7287b560.

O02 -> VALIDATION: a direct preference among the confirmed product categories,
       because the retained set-conditioned item measures add-on choice only.
O06 -> EXPLORATION: the segment-identification support item the pipeline derives
       from the objective's own "compatible segment classifier" need, replacing
       the comparative-interest item that measured competitive positioning.
"""
from __future__ import annotations

from uuid import UUID, uuid4

from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.provider import MODEL
from sitewise.services import legacy_qg_generation, qg_v7_execution

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CID = UUID('7287b560-82fa-4183-85e2-1a2f186c3cca')
CTX = UUID('5c3cefaf-0f14-5f98-9489-51fd5b2fbcf6')
TOKENS = 8000

COUNTS = {'O02': 1, 'O06': 1}
PURPOSES = {'O02': ['VALIDATION'], 'O06': ['EXPLORATION']}


def _plan_from_argv():
    """Allow a single-objective retry without editing the module.

    ``--only O06`` re-dispatches just that objective; the intent and purpose are
    unchanged, so a retry asks for exactly the construct the first call missed.
    """
    import sys
    argv = sys.argv[1:]
    if '--only' in argv:
        wanted = argv[argv.index('--only') + 1]
        return ({wanted: COUNTS[wanted]}, {wanted: PURPOSES[wanted]})
    return COUNTS, PURPOSES



def main() -> int:
    engine = get_m2_engine()
    # The earlier campaign lost eleven dispatches to provider timeouts at the
    # default concurrency; one at a time keeps every call inside its budget.
    legacy_qg_generation.MAX_CONCURRENCY = 1
    counts, purposes = _plan_from_argv()
    objs = list(counts)
    quantity = sum(counts.values())

    preview = qg_v7_execution.prepare(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=objs,
        quantity=quantity, question_counts=counts, request_purposes=purposes,
        output_token_limit=TOKENS)
    if not preview.get('ready_for_consent'):
        print('NOT READY FOR CONSENT:', preview.get('manifest', {}).get('held'))
        return 1

    granted = qg_v7_execution.grant(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=objs,
        quantity=quantity, model=MODEL,
        manifest_sha256=preview['manifest_sha256'], granted=True,
        request_id=uuid4(), question_counts=counts,
        request_purposes=purposes, output_token_limit=TOKENS)
    consent_ids = granted.get('consent_ids') or []
    print('consent:', consent_ids, flush=True)
    # ``grant`` returns descriptor rows, not bare ids. ``generate`` only consults
    # an explicit consent when round 0 holds a single request, which is exactly
    # the single-objective retry, so the id must be unwrapped here.
    first = consent_ids[0] if consent_ids else None
    explicit = first.get('consent_id') if isinstance(first, dict) else first

    result = legacy_qg_generation.generate(
        engine, actor_id=OWNER, assessment_id=AID, confirmation_id=CID,
        context_id=CTX, objective_ids=objs, quantity=quantity, model=MODEL,
        consent_id=explicit,
        question_counts=counts, request_purposes=purposes,
        output_token_limit=TOKENS, recovery_rounds=2)
    print('GENERATED', result.get('generated_count'), 'shortfall',
          result.get('shortfall'), flush=True)
    for q in result.get('questions') or []:
        print(' -', q.get('objective_id'), '|', (q.get('stem') or '')[:100], flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
