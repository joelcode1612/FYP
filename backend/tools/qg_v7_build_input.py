"""Build the real QG V7 envelope from the development database. Read only.

Usage: python tools/qg_v7_build_input.py <assessment_id> [--json out.json]
No provider call, no database write, no DDL.
"""
from __future__ import annotations

import json
import os
import sys

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1.qg_v7_input import build_input  # noqa: E402


def _url() -> str:
    env = os.path.join(os.path.dirname(__file__), '..', '.env')
    for line in open(env, encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def main(argv: list[str]) -> int:
    if not argv:
        raise SystemExit(__doc__)
    assessment_id = argv[0]
    engine = create_engine(_url(), future=True)
    source, provenance = build_input(engine, actor_id=provenance_actor(), assessment_id=assessment_id)
    payload = {'provenance': provenance,
               'input': source.model_dump(mode='json', by_alias=True)}
    if '--json' in argv:
        path = argv[argv.index('--json') + 1]
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, indent=1, ensure_ascii=False)
        print('written', path)
    print(json.dumps(provenance, indent=1))
    return 0


def provenance_actor() -> str:
    """The owner of the assessment under test (single-owner development data)."""
    return os.environ.get('QG_V7_ACTOR', '32ef694a-69b0-4863-a77f-b9cf6c056b56')


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
