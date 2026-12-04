"""CP04 recovery: recompute missing pair evidence for one capture session.

Uses the EXISTING recovery primitive —
``frame_feature_warmup._precompute_pairs(session_id, target_index)`` — the same
function the upload queue calls after each confirmed photograph. No new capture
session, no new panorama job, no photograph re-upload; pairs whose evidence
already validates are skipped by that function itself.

Run:  backend/.venv/Scripts/python.exe var/_recover_capture_pairs.py <session_id> [targets...]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend" / "src"))

from sqlalchemy import text  # noqa: E402

from sitewise.db.session import engine  # noqa: E402
from sitewise.services import frame_feature_warmup  # noqa: E402

SESSION = sys.argv[1] if len(sys.argv) > 1 else ""
TARGETS = [int(t) for t in sys.argv[2:]]


def main() -> int:
    if not SESSION:
        print("usage: _recover_capture_pairs.py <session_id> [targets...]")
        return 1
    with engine.connect() as c:
        plan_version = c.execute(
            text(
                "SELECT capture_plan_version, expected_frames FROM fyp.capture_sessions "
                "WHERE id = :s"
            ),
            {"s": SESSION},
        ).first()
        frames = c.execute(
            text(
                "SELECT target_index FROM fyp.capture_frames "
                "WHERE session_id = :s AND upload_status = 'confirmed' "
                "ORDER BY target_index"
            ),
            {"s": SESSION},
        ).all()
    if plan_version is None:
        print("session not found:", SESSION)
        return 1
    print(
        f"session {SESSION} plan v{plan_version[0]} "
        f"expected {plan_version[1]} confirmed {len(frames)}"
    )
    present = {row[0] for row in frames}
    missing = [t for t in range(1, int(plan_version[1]) + 1) if t not in present]
    print("targets with no confirmed frame:", missing or "none")
    targets = TARGETS or sorted(present)
    for target in targets:
        if target not in present:
            print(f"target {target}: no confirmed photograph, skipped")
            continue
        try:
            frame_feature_warmup._precompute_pairs(SESSION, target)
            print(f"target {target}: pair precompute finished")
        except Exception as exc:  # noqa: BLE001 - report, never mask
            print(f"target {target}: FAILED {type(exc).__name__}: {exc}")
    with engine.connect() as c:
        rows = c.execute(
            text(
                "SELECT count(*) FROM fyp.capture_frame_matches WHERE session_id = :s"
            ),
            {"s": SESSION},
        ).scalar()
        per_target = c.execute(
            text(
                "SELECT target_a, target_b, state FROM fyp.capture_frame_matches "
                "WHERE session_id = :s ORDER BY target_a, target_b"
            ),
            {"s": SESSION},
        ).all()
    print(f"pair evidence rows now: {rows}")
    for a, b, state in per_target:
        print(f"  pair {a:>2}-{b:<2} {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
