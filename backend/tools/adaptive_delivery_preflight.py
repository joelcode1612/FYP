"""Read-only current delivery plan; no consent, generation or migrations."""
import json
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/src'))
from dotenv import load_dotenv
load_dotenv(ROOT / 'backend/.env')
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.qg_v7_input import load_confirmed_context
from sitewise.services.qg_v7_execution import prepare

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('5d961aa4-a1af-4425-b21e-7c7b7cbdf60a')
COUNTS = dict(O01=1, O02=1, O03=1, O04=1, O05=1, O06=2, AO01=2, AO03=2)

if __name__ == '__main__':
    engine = get_m2_engine()
    context = load_confirmed_context(engine, actor_id=OWNER, assessment_id=ASSESSMENT)
    if str(context['confirmation_id']) != '233b6055-9713-4ba2-b39c-4103fe4a9776' or str(context['context_id']) != 'e734416b-728f-565b-a487-4012a1303bfc':
        raise RuntimeError('CONFIRMED_REVISION_14_BINDING_CHANGED')
    preview = prepare(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                      objective_ids=list(COUNTS), quantity=11, question_counts=COUNTS)
    out = ROOT / 'backend/reports/cp_report05_20261205/ADAPTIVE_DELIVERY_PREFLIGHT.json'
    out.write_text(json.dumps(preview, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'ready_for_consent': preview['ready_for_consent'],
                      'manifest_sha256': preview['manifest_sha256'],
                      'held': preview['manifest']['held'],
                      'limits': preview['manifest']['execution_limits'],
                      'requests': preview['manifest']['requests']}, indent=2))
