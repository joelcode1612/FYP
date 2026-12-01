import json, sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, 'src'); sys.path.insert(0, 'tools')
from serve_profile import load_environment
load_environment(Path('var/e2e/pg18/app_pg18.env'))
from sqlalchemy import text
from sitewise.cq_successor.preview_catalogue import build_slot_values
from sitewise.db.m2_session import m2_session_for

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
with m2_session_for(ACTOR) as s:
    rows = s.execute(text("""
        SELECT a.id, a.revision, a.confirmed_revision,
               (SELECT ar.answer_state FROM public.m2_answer_revisions ar
                  JOIN public.m2_item_versions iv ON iv.id = ar.item_version_id
                 WHERE ar.assessment_id = a.id AND iv.item_key = 'M2V2-01'
                 ORDER BY ar.assessment_revision DESC LIMIT 1) AS area_state,
               (SELECT ar.value_json FROM public.m2_answer_revisions ar
                  JOIN public.m2_item_versions iv ON iv.id = ar.item_version_id
                 WHERE ar.assessment_id = a.id AND iv.item_key = 'M2V2-01'
                 ORDER BY ar.assessment_revision DESC LIMIT 1) AS area_value
          FROM public.m2_assessments a ORDER BY a.revision DESC LIMIT 25
    """)).mappings().all()
    print(f'{"m2":<38}{"rev":>4}{"conf":>5}  {"M2V2-01":<10}{"named_area"}')
    for r in rows:
        v = build_slot_values(study_area=r['area_value'], concept_version=None, priced_offer=None)
        area = v.get('named_area', '<UNRESOLVED>')
        print(f'{str(r["id"]):<38}{r["revision"]:>4}{str(r["confirmed_revision"]):>5}  '
              f'{str(r["area_state"]):<10}{area}')
