"""Build and verify the EE-01 diagnostic measurement for the MD-03156 synthetic run.

Produces one snapshot per question at a single cutoff and reports the Q/S/A/V
funnel plus the substantive category cells. This is a *diagnostic* measurement:
the release is a SYNTHETIC_FIXTURE, so production measurement authority is
deliberately absent and `report_admission_granted` stays false.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sitewise.db.m2_session import get_m2_engine
from sitewise.repositories.cq_repository import get_cq_engine
from sitewise.services.ee01_service import Ee01Service
from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/md03156_eval_20261206'
RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RELEASE = UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')
RULE = 'ACCEPTED_EFFECTIVE_DIAGNOSTIC'


def main() -> int:
    from sqlalchemy import text
    with get_m2_engine().connect() as c:
        manifest = c.execute(text('SELECT manifest_json FROM cq_manifest_releases WHERE id=:r'),
                             {'r': RELEASE}).scalar()
    questions = [q['id'] for q in manifest['questions']]
    assert len(questions) == 10

    capability = SyntheticPreviewAuthorization(RUN, developer_user_id=OWNER)
    service = Ee01Service(get_cq_engine(), capability)
    cutoff = datetime.now(timezone.utc)

    snapshots = []
    for qid in questions:
        snapshot = service.build_diagnostic(OWNER, ASSESSMENT, CAMPAIGN, qid, cutoff, RULE)
        cells = snapshot.get('categories') or snapshot.get('category_cells') or []
        snapshots.append({
            'question_id': qid,
            'snapshot_id': str(snapshot['id']) if 'id' in snapshot else snapshot.get('snapshot_id'),
            'status': snapshot.get('status'),
            'Q': snapshot.get('q'), 'S': snapshot.get('s'),
            'A': snapshot.get('a'), 'V': snapshot.get('v'),
            'categories': cells,
            'metadata': {k: snapshot.get(k) for k in
                         ('origin', 'synthetic_run_id', 'real_reportable', 'rule', 'selection')
                         if k in snapshot},
        })
        print(f'{qid[:14]} Q={snapshot.get("q")} S={snapshot.get("s")} '
              f'A={snapshot.get("a")} V={snapshot.get("v")} status={snapshot.get("status")}', flush=True)

    payload = {'rule': RULE, 'cutoff': cutoff.isoformat(), 'release_id': str(RELEASE),
               'campaign_id': str(CAMPAIGN), 'run_id': str(RUN),
               'origin': 'SYNTHETIC_TEST', 'real_reportable': False,
               'production_measurement_authority': 'ABSENT_SYNTHETIC_FIXTURE',
               'snapshots': snapshots}
    (OUT / 'EE01_MEASUREMENT.json').write_text(json.dumps(payload, indent=2, default=str), encoding='utf-8')
    print('wrote', OUT / 'EE01_MEASUREMENT.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
