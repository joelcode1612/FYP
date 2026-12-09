"""Drive the existing full-pool AR path for the confirmed ten-question pool.

Nothing here is a new execution route: prepare / execution_preview / grant_execution
/ execute are the production functions behind /confirmed-pool-input,
/confirmed-pool-execution and the consent endpoints. The script only calls them in
process, because the :8090 listener is serving pre-change code.

Usage::

    python tmp/ar_pool_run.py --prepare
    python tmp/ar_pool_run.py --preview
    python tmp/ar_pool_run.py --execute --request-id <id>
"""
import json
import sys

from sitewise.db.session import engine
from sitewise.services import routing_pool_integration as integration

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
REVISION = 14


def brief(result):
    prompt = result.get('prompt') or {}
    context = prompt.get('context') or {}
    return {
        'revision': result.get('revision'),
        'confirmed_question_count': result.get('confirmed_question_count'),
        'adaptive_application': result.get('adaptive_application'),
        'blockers': result.get('blockers'),
        'pool_binding': result.get('pool_binding'),
        'adaptive_execution_state': result.get('adaptive_execution_state'),
        'reuse_existing_results': result.get('reuse_existing_results'),
        'outdated_result_count': result.get('outdated_result_count'),
        'prompt_version': prompt.get('prompt_version'),
        'prompt_sha256': prompt.get('prompt_sha256'),
        'adaptive_context_digest': result.get('adaptive_context_digest'),
        'derived_fact_count': len(context.get('derived_facts') or []),
        'derived_facts': [f.get('derived_fact_id') for f in (context.get('derived_facts') or [])],
        'no_conditional_relationships': context.get('no_conditional_relationships'),
        'applicability_prerequisite_definitions':
            [d.get('derived_fact_id') or d.get('prerequisite_id')
             for d in (context.get('artifacts', {}).get('applicability_prerequisite_definitions') or [])],
    }


def main(argv):
    if '--prepare' in argv:
        result = integration.prepare(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                     expected_revision=REVISION)
        print(json.dumps(brief(result), indent=1, default=str)[:4000])
    if '--preview' in argv:
        preview = integration.execution_preview(engine, actor_id=OWNER,
                                                assessment_id=ASSESSMENT,
                                                expected_revision=REVISION)
        m = preview['manifest']
        print(json.dumps({'blockers': preview['blockers'],
                          'ready_for_consent': preview['ready_for_consent'],
                          'serialized_request_bytes': preview['serialized_request_bytes'],
                          'manifest_sha256': preview['manifest_sha256'],
                          'question_count': m['question_count'],
                          'maximum_output_tokens': m['maximum_output_tokens'],
                          'timeout_seconds': m['timeout_seconds'],
                          'pool_binding_digest': m['pool_binding_digest'],
                          'prompt_version': m['prompt_version'],
                          'context_digest': m['context_digest'],
                          'packet_sha256': m['packet_sha256']}, indent=1, default=str)[:3000])
    if '--execute' in argv:
        request_id = argv[argv.index('--request-id') + 1]
        preview = integration.execution_preview(engine, actor_id=OWNER,
                                                assessment_id=ASSESSMENT,
                                                expected_revision=REVISION)
        if not preview['ready_for_consent']:
            print(json.dumps({'refused': 'NOT_READY', 'blockers': preview['blockers']}, indent=1))
            return 2
        granted = integration.grant_execution(
            engine, actor_id=OWNER, assessment_id=ASSESSMENT, expected_revision=REVISION,
            manifest_sha256=preview['manifest_sha256'], granted=True, request_id=request_id)
        print(json.dumps({'grant': granted}, indent=1, default=str))
        authorization_id = granted['authorization_id']
        try:
            result = integration.execute(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                         authorization_id=authorization_id)
        except Exception as exc:
            print(json.dumps({'execute_refused': str(exc),
                              'detail': getattr(exc, 'detail', None),
                              'authorization_id': authorization_id},
                             indent=1, default=str)[:4000])
            return 3
        print(json.dumps({'execute': {k: result.get(k) for k in
                                      ('authorization_id', 'candidate_count', 'status',
                                       'pool_binding_digest', 'usage', 'finish_reason')}},
                         indent=1, default=str)[:4000])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
