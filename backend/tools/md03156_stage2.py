"""Stage 2 driver for the MD-03156 assessment (owner-approved scenario).

Uses the existing application services in-process: the marketplace link
service, M2Service answer persistence, and the resolved item projection.
No SQL inserts of answers; no schema change.
"""
from __future__ import annotations

import json
import sys
from uuid import UUID

from sitewise.db.m2_session import get_m2_engine, m2_session_for
from sitewise.db.session import engine as marketplace_engine
from sitewise.repositories.m2_repository import SqlModelM2Repository
from sitewise.services.assessment_link_service import AssessmentLinkService
from sitewise.services.m2_service import M2Service

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
OWNER_EMAIL = 'jedthj-wm23@student.tarc.edu.my'
MARKETPLACE = UUID('c019c67f-1bb9-4df1-8abe-09caa1b38912')

FIXED = {
    'F1': 'First F&B business',
    'F2': 'Café',
    'F3': 'Nearby residents',
    'F4': 'RM20\u201329.99',
    'F5': ['Competitor analysis'],
}
ADAPTIVE = {
    'A1': 'Flexible, but not assessed',
    'A2': 'Customer demand',
    'A3': 'Distinct products',
    'A4': 'Personal expectation only',
    'A5': 'Private vehicle',
    'A6': 'Not validated',
    'D1': 'No research yet',
}
DETAILS = {
    'products': ['Coffee and tea', 'Bread and pastries', 'Cakes and desserts', 'Snacks'],
    'services': ['Dine-in', 'Takeaway', 'Delivery'],
    'features': ['Comfortable seating', 'Quick collection', 'Advance ordering'],
    'occasion': 'Social visit',
    'exact': 'NO',
}
BUDGET = '8000'


def main() -> int:
    link = AssessmentLinkService(marketplace_engine=marketplace_engine,
                                 m2_engine=get_m2_engine())
    resolved = link.resolve(marketplace_assessment_id=MARKETPLACE, user_id=OWNER,
                            verified_email=OWNER_EMAIL, create_if_missing=True)
    print(json.dumps(resolved.as_dict(), indent=2, default=str))

    aid = UUID(str(resolved.m2_assessment_id))
    with m2_session_for(OWNER) as session:
        svc = M2Service(repository=SqlModelM2Repository(session))

        def save(key, value):
            state = svc.read_assessment(aid, OWNER)
            rev = state['assessment']['revision']
            out = svc.update_answer(aid, OWNER, expected_revision=rev, item_key=key,
                                    state='ANSWERED', value=value,
                                    marketplace_assessment_id=MARKETPLACE)
            print(f'saved {key} -> {json.dumps({k: v for k, v in out.items() if k != "items"}, default=str)[:300]}')
            return out

        for key, value in FIXED.items():
            save(key, value)

        state = svc.read_assessment(aid, OWNER)
        applicable = [i['item_key'] for i in state['items']
                      if i.get('applicable') and i['item_key'] in ADAPTIVE]
        print('applicable adaptive:', applicable)
        for key in applicable:
            save(key, ADAPTIVE[key])

        # The composite feature list is projected against the *stored* service
        # selection, so the first save can only carry features that do not
        # depend on dine-in. The second revision adds the seating feature once
        # the service selection is persisted.
        details_v1 = {**DETAILS, 'features': ['Quick collection', 'Advance ordering']}
        save('V3_DETAILS', details_v1)
        save('V3_DETAILS', DETAILS)
        save('V3_SETUP', {'budget': BUDGET})

        final = svc.read_assessment(aid, OWNER)
        print(json.dumps({
            'assessment_id': str(aid),
            'revision': final['assessment']['revision'],
            'selected_adaptive': final.get('derived_selections'),
            'answers': {k: v.get('value_json') for k, v in final['answers'].items()},
        }, indent=2, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
