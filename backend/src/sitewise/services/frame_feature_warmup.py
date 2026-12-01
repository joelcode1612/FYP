"""Incremental feature preparation during capture (PostgreSQL-first).

Once a photograph is durably persisted in PostgreSQL, this module warms
the alignment feature cache for it on a single bounded background
thread, so the final panorama job spends its time on matching and
projection instead of re-detecting features for the whole session.

§6 adds a second bounded stage: after a frame is warmed, its candidate
pairs against already-captured neighbours are matched and persisted as
evidence rows (same ORB/SIFT cascade, same digests, same upsert the
capture ``/match`` endpoint uses) — so the backend prepares during capture
even when the device never calls the incremental endpoint, and pairs the
endpoint did verify are replayed from the existing evidence, never
recomputed.

Design rules:

* The extraction is the EXISTING implementation —
  ``alignment.features.extract_orb_features`` — and the cache key is the
  frame's content SHA-256, which is exactly the key the panorama worker's
  alignment pass looks up. Nothing is computed twice and nothing is
  stored twice; the cache under ``backend/var/alignment_cache`` stays
  derived data only. (The §4 single-flight also makes warm/extract ordering
  harmless: both paths coalesce onto one extraction per frame.)
* ORB (the primary detector) is pre-warmed. The SIFT fallback stays
  selective by design: it is escalated per hard pair at matching time
  (``matching.verify_pair_cascaded``), and pre-warming it for every frame
  would spend the bounded worker's budget on the rare path.
* Bytes are read PostgreSQL-first in short sessions and staged in
  temporary files that are deleted immediately after use — this is
  working state for the extractor, never a photograph cache.
* Bounded: one thread per stage, small queues, duplicates dropped.
  Pairs whose evidence already validates are skipped, so the endpoint's
  work is never duplicated. A slow capture simply drains between
  photographs.
* Best effort by contract: every failure is logged and swallowed, and a
  broken OpenCV install disables both workers instead of erroring uploads.
  The final job re-extracts and re-matches anything missing — warm-up is
  an optimisation, never a correctness input.
"""

from __future__ import annotations

import logging
import queue
import shutil
import tempfile
import threading
from dataclasses import replace
from pathlib import Path

from sitewise.db.session import Session, engine
from sitewise.services import frame_image_store

logger = logging.getLogger("sitewise.capture.feature_warmup")

#: Queue bound. A capture produces at most one photograph every few
#: seconds and extraction is tens of milliseconds, so this never fills in
#: practice; the bound exists so a pathological backlog is droppable.
_WARMUP_QUEUE_MAX = 32
#: Pair-precompute queue bound: one entry per captured frame, drained at
#: matching speed (slower than extraction), so the cap is smaller.
_MATCH_QUEUE_MAX = 8

_queue: "queue.Queue[tuple[object, str]]" = queue.Queue(maxsize=_WARMUP_QUEUE_MAX)
_pending: set[object] = set()
_match_queue: "queue.Queue[tuple[object, int]]" = queue.Queue(maxsize=_MATCH_QUEUE_MAX)
_pending_matches: set[tuple[object, int]] = set()
_pending_lock = threading.Lock()
_thread: threading.Thread | None = None
_match_thread: threading.Thread | None = None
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


def submit_pair_match(session_id: object, target_index: int) -> None:
    """§6: queue a bounded pair precompute for one freshly captured frame.

    Non-blocking and best effort, mirroring :func:`submit`. The precompute
    runs on its own thread so matching never delays feature extraction.
    """
    global _match_thread
    if _disabled:
        return
    key = (session_id, int(target_index))
    with _pending_lock:
        if key in _pending_matches:
            return
        _pending_matches.add(key)
        try:
            _match_queue.put_nowait(key)
        except queue.Full:
            try:
                _match_queue.get_nowait()  # drop the oldest pending submission
            except queue.Empty:
                pass
            try:
                _match_queue.put_nowait(key)
            except queue.Full:  # pragma: no cover - single consumer thread
                _pending_matches.discard(key)
                return
    with _start_lock:
        if _match_thread is None or not _match_thread.is_alive():
            _match_thread = threading.Thread(
                target=_run_matches, name="frame-pair-precompute", daemon=True
            )
            _match_thread.start()


def _run_matches() -> None:
    while True:
        key = _match_queue.get()
        with _pending_lock:
            _pending_matches.discard(key)
        try:
            _precompute_pairs(*key)
        except Exception:  # noqa: BLE001 - precompute never fails an upload
            logger.warning(
                "Pair precompute failed for %s", key, exc_info=True
            )


def _precompute_pairs(session_id: object, target_index: int) -> None:
    """Match and persist one new frame's candidate pairs during capture.

    Runs the same ORB/SIFT cascade as the capture ``/match`` endpoint and
    persists the verdicts with the same evidence stamps, so the panorama
    worker can replay them (§5). Pairs whose evidence already validates are
    skipped — the endpoint's results are replayed, never recomputed — and
    only the candidate photographs are staged from PostgreSQL. Single frame
    at a time; best effort by contract.
    """
    global _disabled
    from sitewise.panorama.alignment import (
        DEFAULT_THRESHOLDS,
        PairFrame,
        candidate_pairs,
        frame_geometry_digest,
        match_config_digest,
        match_new_frame,
        pairs_for_frame,
    )
    from sitewise.services import capture_alignment_service
    from sitewise.services import capture_session_service as svc

    with Session(engine) as db:
        session_row = svc.get_capture_session(db, session_id)
        if session_row is None or session_row.capture_mode not in svc.BACKEND_STITCH_MODES:
            return
        frames = [
            frame
            for frame in svc.list_capture_frames(db, session_id)
            if frame.upload_status == "confirmed"
        ]
    target = next(
        (frame for frame in frames if frame.target_index == target_index), None
    )
    if target is None:
        return

    inputs: dict[int, object] = {}
    for frame in frames:
        item = capture_alignment_service.alignment_input_for_frame(frame)
        if item is not None:
            inputs[frame.target_index] = item
    if target_index not in inputs:
        return
    planner_frames = [
        PairFrame(target_id=item.target_id, rotation=item.rotation, camera=item.camera)
        for item in inputs.values()
    ]
    candidate_partners = {
        (pair.second if pair.first == target_index else pair.first)
        for pair in pairs_for_frame(candidate_pairs(planner_frames), target_index)
    }
    if not candidate_partners:
        return

    checksums = {
        frame.target_index: frame.checksum_sha256
        for frame in frames
        if frame.checksum_sha256
    }
    geometry = {
        target_id: frame_geometry_digest(item) for target_id, item in inputs.items()
    }
    config_digest = match_config_digest(DEFAULT_THRESHOLDS)
    plan_digest = capture_alignment_service.plan_geometry_digest(
        getattr(session_row, "plan_geometry", None) or []
    )
    with Session(engine) as db:
        evidence = capture_alignment_service.load_match_evidence(
            db,
            session_id=session_row.id,
            frame_checksums=checksums,
            frame_geometry=geometry,
            match_config_sha256=config_digest,
            plan_geometry_sha256=plan_digest,
        )
    todo = {
        other
        for other in candidate_partners
        if tuple(sorted((target_index, other))) not in evidence
    }
    if not todo:
        return

    work_dir = Path(tempfile.mkdtemp(prefix="fyp-warm-pairs-"))
    try:
        needed = {target_index} | todo
        staged: dict[int, Path] = {}
        for frame in frames:
            if frame.target_index not in needed:
                continue
            with Session(engine) as frame_db:
                data = frame_image_store.fetch_verified_frame_bytes(
                    frame_db,
                    frame=frame,
                    storage_path=frame.storage_path,
                    expected_checksum=frame.checksum_sha256,
                ).data
                frame_db.commit()
            path = work_dir / f"frame_{frame.target_index:02d}.jpg"
            path.write_bytes(data)
            staged[frame.target_index] = path
        resolved = []
        for target_id, item in inputs.items():
            if target_id in staged:
                resolved.append(replace(item, image_path=str(staged[target_id])))
            else:
                resolved.append(item)
        new_frame = next(i for i in resolved if i.target_id == target_index)
        accepted = [i for i in resolved if i.target_id != target_index]
        result = match_new_frame(new_frame, accepted, partner_ids=todo)
        rows = capture_alignment_service.evidence_rows(
            (
                (target_index, other_id, verdict)
                for other_id, verdict in result.verdicts
            ),
            checksums=checksums,
            geometry=geometry,
            match_config_sha256=config_digest,
            plan_geometry_sha256=plan_digest,
        )
        if rows:
            with Session(engine) as db:
                capture_alignment_service.record_matches(
                    db, session_id=session_row.id, matches=rows
                )
    except RuntimeError as exc:
        # OpenCV missing: neither stage can run in this deployment.
        _disabled = True
        logger.warning("Pair precompute disabled: %s", exc)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
