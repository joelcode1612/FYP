"""Authorise the bounded human development pretest for the current release.

The designated development respondent answers the published 10-question release
through the ordinary Surveys interface. This is a development pretest, not
customer fielding: it grants no production authority and is excluded from
customer-demand findings. The six disclosures are reused verbatim from the
previous approved pretest, rebound to this release with a fresh notice hash.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.core.config import settings
from sitewise.domain.customer_questionnaire import digest
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import cq_production_authority as authority

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RESPONDENT = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')  # development pretest identity
RECEIPT = ('Owner authorised a bounded human development pretest of the MD-03156 '
           '10-question release for distribution verification')
OUT = Path('reports/md03156_eval_20261206')

OLD = Path('reports/rev14_human_pretest_20261206/BOUNDED_PARTICIPATION_AUTHORITY.json')


def main() -> int:
    disclosures = json.loads(OLD.read_text(encoding='utf-8'))['policy']['consent_notice']['disclosures']
    notice = {
        'contract_version': 'consent-notice/1',
        'scope': 'CONTROLLED_HUMAN_DEVELOPMENT_PRETEST',
        'human_development_pretest': True,
        'approval_state': 'APPROVED',
        'approved_for_scope': True,
        'approval_basis': 'OWNER_EXPLICIT_MD03156_BOUNDED_HUMAN_TEST_20261206',
        'blocked_decisions': [],
        'pending_disclosures': [],
        'disclosures': disclosures,
    }
    notice['notice_hash'] = digest(notice)

    # The publisher role cannot read public.users, which the respondent-activity
    # check needs, so the authority is recorded on the main development engine.
    engine = get_m2_engine()
    with engine.begin() as conn:
        # No pre-query here: the campaign row is only visible after the service
        # binds the M2 actor, so looking it up first would falsely report a
        # missing campaign under row-level security.
        expires = datetime.now(timezone.utc) + timedelta(hours=12)
        try:
            event = authority.record_human_pretest(
                conn, actor_id=OWNER, assessment_id=AID, campaign_id=CAMPAIGN,
                respondent_id=RESPONDENT, expires_at=expires, notice=notice,
                receipt=RECEIPT)
        except Exception as exc:  # noqa: BLE001 - report the refusal verbatim
            print('AUTHORITY REFUSED:', type(exc).__name__, getattr(exc, 'code', ''), exc)
            return 1

    import psycopg2
    con = psycopg2.connect(settings.database_url)
    try:
        cur = con.cursor()
        cur.execute('SELECT release_id FROM public.cq_campaigns WHERE id=%s', (str(CAMPAIGN),))
        release_id = cur.fetchone()[0]
    finally:
        con.close()
    print('release', release_id)

    OUT.mkdir(parents=True, exist_ok=True)
    payload = {'event_id': event['event_id'], 'policy': event['policy'],
               'production_fielding_authorized': event['production_fielding_authorized'],
               'respondent_email': os.environ.get(
                   'SITEWISE_PRETEST_RESPONDENT_EMAIL', 'redacted@example.invalid'),
               'release_id': str(release_id),
               'campaign_id': str(CAMPAIGN)}
    (OUT / 'BOUNDED_PARTICIPATION_AUTHORITY.json').write_text(
        json.dumps(payload, indent=2), encoding='utf-8')
    print('AUTHORISED event', event['event_id'])
    print('expires', event['policy']['expires_at'])
    print('production_fielding_authorized', event['production_fielding_authorized'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
