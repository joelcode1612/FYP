"""Owner-authorized adaptive QG dispatch through the maintained service path.

Each objective is prepared, consented and dispatched separately so the evidence
for one measurement never depends on another's outcome. Nothing here creates a
consent the owner did not authorize: ``grant`` is the same function the Stage 4
HTTP route calls, and it refuses unless the manifest digest matches exactly.

Usage::

    python tmp/adaptive_dispatch.py o05
    python tmp/adaptive_dispatch.py o03
"""
import json
import sys
from uuid import uuid4

from sitewise.db.session import engine
from sitewise.services import qg_v7_execution

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
CONFIRMATION = '587afcf9-3703-430f-a88b-c62c32058719'
CONTEXT = 'bb92a517-9621-535d-9d84-141ae6a41f8a'

SCOPES = {
    'o05': {'objective_ids': ['O05'], 'quantity': 2,
            'request_purposes': {'O05': ['VALIDATION', 'VALIDATION']}},
    'o03': {'objective_ids': ['O03'], 'quantity': 1,
            'request_purposes': {'O03': ['EXPLORATION']}},
}
TOKENS = 8000


def main(scope):
    plan = SCOPES[scope]
    preview = qg_v7_execution.prepare(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                      output_token_limit=TOKENS, **plan)
    manifest = preview['manifest']
    print(json.dumps({'stage': 'PREPARED',
                      'ready_for_consent': preview['ready_for_consent'],
                      'manifest_sha256': preview['manifest_sha256'],
                      'requests': [(r['request_number'], r['purpose'],
                                    r['measurement_intent_id'])
                                   for r in manifest['requests']],
                      'held': manifest['held'],
                      'calls': len(manifest['calls']),
                      'maximum_provider_calls': manifest['execution_limits']['maximum_provider_calls'],
                      'maximum_total_tokens': manifest['execution_limits']['maximum_total_tokens']},
                     indent=1))
    if not preview['ready_for_consent'] or manifest['held']:
        return 2
    granted = qg_v7_execution.grant(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                    manifest_sha256=preview['manifest_sha256'],
                                    granted=True, request_id=str(uuid4()),
                                    model=None, output_token_limit=TOKENS, **plan)
    print(json.dumps({'stage': 'GRANTED', 'granted': granted['granted'],
                      'slots': len(granted['consent_ids']),
                      'manifest_sha256': granted['manifest_sha256']}, indent=1))
    from sitewise.services.legacy_qg_generation import generate
    result = generate(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                      confirmation_id=CONFIRMATION, context_id=CONTEXT,
                      output_token_limit=TOKENS, **plan)
    summary = {
        'stage': 'EXECUTED',
        'campaign_id': result.get('campaign_id'),
        'persisted': [{'objective_id': q.get('objective_id'),
                       'temp_key': q.get('temp_key'),
                       'stem': (q.get('stem') or '')[:120],
                       'measurement_intent_id': q.get('measurement_intent_id'),
                       'measurement_role': q.get('measurement_role')}
                      for q in (result.get('questions') or result.get('persisted') or [])],
        'held': result.get('held'),
        'rounds': [{k: r.get(k) for k in ('round', 'label', 'provider_calls',
                                          'questions_requested', 'persisted')}
                   for r in (result.get('rounds') or [])],
        'usage': result.get('usage') or result.get('totals'),
        'shortfall': result.get('shortfall'),
    }
    print(json.dumps(summary, indent=1, default=str)[:4000])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
