#!/usr/bin/env bash
# CP-B06C: the output cap, measured without censoring.
#
# Counting truncation events at cap 4,000 has almost no power: the event is rare
# (~3-10%), so 12 calls would usually observe none and "no difference" would be
# an artefact of sample size, not evidence.
#
# So the cap-8,000 arm does the work: it cannot censor the completion, so its
# completion-token distribution is the *uncensored* distribution of what the
# model actually wants to write. The number of those completions that exceed
# 4,000 IS the truncation rate the 4,000 cap imposes. The cap-4,000 arm is kept
# as the control that shows the censoring directly.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PY="$ROOT/backend/.venv/Scripts/python.exe"
[ -x "$PY" ] || { echo "INTERPRETER NOT FOUND: $PY"; exit 1; }
cd "$HERE"
# Timeout held at the B06B winner (40 s): no arm in 36 controlled calls lost a
# call to 40 s, and it is the cheapest budget that showed no loss.
for cap in 4000 8000; do
  echo "=================== B06C cap=${cap} timeout=40 ==================="
  "$PY" run_arm.py --label "B06C-cap${cap}" --timeout 40 --cap "$cap" --n 12 \
      --no-backup --stop-on-402
done
echo "B06C DONE"
