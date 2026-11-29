"""Backend-managed Supabase synchronization for confirmed capture frames.

PostgreSQL (``fyp.capture_frame_images``) is the PRIMARY photograph store:
the upload endpoint acknowledges persistence the moment the frame row and
its BYTEA payload are committed, and THIS module performs the secondary
Supabase Storage copy independently — never inside an HTTP request.

Design rules:

* ONE synchronization implementation. The upload endpoint only records
  ``cloud_sync_status = 'pending'``; the durable sweep below does the
  network work.
* Durable across backend restarts: the sweep reads pending/failed states
  from ``capture_frames`` on every worker tick, so a process death mid
  transfer simply leaves the row pending and the next sweep retries it.
* Idempotent: a frame already ``synced`` is never re-uploaded; only the
  missing or failed cloud object at the frame's canonical
  ``storage_path`` is written, and the stored copy is verified against
  the frame's checksum afterwards.
* Transaction hygiene: the database session is closed before any network
  transfer and reopened only to record the outcome. No expensive
  transaction is held open across Supabase I/O.
* Bounded: at most ``FRAME_SYNC_SLOTS`` concurrent transfers and at most
  ``limit`` frames per sweep, with an in-process exponential backoff per
  frame so a permanently failing object cannot hammer Storage every tick.
  Backoff is deliberately in-memory only — durability lives in the DB
  states, so a restart always gets a fresh, bounded attempt.
* Historical frames whose ``cloud_sync_status`` is NULL (Supabase-era
  rows) are never backfilled in bulk; on-demand resolution stays the
  documented behaviour of the frame image store.
"""

from __future__ import annotations

import logging
import threading
import tempfile
import time
import uuid
from pathlib import Path

from sqlalchemy import text

from sitewise.db.models.capture_360 import CaptureFrame
from sitewise.db.session import Session, engine
from sitewise.services import capture_storage, frame_image_store

logger = logging.getLogger("sitewise.capture.cloud_sync")

#: At most this many Supabase transfers run concurrently process-wide.
FRAME_SYNC_SLOTS = threading.BoundedSemaphore(2)

#: Sweep bounds: frames per sweep and the in-memory backoff ladder.
DEFAULT_SWEEP_LIMIT = 4
_BACKOFF_BASE_SECONDS = 30.0
_BACKOFF_MAX_SECONDS = 600.0

_sync_backoff: dict[uuid.UUID, float] = {}
_backoff_lock = threading.Lock()


def _eligible(frame_id: uuid.UUID) -> bool:
    """True when the frame's in-process backoff window has elapsed."""
    with _backoff_lock:
        next_at = _sync_backoff.get(frame_id)
    return next_at is None or time.monotonic() >= next_at


def _record_outcome(frame_id: uuid.UUID, failed: bool) -> None:
    """Backoff only failures; a success clears any previous penalty."""
    with _backoff_lock:
        if failed:
            previous = _sync_backoff.get(frame_id)
            delay = _BACKOFF_BASE_SECONDS if previous is None else min(
                previous * 2.0, _BACKOFF_MAX_SECONDS
            )
            _sync_backoff[frame_id] = time.monotonic() + delay
        else:
            _sync_backoff.pop(frame_id, None)


def _transfer(storage_path: str, data: bytes, checksum: str) -> tuple[str, str | None]:
    """Upload the exact bytes to the frame's canonical cloud path and
    verify the stored copy. Pure network work — the caller holds NO open
    database transaction. Returns ``(status, error)``.
    """
    temp = tempfile.NamedTemporaryFile(prefix="fyp-sync-", suffix=".jpg", delete=False)
    path = Path(temp.name)
    try:
        with temp:
            temp.write(data)
            temp.flush()
        try:
            with FRAME_SYNC_SLOTS:
                capture_storage.upload_file(storage_path, path)
                stored = capture_storage.download(storage_path)
        except capture_storage.CaptureStorageUnavailable as exc:
            return frame_image_store.CLOUD_SYNC_FAILED, str(exc)
        except capture_storage.ObjectMissing as exc:
            return (
                frame_image_store.CLOUD_SYNC_FAILED,
                f"storage object missing: {exc}",
            )
        if not capture_storage.verify_checksum(stored, checksum):
            return (
                frame_image_store.CLOUD_SYNC_FAILED,
                "the stored cloud copy does not match the recorded checksum",
            )
        return frame_image_store.CLOUD_SYNC_SYNCED, None
    finally:
        path.unlink(missing_ok=True)


def sync_one_frame(frame_id: uuid.UUID) -> str:
    """Synchronize ONE confirmed frame from PostgreSQL to Supabase.

    Returns the resulting cloud sync status (or ``"skipped"`` when the
    frame disappeared, is already synced, or holds no valid local bytes).
    Each database contact is a short session; the transfer itself runs
    with no open transaction.
    """
    data: bytes | None = None
    checksum = ""
    storage_path = ""
    with Session(engine) as db:
        frame = db.get(CaptureFrame, frame_id)
        if frame is None or frame.upload_status != "confirmed":
            return "skipped"
        if frame.cloud_sync_status == frame_image_store.CLOUD_SYNC_SYNCED:
            return "skipped"
        data = frame_image_store.postgres_frame_bytes(db, frame=frame)
        if data is None:
            frame_image_store.mark_cloud_sync_failed(
                db,
                frame_id=frame.id,
                error="the PostgreSQL copy is missing or fails verification",
            )
            db.commit()
            return frame_image_store.CLOUD_SYNC_FAILED
        frame_image_store.mark_cloud_sync_pending(db, frame_id=frame.id)
        db.commit()
        checksum = frame.checksum_sha256 or ""
        storage_path = frame.storage_path

    status, error = _transfer(storage_path, data, checksum)

    with Session(engine) as db:
        if status == frame_image_store.CLOUD_SYNC_SYNCED:
            frame_image_store.mark_cloud_synced(db, frame_id=frame_id)
        else:
            frame_image_store.mark_cloud_sync_failed(
                db, frame_id=frame_id, error=error or "cloud sync failed"
            )
        db.commit()
    _record_outcome(frame_id, failed=status != frame_image_store.CLOUD_SYNC_SYNCED)
    return status


def drain_pending_cloud_sync(limit: int = DEFAULT_SWEEP_LIMIT) -> int:
    """One bounded sweep of confirmed frames awaiting cloud synchronization.

    Candidates are confirmed frames whose ``cloud_sync_status`` is
    ``pending`` or ``failed`` — exactly the states the upload endpoint
    records at persistence time and a previous sweep leaves behind on a
    failure. The newest frames are attempted first so an active capture
    reaches its cloud copy promptly; per-frame backoff suppresses frames
    that keep failing. Returns the number of frames whose status CHANGED
    to synced.
    """
    try:
        with Session(engine) as db:
            rows = db.execute(
                text(
                    "SELECT id FROM fyp.capture_frames "
                    "WHERE upload_status = 'confirmed' "
                    "AND cloud_sync_status IN (:pending, :failed) "
                    "AND checksum_sha256 IS NOT NULL "
                    "ORDER BY uploaded_at DESC NULLS LAST "
                    "LIMIT :cap"
                ),
                {
                    "pending": frame_image_store.CLOUD_SYNC_PENDING,
                    "failed": frame_image_store.CLOUD_SYNC_FAILED,
                    "cap": max(limit * 4, limit),
                },
            ).all()
        synced = 0
        attempted = 0
        for (frame_id,) in rows:
            if attempted >= limit:
                break
            if not _eligible(frame_id):
                continue
            attempted += 1
            try:
                if sync_one_frame(frame_id) == frame_image_store.CLOUD_SYNC_SYNCED:
                    synced += 1
            except Exception:  # noqa: BLE001 - one frame never kills the sweep
                logger.warning(
                    "Cloud sync failed for frame %s", frame_id, exc_info=True
                )
                _record_outcome(frame_id, failed=True)
        return synced
    except Exception:  # noqa: BLE001 - the sweep is background maintenance
        logger.warning("Cloud sync sweep failed", exc_info=True)
        return 0
