"""Persistence for the adaptive capture plan and the incremental image graph.

Two responsibilities, both narrow:

* **The plan.** The canonical five-ring layout is validated against one shared
  table and then stored with the session. The worker reads those exact target
  directions instead of deriving them from a frame count. A historical session
  keeps its own stored geometry and is never re-planned as the canonical one.
* **The matches.** Each verified or refused image pair is one row. Writes are
  upserts on the ordered pair, so re-matching a connection corrects the record
  instead of adding a contradictory second opinion.

Nothing here recomputes geometry. The mobile client owns target generation and
the backend owns verification; this module only records what both decided.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import Any, Iterable

from sqlalchemy import text
from sqlmodel import Session

from sitewise.core.exceptions import ConflictError, NotFoundError, ValidationError
from sitewise.panorama import plan_compatibility
from sitewise.services.capture_session_service import ADAPTIVE_MODES

logger = logging.getLogger("sitewise.services.capture_alignment")

#: Frames need this many verified connections to count as connected.
VERIFIED_CONNECTION_FLOOR = 2


def _now() -> datetime:
    return datetime.now(UTC)


def _require_session(session: Session, session_id: uuid.UUID) -> None:
    exists = session.execute(
        text("SELECT 1 FROM fyp.capture_sessions WHERE id = :sid"),
        {"sid": str(session_id)},
    ).first()
    if exists is None:
        raise NotFoundError("Capture session not found.")


def _geometry_signature(geometry: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """The full, order-independent identity of a stored target plan.

    Target ids alone are not enough: two plans can use the same ids with
    different yaw/pitch or a different guided order. Refusing only on id
    changes would let a retry silently reinterpret already-captured frames.
    """
    signature: list[tuple[Any, ...]] = []
    for target in geometry:
        if not isinstance(target, dict):
            continue
        order = target.get("captureOrder")
        signature.append(
            (
                int(target.get("targetId") or 0),
                round(float(target.get("yawDeg") or 0), 6),
                round(float(target.get("pitchDeg") or 0), 6),
                str(target.get("ring") or ""),
                int(order) if order is not None else None,
            )
        )
    return sorted(signature, key=lambda item: item[0])


def save_capture_plan(
    session: Session,
    *,
    session_id: uuid.UUID,
    geometry: list[dict[str, Any]],
    intrinsics: dict[str, Any] | None = None,
    plan_version: str | None = None,
) -> None:
    """Persist the generated target geometry for this session.

    Idempotent by design: writing the same plan twice is a no-op, and writing a
    *different* plan for a session that already has one is refused, because
    silently replacing the geometry would orphan every photograph already
    captured against the old target identifiers.
    """
    _require_session(session, session_id)
    # Identity check against the canonical layout. Deliberately non-fatal: the
    # device owns target generation, and aborting a sweep over a label mismatch
    # would be worse than recording it. The discrepancy is logged here and
    # surfaced in the report through ``plan_summary``.
    version = plan_compatibility.normalize_version(plan_version)
    if version in plan_compatibility.RETIRED_EXECUTION_VERSIONS:
        raise ValueError(f"Capture plan {version} is no longer supported for execution.")
    # The compatibility rule book owns every version decision. Only a version
    # with a fixed reference table (canonical 12, historical 11) is compared;
    # a measured-lens historical session keeps its stored geometry verbatim.
    problems = plan_compatibility.validate_plan_geometry(geometry, version)
    if plan_compatibility.is_canonical_version(version):
        # 44 is the tour; 45/46 are the supplementary ceiling/floor targets a
        # session may carry once measured coverage authorised them. Anything
        # else is not a canonical session.
        if not plan_compatibility.is_canonical_target_count(len(geometry)):
            raise ValueError(
                f"Capture plan {version} must contain "
                f"{plan_compatibility.CANONICAL_TARGET_COUNT} baseline targets, "
                f"optionally plus targets "
                f"{sorted(plan_compatibility.CANONICAL_SUPPLEMENTARY_TARGET_IDS)}; "
                f"{len(geometry)} were received."
            )
        if problems:
            raise ValueError(
                f"Capture plan {version} geometry does not match the canonical "
                f"layout: {problems[0]}"
            )
        logger.info(
            "Capture session %s saved the canonical plan %s layout "
            "(%d targets).",
            session_id,
            version,
            len(geometry),
        )
    elif version in plan_compatibility.HISTORICAL_FIXED_TARGET_COUNTS:
        expected_count = plan_compatibility.HISTORICAL_FIXED_TARGET_COUNTS[version]
        if len(geometry) != expected_count:
            raise ValueError(f"Capture plan {version} must contain exactly {expected_count} targets.")
        if problems:
            logger.warning(
                "Capture session %s claims plan version %s but its geometry "
                "differs from that plan's layout: %s",
                session_id,
                plan_version,
                "; ".join(problems[:4]),
            )
    row = session.execute(
        text(
            "SELECT plan_geometry, capture_mode, expected_frames, "
            "capture_plan_version FROM fyp.capture_sessions WHERE id = :sid"
        ),
        {"sid": str(session_id)},
    ).first()
    existing = row[0] if row else None
    if existing:
        if _geometry_signature(existing) != _geometry_signature(geometry):
            raise ValueError(
                "This capture session already has a different target plan; "
                "resume it rather than replacing its geometry."
            )
        stored_version = row[3] if row is not None else None
        if plan_version is not None and str(stored_version or "") != str(plan_version):
            # Same geometry, missing/older label: settle the version now so the
            # device's plan-version assertion on create cannot fail on retry.
            session.execute(
                text(
                    "UPDATE fyp.capture_sessions "
                    "SET capture_plan_version = :version, updated_at = now() "
                    "WHERE id = :sid"
                ),
                {"version": str(plan_version), "sid": str(session_id)},
            )
            session.commit()
        return

    # An adaptive session's frame count is the plan's target count. A plan
    # written after the session was created must therefore settle that count —
    # but only while the session is still empty: changing how many photographs
    # are expected after some exist would make the completeness check lie.
    expected = None
    if row is not None and row[1] in ADAPTIVE_MODES:
        if int(row[2] or 0) != len(geometry):
            captured = session.execute(
                text(
                    "SELECT COUNT(*) FROM fyp.capture_frames WHERE session_id = :sid"
                ),
                {"sid": str(session_id)},
            ).scalar_one()
            if captured:
                raise ValueError(
                    "This capture session has already recorded photographs, so "
                    "its target count cannot be changed."
                )
            expected = len(geometry)

    session.execute(
        text(
            "UPDATE fyp.capture_sessions "
            "SET plan_geometry = CAST(:geometry AS jsonb), "
            "    plan_intrinsics = CAST(:intrinsics AS jsonb), "
            "    capture_plan_version = COALESCE(:version, capture_plan_version), "
            "    expected_frames = COALESCE(:expected, expected_frames), "
            "    updated_at = now() "
            "WHERE id = :sid"
        ),
        {
            "geometry": _json(geometry),
            "intrinsics": _json(intrinsics) if intrinsics is not None else None,
            "version": plan_version,
            "expected": expected,
            "sid": str(session_id),
        },
    )
    session.commit()


SUPPLEMENT_TARGET_ROWS: dict[int, dict[str, Any]] = {
    45: {
        "targetId": 45,
        "ring": "Ceiling ring",
        "yawDeg": 0.0,
        "pitchDeg": 90.0,
        "captureOrder": 45,
    },
    46: {
        "targetId": 46,
        "ring": "Floor ring",
        "yawDeg": 0.0,
        "pitchDeg": -90.0,
        "captureOrder": 46,
    },
}


def authorize_supplementary_targets(
    session: Session,
    *,
    session_id: uuid.UUID,
    target_ids: Iterable[int],
) -> dict[str, Any]:
    """Extend a completed canonical session with targets 45/46, transactionally.

    The agent explicitly initiates this after measured coverage shows the
    ceiling or floor region needs more photographs. The extension:

    * accepts only the recognised supplementary ids (45 = direct ceiling,
      46 = direct floor), and only for a canonical adaptive session whose
      stored geometry is the valid 44-target baseline;
    * is idempotent — authorising an id the session already carries is a
      no-op for that id;
    * refuses while a stitching job is queued or processing (the manifest is
      mid-flight), and refuses outright when the session's panorama is the
      property's active or published panorama, because changing that
      manifest would reinterpret a panorama people are already using;
    * otherwise cancels the session's existing stitching jobs — including a
      done job, which ``request_processing`` would otherwise keep returning
      as live — so a fresh job can be created once the supplementary
      photographs are captured, and appends the supplementary rows to the
      stored geometry and raises ``expected_frames`` in one transaction.

    Rows already present stay untouched: only the supplement rows are added,
    so every photograph captured against the original geometry keeps its
    identity. Returns a summary the caller can show the agent.
    """
    _require_session(session, session_id)
    requested: list[int] = []
    for raw in target_ids:
        target_id = int(raw)
        if not plan_compatibility.is_supplementary_target_id(target_id):
            raise ValidationError(
                f"Target {target_id} is not a supplementary ceiling/floor "
                "target; only targets "
                f"{sorted(plan_compatibility.CANONICAL_SUPPLEMENTARY_TARGET_IDS)} "
                "can be authorised."
            )
        if target_id not in requested:
            requested.append(target_id)
    if not requested:
        raise ValidationError("Name at least one supplementary target (45 or 46).")

    record_session = session.execute(
        text(
            "SELECT id, capture_mode, status, capture_plan_version, "
            "       plan_geometry, expected_frames "
            "FROM fyp.capture_sessions WHERE id = :sid "
            "FOR UPDATE"
        ),
        {"sid": str(session_id)},
    ).first()
    if record_session is None:
        raise NotFoundError("Capture session not found.")
    (
        _sid,
        capture_mode,
        status,
        plan_version,
        geometry,
        expected_frames,
    ) = record_session
    if status == "cancelled":
        raise ConflictError("A cancelled capture session cannot be extended.")
    if not plan_compatibility.is_canonical_version(plan_version):
        raise ConflictError(
            "Only a canonical adaptive session can take supplementary targets."
        )
    if capture_mode not in ADAPTIVE_MODES:
        raise ConflictError("This capture mode does not carry a target plan.")
    if not isinstance(geometry, list) or not geometry:
        raise ConflictError(
            "This session has no stored target geometry to extend."
        )

    problems = plan_compatibility.validate_plan_geometry(geometry, plan_version)
    if problems or len(geometry) < plan_compatibility.CANONICAL_TARGET_COUNT:
        raise ConflictError(
            "The stored plan is not the valid canonical baseline; refusing to "
            f"extend it: {problems[0] if problems else 'baseline incomplete'}"
        )
    existing_ids = set(plan_compatibility.directions_from_geometry(geometry))
    added = [tid for tid in sorted(set(requested)) if tid not in existing_ids]
    if len(geometry) + len(added) > plan_compatibility.CANONICAL_MAX_TARGET_COUNT:
        raise ConflictError(
            "The session already carries every supplementary target it can."
        )

    # A mid-flight job means the manifest is being read right now; extending
    # underneath it would race the stitcher's completeness check.
    live_jobs = session.execute(
        text(
            "SELECT id, status FROM fyp.panorama_jobs WHERE session_id = :sid "
            "AND status IN ('queued', 'processing') "
            "ORDER BY created_at DESC LIMIT 1"
        ),
        {"sid": str(session_id)},
    ).first()
    if live_jobs is not None:
        raise ConflictError(
            "A panorama job for this session is queued or processing; wait "
            "for it to finish before authorising supplementary targets."
        )

    # A candidate panorama is fine to supersede — the agent is recapturing by
    # definition — but the active or published one is not ours to invalidate.
    panorama_row = session.execute(
        text(
            "SELECT p.panorama_id, p.published_at "
            "FROM fyp.panoramas p WHERE p.session_id = :sid LIMIT 1"
        ),
        {"sid": str(session_id)},
    ).first()
    if panorama_row is not None:
        panorama_id, published_at = panorama_row
        if published_at is not None:
            raise ConflictError(
                "This session's panorama is published; start a new capture "
                "session instead of extending a published manifest."
            )
        active = session.execute(
            text(
                "SELECT 1 FROM fyp.agent_listing_assignment "
                "WHERE panorama_id = :pid LIMIT 1"
            ),
            {"pid": str(panorama_id)},
        ).first()
        if active is not None:
            raise ConflictError(
                "This session's panorama is the listing's active panorama; "
                "start a new capture session instead."
            )
        # The old candidate is superseded by the extended manifest.
        session.execute(
            text(
                "UPDATE fyp.panorama_jobs SET status = 'cancelled', "
                "       error_message = :reason, updated_at = now() "
                "WHERE session_id = :sid AND status = 'done'"
            ),
            {
                "reason": "Superseded: the session manifest was extended with "
                          "supplementary ceiling/floor targets.",
                "sid": str(session_id),
            },
        )

    if added:
        new_geometry = list(geometry) + [SUPPLEMENT_TARGET_ROWS[tid] for tid in added]
        problems = plan_compatibility.validate_plan_geometry(
            new_geometry, plan_version
        )
        if problems:
            raise ConflictError(
                "The extended plan failed validation: " + problems[0]
            )
        session.execute(
            text(
                "UPDATE fyp.capture_sessions "
                "SET plan_geometry = CAST(:geometry AS jsonb), "
                "    expected_frames = :expected, "
                "    updated_at = now() "
                "WHERE id = :sid"
            ),
            {
                "geometry": _json(new_geometry),
                # Contiguous canonical ids: the baseline is 1..44 and the
                # supplements are 45/46, so the count is the highest id.
                "expected": len(new_geometry),
                "sid": str(session_id),
            },
        )
        logger.info(
            "Capture session %s authorised supplementary targets %s; the "
            "manifest now expects %d frames.",
            session_id,
            added,
            len(new_geometry),
        )

    session.commit()
    final_geometry = new_geometry if added else list(geometry)
    return {
        "sessionId": str(session_id),
        "authorisedTargetIds": added,
        "alreadyAuthorisedTargetIds": [
            tid for tid in sorted(set(requested)) if tid in existing_ids
        ],
        "expectedFrames": len(final_geometry),
        "geometry": final_geometry,
    }


def stored_plan(session: Session, session_id: uuid.UUID) -> dict[str, Any] | None:
    """The persisted plan, or ``None`` for a historical session."""
    row = session.execute(
        text(
            "SELECT plan_geometry, plan_intrinsics, capture_plan_version "
            "FROM fyp.capture_sessions WHERE id = :sid"
        ),
        {"sid": str(session_id)},
    ).first()
    if row is None:
        raise NotFoundError("Capture session not found.")
    if not row[0]:
        return None
    return {
        "geometry": row[0],
        "intrinsics": row[1],
        "planVersion": row[2],
        # Additive: lets a report state whether the stored geometry still
        # matches the reference layout it claims, without re-deriving it.
        "summary": plan_compatibility.plan_summary(row[0], row[2]),
    }


def record_matches(
    session: Session,
    *,
    session_id: uuid.UUID,
    matches: Iterable[dict[str, Any]],
) -> int:
    """Upsert image-pair verdicts. Returns the number of rows written."""
    written = 0
    for match in matches:
        first = int(match.get("a") or 0)
        second = int(match.get("b") or 0)
        if first <= 0 or second <= 0 or first == second:
            continue
        target_a, target_b = (first, second) if first < second else (second, first)
        session.execute(
            text(
                """
                INSERT INTO fyp.capture_frame_matches (
                    session_id, target_a, target_b, state, inliers, candidates,
                    inlier_ratio, median_error_px, p95_error_px, spread_cells,
                    azimuth_sectors, confidence, reason, updated_at
                ) VALUES (
                    :sid, :a, :b, :state, :inliers, :candidates,
                    :ratio, :median, :p95, :spread,
                    :sectors, :confidence, :reason, now()
                )
                ON CONFLICT (session_id, target_a, target_b) DO UPDATE SET
                    state = EXCLUDED.state,
                    inliers = EXCLUDED.inliers,
                    candidates = EXCLUDED.candidates,
                    inlier_ratio = EXCLUDED.inlier_ratio,
                    median_error_px = EXCLUDED.median_error_px,
                    p95_error_px = EXCLUDED.p95_error_px,
                    spread_cells = EXCLUDED.spread_cells,
                    azimuth_sectors = EXCLUDED.azimuth_sectors,
                    confidence = EXCLUDED.confidence,
                    reason = EXCLUDED.reason,
                    updated_at = now()
                """
            ),
            {
                "sid": str(session_id),
                "a": target_a,
                "b": target_b,
                "state": str(match.get("state") or "failed"),
                "inliers": int(match.get("inliers") or 0),
                "candidates": int(match.get("candidates") or 0),
                "ratio": float(match.get("inlierRatio") or 0.0),
                "median": float(match.get("medianErrorPx") or 0.0),
                "p95": float(match.get("p95ErrorPx") or 0.0),
                "spread": int(match.get("spreadCells") or 0),
                "sectors": int(match.get("azimuthSectors") or 0),
                "confidence": float(match.get("confidence") or 0.0),
                "reason": match.get("reason"),
            },
        )
        written += 1
    if written:
        _refresh_frame_status(session, session_id)
    session.commit()
    return written


def _refresh_frame_status(session: Session, session_id: uuid.UUID) -> None:
    """Recompute each frame's matching status from its verified edges.

    Computed in Python rather than as one large UPDATE…FROM: the aggregation is
    three lines here and the SQL equivalent needed two CTEs and a lateral join
    to express the same thing, which is a maintenance cost with no benefit at
    44 rows per session.
    """
    rows = session.execute(
        text(
            "SELECT target_a, target_b, state, confidence "
            "FROM fyp.capture_frame_matches WHERE session_id = :sid"
        ),
        {"sid": str(session_id)},
    ).mappings().all()

    strong: dict[int, int] = {}
    best_confidence: dict[int, float] = {}
    for row in rows:
        for target in (row["target_a"], row["target_b"]):
            confidence = float(row["confidence"] or 0.0)
            if confidence > best_confidence.get(target, 0.0):
                best_confidence[target] = confidence
            if row["state"] == "strong":
                strong[target] = strong.get(target, 0) + 1

    frames = session.execute(
        text("SELECT target_index FROM fyp.capture_frames WHERE session_id = :sid"),
        {"sid": str(session_id)},
    ).scalars().all()

    for target in frames:
        count = strong.get(target, 0)
        if count >= VERIFIED_CONNECTION_FLOOR:
            status = "verified"
        elif count > 0:
            status = "connected"
        elif target in best_confidence:
            status = "weak"
        else:
            status = "pending"
        session.execute(
            text(
                "UPDATE fyp.capture_frames "
                "SET matching_status = :status, matching_confidence = :confidence "
                "WHERE session_id = :sid AND target_index = :target"
            ),
            {
                "status": status,
                "confidence": best_confidence.get(target),
                "sid": str(session_id),
                "target": int(target),
            },
        )


def alignment_state(session: Session, session_id: uuid.UUID) -> dict[str, Any]:
    """Everything the capture screen and the admin panel read about alignment."""
    _require_session(session, session_id)
    matches = session.execute(
        text(
            "SELECT target_a, target_b, state, inliers, candidates, inlier_ratio, "
            "       median_error_px, p95_error_px, spread_cells, azimuth_sectors, "
            "       confidence, reason "
            "FROM fyp.capture_frame_matches WHERE session_id = :sid "
            "ORDER BY target_a, target_b"
        ),
        {"sid": str(session_id)},
    ).mappings().all()
    frames = session.execute(
        text(
            "SELECT target_index, matching_status, matching_confidence, "
            "       coverage_contribution "
            "FROM fyp.capture_frames WHERE session_id = :sid "
            "ORDER BY target_index"
        ),
        {"sid": str(session_id)},
    ).mappings().all()
    summary = session.execute(
        text("SELECT alignment_summary FROM fyp.capture_sessions WHERE id = :sid"),
        {"sid": str(session_id)},
    ).scalar()

    strong = [m for m in matches if m["state"] == "strong"]
    weak = [m for m in matches if m["state"] == "weak"]
    verified_targets = sorted(
        {m["target_a"] for m in strong} | {m["target_b"] for m in strong}
    )
    return {
        "sessionId": str(session_id),
        "verifiedConnections": len(strong),
        "weakConnections": len(weak),
        "failedConnections": len(matches) - len(strong) - len(weak),
        "verifiedTargets": verified_targets,
        "frames": [
            {
                "targetId": row["target_index"],
                "status": row["matching_status"] or "pending",
                "confidence": row["matching_confidence"],
                "coverageContribution": row["coverage_contribution"],
            }
            for row in frames
        ],
        "matches": [
            {
                "a": row["target_a"],
                "b": row["target_b"],
                "state": row["state"],
                "inliers": row["inliers"],
                "candidates": row["candidates"],
                "inlierRatio": row["inlier_ratio"],
                "medianErrorPx": row["median_error_px"],
                "p95ErrorPx": row["p95_error_px"],
                "spreadCells": row["spread_cells"],
                "azimuthSectors": row["azimuth_sectors"],
                "confidence": row["confidence"],
                "reason": row["reason"],
            }
            for row in matches
        ],
        "summary": summary,
    }


def save_alignment_summary(
    session: Session, *, session_id: uuid.UUID, summary: dict[str, Any]
) -> None:
    """Store the last full-session alignment result on the session row."""
    session.execute(
        text(
            "UPDATE fyp.capture_sessions "
            "SET alignment_summary = CAST(:summary AS jsonb), updated_at = now() "
            "WHERE id = :sid"
        ),
        {"summary": _json(summary), "sid": str(session_id)},
    )
    session.commit()


def save_coverage_contributions(
    session: Session,
    *,
    session_id: uuid.UUID,
    contributions: dict[int, float],
) -> None:
    """Record each photograph's share of the sphere, for the coverage panel."""
    for target_id, fraction in contributions.items():
        session.execute(
            text(
                "UPDATE fyp.capture_frames SET coverage_contribution = :value "
                "WHERE session_id = :sid AND target_index = :target"
            ),
            {"value": float(fraction), "sid": str(session_id), "target": int(target_id)},
        )
    session.commit()


def _json(value: Any) -> str:
    import json

    return json.dumps(value, separators=(",", ":"), default=str)


__all__ = [
    "VERIFIED_CONNECTION_FLOOR",
    "alignment_state",
    "authorize_supplementary_targets",
    "record_matches",
    "save_alignment_summary",
    "save_capture_plan",
    "save_coverage_contributions",
    "stored_plan",
]
