"""Read-only: the verdict the application shows for one assessment.

Calls the same ``assessment_progress.load_evidence`` + ``evaluate`` the
workflow-readiness route uses, with the actor bound so RLS admits the owner's
rows. Prints every stage's state, reason and the composition/coverage detail
behind it. Writes nothing.
"""
import json
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from sitewise.core.config import settings
from sitewise.services import assessment_progress as ap

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
MP = sys.argv[1] if len(sys.argv) > 1 else 'ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137'

engine = create_engine(settings.database_url, hide_parameters=True,
                       pool_pre_ping=True, connect_args={'connect_timeout': 30})

with Session(engine) as s:
    s.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    row = s.execute(text(
        'select property_selected_at, requirements_saved_at '
        'from public.assessment where assessment_id = :i'), {'i': MP}).mappings().first()
    print('record timestamps:', dict(row) if row else None)

    evidence = ap.load_evidence(
        s, ACTOR, [MP],
        property_selected_at={MP: row['property_selected_at']},
        requirements_saved_at={MP: row['requirements_saved_at']},
    )[MP]

    out = ap.evaluate(evidence)

    print('\ncompleted:', out['completed_stages'], 'of', out['total_stages'],
          '| current:', out.get('current_stage'))
    print('-' * 76)
    for st in out['stages']:
        print(f"{st['number']}. {st['title']:<34} {st['state']:<12} {st['reason'] or ''}")

    print('-' * 76)
    print('objectives  :', json.dumps(evidence['objectives'], default=str))
    print('candidates  :', json.dumps(evidence['candidates'], default=str))
    print('declaration :', 'present' if evidence['declaration'] else evidence['declaration_reason'])
    print('stage3      :', json.dumps(evidence.get('stage3') or {}, default=str, indent=2)[:2500])
    print('composition :', json.dumps(evidence.get('composition') or {}, default=str)[:600])
    print('coverage    :', json.dumps(evidence.get('coverage') or {}, default=str)[:1200])

    cov = evidence.get('coverage') or {}
    print('\ncoverage per objective:')
    for obj in (cov.get('objectives') or []):
        print(f"  {obj.get('objective_id'):<4} {obj.get('kind'):<8} "
              f"disp={obj.get('disposition'):<13} req={obj.get('evidence_requirement'):<14} "
              f"applicable={obj.get('applicable')} ready={obj.get('measurement_ready')} "
              f"status={obj.get('status')}")
    print('  complete:', cov.get('complete'), '| blockers:',
          json.dumps(cov.get('blockers') or [], default=str)[:500])

engine.dispose()

print('\nprogress_percent:', out.get('progress_percent'),
      '| completed:', out['completed_stages'], '| total:', out['total_stages'])
