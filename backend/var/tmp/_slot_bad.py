import json, sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, 'src'); sys.path.insert(0, 'tools')
from serve_profile import load_environment
load_environment(Path('var/e2e/pg18/app_pg18.env'))
from sqlalchemy import text
from sitewise.cq_successor.preview_catalogue import build_slot_values, _GEO_KEYS
from sitewise.db.m2_session import m2_session_for
from sitewise.modules.decision_engine.domain.geo_catalogue import area_label

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
BAD = ['0f958d15-c629-4df4-90b1-ba444e042612','c3082df0-c748-424d-be3b-7ce0261b1566',
       '5aae9f54-61b1-495c-ad2c-319103c77476','3eac222f-5376-426c-866e-bae90c0825ba']
with m2_session_for(ACTOR) as s:
    for m in BAD:
        r = s.execute(text("""
            SELECT ar.value_json, ar.assessment_revision, ar.item_version_id
              FROM public.m2_answer_revisions ar
              JOIN public.m2_item_versions iv ON iv.id = ar.item_version_id
             WHERE ar.assessment_id = :m AND iv.item_key = 'M2V2-01'
             ORDER BY ar.assessment_revision DESC LIMIT 1
        """), {'m': m}).mappings().first()
        v = r['value_json']
        kind = type(v).__name__
        keys = sorted(v) if isinstance(v, dict) else None
        print(f'{m[:8]} rev={r["assessment_revision"]} type={kind}')
        print(f'   value={json.dumps(v, ensure_ascii=False)[:220]}')
        print(f'   keys={keys} geo_shape={isinstance(v, dict) and _GEO_KEYS <= set(v)}')
        print(f'   area_label={area_label(v)!r}')
        print(f'   build_slot_values={build_slot_values(study_area=v, concept_version=None, priced_offer=None)}')
        print()
