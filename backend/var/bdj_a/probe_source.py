"""Read the confirmed M2 source for the live assessment. Read-only.

Reproduces `project1_workflow.source()` without taking the confirmation lock and
without any write, so the packet used to design and test deterministic rules is
byte-identical to the one the route would evaluate.

    python var/bdj_a/probe_source.py [assessment_id] [revision]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / 'src'))
for _l in (BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env').read_text(
        encoding='utf-8', errors='replace').splitlines():
    if '=' in _l and not _l.lstrip().startswith('#'):
        k, v = _l.split('=', 1)
        os.environ[k.strip()] = v.strip()

from uuid import UUID                                        # noqa: E402
from sitewise.db.m2_session import m2_session_for             # noqa: E402
from sitewise.repositories.m2_repository import SqlModelM2Repository  # noqa: E402
from sitewise.project1.projection import M2SourceProjection           # noqa: E402
from sitewise.project1.contracts import digest                # noqa: E402

OWNER = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
M2 = UUID(sys.argv[1]) if len(sys.argv) > 1 else UUID('1ec3e873-265d-4c45-a4ed-1a121bfd66c5')
REV = int(sys.argv[2]) if len(sys.argv) > 2 else 24


class U:
    user_id = OWNER


def main() -> int:
    with m2_session_for(OWNER) as s:
        repo = SqlModelM2Repository(s)
        conf = repo.latest_confirmation(M2, OWNER)
        print('confirmation:', {k: conf[k] for k in ('id', 'snapshot_digest')} if conf else None)
        if conf is None:
            return 1
        packet = M2SourceProjection(repo).read(M2, OWNER, REV)
        print('projection keys:', sorted(packet))
        print('confirmed:', packet.get('confirmed'), 'instrument:', packet.get('instrument_version'))
        packet['confirmation'] = {k: str(conf[k]) for k in ('confirmation_id', 'snapshot_digest')}
        packet['source_fingerprint'] = digest({k: v for k, v in packet.items()
                                               if k != 'source_fingerprint'})
        print('fingerprint:', packet['source_fingerprint'][:24])
        print(f'\n{"item":10s} {"state":12s} value')
        for d in packet['declarations']:
            v = d['value']
            print(f"{d['item_key']:10s} {d['answer_state']:12s} {json.dumps(v, ensure_ascii=False)[:220]}")
        out = BACKEND / 'var' / 'bdj_a' / 'live_source_packet.json'
        out.write_text(json.dumps(packet, indent=1, ensure_ascii=False), encoding='utf-8')
        print('\nwritten', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
