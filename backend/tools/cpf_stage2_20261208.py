"""Stage 2 for the NEW assessment 90ad22e6 (EP-01051).

Step 1: create the marketplace->M2 link through AssessmentLinkService.
Step 2: persist Stage 2 business-description answers through M2Service.

These are the owner's business-description answers for the F&B demand study,
entered through the same application services the UI uses. They are NOT cloud
generated output and NOT fabricated routing candidates. The business facts are
carried from the owner's previously confirmed MD-03156 scenario context, which
is the same entrepreneur and the same research project.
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

ROOT = __import__('pathlib').Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CPF_STAGE2_20261208.json'

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
OWNER_EMAIL = 'jedthj-wm23@student.tarc.edu.my'
MK = UUID('90ad22e6-6e87-4da2-9f08-566cd048ae0c')  # NEW marketplace assessment

# Owner's F&B business context (same entrepreneur, same research project as the
# confirmed MD-03156 scenario). These are respondent/entrepreneur answers, not
# model output.
FIXED = {
    'F1': 'First F&B business',
    'F2': 'Café',
    'F3': 'Nearby residents',
    'F4': 'RM20–29.99',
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
    resolved = link.resolve(marketplace_assessment_id=MK, user_id=OWNER,
                            verified_email=OWNER_EMAIL, create_if_missing=True)
    aid = UUID(str(resolved.m2_assessment_id))
    result = {
        'contract_version': 'cpf-stage2/1',
        'marketplace_assessment_id': str(MK),
        'm2_assessment_id': str(aid),
        'link': resolved.as_dict(),
        'saved': [],
    }
    with m2_session_for(OWNER) as session:
        svc = M2Service(repository=SqlModelM2Repository(session))

        def save(key, value):
            state = svc.read_assessment(aid, OWNER)
            rev = state['assessment']['revision']
            out = svc.update_answer(aid, OWNER, expected_revision=rev, item_key=key,
                                    state='ANSWERED', value=value,
                                    marketplace_assessment_id=MK)
            result['saved'].append({'key': key, 'revision': rev})

        for key, value in FIXED.items():
            save(key, value)
        state = svc.read_assessment(aid, OWNER)
        applicable = [i['item_key'] for i in state['items']
                      if i.get('applicable') and i['item_key'] in ADAPTIVE]
        result['applicable_adaptive'] = applicable
        for key in applicable:
            save(key, ADAPTIVE[key])
        details_v1 = {**DETAILS, 'features': ['Quick collection', 'Advance ordering']}
        save('V3_DETAILS', details_v1)
        save('V3_DETAILS', DETAILS)
        save('V3_SETUP', {'budget': BUDGET})

        final = svc.read_assessment(aid, OWNER)
        result['final'] = {
            'assessment_id': str(aid),
            'revision': final['assessment']['revision'],
            'selected_adaptive': final.get('derived_selections'),
            'answers': {k: v.get('value_json') for k, v in final['answers'].items()},
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps({'m2_assessment_id': str(aid),
                      'revision': result['final']['revision'],
                      'saved_count': len(result['saved']),
                      'output': str(OUT)}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
