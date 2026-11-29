"""Exercise the section-04 register loader against the served M2 store."""
import os

for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    os.environ.setdefault(k.strip(), v.strip())

from sqlalchemy.orm import Session  # noqa: E402

from sitewise.db.m2_session import get_m2_engine  # noqa: E402
from sitewise.services.report_decision_register import load_decision_register  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
TARGETS = [('df15adf3-be2c-4751-86aa-78fda663cf93', 'MD-03209'),
           ('1ec3e873-265d-4c45-a4ed-1a121bfd66c5', 'MD-03578'),
           ('0f958d15-c629-4df4-90b1-ba444e042612', 'EP-02638'),
           (None, 'NO LINK')]

for aid, label in TARGETS:
    with Session(get_m2_engine()) as s:
        reg = load_decision_register(s, actor_id=ACTOR, m2_assessment_id=aid)
    print(f'== {label}')
    print('   state:', reg['state'], '| rev', reg['assessment_revision'],
          '| conf', str(reg['confirmation_id'])[:8])
    print('   counts:', reg['counts'], '| superseded:', reg['superseded'])
    for p in reg['proposals']:
        print('    proposal', p['proposal_id'][:8], p['review_state'],
              '|', (p['research_objective'] or '')[:60].replace('\n', ' '))
    for a in reg['admissions']:
        print('    admission', a['admission_id'][:8], a['objective_id'],
              a['decision'], a['policy_disposition'])
    for q in reg['questions']:
        print('    question', q['candidate_id'][:8], q['candidate_state'],
              q['review_decision'], 'rev', q['assessment_revision'])
    print('   detail:', (reg['detail'] or '')[:150])
