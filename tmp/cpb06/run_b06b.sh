#!/usr/bin/env bash
# CP-B06B: the timeout arms. Primary only, so a rescue cannot mask a stall, and
# the output cap is held at the historical 4,000 so the two effects stay separate.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PY="$ROOT/backend/.venv/Scripts/python.exe"
[ -x "$PY" ] || { echo "INTERPRETER NOT FOUND: $PY"; exit 1; }
cd "$HERE"
for t in 40 60 90; do
  echo "=================== B06B timeout=${t}s ==================="
  "$PY" run_arm.py --label "B06B-t${t}" --timeout "$t" --cap 4000 --n 12 \
      --no-backup --stop-on-402
done
echo "B06B DONE"
