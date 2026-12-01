"""CP-SQ-07 controlled A/B: adopted V8 vs a specificity clause, one model.

4 calls: 2 fixed scenarios x 2 prompt versions. Same provider, same model, same
source packet, same generation parameters. Isolated: reads the production packet
read-only, writes no assessment, proposal, decision or ledger row. Only the
budget ledger is incremented, so the spend is accounted for.

Run:  python var/tmp/_cp_sq_07_ab.py
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text  # noqa: E402

from sitewise.core.config import settings, provider_timeout_seconds, tokenharbor_available  # noqa: E402
from sitewise.db.m2_session import m2_session_for  # noqa: E402
from sitewise.project1 import budget  # noqa: E402
from sitewise.project1.m2v2_projection import M2V2_VERSION  # noqa: E402
from sitewise.project1.objective_proposal import (  # noqa: E402
    ObjectiveProposal,
    validate_objective_proposal,
)
from sitewise.project1.projection import M2SourceProjection  # noqa: E402
from sitewise.project1.prompts import PROMPTS, Prompt  # noqa: E402
from sitewise.project1.provider import ModelRunner, TokenHarbor  # noqa: E402
from sitewise.repositories.m2_repository import SqlModelM2Repository  # noqa: E402

OWNER = uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')

# S1: area UNDECIDED, price not decided, price-acceptability declared as the
#     entrepreneur's stated priority -> the observed degenerate case.
# S2: priced offer + hypothesis + declared O3 -> the observed good case.
#: Each scenario carries its own owner: RLS is actor-bound, and S1's fixture
#: belongs to a different owner from the application account.
SCENARIOS = {
    'S1-thin': (uuid.UUID('c4729100-d610-4779-89a1-fca3edbe15b3'),
                uuid.UUID('fb33e0e7-00d0-4744-b871-474e4d3d8750')),
    'S2-rich': (uuid.UUID('df15adf3-be2c-4751-86aa-78fda663cf93'),
                uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')),
}

#: The evaluation-only clause. It changes nothing structural: same contract, same
#: schema, same examples, same one-objective ceiling. It adds four constraints the
#: diagnosis identified as missing, and nothing else.
SPECIFICITY_CLAUSE = (
    ' Three constraints on research_objective. First, name the business decision and the '
    'alternatives or values at stake, not the declaration that raised it: never write an '
    'item key such as M2V2-01, and never write a sentence whose content is that a '
    'declaration is undecided. "To investigate what the confirmed M2V2-01 declaration '
    'leaves unresolved" is forbidden because it names the source instead of the question. '
    'Second, when more than one confirmed declaration establishes a gap, do not take the '
    'first one in document order: prefer the declaration the entrepreneur named in '
    'M2V2-10 as their primary research priority, then any declaration that states a '
    'concrete priced offer, product, customer definition or hypothesis, because those '
    'carry the alternatives the objective must compare. Third, the objective must be '
    'answerable by evidence a customer can supply, and must not restate a permanent '
    'objective (O1 stated interest, O2 product preference, O3 price acceptability, O4 '
    'service-mode preference, O5 experience-feature preference, O6 segment interest).')

V8 = PROMPTS['BDJ_OBJECTIVE_M2V2_V8']
V8P = Prompt('BDJ-OBJECTIVE-8-M2V2-CAND+SPEC-EVAL-1', V8.role,
             V8.instruction + SPECIFICITY_CLAUSE, V8.examples)

ARMS = {'A-v8-adopted': V8, 'B-v8-specificity': V8P}
MAX_REC = 1


def build_packet(session, aid: uuid.UUID, actor: uuid.UUID) -> dict:
    row = session.execute(
        text('select revision, instrument_id from public.m2_assessments where id = :i'),
        {'i': str(aid)}).mappings().first()
    if row is None:
        raise SystemExit(f'assessment {aid} not found')
    return M2SourceProjection(SqlModelM2Repository(session)).read(
        aid, actor, int(row['revision']), read_only=True)


def main() -> int:
    st = budget.status()
    print(f"budget before: spent={st['spent']} limit={st['authorized_limit']} "
          f"remaining={st['remaining']} | reserved=53 | available={st['remaining'] - 53}")
    if st['remaining'] - 53 < 4:
        print('REFUSED: fewer than 4 unreserved calls available.')
        return 2

    engine = create_engine(
        'postgresql+psycopg2://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/'
        'project1_pg18_migrated_tests')
    provider = TokenHarbor(
        settings.tokenharbor_api_key, enabled=tokenharbor_available(),
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=provider_timeout_seconds(),
        identity_exception=settings.tokenharbor_model_identity_exception)
    print(f'provider model: {provider.model} | endpoint: {provider.endpoint}')
    schema = ModelRunner.output_schema(ObjectiveProposal, MAX_REC)

    results = []
    for sname, (aid, actor) in SCENARIOS.items():
        with m2_session_for(actor) as session:
            packet = build_packet(session, aid, actor)
        print(f'\n{sname}: packet built, declarations={len(packet.get("declarations") or [])}')
        for aname, prompt in ARMS.items():
            messages = prompt.messages(packet, schema)
            spent = budget.reserve(scenario=f'CP-SQ-07:{sname}:{aname}')
            t0 = time.monotonic()
            outcome, error, proposal = 'DISPATCHED', None, None
            try:
                proposal = provider.complete(messages, ObjectiveProposal, schema=schema)
            except Exception as exc:  # noqa: BLE001
                outcome, error = 'FAILED', f'{type(exc).__name__}: {str(exc)[:180]}'
            latency = round(time.monotonic() - t0, 2)
            ex = provider.last_execution or {}
            rec = {
                'scenario': sname, 'arm': aname, 'prompt_version': prompt.version,
                'prompt_sha256': prompt.fingerprint, 'assessment_id': str(aid),
                'budget_slot': spent, 'outcome': outcome, 'error': error,
                'latency_s': latency, 'usage': ex.get('usage'),
                'provider_reported_cost': ex.get('provider_reported_cost'),
                'cost_currency': ex.get('cost_currency'),
                'model_returned': ex.get('model_returned'),
                'identity_verified': ex.get('identity_verified'),
                'max_tokens': ex.get('max_tokens'),
                'validation': None, 'objective': None, 'reason': None,
            }
            if isinstance(proposal, dict):
                try:
                    proposal = ObjectiveProposal.model_validate(proposal)
                except Exception as exc:  # noqa: BLE001
                    outcome, error, proposal = 'UNPARSEABLE', f'{type(exc).__name__}: {str(exc)[:160]}', None
                    rec['outcome'], rec['error'] = outcome, error
            if proposal is not None:
                rec['objective'] = proposal.recommendations[0].research_objective \
                    if proposal.recommendations else None
                rec['reason'] = proposal.recommendations[0].reason \
                    if proposal.recommendations else None
                rec['recommendation_count'] = len(proposal.recommendations)
                try:
                    validate_objective_proposal(
                        proposal.model_dump(), packet, max_recommendations=MAX_REC)
                    rec['validation'] = 'VALID'
                except Exception as exc:  # noqa: BLE001
                    rec['validation'] = f'INVALID: {type(exc).__name__}: {str(exc)[:160]}'
            results.append(rec)
            Path('var/tmp/_cp_sq_07_ab_results.json').write_text(
                json.dumps(results, indent=1, default=str), encoding='utf-8')
            print(f'  {aname:18} {outcome:10} {latency:5.2f}s slot={spent} '
                  f'val={rec["validation"]}')
            if rec['objective']:
                print(f'     -> {rec["objective"][:170]}')

    out = Path('var/tmp/_cp_sq_07_ab_results.json')
    out.write_text(json.dumps(results, indent=1, default=str), encoding='utf-8')
    after = budget.status()
    print(f"\nbudget after: spent={after['spent']} remaining={after['remaining']}")
    print(f'results -> {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
