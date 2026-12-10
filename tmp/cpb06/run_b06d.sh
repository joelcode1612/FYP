#!/usr/bin/env bash
# CP-B06D: combined optimisation AND the rescue effect, as one 2x2.
#
# B06C showed the cap is not independent of the timeout: the requested max_tokens
# also acts as a length target (historical median 2,290 at cap 4,000 vs 4,256 at
# cap 8,000), so a bigger cap writes longer and eats the time budget. Arms at
# (cap 8000, timeout 40) already finished a call at 39.7 s against a 40 s
# deadline, which is how a *successful* call gets discarded as an unknown
# outcome. So the cap and its budget must be raised together.
#
#   (4000, 40) x primary-only / with-fallback   <- the current deployment
#   (8000, 60) x primary-only / with-fallback   <- cap raised with its budget
#
# 4 arms x 10 calls. Down a column isolates the rescue; across a row isolates the
# budget pair.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PY="$ROOT/backend/.venv/Scripts/python.exe"
[ -x "$PY" ] || { echo "INTERPRETER NOT FOUND: $PY"; exit 1; }
cd "$HERE"
run() {
  local name="$1" t="$2" cap="$3" rescue="$4"
  shift 4
  echo "=========== B06D ${name} (timeout=${t} cap=${cap} rescue=${rescue}) ==========="
  "$PY" run_arm.py "$@" --n 10 --stop-on-402
}
run A-primary 40 4000 no  --label B06D-A-primary  --timeout 40 --cap 4000 --no-backup
run A-fallback 40 4000 yes --label B06D-A-fallback --timeout 40 --cap 4000
run B-primary 60 8000 no  --label B06D-B-primary  --timeout 60 --cap 8000 --no-backup
run B-fallback 60 8000 yes --label B06D-B-fallback --timeout 60 --cap 8000
echo "B06D DONE"
