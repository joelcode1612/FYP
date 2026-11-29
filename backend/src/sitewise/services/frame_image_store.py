"""PostgreSQL-first photograph-byte store for 360° capture frames.

The original bytes of every confirmed frame live in
``fyp.capture_frame_images`` (BYTEA, keyed 1:1 by ``capture_frames.id``) —
the PRIMARY source for panorama processing. Supabase Storage stays the
secondary exact-bytes copy and the recovery mechanism. There is NO
filesystem cache of photographs: the worker materialises verified bytes
into its own per-job scratch directory, which is temporary working state,
never a persistent cache.

Design rules enforced here:

* Binary retrieval is a separate bounded path — one primary-key BYTEA read
  per frame, never a join with metadata queries, never a whole-session
  binary scan.
* Every retrieval is verified (size + SHA-256 + identity of the frame row)
  before the caller may use the bytes. Invalid local bytes are never
  trusted; the Supabase copy is consulted instead.
* Supabase is only downloaded when PostgreSQL cannot supply VALID bytes —
  never as a redundant second read.
* When the Supabase copy verifies and the frame is confirmed locally, the
  bytes are restored into ``capture_frame_images`` (also the on-demand
  backward-compatibility path for historical Supabase-only rows).
* Retention cleanup is an explicit, operator-invoked function: only frames
  whose cloud copy is VERIFIED (``cloud_sync_status = 'synced'``) and older
  than the configured horizon are eligible; pending/failed/unknown states
  are always protected.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from sitewise.db.models.capture_360 import CaptureFrame, CaptureFrameImage
from sitewise.services import capture_storage

logger = logging.getLogger(__name__)

#: Cloud sync states stored on ``capture_frames.cloud_sync_status``.
CLOUD_SYNC_PENDING = "pending"
CLOUD_SYNC_SYNCED = "synced"
CLOUD_SYNC_FAILED = "failed"

#: States that must NEVER have their local bytes reclaimed by retention.
_PROTECTED_CLOUD_STATES = frozenset({None, CLOUD_SYNC_PENDING, CLOUD_SYNC_FAILED})


class FrameBytesUnavailable(Exception):
    """Neither PostgreSQL nor Supabase could supply verified bytes."""


@dataclass(frozen=True)
class FrameBytes:
    """Verified original bytes plus an honest account of where they came from."""

    data: bytes
    source: str  # "postgres" | "supabase"
    checksum_sha256: str
    content_type: str
    restored_from_supabase: bool


# ---------------------------------------------------------------------------
# Writes (upload endpoint + fallback restore)
# ---------------------------------------------------------------------------


def store_frame_image(
    session: Session,
    *,
    frame_id: uuid.UUID,
    data: bytes,
    checksum_sha256: str,
    content_type: str = "image/jpeg",
) -> bool:
    """Idempotently persist the original bytes alongside the frame row.

    Adds the caller's transaction — the upload endpoint commits this together
    with ``confirm_frame`` so metadata and bytes are consistent in ONE
    transaction. Returns ``True`` when a row was created or replaced;
    ``False`` when an identical row already existed (same checksum and size),
    in which case nothing is rewritten.
    """
    if len(data) > capture_storage.FRAME_MAX_BYTES:
        raise ValueError("Frame image exceeds the maximum accepted size.")
    existing = session.get(CaptureFrameImage, frame_id, populate_existing=True)
    if (
        existing is not None
        and existing.image_data
        and existing.checksum_sha256 == checksum_sha256
        and existing.size_bytes == len(data)
    ):
        return False
    if existing is None:
        record = CaptureFrameImage(
            frame_id=frame_id,
            image_data=data,
            checksum_sha256=checksum_sha256,
            content_type=content_type,
            size_bytes=len(data),
        )
    else:
        # A genuinely new capture for the same frame (safe recapture)
        # replaces the bytes in place; there is exactly one row per frame.
        record = existing
        record.image_data = data
        record.checksum_sha256 = checksum_sha256
        record.content_type = content_type
        record.size_bytes = len(data)
        record.updated_at = datetime.now(UTC)
    session.add(record)
    return True


def mark_cloud_synced(session: Session, *, frame_id: uuid.UUID) -> None:
    record = session.get(CaptureFrame, frame_id)
    if record is None:
        return
    record.cloud_sync_status = CLOUD_SYNC_SYNCED
    record.cloud_synced_at = datetime.now(UTC)
    record.cloud_sync_error = None
    session.add(record)


def mark_cloud_sync_failed(
    session: Session, *, frame_id: uuid.UUID, error: str
) -> None:
    record = session.get(CaptureFrame, frame_id)
    if record is None:
        return
    record.cloud_sync_status = CLOUD_SYNC_FAILED
    record.cloud_sync_error = (error or "cloud sync failed")[:500]
    session.add(record)


def mark_cloud_sync_pending(session: Session, *, frame_id: uuid.UUID) -> None:
    record = session.get(CaptureFrame, frame_id)
    if record is None:
        return
    record.cloud_sync_status = CLOUD_SYNC_PENDING
    record.cloud_sync_error = None
    session.add(record)


# ---------------------------------------------------------------------------
# Reads (panorama worker — the PG-first retrieval path)
# ---------------------------------------------------------------------------


def _valid_postgres_bytes(
    session: Session,
    *,
    frame: CaptureFrame,
    expected_checksum: str | None,
) -> bytes | None:
    """Bounded primary-key BYTEA read, verified before use.

    Verification is mandatory: the recorded size must match, and when the
    frame row carries a checksum the bytes must reproduce it. Any mismatch
    or decode-level inconsistency means the local copy is NOT trusted.
    """
    row = session.execute(
        select(CaptureFrameImage.image_data, CaptureFrameImage.size_bytes)
        .where(CaptureFrameImage.frame_id == frame.id)
    ).first()
    if row is None:
        return None
    data = bytes(row[0])
    if not data:
        return None
    if len(data) > capture_storage.FRAME_MAX_BYTES:
        logger.warning(
            "Frame %s local image exceeds the size limit; ignoring local copy.",
            frame.id,
        )
        return None
    if row[1] is not None and int(row[1]) != len(data):
        logger.warning(
            "Frame %s local image size mismatch (recorded %s, actual %d).",
            frame.id,
            row[1],
            len(data),
        )
        return None
    if not capture_storage.verify_checksum(data, expected_checksum or frame.checksum_sha256):
        logger.warning(
            "Frame %s local image failed its checksum; ignoring local copy.",
            frame.id,
        )
        return None
    return data


def _restore_from_supabase(
    session: Session,
    *,
    frame: CaptureFrame,
    storage_path: str,
    expected_checksum: str | None,
) -> bytes:
    """Download the Supabase copy, verify it, and restore the local BYTEA.

    This is also the backward-compatibility path for historical
    Supabase-only frames: population happens on demand, never as a bulk
    migration. Restoration is committed by the caller's transaction; if the
    caller runs without one, the caller commits explicitly.

    The restore UPDATES the frame's existing row when one is present (for
    example a retention-reclaimed row whose ``image_data`` is empty) and
    inserts only when no row exists. Two concurrent restorations cannot
    both insert: the write runs inside a savepoint, and the loser of an
    insert race re-reads the winner's row and updates it instead.
    """
    data = capture_storage.download(storage_path)
    if not capture_storage.verify_checksum(data, expected_checksum or frame.checksum_sha256):
        raise FrameBytesUnavailable(
            f"The cloud copy of the frame at {storage_path} does not match "
            "its recorded checksum."
        )
    checksum = (
        expected_checksum or frame.checksum_sha256 or capture_storage.sha256_hex(data)
    )
    try:
        # A savepoint keeps a lost insert race from poisoning the caller's
        # larger transaction: only this statement rolls back, and the row is
        # re-read afterwards.
        with session.begin_nested():
            store_frame_image(
                session,
                frame_id=frame.id,
                data=data,
                checksum_sha256=checksum,
                content_type="image/jpeg",
            )
    except IntegrityError:
        # The savepoint context manager already rolled the failed insert back,
        # leaving the caller's outer transaction intact. Another worker
        # restored this frame first: re-read its row and update it in place
        # under the original frame identity when the winner's copy differs.
        existing = session.get(CaptureFrameImage, frame.id, populate_existing=True)
        if (
            existing is None
            or not existing.image_data
            or existing.checksum_sha256 != checksum
            or existing.size_bytes != len(data)
        ):
            store_frame_image(
                session,
                frame_id=frame.id,
                data=data,
                checksum_sha256=checksum,
                content_type="image/jpeg",
            )
    return data


def fetch_verified_frame_bytes(
    session: Session,
    *,
    frame: CaptureFrame,
    storage_path: str,
    expected_checksum: str | None = None,
) -> FrameBytes:
    """PG-first verified retrieval with Supabase fallback.

    Never downloads from Supabase when a valid PostgreSQL copy exists.
    Raises [FrameBytesUnavailable] only when neither source can supply
    verified bytes — the worker treats that as a failed retrieval, not as a
    reason to stitch a partial session.
    """
    local = _valid_postgres_bytes(
        session, frame=frame, expected_checksum=expected_checksum
    )
    if local is not None:
        return FrameBytes(
            data=local,
            source="postgres",
            checksum_sha256=expected_checksum or frame.checksum_sha256 or "",
            content_type="image/jpeg",
            restored_from_supabase=False,
        )
    data = _restore_from_supabase(
        session, frame=frame, storage_path=storage_path, expected_checksum=expected_checksum
    )
    return FrameBytes(
        data=data,
        source="supabase",
        checksum_sha256=expected_checksum or frame.checksum_sha256 or "",
        content_type="image/jpeg",
        restored_from_supabase=True,
    )


def local_bytes_valid(
    session: Session,
    *,
    frame: CaptureFrame,
    expected_checksum: str | None = None,
) -> bool:
    """True when PostgreSQL holds bytes that verify against the checksum.

    The upload endpoint's retry path uses this to honour the handoff rule: a
    valid local copy means the device's bytes are never uploaded again — only
    a missing cloud object is retried.
    """
    return (
        _valid_postgres_bytes(
            session, frame=frame, expected_checksum=expected_checksum
        )
        is not None
    )


def postgres_frame_bytes(
    session: Session, *, frame: CaptureFrame
) -> bytes | None:
    """The verified local copy for cloud-sync retries (None when invalid)."""
    return _valid_postgres_bytes(
        session, frame=frame, expected_checksum=frame.checksum_sha256
    )


def postgres_frame_bytes_by_id(
    session: Session,
    *,
    frame_id: uuid.UUID,
    expected_checksum: str | None = None,
) -> bytes | None:
    """Bounded primary-key BYTEA read for callers that hold only the id.

    Same verification rules as every other retrieval: recorded size and
    checksum must match before the bytes may be used. Used by the
    background feature warm-up, which never needs the full frame row.
    """
    frame = session.get(CaptureFrame, frame_id)
    if frame is None:
        return None
    return _valid_postgres_bytes(
        session, frame=frame, expected_checksum=expected_checksum
    )


# ---------------------------------------------------------------------------
# Cloud-sync accounting (review/publish gate + honest reporting)
# ---------------------------------------------------------------------------


def cloud_sync_summary(session: Session, *, session_id: uuid.UUID) -> dict[str, Any]:
    """Counts of confirmed frames by cloud sync state for one session.

    Rows with NULL ``cloud_sync_status`` are historical Supabase-era frames:
    reported as ``unknown`` and resolved on demand by verifying Storage —
    never backfilled in bulk.
    """
    rows = session.execute(
        text(
            "SELECT COALESCE(cloud_sync_status, 'unknown'), count(*) "
            "FROM fyp.capture_frames "
            "WHERE session_id = :sid AND upload_status = 'confirmed' "
            "GROUP BY 1"
        ),
        {"sid": str(session_id)},
    ).all()
    summary: dict[str, Any] = {"confirmed": 0, "synced": 0}
    for state, count in rows:
        summary["confirmed"] += int(count)
        summary[str(state)] = int(count)
    # ``verified_cloud`` is the eligibility number for admin review and
    # publication: synced plus unknown-that-still-exists is resolved by the
    # caller's explicit Storage verification, never assumed here.
    summary["verified_cloud"] = int(summary.get(CLOUD_SYNC_SYNCED, 0))
    return summary


# ---------------------------------------------------------------------------
# Retention (configurable, operator-invoked, protection-state aware)
# ---------------------------------------------------------------------------


def cleanup_expired_frame_images(
    session: Session, *, retention_days: int
) -> int:
    """Reclaim BYTEA storage for frames whose cloud copy is verified.

    An explicit, operator-invoked maintenance function — nothing in the
    application calls it automatically. ``retention_days <= 0`` disables it
    entirely (keep every local copy). Eligibility requires ALL of:

    * ``cloud_sync_status = 'synced'`` (the Supabase objects were verified
      against their checksums at sync time) — pending, failed and NULL
      (unknown) rows are ALWAYS protected;
    * the local copy is older than the retention horizon.

    Returns the number of BYTEA payloads reclaimed (the row itself is kept
    with NULL ``image_data`` so the frame's history stays intact; the
    Supabase copy remains the recovery source).
    """
    if retention_days <= 0:
        return 0
    horizon = datetime.now(UTC) - timedelta(days=retention_days)
    rows = session.execute(
        text(
            "SELECT i.frame_id FROM fyp.capture_frame_images i "
            "JOIN fyp.capture_frames f ON f.id = i.frame_id "
            "WHERE f.cloud_sync_status = :synced "
            "AND i.updated_at < :horizon "
            "AND i.image_data IS NOT NULL"
        ),
        {"synced": CLOUD_SYNC_SYNCED, "horizon": horizon},
    ).all()
    reclaimed = 0
    for (frame_id,) in rows:
        record = session.get(CaptureFrameImage, frame_id)
        if record is None or record.image_data is None:
            continue
        record.image_data = b""
        record.updated_at = datetime.now(UTC)
        session.add(record)
        reclaimed += 1
    if reclaimed:
        logger.info(
            "Reclaimed %d expired frame images past the %d-day retention "
            "horizon (cloud copies verified).",
            reclaimed,
            retention_days,
        )
    return reclaimed
