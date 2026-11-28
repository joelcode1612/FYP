"""The single backend rule book for capture-plan compatibility.

Plan 12 is the only active adaptive plan: every NEW session is created from its
persisted geometry and is validated against :mod:`sitewise.panorama.capture_plan`.
Older versions are not selectable capture modes. They exist only so a stored
session, its photographs and its panorama job can still be read or processed
without rewriting history.

Callers must not keep their own supported-version literals. Use the constants
and predicates here for session creation, plan validation and worker gating.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

from sitewise.panorama import capture_plan
from sitewise.panorama.legacy import plan_v11

#: Persisted identifier of the one canonical plan. The name stays "12" so an
#: existing session keeps its stored version and captured target identities.
CANONICAL_PLAN_VERSION: str = capture_plan.CANONICAL_PLAN_VERSION
CANONICAL_TARGET_COUNT: int = capture_plan.CANONICAL_TARGET_COUNT
#: A canonical session carries the 44 baseline targets and may later be
#: extended with at most target 45 (direct ceiling) and target 46 (direct
#: floor) when measured coverage authorises them. Nothing above this count is
#: a canonical session.
CANONICAL_MAX_TARGET_COUNT: int = capture_plan.CANONICAL_MAX_TARGET_COUNT
CANONICAL_SUPPLEMENTARY_TARGET_IDS: frozenset[int] = (
    capture_plan.CANONICAL_SUPPLEMENTARY_TARGET_IDS
)

#: Versions accepted for a NEW adaptive session. Plan 12 only: the retired
#: layouts are never offered as capture modes again.
ACTIVE_NEW_SESSION_VERSIONS: frozenset[str] = frozenset({CANONICAL_PLAN_VERSION})

#: Old sessions that may resolve an idempotent create replay so their already
#: captured photographs can still be handed off. This is a session-identity
#: compatibility path, not a plan-selection path: no new geometry is generated.
HISTORICAL_RETRY_VERSIONS: frozenset[str] = frozenset(
    {"1", "2", "3", "4", plan_v11.PLAN_V11_VERSION}
)

#: Old sessions whose completed frame set may still be processed. Processing
#: uses the geometry persisted with the session; where none exists, the only
#: fixed historical table consulted is the read-only V11 compatibility source.
HISTORICAL_PROCESSING_VERSIONS: frozenset[str] = frozenset(
    {"1", "2", "3", "4", "10", plan_v11.PLAN_V11_VERSION}
)

PROCESSABLE_VERSIONS: frozenset[str] = frozenset(
    ACTIVE_NEW_SESSION_VERSIONS | HISTORICAL_PROCESSING_VERSIONS
)

#: Versions that once had a selectable capture mode but no longer have an
#: implementation. Their stored records stay readable and processable where
#: listed above; they cannot start or continue a capture.
RETIRED_EXECUTION_VERSIONS: frozenset[str] = frozenset(
    {"5", "6", "7", "8", "9", "10"}
)

#: The only historical version with a fixed table a save request can still
#: refer to. Its target count was previously enforced at write time; that
#: behaviour is preserved here instead of being reimplemented in the service.
HISTORICAL_FIXED_TARGET_COUNTS: dict[str, int] = {
    plan_v11.PLAN_V11_VERSION: plan_v11.PLAN_V11_TARGET_COUNT,
}

#: Plans with no isolated zenith/nadir photograph. Canonical plan 12 belongs
#: here: its ±65° polar rings are oblique frames with real wall/ceiling bands.
#: The stitcher uses this rule only for a manifest that recorded no directions.
OBLIQUE_ONLY_VERSIONS: frozenset[str] = frozenset(
    {CANONICAL_PLAN_VERSION, "4", plan_v11.PLAN_V11_VERSION}
)


def normalize_version(version: str | int | None) -> str:
    """The stored version label, without whitespace or ``None`` ambiguity."""
    return str(version).strip() if version is not None else ""


def is_canonical_version(version: str | int | None) -> bool:
    return normalize_version(version) == CANONICAL_PLAN_VERSION


def is_active_new_session_version(version: str | int | None) -> bool:
    return normalize_version(version) in ACTIVE_NEW_SESSION_VERSIONS


def can_retry_historical_session(version: str | int | None) -> bool:
    return normalize_version(version) in HISTORICAL_RETRY_VERSIONS


def can_process_version(version: str | int | None) -> bool:
    return normalize_version(version) in PROCESSABLE_VERSIONS


def is_oblique_only_version(version: str | int | None) -> bool:
    return normalize_version(version) in OBLIQUE_ONLY_VERSIONS


def is_supplementary_target_id(target_id: int) -> bool:
    """Whether an id belongs to the optional direct-ceiling/floor targets."""
    return capture_plan.is_supplementary_target_id(target_id)


def is_canonical_target_count(count: int | None) -> bool:
    """Whether a frame/manifest count is a valid canonical session size."""
    try:
        value = int(count or 0)
    except (TypeError, ValueError):
        return False
    return CANONICAL_TARGET_COUNT <= value <= CANONICAL_MAX_TARGET_COUNT


def validate_plan_geometry(
    geometry: Iterable[Any], version: str | int | None
) -> list[str]:
    """Validate only the versions that own a fixed reference table.

    A historical session's stored geometry is authoritative. It is never
    compared against the canonical table, because doing so would reinterpret
    photographs that were captured under different geometry.
    """
    label = normalize_version(version)
    if label == CANONICAL_PLAN_VERSION:
        return capture_plan.validate_plan_geometry(geometry, label)
    if label == plan_v11.PLAN_V11_VERSION:
        return plan_v11.validate_plan_geometry(geometry, label)
    return []


def plan_summary(geometry: Iterable[Any], version: str | int | None) -> dict[str, Any] | None:
    """A report-only summary, or ``None`` when no fixed table owns the version."""
    label = normalize_version(version)
    if label == CANONICAL_PLAN_VERSION:
        return capture_plan.plan_summary(geometry, label)
    if label == plan_v11.PLAN_V11_VERSION:
        return plan_v11.plan_summary(geometry, label)
    return None


def _historical_v4_direction(target_id: int) -> tuple[float, float] | None:
    if not 1 <= target_id <= 44:
        return None
    if target_id <= 4:
        return float(((target_id - 1) * 90) % 360), 65.0
    if target_id <= 16:
        return float(((target_id - 5) * 30) % 360), 30.0
    if target_id <= 28:
        return float(((target_id - 17) * 30) % 360), 0.0
    if target_id <= 40:
        return float(((target_id - 29) * 30) % 360), -30.0
    return float(((target_id - 41) * 90) % 360), -65.0


def _historical_v3_direction(target_id: int) -> tuple[float, float] | None:
    if not 1 <= target_id <= 56:
        return None
    middle = tuple(float(((i * 20 + 180) % 360) - 180) for i in range(18))
    upper = tuple(float(((340 - i * 20 + 180) % 360) - 180) for i in range(18))
    if target_id <= 18:
        return middle[target_id - 1], 0.0
    if target_id == 19:
        return 0.0, 90.0
    if target_id <= 37:
        return upper[target_id - 20], 40.0
    if target_id <= 55:
        return middle[target_id - 38], -40.0
    return 0.0, -90.0


def _historical_38_direction(target_id: int, version: str) -> tuple[float, float] | None:
    if not 1 <= target_id <= 38:
        return None
    middle = (0, 30, 60, 90, 120, 150, 180, -150, -120, -90, -60, -30)
    upper = (-30, -60, -90, -120, -150, 180, 150, 120, 90, 60, 30, 0)
    pitch = 35.0 if version == "1" else 40.0
    if target_id <= 12:
        return float(middle[target_id - 1]), 0.0
    if target_id == 13:
        return 0.0, 90.0
    if target_id <= 25:
        return float(upper[target_id - 14]), pitch
    if target_id <= 37:
        return float(middle[target_id - 26]), -pitch
    return 0.0, -90.0


def target_direction(target_id: int, version: str | int | None) -> tuple[float, float] | None:
    """Read-only fallback for a manifest that recorded no target directions.

    The worker always prefers ``directions_from_geometry`` on the session's
    stored plan. This is used only when a historical session has no geometry.
    """
    label = normalize_version(version)
    if label == CANONICAL_PLAN_VERSION:
        row = capture_plan.target_by_id(target_id)
        return (row.yaw_deg, row.pitch_deg) if row is not None else None
    if label == plan_v11.PLAN_V11_VERSION:
        row = plan_v11.target_by_id(target_id)
        return (row.yaw_deg, row.pitch_deg) if row is not None else None
    if label == "4":
        return _historical_v4_direction(target_id)
    if label == "3":
        return _historical_v3_direction(target_id)
    if label in {"1", "2"}:
        return _historical_38_direction(target_id, label)
    return None


def directions_from_geometry(geometry: Iterable[Any] | None) -> dict[int, tuple[float, float]]:
    """The session's own persisted target directions, never derived from count."""
    result: dict[int, tuple[float, float]] = {}
    for row in geometry or ():
        if not isinstance(row, dict):
            continue
        try:
            target_id = int(row.get("targetId") or 0)
            yaw = float(row.get("yawDeg"))
            pitch = float(row.get("pitchDeg"))
        except (TypeError, ValueError):
            continue
        if target_id > 0 and math.isfinite(yaw) and math.isfinite(pitch):
            result[target_id] = (yaw, pitch)
    return result


__all__ = [
    "ACTIVE_NEW_SESSION_VERSIONS",
    "CANONICAL_MAX_TARGET_COUNT",
    "CANONICAL_PLAN_VERSION",
    "CANONICAL_SUPPLEMENTARY_TARGET_IDS",
    "CANONICAL_TARGET_COUNT",
    "HISTORICAL_FIXED_TARGET_COUNTS",
    "HISTORICAL_PROCESSING_VERSIONS",
    "HISTORICAL_RETRY_VERSIONS",
    "OBLIQUE_ONLY_VERSIONS",
    "PROCESSABLE_VERSIONS",
    "RETIRED_EXECUTION_VERSIONS",
    "can_process_version",
    "can_retry_historical_session",
    "directions_from_geometry",
    "is_active_new_session_version",
    "is_canonical_target_count",
    "is_canonical_version",
    "is_oblique_only_version",
    "is_supplementary_target_id",
    "normalize_version",
    "plan_summary",
    "target_direction",
    "validate_plan_geometry",
]
