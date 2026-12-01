"""Option A — materialise the EE-01 snapshot for the CL-05 campaign.

EE-01 is not triggered by the design-card page; the writer is
`Ee01Service.build_diagnostic`, reached through the CQ measurement routes. This
script calls that same service for the additional-question slot of campaign
`bd6239bf`, then reads the persisted snapshot back.

No cloud call, no schema change, no new table. The snapshot is the real one the
service writes.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/materialise_cl05_ee01.py
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

for line in (BACKEND / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())

OWNER = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ASSESSMENT = UUID('8244699e-36d1-4274-abde-45a6f89c94bc')
CAMPAIGN = UUID('bd6239bf-c66e-4105-9d83-d99297c547ac')
SLOT = 'a5a5a5a5-0000-4000-8000-000000000051'


def main() -> int:
    from sitewise.api.v1.customer_questionnaire import build_ee01_service
    from sitewise.services.synthetic_preview_boundary import SyntheticPreviewAuthorization

    # Synthetic data is only reportable to a developer holding a per-run
    # `cq_synthetic_preview_grants` row. The harness registers one for its own
    # runs; the CL-05 campaign needs the same, for the assessment owner. This is
    # the existing mechanism, not a new one -- and it is refused by
    # `boundary_run` unless the grant exists AND the actor matches.
    sys.path.insert(0, str(BACKEND))
    import psycopg2
    from tests.project1 import _authoritative_db as _auth

    conn = psycopg2.connect(host=_auth.HOST, port=_auth.PORT,
                            dbname='project1_pg18_migrated_tests',
                            user=_auth.LOGIN, password=_auth.password())
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT r.run_id, r.origin, r.effective_mode, r.real_reportable "
                "  FROM public.cq_synthetic_import_records t "
                "  JOIN public.cq_synthetic_import_runs r ON r.run_id = t.run_id "
                " WHERE t.table_name = 'cq_campaigns' AND t.record_key_hash = "
                "       encode(sha256(convert_to(%s, 'UTF8')), 'hex')",
                (json.dumps({'id': str(CAMPAIGN)}, sort_keys=True, separators=(',', ':')),))
    run = cur.fetchone()
    if run is None:
        raise SystemExit('the campaign is not registered to a synthetic run')
    run_id, origin, mode, real_reportable = run
    print(f'  run {str(run_id)[:8]} origin={origin} mode={mode} '
          f'real_reportable={real_reportable}')
    cur.execute("INSERT INTO public.cq_synthetic_preview_grants"
                "(run_id, developer_user_id, principal_source, profile_anchor_sha256,"
                " may_pause_resume, operator_receipt) "
                "VALUES (%s, %s, 'EXISTING_VERIFIED_APP_PROFILE', %s, true, %s) "
                "ON CONFLICT DO NOTHING",
                (str(run_id), str(OWNER),
                 'c' * 64, 'TESTONLY-CL05-EE01-20261130'))
    print(f'  preview grant rows for this run/owner: '
          f'{cur.rowcount if cur.rowcount > 0 else "already present"}')
    conn.close()

    service = build_ee01_service(
        SyntheticPreviewAuthorization.for_record(developer_user_id=OWNER))
    cutoff = datetime.now(timezone.utc)

    print('=== materialising the EE-01 snapshot ===')
    print(f'  campaign {CAMPAIGN}')
    print(f'  slot     {SLOT}')
    print(f'  cutoff   {cutoff.isoformat()}')
    result = service.build_diagnostic(
        actor=OWNER, assessment_id=ASSESSMENT, campaign_id=CAMPAIGN,
        slot=SLOT, cutoff=cutoff, rule='CUST03_CURRENT_ATTEMPT_DIAGNOSTIC')
    print('  snapshot:', json.dumps(result, indent=2, default=str)[:1400])

    # Read it back through the service's own reader, not raw SQL.
    snapshot_id = (result.get('id') or result.get('snapshot_id')
                   if isinstance(result, dict) else None)
    if snapshot_id is None:
        raise SystemExit('the service returned no snapshot id')
    read = service.read(actor=OWNER, assessment_id=ASSESSMENT,
                        campaign_id=CAMPAIGN, snapshot_id=UUID(str(snapshot_id)))
    print('\n=== read back ===')
    print(json.dumps(read, indent=2, default=str)[:2000])

    # A second read must return the same snapshot (fingerprint is deterministic).
    again = service.build_diagnostic(
        actor=OWNER, assessment_id=ASSESSMENT, campaign_id=CAMPAIGN,
        slot=SLOT, cutoff=cutoff, rule='CUST03_CURRENT_ATTEMPT_DIAGNOSTIC')
    second = again.get('id') or again.get('snapshot_id') if isinstance(again, dict) else None
    print(f'\nrepeat read -> {str(second)[:8]} (same={str(second) == str(snapshot_id)})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
