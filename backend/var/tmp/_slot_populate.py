import sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, 'src'); sys.path.insert(0, 'tools')
from serve_profile import load_environment
load_environment(Path('var/e2e/pg18/app_pg18.env'))
from sitewise.cq_successor.preview_catalogue import (
    PreviewQuestionCatalogue, build_slot_values)
from sitewise.db.m2_session import m2_session_for
from sitewise.services.questionnaire_composition import load_declarations

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
cat = PreviewQuestionCatalogue.load()
for label, m2 in [('MD-02817', UUID('428df6ab-d82a-4948-b3c5-10c42086f91c')),
                  ('MD-04816', UUID('757f275e-187e-45d4-9a4a-976d68420468'))]:
    with m2_session_for(ACTOR) as s:
        from sqlalchemy import text
        rev = s.execute(text('SELECT revision FROM public.m2_assessments WHERE id=:m'),
                        {'m': str(m2)}).scalar()
        decl = load_declarations(s, assessment_id=m2, revision=int(rev))
    values = build_slot_values(study_area=decl['study_area'],
                               concept_version=decl['concept_version'],
                               priced_offer=decl['priced_offer'])
    pop = cat.populate(values)
    unresolved = []
    for q in pop.questions:
        for u in getattr(q, 'unresolved', ()):
            if u.required:
                unresolved.append((q.question.question_id, u.slot, u.reason))
    print(f'{label}: values={sorted(values)}')
    print(f'   unresolved_required={unresolved}')
