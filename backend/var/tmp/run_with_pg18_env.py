"""Run pytest with the pg18 role DSNs loaded from ``var/e2e/pg18/app_pg18.env``.

The env file is not shell-sourceable (it contains prose with parentheses), so the
lines are parsed here instead. Only ``KEY=value`` lines whose key looks like an
environment variable are adopted; comments and prose are ignored.

Usage:
    python var/tmp/run_with_pg18_env.py tests/project1/test_x.py -q
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[2] / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

#: An env assignment: a shell-identifier key, ``=``, then the value to end of line.
#: The key class must accept lowercase: this profile file carries settings such as
#: ``project1_objective_prompt_version`` in lower case, and an uppercase-only class
#: silently dropped them -- which is how the three objective adoption pins were
#: once mis-read as unset.
_ASSIGNMENT = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$')


def load(path: Path) -> dict[str, str]:
    loaded: dict[str, str] = {}
    for raw in path.read_text(encoding='utf-8').splitlines():
        match = _ASSIGNMENT.match(raw.rstrip())
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        loaded[key] = value
    return loaded


def main(argv: list[str]) -> int:
    if not ENV_FILE.exists():
        print(f'missing env file: {ENV_FILE}', file=sys.stderr)
        return 2
    loaded = load(ENV_FILE)
    # Never let an inherited DSN from backend/.env (a protected 5432 database)
    # win over the pg18 role targets.
    os.environ.update(loaded)
    print(f'[env] adopted {len(loaded)} assignments from {ENV_FILE.name}')
    for key in sorted(k for k in loaded if k.endswith('DATABASE_URL')):
        print(f'[env]   {key}={loaded[key]}')
    import pytest
    return int(pytest.main(argv))


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
