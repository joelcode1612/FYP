"""CP-01: trace the persisted records behind FIXED_CORE_SLOT_UNRESOLVED."""
import json
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sqlalchemy import text

from sitewise.cq_successor.preview_catalogue import build_slot_values
from sitewise.db.m2_session import m2_session_for
from sitewise.modules.decision_engine.domain.geo_catalogue import (
    CATALOGUE_VERSION, area_label, jurisdiction_areas,
)
from sitewise.services.questionnaire_composition import load_declarations

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
TARGETS = [
    ('MD-02817', UUID('428df6ab-d82a-4948-b3c5-10c42086f91c')),
    ('MD-04816', UUID('757f275e-187e-45d4-9a4a-976d68420468')),
]

print('catalogue_version constant:', CATALOGUE_VERSION)
print('served areas:', [a['area_ref'] for a in jurisdiction_areas()])
print()

for label, m2 in TARGETS:
    print('=' * 78)
    print(f'{label}  m2={m2}')
    with m2_session_for(ACTOR) as session:
        row = session.execute(text("""
            SELECT revision, confirmed_revision FROM public.m2_assessments WHERE id = :m
        """), {'m': str(m2)}).mappings().one()
        print(f'  1. revision={row["revision"]} confirmed_revision={row["confirmed_revision"]}')

        snap = session.execute(text("""
            SELECT id, assessment_revision, snapshot_digest
              FROM public.m2_confirmation_snapshots
             WHERE assessment_id = :m ORDER BY created_at DESC LIMIT 1
        """), {'m': str(m2)}).mappings().first()
        if snap:
            print(f'  2. confirmation={snap["id"]} rev={snap["assessment_revision"]} '
                  f'digest={str(snap["snapshot_digest"])[:16]}…')

        ans = session.execute(text("""
            SELECT ar.answer_state, ar.value_json, ar.assessment_revision
              FROM public.m2_answer_revisions ar
              JOIN public.m2_item_versions iv ON iv.id = ar.item_version_id
             WHERE ar.assessment_id = :m AND iv.item_key = 'M2V2-01'
             ORDER BY ar.assessment_revision DESC LIMIT 1
        """), {'m': str(m2)}).mappings().first()
        print(f'  3. M2V2-01 state={ans["answer_state"]} rev={ans["assessment_revision"]}')
        print(f'     value_json={json.dumps(ans["value_json"], ensure_ascii=False)}')
        print(f'     area_label(value) = {area_label(ans["value_json"])!r}')

        ctx = session.execute(text("""
            SELECT context_id, packet_hash, concept_version, lifecycle_status
              FROM public.m2_business_contexts
             WHERE assessment_id = :m ORDER BY created_at DESC LIMIT 1
        """), {'m': str(m2)}).mappings().first()
        if ctx:
            print(f'  4. bcb context={ctx["context_id"]} hash={str(ctx["packet_hash"])[:16]}… '
                  f'concept={ctx["concept_version"]} status={ctx["lifecycle_status"]}')
            packet = session.execute(text("""
                SELECT packet_json FROM public.m2_business_contexts WHERE context_id = :c
            """), {'c': str(ctx['context_id'])}).scalar()
            packet = packet or {}
            bd = (packet.get('business_description') or {})
            print(f'  5. bcb.business_description.study_area = '
                  f'{json.dumps(bd.get("study_area"), ensure_ascii=False)}')
            print(f'  6. bcb.geography = '
                  f'{json.dumps(packet.get("geography"), ensure_ascii=False)[:200]}')

        decl = load_declarations(session, assessment_id=m2,
                                 revision=int(row['revision']),
                                 confirmation_id=snap['id'] if snap else None)
        print(f'  9. load_declarations study_area = '
              f'{json.dumps(decl["study_area"], ensure_ascii=False)}')
        values = build_slot_values(
            study_area=decl['study_area'],
            concept_version=decl['concept_version'],
            priced_offer=decl['priced_offer'],
        )
        print(f'     build_slot_values -> {json.dumps(values, ensure_ascii=False)}')
        print(f'     named_area resolved: {"named_area" in values}')
    print()
