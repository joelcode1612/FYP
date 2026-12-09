"""Re-derive the stored adaptive evaluation from the stored provider record.

This is a repair of a derived field, not an execution: it makes no provider call,
does not touch ``raw_response``, ``parsed_response`` or ``provider_execution``, and
refuses unless the packet rebuilt from the current confirmed pool has exactly the
digests the recorded call was made with.

The stored record was classified through a view that could not read the
dispatcher's record shape, so two validator-accepted conditional proposals were
read as an empty response. The provider output itself was correct; only the
classification derived from it was wrong.

Usage::

    python tmp/repair_ar_evaluation.py <authorization_id> [--apply]
"""
import json
import sys
from datetime import datetime, timezone

from sitewise.db.session import engine
from sitewise.db.m2_session import m2_session_for
from sitewise.project1.qg_v7_input import load_confirmed_context
from sitewise.services import routing_pool_integration as integration
from sitewise.services.adaptive_full_pool_ar import (
    build_application_full_pool_prompt, evaluate_application_full_pool_ar,
)
from sitewise.services.confirmed_question_pool import build

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'


def main(argv):
    authorization_id = argv[0]
    apply = '--apply' in argv
    binding = load_confirmed_context(engine, actor_id=OWNER, assessment_id=ASSESSMENT)
    with m2_session_for(OWNER) as session:
        pool = build(session=session, actor_id=OWNER, assessment_id=ASSESSMENT,
                     revision=binding['revision'], confirmation_id=binding['confirmation_id'])
    packet = build_application_full_pool_prompt(pool, strict_dependencies=True)
    path = integration._authorization_path(authorization_id).with_suffix('.result.json')
    result = json.loads(path.read_text(encoding='utf-8'))
    if (result.get('context_digest') != packet['canonical_context_digest']
            or result.get('prompt_sha256') != packet['prompt_sha256']):
        print(json.dumps({'refused': 'RD_POOL_RESULT_BINDING_MISMATCH'}, indent=1))
        return 2
    recomputed = evaluate_application_full_pool_ar(packet, result)
    previous = result.get('adaptive_evaluation') or {}
    changed = previous != recomputed
    print(json.dumps({'authorization_id': authorization_id,
                      'previous_category': (previous.get('evaluation') or {}).get('category'),
                      'recomputed_category': recomputed['evaluation']['category'],
                      'recovery_action': recomputed['recovery']['automatic_action'],
                      'changed': changed, 'applied': bool(apply and changed)}, indent=1))
    if not (apply and changed):
        return 0
    result['adaptive_evaluation'] = recomputed
    result['adaptive_evaluation_repair'] = {
        'repaired_at': datetime.now(timezone.utc).isoformat(),
        'source': 'STORED_PROVIDER_RECORD',
        'redispatch': False,
        'previous_category': (previous.get('evaluation') or {}).get('category'),
        'reason': ('The stored record was classified through a view that could not read the '
                   'dispatcher record shape, so validator-accepted conditional proposals were '
                   'read as an empty response. The provider output is unchanged.'),
        'packet_context_digest': packet['canonical_context_digest'],
        'prompt_sha256': packet['prompt_sha256'],
    }
    path.write_text(json.dumps(result, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'written': str(path)}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
