"""Issue one exact-bound, single-use QG authorization for the approved V7 run.

Owner authorisation: 2026-12-01, one controlled live attempt, provider
tokenharbor / model deepseek-v4.1-flash-1017.

The authorization is the spend record. It is bound to the admission that already
authorises O1 for confirmation 0ab0327f at revision 37, to the approved
measurement P1-MEAS-O1-SIMQG/1.0-SIMQG, and to the registered V7 prompt hash.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1 import qg_authorization  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_v7 import PROMPT_KEY  # noqa: E402

ASSESSMENT = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
CONFIRMATION = '0ab0327f-8a39-4109-963a-22a52fb9f998'
REVISION = 37
CONTEXT = '57b51c95-85e3-5ca1-9343-98d22c0fc02e'
PACKET_HASH = 'f558dfd143b45e2accc307de529e286d32f89264a04ffc9dfcc483284b7e86a5'
SOURCE = '57d9197230f65cb5d8fbfc00443bf97c3cf17f24381f1e6296779c6de1a9d4ff'
ADMISSION = 'c303394d-9adb-48cc-9b0e-cc3b4cd9e969'
MEASUREMENT = 'P1-MEAS-O1-SIMQG'
MEASUREMENT_VERSION = '1.0-SIMQG'
OBJECTIVE = 'O1'
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def main() -> int:
    prompt = PROMPTS[PROMPT_KEY]
    row = qg_authorization.issue(
        create_engine(_url(), future=True),
        actor_id=ACTOR,
        assessment_id=ASSESSMENT,
        confirmation_id=CONFIRMATION,
        assessment_revision=REVISION,
        source_fingerprint=SOURCE,
        context_id=CONTEXT,
        context_packet_hash=PACKET_HASH,
        objective_id=OBJECTIVE,
        objective_admission_id=ADMISSION,
        measurement_id=MEASUREMENT,
        measurement_version=MEASUREMENT_VERSION,
        prompt_version=prompt.version,
        prompt_sha256=prompt.fingerprint,
        ttl=timedelta(hours=4),
    )
    print(json.dumps({'authorization_id': str(row['authorization_id']),
                      'expires_at': str(row['expires_at']),
                      'consumed': row['consumed'],
                      'prompt_version': prompt.version,
                      'prompt_sha256': prompt.fingerprint}, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
