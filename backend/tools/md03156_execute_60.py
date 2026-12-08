"""Execute the frozen Revision 2 respondent design against the published release.

Drives each of the 60 governed synthetic sessions through the existing
`SyntheticExecutionService` -- the same service the developer-import HTTP surface
calls -- using the answer pattern recorded in RESPONDENT_PROFILES_60.csv.

Sequential on purpose: the CQ write path takes the campaign advisory lock and the
slot write barrier in an order that deadlocks under concurrency
(cp12.write_barrier()). One session at a time is slower and correct.

Writes no accounts, changes no account status, and inserts no answer that is not
in the frozen design.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))

from md03156_profiles_60 import Q as QUESTION_IDS  # noqa: E402

OUT = ROOT / 'reports/md03156_eval_20261206'
RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RELEASE = UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')
MANIFEST_HASH = 'e089e3944c96db389ff07cfbe89f00d2f1ab936eabede5f55f2cb7a9778a8c54'
TOTAL = 60
LIMIT = int(os.environ.get('MD03156_LIMIT', str(TOTAL)))

# question id -> profile column
BY_QUESTION = {v: k for k, v in QUESTION_IDS.items()}


def load_profiles():
    rows = list(csv.DictReader((OUT / 'RESPONDENT_PROFILES_60.csv').open(encoding='utf-8-sig')))
    assert len(rows) == TOTAL, len(rows)
    return rows


def load_accounts():
    rows = list(csv.reader((OUT / 'ACCOUNT_INVENTORY_ORIGINAL_STATE.csv').open(encoding='utf-8')))
    ids = [UUID(r[0]) for r in rows if r]
    assert len(ids) == TOTAL and len(set(ids)) == TOTAL
    return ids


def main() -> int:
    from sitewise.core.config import settings
    from sitewise.services.synthetic_execution_service import SyntheticExecutionService

    profiles = load_profiles()
    accounts = load_accounts()
    engine = create_engine(settings.cq_synthetic_execution_database_url.get_secret_value())
    service = SyntheticExecutionService(engine)

    # The response format decides whether a value is a string or a list.
    # The execution principal holds no privilege on the release table, so the
    # manifest is read once through the M2 engine. Read-only; nothing is written.
    from sitewise.db.m2_session import get_m2_engine
    with get_m2_engine().connect() as c:
        manifest = c.execute(text('SELECT manifest_json FROM cq_manifest_releases WHERE id=:r'),
                             {'r': RELEASE}).scalar()
    multi = {q['id'] for q in manifest['questions']
             if q['measurement_specification']['response_format'] == 'MULTIPLE_CHOICE'}
    consent_version = manifest['consent_version']
    assert len(manifest['questions']) == 10

    results = []
    for index, (profile, account) in enumerate(zip(profiles, accounts), start=1):
        if index > LIMIT:
            break
        sid = uuid5(RUN, str(account))
        view = service.execute(OWNER, RUN, sid, 'read')
        if view['status'] == 'SUBMITTED':
            results.append({'respondent_no': profile['respondent_no'], 'session_id': str(sid),
                            'status': 'ALREADY_SUBMITTED'})
            continue
        if not view['consented']:
            view = service.execute(OWNER, RUN, sid, 'consent', revision=view['revision'],
                                   manifest_hash=MANIFEST_HASH, request_id=str(uuid4()),
                                   consented=True, version=consent_version)

        answered = []
        for _ in range(12):
            if view['can_submit']:
                break
            slot = view['next_slot_id']
            if slot is None:
                # No actionable slot. Either the collection is complete (handled
                # above) or the governed ready set has exhausted its obligations
                # without meeting them. That is a real outcome, not a stall to
                # force: the frozen answers are never changed to unblock it.
                break
            row = next(r for r in view['routing'] if r['slot_id'] == slot)
            column = BY_QUESTION[row['question_id']]
            raw = profile[column]
            value = raw.split('|') if row['question_id'] in multi else raw

            view = service.execute(OWNER, RUN, sid, 'present', revision=view['revision'],
                                   manifest_hash=MANIFEST_HASH)
            display = view['presentation']['display_id']
            if view['presentation']['slot_id'] != slot:
                raise RuntimeError(f'{profile["respondent_no"]}: unexpected presentation slot')
            view = service.execute(OWNER, RUN, sid, 'rendered', revision=view['revision'],
                                   manifest_hash=MANIFEST_HASH, display_id=display)
            view = service.execute(OWNER, RUN, sid, 'answer', revision=view['revision'],
                                   manifest_hash=MANIFEST_HASH, request_id=str(uuid4()),
                                   display_id=display, slot_id=slot, value=value)
            answered.append(column)

        if not view['can_submit']:
            adaptive = view.get('adaptive_execution') or {}
            status = adaptive.get('status')
            if status == 'EVIDENCE_INSUFFICIENT':
                results.append({'respondent_no': profile['respondent_no'], 'session_id': str(sid),
                                'archetype': profile['archetype'],
                                'status': 'EVIDENCE_INSUFFICIENT',
                                'lifecycle_status': view.get('lifecycle_status'),
                                'reason': adaptive.get('reason'),
                                'questions_answered': len(answered),
                                'execution_scope': view['execution_scope']})
                print(f'[{index:02d}/{TOTAL}] {profile["respondent_no"]} '
                      f'{profile["archetype"]:26s} {len(answered)} answers '
                      f'EVIDENCE_INSUFFICIENT ({adaptive.get("reason")})', flush=True)
                continue
            raise RuntimeError(f'{profile["respondent_no"]}: questionnaire did not terminate '
                               f'(adaptive status={status})')
        view = service.execute(OWNER, RUN, sid, 'submit', revision=view['revision'],
                               manifest_hash=MANIFEST_HASH, request_id=str(uuid4()))
        if view['status'] != 'SUBMITTED' or not view.get('receipt'):
            raise RuntimeError(f'{profile["respondent_no"]}: submission receipt missing')

        receipt = view['receipt']
        results.append({'respondent_no': profile['respondent_no'], 'session_id': str(sid),
                        'archetype': profile['archetype'], 'status': 'SUBMITTED',
                        'lifecycle_status': view.get('lifecycle_status'),
                        'receipt_id': receipt['receipt_id'],
                        'receipt_hash': receipt['receipt_hash'],
                        'answer_revision': receipt['answer_revision'],
                        'questions_answered': len(answered),
                        'execution_scope': view['execution_scope'],
                        'production_fielding_authorized': view['production_fielding_authorized']})
        print(f'[{index:02d}/{TOTAL}] {profile["respondent_no"]} {profile["archetype"]:26s} '
              f'{len(answered)} answers SUBMITTED', flush=True)

    payload = {'run_id': str(RUN), 'campaign_id': str(CAMPAIGN), 'release_id': str(RELEASE),
               'manifest_hash': MANIFEST_HASH, 'origin': 'SYNTHETIC_TEST',
               'real_reportable': False, 'total': TOTAL,
               'submitted': sum(1 for r in results if r['status'] == 'SUBMITTED'),
               'cases': results}
    (OUT / 'EXECUTION_60_RESULT.json').write_text(json.dumps(payload, indent=2), encoding='utf-8')
    print(json.dumps({k: payload[k] for k in ('total', 'submitted')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
