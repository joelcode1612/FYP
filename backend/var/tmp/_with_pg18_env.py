"""Run a probe with the pg18 profile loaded the way the launcher loads it."""
import os
import runpy
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

for line in ENV.read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    key, value = line.split('=', 1)
    if not key.isidentifier():
        continue
    os.environ[key] = value.strip().strip('"').strip("'")

sys.path.insert(0, str(BACKEND / 'src'))
runpy.run_path(sys.argv[1], run_name='__main__')
