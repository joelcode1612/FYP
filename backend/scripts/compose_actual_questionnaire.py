"""CP-ARD-70A/70C — run the actual Stage 5 composer for one assessment.

Replicates `GET /api/v1/project1/assessments/{id}/stage5/composed-questionnaire`
exactly: same helpers, same order, same gates. `compose` is pure, so this writes
nothing, calls no model and grants no authority.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/compose_actual_questionnaire.py [assessment_uuid]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from uuid import UUID

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

for line in (BACKEND / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())

from sqlalchemy import text  # noqa: E402

OWNER = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
DEFAULT_ASSESSMENT = UUID('8244699e-36d1-4274-abde-45a6f89c94bc')
DEFAULT_CONFIRMATION = UUID('078d2ec6-a895-461e-a1b5-6cce77b904d2')
OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'


def main() -> int:
    from sitewise.cq_successor.preview_catalogue import (
        PreviewQuestionCatalogue, build_slot_values)
    from sitewise.db.m2_session import m2_session_for
    from sitewise.project1.qg_candidate_read import list_candidates_in_session
    from sitewise.services import questionnaire_composition as composition

    assessment_id = UUID(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_ASSESSMENT
    confirmation_id = UUID(sys.argv[2]) if len(sys.argv) > 2 else None

    with m2_session_for(OWNER) as session:
        row = session.execute(text("""
            SELECT owner_user_id, revision, confirmed_revision, instrument_id
              FROM public.m2_assessments WHERE id = :id
        """), {'id': str(assessment_id)}).mappings().first()
        if row is None or str(row['owner_user_id']) != str(OWNER):
            raise SystemExit('COMPOSITION_ASSESSMENT_NOT_FOUND')
        revision = row['revision']
        print(f'assessment {assessment_id}  revision={revision} '
              f'confirmed_revision={row["confirmed_revision"]}')

        if confirmation_id is None:
            latest = session.execute(text("""
                SELECT id FROM public.m2_confirmation_snapshots
                 WHERE assessment_id = :aid AND assessment_revision = :rev
                 ORDER BY created_at DESC LIMIT 1
            """), {'aid': str(assessment_id), 'rev': revision}).scalar()
            if latest is None:
                raise SystemExit('COMPOSITION_CONFIRMATION_NOT_FOUND (none at this revision)')
            confirmation_id = latest
        confirmation = session.execute(text("""
            SELECT id, assessment_revision FROM public.m2_confirmation_snapshots
             WHERE id = :cid AND assessment_id = :aid
        """), {'cid': str(confirmation_id), 'aid': str(assessment_id)}).mappings().first()
        if confirmation is None:
            raise SystemExit('COMPOSITION_CONFIRMATION_NOT_FOUND')
        print(f'confirmation {confirmation_id} rev={confirmation["assessment_revision"]}')

        # -- CP-ARD-70A: the inputs ------------------------------------------
        declarations = composition.load_declarations(
            session, assessment_id=assessment_id, revision=revision,
            confirmation_id=confirmation_id)
        admitted = composition.count_authorised_objectives(
            session, assessment_id=assessment_id, confirmation_id=confirmation_id,
            revision=revision, decision=composition.ADMITTED_DECISION)
        readback = list_candidates_in_session(
            session, actor_id=OWNER, assessment_id=assessment_id)
        candidates = list(readback['candidates'])
        context = declarations['context']

    print(f'\n=== CP-ARD-70A inputs ===')
    print(f'  declarations keys : {sorted(declarations)}')
    print(f'  admitted objectives: {admitted}')
    print(f'  persisted candidates: {len(candidates)}')
    for c in candidates:
        print(f'    - {str(c.get("candidate_id"))[:28]:30s} '
              f'obj={str(c.get("objective_id")):14s} '
              f'state={str(c.get("candidate_state")):12s} '
              f'q={str(c.get("question_id"))[:20]}')

    values = build_slot_values(
        study_area=declarations['study_area'],
        concept_version=declarations['concept_version'],
        priced_offer=declarations['priced_offer'])
    populated = PreviewQuestionCatalogue.load().populate(values)
    print(f'  fixed core questions: {len(populated.questions)}')

    # -- CP-ARD-70C: the construction ----------------------------------------
    composed = composition.compose(
        populated=populated, candidates=candidates,
        assessment_id=str(assessment_id), confirmation_id=str(confirmation_id),
        revision=revision,
        declarations={
            'slot_values': values,
            'context_available': context is not None,
            'context_id': str(context['context_id']) if context is not None else None,
            'context_packet_hash': context['packet_hash'] if context is not None else None,
        },
        admitted_objective_count=admitted)

    items = composed.get('items') or []
    excluded = composed.get('excluded') or []
    print(f'\n=== CP-ARD-70C composed questionnaire ===')
    print(f'  items    : {len(items)}')
    print(f'  excluded : {len(excluded)}')
    for i, item in enumerate(items, 1):
        print(f'   {i:>2}. {str(item.get("item_id"))[:40]:42s} '
              f'sec={item.get("section")} v={item.get("question_version")}')
    for ex in excluded:
        print(f'   EXCLUDED {str(ex.get("candidate_id"))[:20]} '
              f'reason={ex.get("reason")}')

    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / 'COMPOSED_QUESTIONNAIRE.json'
    target.write_text(json.dumps({
        'assessment_id': str(assessment_id),
        'revision': revision,
        'confirmation_id': str(confirmation_id),
        'admitted_objective_count': admitted,
        'candidate_count': len(candidates),
        'composed': composed,
    }, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(f'\nwrote {target.name}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
