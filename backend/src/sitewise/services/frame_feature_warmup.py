"""Incremental feature preparation during capture (PostgreSQL-first).

Once a photograph is durably persisted in PostgreSQL, this module warms
the alignment feature cache for it on a single bounded background
thread, so the final panorama job spends its time on matching and
projection instead of re-detecting features for the whole session.

Design rules:

* The extraction is the EXISTING implementation —
  ``alignment.features.extract_orb_features`` — and the cache key is the
  frame's content SHA-256, which is exactly the key the panorama worker's
  alignment pass looks up. Nothing is computed twice and nothing is
  stored twice; the cache under ``backend/var/alignment_cache`` stays
  derived data only.
* ORB (the primary detector) is pre-warmed. The SIFT fallback stays
  selective by design: it is escalated per hard pair at matching time
  (``matching.verify_pair_cascaded``), and pre-warming it for every frame
  would spend the bounded worker's budget on the rare path.
* Bytes are read from PostgreSQL in a short session and staged in a
  temporary file that is deleted immediately after extraction — this is
  working state for the extractor, never a photograph cache.
* Bounded: one worker thread, a small queue, and duplicate submissions
  for the same frame are dropped. Extraction cost is ~25 ms per
  megapixel (ORB); a slow capture simply drains between photographs and
  the queue is capped so a burst can never accumulate unbounded work.
* Best effort by contract: every failure is logged and swallowed, and a
  broken OpenCV install disables the worker instead of erroring uploads.
  The final job re-extracts anything missing — warm-up is an
  optimisation, never a correctness input.
"""

from __future__ import annotations

import logging
import queue
import tempfile
import threading
from pathlib import Path

from sitewise.db.session import Session, engine
from sitewise.services import frame_image_store

logger = logging.getLogger("sitewise.capture.feature_warmup")

#: Queue bound. A capture produces at most one photograph every few
#: seconds and extraction is tens of milliseconds, so this never fills in
#: practice; the bound exists so a pathological backlog is droppable.
_WARMUP_QUEUE_MAX = 32

_queue: "queue.Queue[tuple[object, str]]" = queue.Queue(maxsize=_WARMUP_QUEUE_MAX)
_pending: set[object] = set()
_pending_lock = threading.Lock()
_thread: threading.Thread | None = None
_start_lock = threading.Lock()
_disabled = False


def submit(frame_id: object, checksum: str) -> None:
    """Queue one persisted frame for background ORB extraction.

    Non-blocking and best effort: a full queue drops the oldest pending
    submission (the final job re-extracts anything missing), and a frame
    already queued is not queued twice.
    """
    global _thread
    if _disabled or not checksum:
        return
    with _pending_lock:
        if frame_id in _pending:
            return
        _pending.add(frame_id)
        try:
            _queue.put_nowait((frame_id, checksum))
        except queue.Full:
            try:
                _queue.get_nowait()  # drop the oldest pending submission
            except queue.Empty:
                pass
            try:
                _queue.put_nowait((frame_id, checksum))
            except queue.Full:  # pragma: no cover - single consumer thread
                _pending.discard(frame_id)
                return
    with _start_lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(
                target=_run, name="frame-feature-warmup", daemon=True
            )
            _thread.start()


def _run() -> None:
    while True:
        frame_id, checksum = _queue.get()
        with _pending_lock:
            _pending.discard(frame_id)
        try:
            _warm_one(frame_id, checksum)
        except Exception:  # noqa: BLE001 - warm-up never fails an upload
            logger.warning(
                "Feature warm-up failed for frame %s", frame_id, exc_info=True
            )


def _warm_one(frame_id: object, checksum: str) -> None:
    from sitewise.panorama.alignment import features

    with Session(engine) as db:
        bytes_data = frame_image_store.postgres_frame_bytes_by_id(
            db, frame_id=frame_id, expected_checksum=checksum
        )
    if not bytes_data:
        return
    temp = tempfile.NamedTemporaryFile(prefix="fyp-warm-", suffix=".jpg", delete=False)
    path = Path(temp.name)
    try:
        with temp:
            temp.write(bytes_data)
            temp.flush()
        try:
            features.extract_orb_features(path, content_sha256=checksum)
        except RuntimeError as exc:
            # OpenCV missing: warm-up cannot run in this deployment. The
            # worker's alignment pass reports the real problem if it ever
            # matters; disabling here keeps uploads untouched.
            global _disabled
            _disabled = True
            logger.warning("Feature warm-up disabled: %s", exc)
    finally:
        path.unlink(missing_ok=True)
