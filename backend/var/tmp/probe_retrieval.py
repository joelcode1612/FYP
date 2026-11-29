import json, sys
exec(open('var/tmp/api.py').read().split("if __name__")[0])

def brief(v, n=220):
    s = json.dumps(v) if not isinstance(v, str) else v
    return s[:n]

def probe(label, mk, m2):
    print('=' * 78)
    print(f'{label}  marketplace={mk[:8]}  m2={m2[:8]}')
    steps = [
        ('confirmed-revision', f'/api/v1/m2/assessments/{m2}/confirmation-current'),
        ('bdj-current',        f'/api/v1/m2/assessments/{m2}/bdj/current'),
        ('qg-candidates',      f'/api/v1/m2/assessments/{m2}/qg-candidates'),
        ('qg-eligibility',     f'/api/v1/m2/assessments/{m2}/qg-eligibility'),
        ('m2-questionnaire',   f'/api/v1/m2/assessments/{m2}/questionnaire-preview'),
        ('report',             f'/api/v1/assessments/{mk}/report'),
        ('question-charts',    f'/api/v1/assessments/{mk}/question-charts'),
        ('report-composition', f'/api/v1/assessments/{mk}/report-composition'),
        ('explanation',        f'/api/v1/assessments/{mk}/explanation'),
        ('workflow-readiness', f'/api/v1/assessments/{mk}/workflow-readiness'),
    ]
    for name, path in steps:
        s, b = get(path)
        print(f'  {name:20} {s}  {brief(b)}')

for label, mk, m2 in [
    ('MD-03209 (has 18 EE-01 snapshots, 1 candidate@rev24)', '7807c154-c945-442e-8c18-b59af65e0be4', 'df15adf3-be2c-4751-86aa-78fda663cf93'),
    ('MD-03578 (5 candidates@rev24/35, rev37)', 'ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137', '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'),
]:
    probe(label, mk, m2)
