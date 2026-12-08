"""Build the explanation plan for the MD-03156 synthetic run.

Reads the prepared sessions back from the database so the plan states what
actually exists rather than what was intended.
"""
from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.db.m2_session import get_m2_engine

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/md03156_eval_20261206'
RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RELEASE = UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')


def main() -> int:
    with get_m2_engine().connect() as c:
        release = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                            {'r': RELEASE}).mappings().one()
        rows = c.execute(text(
            'SELECT s.id,s.respondent_user_id,s.state,x.case_key FROM cq_sessions s '
            'JOIN cq_synthetic_cases x ON x.session_id=s.id '
            'WHERE s.campaign_id=:c AND x.run_id=:r ORDER BY x.case_key'),
            {'c': CAMPAIGN, 'r': RUN}).mappings().all()
    cases = [{'session_id': str(r['id']), 'respondent_user_id': str(r['respondent_user_id']),
              'case_key': r['case_key'], 'state': r['state']} for r in rows]
    plan = {'run_id': str(RUN), 'owner_user_id': str(OWNER), 'assessment_id': str(ASSESSMENT),
            'marketplace_assessment_id': str(ASSESSMENT), 'campaign_id': str(CAMPAIGN),
            'release_id': str(RELEASE), 'manifest_hash': release['manifest_hash'],
            'manifest': release['manifest_json'], 'cases': cases}
    path = OUT / 'EXPLANATION_PLAN.json'
    path.write_text(json.dumps(plan, indent=2, default=str), encoding='utf-8')
    print(json.dumps({'cases': len(cases),
                      'submitted': sum(1 for x in cases if x['state'] == 'SUBMITTED'),
                      'path': str(path)}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
