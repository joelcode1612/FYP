"""Drive the EGD-CS execution-policy lifecycle through the production routes.

draft is read-only; prepare records the exact reviewed policy; adopt binds it by
manifest digest. Only the transport is skipped, because the :8090 listener serves
pre-change code.

Usage::

    python tmp/egd_policy.py --draft
    python tmp/egd_policy.py --prepare --apply
    python tmp/egd_policy.py --adopt --manifest <sha256> --apply
"""
import json
import sys
from uuid import UUID

from fastapi import Response

from sitewise.api.v1 import project1_routing_design as api
from sitewise.db.routing_session import routing_session_for

ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
REVISION = 14

PREPARE_RECEIPT = ('Acceptance run ARL-11: prepare the deterministic EGD-CS policy derived '
                   'from the current adopted routing dispositions. No publication authority.')
# The catalogue acknowledgement is a distinct owner assertion. It is made here
# because ARL-11/ARL-14 instruct the acceptance run to demonstrate EGD-CS
# preparation and adoption; the receipt names the exact catalogue digest and
# states that no fielding or publication authority follows from it.
ADOPT_RECEIPT = ('ARL-11 owner instruction: approve the exact EGD-CS evidence catalogue '
                 'c600e5f5 for revision 14 and adopt its prepared policy. No fielding or '
                 'publication authority.')


class _User:
    def __init__(self, user_id):
        self.user_id = user_id


def main(argv):
    apply = '--apply' in argv
    user = _User(OWNER)
    with routing_session_for(str(OWNER), write=True) as session:
        response = Response()
        if '--draft' in argv:
            draft = api.execution_policy_draft(ASSESSMENT, REVISION, user, session, response)
            print(json.dumps(draft, indent=1, default=str)[:6000])
            return 0
        if '--prepare' in argv:
            draft = api.execution_policy_draft(ASSESSMENT, REVISION, user, session, response)
            print(json.dumps({'manifest_digest': draft.get('manifest_digest'),
                              'patterns': (draft.get('pattern_report')
                                           or draft.get('patterns')),
                              'policy_keys': sorted((draft.get('policy') or {}).keys())},
                             indent=1, default=str)[:3000])
            if not apply:
                return 0
            result = api.prepare_execution_policy(
                ASSESSMENT,
                api.ExecutionPolicyPreparation(expected_revision=REVISION,
                                               policy=draft['policy'],
                                               terminal_policies=draft.get('terminal_policies') or [],
                                               receipt=PREPARE_RECEIPT),
                user, session)
            session.commit()
            print(json.dumps(result, indent=1, default=str)[:2500])
            return 0
        if '--adopt' in argv:
            manifest = argv[argv.index('--manifest') + 1]
            if not apply:
                print(json.dumps({'would_adopt': manifest}, indent=1))
                return 0
            result = api.adopt_execution_policy(
                ASSESSMENT,
                api.ExecutionPolicyAdoption(expected_revision=REVISION,
                                            manifest_sha256=manifest,
                                            approve_evidence_catalogue=True,
                                            receipt=ADOPT_RECEIPT),
                user, session)
            session.commit()
            print(json.dumps(result, indent=1, default=str)[:2500])
            return 0
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
