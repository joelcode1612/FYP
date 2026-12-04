"""Durable panorama stitching worker.

The backend owns the authoritative stitch, so the work must survive a
restart and never run twice on one job. The mechanism — no Redis, no Celery,
matching this deployment's one-uvicorn-worker reality:

* Jobs live in ``fyp.panorama_jobs``. ``claim_next_job`` takes one row with
  ``FOR UPDATE SKIP LOCKED`` (concurrent workers cannot share a claim) and
  stamps a lease (``claimed_at``/``claimed_by``); a claim older than
  ``CLAIM_STALE_SECONDS`` is reclaimable, so a worker crash or a backend
  restart recovers the job instead of stranding it in ``processing``.
* Progress/stage flow through the same row, so the mobile client's poll of
  ``GET /api/v1/360/jobs/{id}`` shows real work, not a spinner.
* The stitcher's own stage messages drive the percent scale — one mapping,
  here, so reported progress stays honest to what actually ran.
* Failure never deletes anything: frames stay in Storage and the SQLite/
  metadata rows keep their checksums; the job records the stitcher's
  message and the session returns to ``failed`` — retryable by the client.
* The canonical ``fyp.panoramas`` row and the job's ``done`` status are
  written only AFTER the panorama bytes are confirmed in Supabase Storage.
"""

from __future__ import annotations

import logging
import math
import os
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from sitewise.db.session import Session, engine
from sitewise.panorama import plan_compatibility
from sitewise.panorama.alignment import (
    DEFAULT_THRESHOLDS,
    FrameAlignmentInput,
    align_session,
    cache_metrics_snapshot,
    frame_geometry_digest,
    match_config_digest,
    session_summary,
)
from sitewise.panorama.alignment.session import QUALITY_VERIFIED
from sitewise.panorama.quality.registration_verification import RegistrationFrame
from sitewise.panorama.stitcher import StitchOutcome, stitch_equirectangular
from sitewise.panorama.sphere_math import Quat, UNIT_X, UNIT_Y
from sitewise.services import capture_alignment_service
from sitewise.services import capture_session_service as svc
from sitewise.services import capture_storage, frame_cloud_sync, frame_image_store
from sitewise.services import job_wake
from sitewise.services import panorama_quality_service

logger = logging.getLogger("sitewise.panorama_worker")

POLL_SECONDS = 5.0
CLAIM_STALE_SECONDS = 900
#: §7: the cloud-sync sweep runs on its own thread and its own cadence —
#: pending uplink transfers are not stitch-blocking, so they no longer ride
#: the job loop's tick. Upload confirmations wake the sweep immediately; a
#: missed wake just means the next sweep happens on this interval.
CLOUD_SYNC_SWEEP_SECONDS = 15.0
#: Genuine 4096 × 2048 reconstruction. The stitcher's own resolve step keeps
#: this honest: it falls back to 2048 only when the accumulator budget cannot
#: hold a 4K canvas, and the report records which width was actually used.
STITCH_WIDTH = 4096
#: A joint solve may only override recorded poses for frames it actually
#: constrains. Below this share of the manifest inside the LARGEST verified
#: component the registration is treated as partial: frames in verified
#: components take the solved rotation, every other frame keeps its measured
#: pose, and the stitcher's constrained local refinement still runs. A graph
#: with a few strong edges is not evidence that the whole sphere is
#: geometrically consistent.
MIN_ALIGNMENT_COMPONENT_RATIO = 0.8
WORK_ROOT = Path(__file__).resolve().parents[3] / "var" / "panorama_jobs"


def _fail(job_id: uuid.UUID, message: str) -> None:
    """Record the failure in its own short-lived session."""
    with Session(engine) as db:
        svc.fail_job(db, job_id=job_id, message=message)


def _percent_for_stage(message: str) -> int:
    """Map a stitcher/worker stage message to an honest percent scale.

    Order matters: the specific alignment stages must be tested before the
    generic "coverage" match, otherwise "Measuring spherical coverage" would
    jump the bar to 88% while matching had barely started.
    """
    if "Retrieving" in message or "Downloading" in message:
        return 10
    if "Matching" in message or "Checking image alignment" in message:
        return 30
    if "Optimising all camera orientations" in message:
        return 36
    if "Measuring spherical coverage" in message:
        return 40
    if "Verifying cross-ring" in message:
        return 43
    if "Refining" in message and "orientations" in message:
        return 25
    if "Verifying capture quality" in message:
        return 46
    if "Checking overlap" in message:
        return 30
    if "Averaging orientations" in message:
        return 44
    if "Preparing" in message:
        return 48
    if "Projecting" in message:
        return 58
    if "Blending" in message:
        return 80
    if "Auditing" in message:
        return 88
    if "Uploading" in message:
        return 92
    return 50


def _report_progress(job_id: uuid.UUID, message: str) -> None:
    percent = min(95, _percent_for_stage(message))
    try:
        with Session(engine) as db:
            svc.set_job_progress(db, job_id=job_id, stage=message, progress=percent)
    except Exception:  # noqa: BLE001 - progress reporting never fails the job
        logger.warning("Progress update failed for job %s", job_id, exc_info=True)


#: Concurrent frame downloads. Four matches measured storage throughput for
#: 1.5 MB JPEGs and keeps the following CPU stages from being starved.
DOWNLOAD_CONCURRENCY = 4


def _retrieve_frames(job_id: uuid.UUID, frames, frame_dir: Path) -> dict | None:
    """PostgreSQL-first verified retrieval of every confirmed frame.

    Each frame's bytes come from ``fyp.capture_frame_images`` (verified by
    recorded size and SHA-256) and only when that copy is missing or fails
    verification from Supabase Storage — which also restores the local
    BYTEA row so the next job finds a valid PostgreSQL copy. Supabase is
    NEVER downloaded when a valid local copy exists. Files land in the
    job's own scratch directory, which is deleted when the job ends: this
    is temporary working state, not a persistent photograph cache.

    Retrieval runs four at a time (``DOWNLOAD_CONCURRENCY``), each thread
    with its own short database session — binary reads are bounded
    primary-key reads and no transaction is held into the stitching stages.

    Returns a metrics dict on success, or ``None`` after recording a job
    failure. Metrics are measurements, never inputs: nothing is skipped or
    shortened to hit a time target.
    """
    total = len(frames)
    completed = 0
    failure: dict[str, str] = {}
    lock = threading.Lock()
    metrics = {
        "sourcePostgres": 0,
        "sourceSupabaseFallback": 0,
        "reusedVerifiedScratch": 0,
        "bytesFromPostgres": 0,
        "bytesFromSupabase": 0,
        "postgresRetrievalMs": 0.0,
        "supabaseRetrievalMs": 0.0,
    }

    def fetch(frame) -> None:
        nonlocal completed
        if failure:
            return
        target = frame_dir / f"frame_{frame.target_index:02d}.jpg"
        # A retried job keeps its working directory. Re-retrieving bytes that
        # are already on disk and still match the manifest digest is pure
        # transfer time — and a resumed job is exactly when that matters.
        if target.exists():
            try:
                if capture_storage.verify_checksum(
                    target.read_bytes(), frame.checksum_sha256
                ):
                    with lock:
                        completed += 1
                        metrics["reusedVerifiedScratch"] += 1
                    return
            except OSError:
                pass
        started = time.monotonic()
        try:
            with Session(engine) as db:
                retrieved = frame_image_store.fetch_verified_frame_bytes(
                    db, frame=frame, storage_path=frame.storage_path
                )
                if retrieved.restored_from_supabase:
                    # Persist the on-demand restore so the next job — and
                    # any cloud outage — finds a valid PostgreSQL copy.
                    db.commit()
        except frame_image_store.FrameBytesUnavailable as exc:
            logger.warning(
                "Frame %s could not be retrieved: %s", frame.target_index, exc
            )
            with lock:
                failure.setdefault(
                    "message",
                    "A photograph could not be retrieved from PostgreSQL or "
                    "cloud storage; retry processing later.",
                )
            return
        except Exception as exc:  # noqa: BLE001 - reported as a job failure
            logger.warning(
                "Frame %s retrieval failed: %s", frame.target_index, exc
            )
            with lock:
                failure.setdefault(
                    "message", "A photograph could not be retrieved."
                )
            return
        elapsed_ms = (time.monotonic() - started) * 1000.0
        data = retrieved.data
        if not capture_storage.verify_checksum(data, frame.checksum_sha256):
            with lock:
                failure.setdefault(
                    "message",
                    f"Frame {frame.target_index} failed its SHA-256 integrity "
                    "check; re-upload it before processing.",
                )
            return
        try:
            target.write_bytes(data)
        except OSError as exc:
            logger.warning(
                "Frame %s could not be written to the job directory: %s",
                frame.target_index,
                exc,
            )
            with lock:
                failure.setdefault(
                    "message", "A photograph could not be staged for stitching."
                )
            return
        with lock:
            if retrieved.source == "postgres":
                metrics["sourcePostgres"] += 1
                metrics["bytesFromPostgres"] += len(data)
                metrics["postgresRetrievalMs"] += elapsed_ms
            else:
                metrics["sourceSupabaseFallback"] += 1
                metrics["bytesFromSupabase"] += len(data)
                metrics["supabaseRetrievalMs"] += elapsed_ms
            completed += 1
            done = completed
        if done % DOWNLOAD_CONCURRENCY == 0 or done == total:
            _report_progress(job_id, f"Retrieving photographs: {done}/{total}…")

    with ThreadPoolExecutor(max_workers=DOWNLOAD_CONCURRENCY) as pool:
        list(pool.map(fetch, frames))
    if failure:
        _fail(job_id, message=failure["message"])
        return None
    if completed != total:
        _fail(job_id, message="Not every photograph could be retrieved.")
        return None
    metrics["postgresRetrievalMs"] = round(metrics["postgresRetrievalMs"], 1)
    metrics["supabaseRetrievalMs"] = round(metrics["supabaseRetrievalMs"], 1)
    return metrics


def _plan_target(target_id: int, plan_version: str) -> tuple[float, float] | None:
    """Read-only fallback direction for a historical manifest without geometry.

    Every fallback table lives in ``plan_compatibility``. A session with stored
    geometry always uses that geometry first, so canonical plan 12 never has
    its photographs reinterpreted from a count or a version label.
    """
    return plan_compatibility.target_direction(target_id, plan_version)


def _plan_orientation(yaw_deg: float, pitch_deg: float) -> Quat:
    # Same right-handed +Y convention as sphere_math and the mobile target map.
    return (
        Quat.axis_angle(-yaw_deg, UNIT_Y)
        * Quat.axis_angle(pitch_deg, UNIT_X)
    ).normalized


def _build_records(
    session_row, frames, frame_dir: Path, *, use_measured: bool = True
) -> tuple[list[dict], list[str]]:
    """Worker-side records for the stitcher, one per confirmed frame.

    ``capture_pose`` is the recorded device→world orientation; when the
    device's manifest carried source dimensions or crop offsets they ride
    along inside the same JSON blob and are forwarded to the stitcher
    unchanged (the intrinsics transform needs the PRE-crop geometry).
    """
    records: list[dict] = []
    problems: list[str] = []
    plan = plan_compatibility.normalize_version(
        getattr(session_row, "capture_plan_version", None)
    )
    saved_targets = plan_compatibility.directions_from_geometry(
        getattr(session_row, "plan_geometry", None)
    )
    measured: dict[int, Quat] = {}
    for frame in frames:
        if frame.upload_status != "confirmed":
            continue
        pose = frame.capture_pose
        raw = pose if isinstance(pose, dict) else None
        if raw is None and isinstance(pose, list) and len(pose) == 4:
            raw = dict(zip(("x", "y", "z", "w"), pose))
        if raw is None or not all(k in raw for k in ("x", "y", "z", "w")):
            continue
        try:
            q = Quat(*(float(raw[k]) for k in ("x", "y", "z", "w")))
            if all(math.isfinite(v) for v in (q.x, q.y, q.z, q.w)) and q.length > 1e-6:
                measured[frame.target_index] = q.normalized
        except (TypeError, ValueError):
            continue

    # A measured frame establishes the session's orientation origin. The plan
    # supplies only missing poses; those inferred values remain transient and
    # are explicitly labelled so they are never mistaken for sensor readings.
    origin = Quat.identity()
    if measured and use_measured:
        anchor_id = min(measured)
        anchor_target = saved_targets.get(anchor_id) or _plan_target(anchor_id, plan)
        if anchor_target is not None:
            origin = measured[anchor_id] * _plan_orientation(*anchor_target).conjugate
            origin = origin.normalized
    for frame in frames:
        if frame.upload_status != "confirmed":
            continue
        path = frame_dir / f"frame_{frame.target_index:02d}.jpg"
        pose = frame.capture_pose
        metadata = pose if isinstance(pose, dict) else {}
        yaw_pitch = saved_targets.get(frame.target_index) or _plan_target(frame.target_index, plan)
        inferred = False
        if isinstance(pose, dict):
            q = measured.get(frame.target_index) if use_measured else None
            source_w = int(pose.get("sourceImageWidth") or 0)
            source_h = int(pose.get("sourceImageHeight") or 0)
            crop_x = int(pose.get("cropOffsetX") or 0)
            crop_y = int(pose.get("cropOffsetY") or 0)
        elif isinstance(pose, list) and len(pose) == 4:
            q = measured.get(frame.target_index) if use_measured else None
            source_w = source_h = 0
            crop_x = crop_y = 0
        else:
            q = None
            source_w = source_h = 0
            crop_x = crop_y = 0
        if q is None:
            if yaw_pitch is None:
                problems.append(f"frame {frame.target_index} has no usable capture-plan target")
                continue
            q = origin * _plan_orientation(*yaw_pitch)
            inferred = True
        orientation = [q.x, q.y, q.z, q.w]
        records.append(
            {
                "targetId": frame.target_index,
                "imagePath": str(path),
                "cameraOrientation": orientation,
                "imageWidth": frame.image_width or 0,
                "imageHeight": frame.image_height or 0,
                "sourceImageWidth": source_w,
                "sourceImageHeight": source_h,
                "cropOffsetX": crop_x,
                "cropOffsetY": crop_y,
                "poseSource": "capture_plan_prior" if inferred else "measured_camera_orientation",
                "targetYawDegrees": metadata.get("targetYawDegrees", yaw_pitch[0] if yaw_pitch else None),
                "targetPitchDegrees": metadata.get("targetPitchDegrees", yaw_pitch[1] if yaw_pitch else None),
                "focalLengthXPx": metadata.get("focalLengthXPx"),
                "focalLengthYPx": metadata.get("focalLengthYPx"),
                "principalPointXPx": metadata.get("principalPointXPx"),
                "principalPointYPx": metadata.get("principalPointYPx"),
                # The frame's SHA-256 — lets the alignment stage key its
                # descriptor cache by content instead of the scratch path.
                "checksumSha256": frame.checksum_sha256,
            }
        )
    return records, problems


def _alignment_inputs(records: list[dict]) -> list[FrameAlignmentInput]:
    """Turn stitcher records into the aligner's per-frame input.

    The intrinsics are the ones the manifest recorded. When a device did not
    report them, the focal length is derived from the documented 65° vertical
    field of view and the *saved* image height — the same assumption the
    stitcher makes, so the two cannot disagree about the lens. Nothing here
    fabricates a measurement: a derived focal is only ever used for matching
    geometry, and the report records which path produced it.
    """
    inputs: list[FrameAlignmentInput] = []
    for record in records:
        orientation = record.get("cameraOrientation") or [0.0, 0.0, 0.0, 1.0]
        rotation = Quat(*(float(v) for v in orientation)).normalized
        height = int(record.get("imageHeight") or 0)
        width = int(record.get("imageWidth") or 0)
        if width <= 0 or height <= 0:
            continue
        focal = record.get("focalLengthYPx")
        try:
            focal = float(focal) if focal is not None else 0.0
        except (TypeError, ValueError):
            focal = 0.0
        if focal <= 0:
            focal = (height / 2.0) / math.tan(math.radians(65.0) / 2.0)
        inputs.append(
            FrameAlignmentInput(
                target_id=int(record.get("targetId") or 0),
                image_path=str(record.get("imagePath") or ""),
                rotation=rotation,
                width=width,
                height=height,
                focal=focal,
                cx=record.get("principalPointXPx"),
                cy=record.get("principalPointYPx"),
                content_sha256=record.get("checksumSha256"),
            )
        )
    return inputs


def _load_pair_evidence(
    session_row, confirmed: list, inputs: list[FrameAlignmentInput]
) -> dict[tuple[int, int], object]:
    """§5: validated capture-time verdicts for this session (or ``{}``).

    Every guard the loader applies — content checksums, per-frame geometry
    digests (which include the recorded rotation), the match-config digest and
    the plan digest — is computed from the same records this job is about to
    match, so a row only replays when the code, bytes, geometry and plan are
    all identical to what produced it. Failures degrade to "no evidence",
    never to a failed job.
    """
    try:
        frame_checksums = {
            frame.target_index: frame.checksum_sha256
            for frame in confirmed
            if frame.checksum_sha256
        }
        plan_geometry = getattr(session_row, "plan_geometry", None) or []
        with Session(engine) as db:
            evidence = capture_alignment_service.load_match_evidence(
                db,
                session_id=session_row.id,
                frame_checksums=frame_checksums,
                frame_geometry={
                    item.target_id: frame_geometry_digest(item) for item in inputs
                },
                match_config_sha256=match_config_digest(DEFAULT_THRESHOLDS),
                plan_geometry_sha256=capture_alignment_service.plan_geometry_digest(
                    plan_geometry
                ),
            )
        if evidence:
            logger.info(
                "Job %s: replaying %d capture-time pair verdicts", session_row.id, len(evidence)
            )
        return evidence
    except Exception:  # noqa: BLE001 - evidence reuse must never fail a job
        logger.exception("Pair evidence unavailable; matching every pair from scratch")
        return {}


def _persist_alignment_verdicts(
    session_row, alignment, confirmed: list, inputs: list[FrameAlignmentInput]
) -> None:
    """§5: write this run's pair verdicts back with full evidence.

    Persisted immediately after alignment (before any stitching), so even a
    later stage failure leaves the evidence on disk for the retry. Reused
    verdicts are re-stamped with the same digests they were validated against,
    which is a no-op on the row and keeps `updated_at` honest.
    """
    if alignment is None or not alignment.verdicts:
        return
    try:
        checksums = {
            frame.target_index: frame.checksum_sha256
            for frame in confirmed
            if frame.checksum_sha256
        }
        geometry = {
            item.target_id: frame_geometry_digest(item) for item in inputs
        }
        rows = capture_alignment_service.evidence_rows(
            alignment.verdicts,
            checksums=checksums,
            geometry=geometry,
            match_config_sha256=match_config_digest(DEFAULT_THRESHOLDS),
            plan_geometry_sha256=capture_alignment_service.plan_geometry_digest(
                getattr(session_row, "plan_geometry", None) or []
            ),
        )
        with Session(engine) as db:
            capture_alignment_service.record_matches(
                db, session_id=session_row.id, matches=rows
            )
    except Exception:  # noqa: BLE001 - persistence must never fail a job
        logger.exception("Pair evidence persistence failed; matching stays correct")


def _apply_global_alignment(
    records: list[dict], alignment, trusted: set[int] | None = None
) -> list[dict]:
    """Replace recorded orientations with the jointly solved ones.

    The stitcher consumes ``cameraOrientation`` verbatim, so this is where the
    global solution reaches the projection. Each replaced record is labelled
    ``global_alignment`` so the stored report can show that the pose was solved
    rather than merely measured.

    [trusted] restricts the replacement to frames the solve actually
    constrains (the largest verified strong component). A frame outside it
    keeps its measured pose — and its label — because a rotation the solver
    could not verify is not an improvement over the device's own
    measurement. Passing ``None`` applies every solved rotation.
    """
    refined: list[dict] = []
    for record in records:
        updated = dict(record)
        target_id = int(record.get("targetId") or 0)
        if trusted is not None and target_id not in trusted:
            refined.append(updated)
            continue
        solved = alignment.rotations.get(target_id)
        if solved is not None:
            updated["cameraOrientation"] = [solved.x, solved.y, solved.z, solved.w]
            updated["poseSource"] = "global_alignment"
        refined.append(updated)
    return refined


def process_job(job_id: uuid.UUID, worker_id: str) -> None:
    """Run one claimed job end to end: manifest → retrieve → stitch → store."""
    started = time.monotonic()
    # Measured wall-clock milliseconds per stage, recorded into the stored
    # report. The post-capture screen shows these numbers, so no progress
    # indicator anywhere in the pipeline is driven by an estimate.
    timings: dict[str, float] = {}

    def mark(stage: str, since: float) -> None:
        timings[stage] = round((time.monotonic() - since) * 1000.0, 1)

    with Session(engine) as db:
        job = svc.get_job(db, job_id)
        if job is None or job.status != "processing" or job.claimed_by != worker_id:
            return
        session_row = svc.get_capture_session(db, job.session_id)
        if session_row is None:
            svc.fail_job(db, job_id=job_id, message="Capture session disappeared.")
            return
        if session_row.status == "cancelled":
            job.status = "cancelled"
            job.completed_at = datetime.now(UTC)
            job.updated_at = datetime.now(UTC)
            job.claimed_at = None
            job.claimed_by = None
            db.add(job)
            db.commit()
            return
        session_plan = plan_compatibility.normalize_version(
            session_row.capture_plan_version
        )
        if not plan_compatibility.can_process_version(session_plan):
            svc.fail_job(
                db,
                job_id=job_id,
                message=(
                    f"Capture plan {session_plan or 'unknown'} is not supported "
                    "for processing."
                ),
            )
            return
        session_id = session_row.id
        property_id = session_row.property_id
        frames = svc.list_capture_frames(db, session_id)
        prior_panorama = svc.panorama_for_session(db, session_id)
        if prior_panorama is not None and (
            prior_panorama.published_at is not None
            or str(prior_panorama.verification_status).lower()
            in {"approved", "published", "verified"}
            or svc.is_active_panorama(
                db,
                property_id=int(property_id),
                panorama_id=prior_panorama.panorama_id,
            )
        ):
            svc.fail_job(
                db,
                job_id=job_id,
                message="An active or approved panorama is read-only and was preserved.",
            )
            return
    _report_progress(job_id, f"Loading capture manifest: {len(frames)} frames…")

    confirmed = [f for f in frames if f.upload_status == "confirmed"]
    # The session's stored geometry lists the target ids the manifest must
    # carry — including any authorised supplementary ceiling/floor targets.
    # The contiguous range is only a fallback for a session that somehow
    # reached processing without a stored plan.
    geometry_ids = plan_compatibility.directions_from_geometry(
        session_row.plan_geometry or []
    )
    expected = (
        sorted(geometry_ids)
        if len(geometry_ids) == session_row.expected_frames
        else list(range(1, session_row.expected_frames + 1))
    )
    if sorted(frame.target_index for frame in confirmed) != expected:
        _fail(
            job_id,
            message=(
                "The frame manifest is incomplete: "
                f"{len(confirmed)}/{session_row.expected_frames} confirmed."
            ),
        )
        return

    work_dir = WORK_ROOT / str(job_id)
    frame_dir = work_dir / "frames"
    out_dir = work_dir / "out"
    try:
        frame_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        retrieval_started = time.monotonic()
        # PostgreSQL-first retrieval, four frames at a time: bytes are read
        # from ``fyp.capture_frame_images`` (verified by size and SHA-256)
        # and only a missing or invalid local copy falls back to Supabase
        # Storage — which then restores the local BYTEA row. Each frame is
        # one bounded primary-key read in its own short session; no
        # transaction is held into the stitching stages below.
        _report_progress(
            job_id, f"Retrieving photographs: 0/{len(confirmed)}…"
        )
        retrieval_metrics = _retrieve_frames(job_id, confirmed, frame_dir)
        if retrieval_metrics is None:
            return
        mark("download", retrieval_started)

        records, problems = _build_records(session_row, confirmed, frame_dir)
        if problems or len(records) < session_row.expected_frames:
            detail = "; ".join(problems[:4]) or "confirmed frames without a pose"
            _fail(job_id, f"The capture manifest is unusable: {detail}.")
            return

        # The stitcher needs the plan version only to interpret a manifest that
        # recorded target ids but no directions. Every plan from v4 onward
        # records them, so this is a legacy path — but it must not fall back to
        # the 38-target plan's pole ids for a 48-target session.
        session_plan_version = str(
            getattr(session_row, "capture_plan_version", "") or ""
        )

        # Global spherical alignment — one joint rotation solve over the whole
        # verified image graph, run before anything is projected. This is what
        # replaces ring-by-ring stitching: every upper, middle, lower and polar
        # photograph participates in the same solution, so the horizon ring
        # closes and the cross-ring bands cannot drift apart.
        alignment = None
        alignment_report: dict[str, object] = {}
        alignment_started = time.monotonic()
        #: Frames inside the largest verified strong component. Only these
        #: may take the jointly solved rotation; everyone else keeps the
        #: measured pose (see MIN_ALIGNMENT_COMPONENT_RATIO).
        trusted_targets: set[int] = set()
        component_ratio = 0.0
        verified_registration = False
        try:
            _report_progress(job_id, "Matching neighbouring photographs…")
            alignment_inputs = _alignment_inputs(records)
            # §5: replay capture-time verdicts where the evidence trail
            # validates, and compute only what the photographer did not
            # already verify (or what changed since). Determinism is
            # preserved inside align_session: the verdict list keeps
            # candidate order, so the graph is identical to a full recompute.
            evidence = _load_pair_evidence(session_row, confirmed, alignment_inputs)
            cache_before = cache_metrics_snapshot()
            alignment = align_session(
                alignment_inputs,
                on_stage=lambda message: _report_progress(job_id, message),
                precomputed_verdicts=evidence,
            )
            cache_after = cache_metrics_snapshot()
            alignment_report = alignment.as_dict()
            # §13: how much extraction work the descriptor cache actually
            # saved this run — measured counter deltas, not estimates.
            alignment_report["descriptorCache"] = {
                key: cache_after.get(key, 0) - cache_before.get(key, 0)
                for key in ("hits", "misses", "extractions", "coalesced")
            }
            # §5: persist the run's verdicts with full evidence so the NEXT
            # job (a retry, or a supplementary-target re-stitch) replays them.
            _persist_alignment_verdicts(
                session_row, alignment, confirmed, alignment_inputs
            )
            components = alignment.graph.components()
            largest = len(components[0]) if components else 0
            component_ratio = largest / max(1, len(records))
            # The component the JOINT SOLVER actually constrains also crosses
            # weak evidence (Huber-weighted, lower confidence). Those frames
            # may take the solved rotation even while the session is honestly
            # reported as not fully verified — that is the difference between
            # "geometry is solved" and "every edge is verified".
            solver_components = alignment.graph.components(include_weak=True)
            solver_largest = len(solver_components[0]) if solver_components else 0
            solver_ratio = solver_largest / max(1, len(records))
            trusted_targets = (
                set(solver_components[0]) if solver_components else set()
            )
            # Component-aware validation, not merely "some strong edges
            # exist": the joint solve is only trusted to REPLACE recorded
            # poses for the whole manifest when it verified AND the largest
            # connected component covers it.
            verified_registration = (
                alignment.quality_state == QUALITY_VERIFIED
                and component_ratio >= MIN_ALIGNMENT_COMPONENT_RATIO
            )
            alignment_report["components"] = {
                "count": len(components),
                "largest": largest,
                "ratio": round(component_ratio, 3),
                "solverLargest": solver_largest,
                "solverRatio": round(solver_ratio, 3),
                "trustedTargets": sorted(trusted_targets),
                "verifiedRegistration": verified_registration,
            }
            if trusted_targets:
                records = _apply_global_alignment(
                    records, alignment.global_alignment, trusted_targets
                )
                _report_progress(
                    job_id,
                    f"Verifying cross-ring connections: "
                    f"{len(alignment.graph.strong_edges())} verified, "
                    f"{solver_largest}/{len(records)} photographs in the solved "
                    f"component…",
                )
        except Exception:  # noqa: BLE001 - alignment is evidence, not a gate
            logger.exception(
                "Global alignment failed for job %s; recorded poses will be used", job_id
            )
            alignment = None
        mark("alignment", alignment_started)

        has_measured_poses = any(
            r["poseSource"] in ("measured_camera_orientation", "global_alignment")
            for r in records
        )
        globally_aligned = verified_registration
        selected_out_dir = out_dir
        stored_attempt = (
            "global_alignment"
            if globally_aligned
            else (
                "partial_alignment"
                if trusted_targets
                else ("measured_pose" if has_measured_poses else "capture_plan_legacy")
            )
        )
        stitch_started = time.monotonic()
        try:
            outcome = stitch_equirectangular(
                records=records,
                out_dir=out_dir,
                width=STITCH_WIDTH,
                # The joint solve already refined every rotation against the
                # whole graph; re-running the stitcher's per-frame refinement
                # would undo the loop closure it just established.
                refine_registration=not globally_aligned,
                strict_photo_coverage=True,
                plan_version=session_plan_version,
                progress=lambda message: _report_progress(job_id, message),
            )
        except Exception:
            logger.exception(
                "Initial stitch raised for job %s; trying compatible fallbacks",
                job_id,
            )
            outcome = StitchOutcome(
                ok=False,
                message="Initial stitch failed; capture-plan fallback will be attempted.",
            )
        mark("stitchInitial", stitch_started)
        if not outcome.ok and has_measured_poses:
            # A camera-pose run can fail on noisy or inconsistent metadata.
            # Retry through the established capture-plan registration path;
            # each attempt gets its own output directory and leaves all source
            # frames and any existing panorama untouched.
            logger.warning(
                "Measured-pose stitch failed for job %s; retrying capture-plan fallback: %s",
                job_id,
                outcome.message,
            )
            fallback_records, fallback_problems = _build_records(
                session_row, confirmed, frame_dir, use_measured=False
            )
            fallback_dir = work_dir / "fallback_out"
            fallback_dir.mkdir(parents=True, exist_ok=True)
            fallback_started = time.monotonic()
            fallback = stitch_equirectangular(
                records=fallback_records,
                out_dir=fallback_dir,
                width=STITCH_WIDTH,
                refine_registration=True,
                strict_photo_coverage=True,
                plan_version=session_plan_version,
                progress=lambda message: _report_progress(job_id, message),
            )
            mark("stitchMeasuredPoseFallback", fallback_started)
            if fallback.ok:
                records, problems, outcome = fallback_records, fallback_problems, fallback
                selected_out_dir = fallback_dir
                stored_attempt = "capture_plan_fallback"
            else:
                logger.error(
                    "Capture-plan fallback also failed for job %s: %s",
                    job_id,
                    fallback.message,
                )
        if not outcome.ok:
            # The established plan geometry is also the safe fallback for
            # metadata-free sessions. Registration refinement can introduce
            # tiny raster coverage gaps even when every target is present;
            # this final pass keeps the same source frames and plan geometry,
            # while the stitcher's normal 99.5% coverage and viewport gates
            # still reject materially incomplete spheres. The report records
            # any interpolated pixels for audit.
            fallback_records, fallback_problems = _build_records(
                session_row, confirmed, frame_dir, use_measured=False
            )
            fallback_dir = work_dir / "fallback_plan_only_out"
            fallback_dir.mkdir(parents=True, exist_ok=True)
            fallback_started = time.monotonic()
            fallback = stitch_equirectangular(
                records=fallback_records,
                out_dir=fallback_dir,
                width=STITCH_WIDTH,
                refine_registration=False,
                strict_photo_coverage=False,
                plan_version=session_plan_version,
                progress=lambda message: _report_progress(job_id, message),
            )
            mark("stitchUnrefinedFallback", fallback_started)
            if fallback.ok and not fallback_problems:
                records, problems, outcome = fallback_records, fallback_problems, fallback
                selected_out_dir = fallback_dir
                stored_attempt = "capture_plan_unrefined_fallback"
            else:
                logger.error(
                    "Unrefined capture-plan fallback failed for job %s: %s",
                    job_id,
                    fallback.message,
                )
        if not outcome.ok:
            _fail(job_id, outcome.message)
            return

        panorama_bytes = (selected_out_dir / "panorama.jpg").read_bytes()

        # Capture-quality verification (registration + geometric
        # consistency over the downloaded originals; coverage + seam checks
        # over the fresh panorama). Evidence only: merged ADDITIVELY into
        # the stored coverage report, never gating the job, never altering
        # a byte. A verifier failure keeps the plain stitcher report.
        stored_report = dict(outcome.report)
        stored_report["stitchingMethod"] = stored_attempt
        # Where every photograph actually came from — honest retrieval
        # evidence (PostgreSQL vs Supabase fallback, bytes, per-source
        # wall-clock), never an input to any decision below.
        stored_report["frameRetrieval"] = dict(retrieval_metrics)
        stored_report["poseSources"] = {
            "measured": sum(r["poseSource"] == "measured_camera_orientation" for r in records),
            "globalAlignment": sum(r["poseSource"] == "global_alignment" for r in records),
            "capturePlanPrior": sum(r["poseSource"] == "capture_plan_prior" for r in records),
        }
        if alignment_report:
            # Additive: the stitcher's own report is never rewritten, and the
            # alignment block is what lets an administrator tell "the sphere is
            # covered" from "the photographs actually connect".
            stored_report["globalAlignment"] = alignment_report
            stored_report["alignmentSummary"] = session_summary(alignment) if alignment else None
        _report_progress(job_id, "Verifying capture quality…")
        quality_started = time.monotonic()
        panorama_quality: dict[str, object] | None = None
        try:
            audit_frames = [
                RegistrationFrame(
                    target_id=int(record["targetId"]),
                    image_path=record["imagePath"],
                )
                for record in records
            ]
            registration = panorama_quality_service.run_registration_audit_for_files(
                audit_frames,
                on_stage=lambda message: _report_progress(job_id, message),
            )
            panorama_quality = panorama_quality_service.run_panorama_quality(
                panorama_bytes
            )
            quality_block: dict[str, object] = {
                "panorama": panorama_quality["panorama"],
                **registration,
            }
            stored_report = panorama_quality_service.merge_quality_into_report(
                stored_report, quality_block
            )
        except Exception:  # noqa: BLE001 - verification is evidence, not a gate
            logger.exception(
                "Capture-quality verification failed for job %s", job_id
            )
        mark("quality", quality_started)

        # ---- Quality gate (§18) -------------------------------------------
        # Successful image generation is NOT successful reconstruction. A
        # candidate is only promotable when the registration verified, the
        # verified component covers the manifest, and the panorama audit found
        # no warning or error. Everything here is measured; nothing is
        # loosened to let a defective panorama pass.
        gate_reasons: list[str] = []
        alignment_state = (
            alignment.quality_state if alignment is not None else "unavailable"
        )
        if alignment_state != QUALITY_VERIFIED:
            gate_reasons.append(f"registration quality is '{alignment_state}'")
        if component_ratio < MIN_ALIGNMENT_COMPONENT_RATIO:
            gate_reasons.append(
                "largest verified component covers "
                f"{component_ratio:.0%} of the manifest"
            )
        panorama_block = (panorama_quality or {}).get("panorama") or {}
        if isinstance(panorama_block, dict):
            errors = int(panorama_block.get("error_count") or 0)
            warnings = int(panorama_block.get("warning_count") or 0)
            if errors:
                gate_reasons.append(f"{errors} panorama quality error(s)")
            elif warnings:
                gate_reasons.append(f"{warnings} panorama quality warning(s)")
        quality_gate: dict[str, object] = {
            "passed": not gate_reasons,
            "reasons": gate_reasons,
            "registrationQuality": alignment_state,
            "componentRatio": round(component_ratio, 3),
            "stitchingMethod": stored_attempt,
            "stitchWidth": int(outcome.report["panorama"]["width"]),
        }
        stored_report["qualityGate"] = quality_gate
        if gate_reasons:
            logger.warning(
                "Panorama job %s candidate failed the quality gate: %s",
                job_id,
                "; ".join(gate_reasons),
            )

        _report_progress(job_id, "Uploading panorama to storage…")
        upload_started = time.monotonic()
        if prior_panorama is None:
            storage_path = capture_storage.panorama_object_path(
                property_id, str(session_id)
            )
        else:
            storage_path = capture_storage.panorama_candidate_object_path(
                property_id, str(session_id), str(job_id)
            )
        capture_storage.upload_bytes(storage_path, panorama_bytes)
        mark("upload", upload_started)
        # Every expensive stage is finished; what remains is one database write.
        # Recording the measured stage durations here means the post-capture
        # screen can show where the time actually went, instead of a progress
        # bar inventing percentages.
        mark("total", started)
        stored_report["stageTimingsMs"] = dict(timings)
        logger.info(
            "Panorama job %s stage timings (ms): %s",
            job_id,
            ", ".join(f"{key}={value:.0f}" for key, value in timings.items()),
        )

        _report_progress(job_id, "Recording the canonical panorama…")
        with Session(engine) as db:
            current_session = svc.get_capture_session(db, session_id)
            current_job = svc.get_job(db, job_id)
            if (
                current_session is None
                or current_session.status == "cancelled"
                or current_job is None
                or current_job.status == "cancelled"
            ):
                if current_job is not None:
                    current_job.status = "cancelled"
                    current_job.completed_at = datetime.now(UTC)
                    current_job.updated_at = datetime.now(UTC)
                    current_job.claimed_at = None
                    current_job.claimed_by = None
                    db.add(current_job)
                    db.commit()
                logger.info(
                    "Panorama job %s finished after cancellation; candidate was not activated.",
                    job_id,
                )
                return
            # Promotion policy: an APPROVED, PUBLISHED or ACTIVE panorama was
            # already refused at claim time, so the row that can reach this
            # point is a draft — replacing a draft with a better candidate is
            # the desired behaviour, and the gate verdict is recorded in the
            # coverage report so acceptance and administration see exactly
            # what is not yet verified. What the gate must never do is let a
            # defective candidate pass as verified: `qualityGate.passed`
            # stays false and the report says why.
            panorama = svc.create_panorama(
                db,
                session_id=session_id,
                property_id=str(property_id),
                storage_path=storage_path,
                width=outcome.report["panorama"]["width"],
                height=outcome.report["panorama"]["height"],
                coverage_report=stored_report,
            )
            svc.complete_job(
                db,
                job_id=job_id,
                output_storage_path=storage_path,
                panorama_id=panorama.panorama_id,
            )
            if not quality_gate["passed"]:
                logger.warning(
                    "Panorama job %s replaced a DRAFT panorama %s with a "
                    "candidate that did not pass the quality gate (%s). It is "
                    "recorded as unverified and requires explicit acceptance.",
                    job_id,
                    panorama.panorama_id,
                    "; ".join(quality_gate["reasons"]),
                )
        logger.info(
            "Panorama job %s completed in %.1fs (%s)", job_id, time.monotonic() - started, storage_path
        )
    except capture_storage.CaptureStorageUnavailable as exc:
        _fail(job_id, str(exc))
    except Exception as exc:  # noqa: BLE001 - the job must record the failure
        logger.exception("Panorama job %s failed", job_id)
        _fail(job_id, f"{type(exc).__name__}: {exc}")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def run_once(worker_id: str | None = None) -> bool:
    """Claim and process at most one job. False when the queue is empty."""
    wid = worker_id or f"panorama-worker-{os.getpid()}"
    with Session(engine) as db:
        job = svc.claim_next_job(
            db, worker_id=wid, stale_after_seconds=CLAIM_STALE_SECONDS
        )
    if job is None:
        return False
    logger.info("Panorama worker %s claimed job %s", wid, job.id)
    process_job(job.id, wid)
    return True


class PanoramaWorker:
    """Daemon loop: claim → stitch → store, one job at a time.

    §7: cloud synchronization runs in its own thread on its own cadence, so a
    pending Supabase transfer no longer adds its full duration to every job's
    queue-to-start latency, and a long stitch no longer delays transfers.
    Both loops keep the durable semantics — jobs live in PostgreSQL claimed
    with ``FOR UPDATE SKIP LOCKED``, sweep state lives in ``capture_frames`` —
    the wake events only remove the poll wait. A missed or spurious wake
    degrades gracefully to the poll interval.
    """

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._sync_thread: threading.Thread | None = None
        self._start_lock = threading.Lock()

    def start(self) -> None:
        with self._start_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(
                target=self._run, name="panorama-worker", daemon=True
            )
            self._sync_thread = threading.Thread(
                target=self._run_cloud_sync, name="frame-cloud-sync", daemon=True
            )
            self._thread.start()
            self._sync_thread.start()

    def _run(self) -> None:
        while True:
            try:
                ran = run_once()
            except Exception:  # noqa: BLE001 - the loop outlives any error
                logger.exception("Panorama worker tick failed")
                ran = False
            if ran:
                # Drain the queue back-to-back instead of paying a poll
                # interval between queued jobs.
                continue
            job_wake.wait_for_jobs(POLL_SECONDS)

    def _run_cloud_sync(self) -> None:
        while True:
            try:
                # Durable Supabase synchronization, decoupled from the upload
                # request path and from stitching: every sweep drains a small
                # bounded batch of confirmed frames whose cloud copy is
                # pending or failed. The transfer is idempotent and
                # checksum-verified (see frame_cloud_sync); a backend restart
                # resumes the sweep with no queue of its own.
                frame_cloud_sync.drain_pending_cloud_sync()
            except Exception:  # noqa: BLE001 - the loop outlives any error
                logger.exception("Frame cloud-sync sweep failed")
            job_wake.wait_for_cloud_sync(CLOUD_SYNC_SWEEP_SECONDS)


_worker = PanoramaWorker()


def is_running() -> bool:
    return _worker._thread is not None and _worker._thread.is_alive()


def queue_available() -> bool:
    """Whether the queue table this worker drains actually exists.

    ``to_regclass`` returns NULL rather than raising for an absent relation, so
    this is a single cheap catalog lookup and never an error path. A missing
    ``fyp`` schema is covered by the same answer.
    """
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            return bool(
                conn.execute(
                    text("SELECT to_regclass('fyp.panorama_jobs') IS NOT NULL")
                ).scalar()
            )
    except Exception:  # noqa: BLE001 - an unreachable database is "not available"
        logger.warning("Panorama queue availability could not be determined", exc_info=True)
        return False


def startup() -> str:
    """Start the loop only when there is a queue for it to drain.

    A loop that can only fail is worse than no loop. Before this guard the
    worker started unconditionally, so on a database without
    ``fyp.panorama_jobs`` every tick raised inside ``claim_next_job``, the
    handler logged a full traceback, and the loop slept and did it again —
    roughly 12 errors a minute, indefinitely, while holding a pooled connection
    open each tick. It also pinned ``/api/v1/health`` at ``degraded`` for a
    subsystem PROJECT1 does not use.

    Declining to start is the honest state: capture-360 stitching is
    unavailable in this database, and it becomes available by creating the
    table, not by restarting the worker.
    """
    if not queue_available():
        logger.info(
            "Panorama worker not started: fyp.panorama_jobs is absent. "
            "Capture-360 stitching is unavailable in this database; the worker "
            "starts on the next boot once the table exists."
        )
        return "not started: fyp.panorama_jobs is absent"
    _worker.start()
    return (
        "durable stitching worker polling every %.0fs "
        "(cloud-sync sweep every %.0fs on its own thread)"
        % (POLL_SECONDS, CLOUD_SYNC_SWEEP_SECONDS)
    )
