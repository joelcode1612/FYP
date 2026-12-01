"""Canonical 360° capture metadata models (``fyp`` schema).

The backend is the authoritative panorama processor; these tables are
its only canonical records. ``fyp.capture_sessions``/``capture_frames``/
``panorama_jobs`` predate this module (created out-of-band, empty until the
capture API went live) — the models document the EXTENDED shape after
revision ``0012_capture_session_authorization`` rather than recreating them.
``fyp.panoramas`` is new: exactly one per completed capture session.

``property_id`` columns hold the ``fyp.rental_properties.id`` as text —
an application-level reference, resolved through
``sitewise.services.provider_scope`` before any row is readable, because the
legacy tables typed it as text and the property master's integer id must
never be confused with a Supabase auth UUID.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import LargeBinary
from sqlmodel import JSON, Column, Field, SQLModel

_FYP_SCHEMA = {"schema": "fyp", "info": {"externally_managed": True}}


def _utcnow() -> datetime:
    return datetime.now(UTC)


class CaptureSession(SQLModel, table=True):
    __tablename__ = "capture_sessions"
    __table_args__ = _FYP_SCHEMA

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    property_id: str = Field(index=True)
    owner_id: uuid.UUID = Field()
    status: str = Field(default="capturing")
    expected_frames: int = Field(default=38)
    capture_mode: str = Field(default="device_38")
    capture_plan_version: str = Field(default="1")
    # The adaptive plan, persisted because it is generated per camera: the
    # target directions can no longer be derived from a fixed count, and a
    # resumed or late-stitched session must keep the geometry its photographs
    # were planned for. NULL on historical sessions, whose geometry comes from
    # ``capture_plan_version`` exactly as before.
    plan_geometry: list[Any] | None = Field(default=None, sa_column=Column(JSON))
    plan_intrinsics: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    alignment_summary: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON)
    )
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class CaptureFrame(SQLModel, table=True):
    __tablename__ = "capture_frames"
    __table_args__ = _FYP_SCHEMA

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    session_id: uuid.UUID = Field(foreign_key="fyp.capture_sessions.id")
    target_index: int = Field()
    storage_path: str = Field()
    checksum_sha256: str | None = Field(default=None)
    image_width: int | None = Field(default=None)
    image_height: int | None = Field(default=None)
    # The recorded camera orientation [x, y, z, w] exactly as the manifest
    # writes it, so the stitcher reconstructs the capture without re-deriving.
    capture_pose: dict[str, Any] | list[Any] | None = Field(
        default=None, sa_column=Column(JSON)
    )
    captured_at: datetime | None = Field(default=None)
    upload_status: str = Field(default="confirmed")
    uploaded_at: datetime = Field(default_factory=_utcnow)
    # Per-photograph matching verdict, written by the incremental matcher.
    # ``verified`` requires at least two strong connections; ``weak`` means the
    # frame was matched but not reliably; NULL means it has not been attempted.
    matching_status: str | None = Field(default=None)
    matching_confidence: float | None = Field(default=None)
    coverage_contribution: float | None = Field(default=None)
    # Cloud-sync truth, kept separate from local persistence: ``upload_status``
    # records that the original is PERSISTED (since the PostgreSQL-first
    # change, in ``capture_frame_images``), while ``cloud_sync_status`` tracks
    # the exact-bytes copy in Supabase Storage — 'pending' | 'synced' |
    # 'failed'. NULL on rows written before this column existed; NULL is read
    # as 'unknown' and resolved on demand (revision 0021_capture_frame_images).
    cloud_sync_status: str | None = Field(default=None)
    cloud_synced_at: datetime | None = Field(default=None)
    cloud_sync_error: str | None = Field(default=None)


class CaptureFrameImage(SQLModel, table=True):
    """The original photograph bytes, persisted in PostgreSQL (BYTEA).

    Exactly one row per confirmed frame, keyed 1:1 by ``capture_frames.id``.
    This table is the PRIMARY retrieval source for panorama processing;
    Supabase Storage remains the secondary exact-bytes copy and the recovery
    mechanism. Metadata queries never join this table — binary retrieval is
    a separate bounded path, and the binary column carries no index.
    """

    __tablename__ = "capture_frame_images"
    __table_args__ = _FYP_SCHEMA

    frame_id: uuid.UUID = Field(
        foreign_key="fyp.capture_frames.id", primary_key=True
    )
    image_data: bytes = Field(sa_column=Column(LargeBinary))
    checksum_sha256: str = Field()
    content_type: str = Field(default="image/jpeg")
    size_bytes: int = Field()
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class CaptureFrameMatch(SQLModel, table=True):
    """One attempted image-pair verification, keyed by the ordered target pair.

    Re-matching a pair updates the row in place, so a session cannot hold two
    contradictory verdicts for the same connection.

    The evidence columns (all nullable, additive migration
    ``20261201_0100_capture_frame_match_evidence``) record everything the
    global solver consumes, so a pair verified once — during capture or in a
    previous worker pass — is not re-verified against identical inputs:

    * ``relative_rotation`` — the measured ``R_b⁻¹ R_a`` quaternion, the
      solver's edge constraint (NULL when the pair was refused);
    * ``a/b_checksum_sha256`` — the exact source photograph bytes the verdict
      describes; any replaced photograph invalidates the row automatically;
    * ``a/b_geometry_sha256`` — digest of the intrinsics and recorded
      orientation used at match time; a changed camera model invalidates it;
    * ``detector`` / ``match_config_sha256`` / ``plan_geometry_sha256`` —
      which detector decided, under which cascade configuration, against
      which capture-plan geometry.
    """

    __tablename__ = "capture_frame_matches"
    __table_args__ = _FYP_SCHEMA

    session_id: uuid.UUID = Field(
        foreign_key="fyp.capture_sessions.id", primary_key=True
    )
    target_a: int = Field(primary_key=True)
    target_b: int = Field(primary_key=True)
    state: str = Field()
    inliers: int = Field(default=0)
    candidates: int = Field(default=0)
    inlier_ratio: float = Field(default=0.0)
    median_error_px: float = Field(default=0.0)
    p95_error_px: float = Field(default=0.0)
    spread_cells: int = Field(default=0)
    azimuth_sectors: int = Field(default=0)
    confidence: float = Field(default=0.0)
    reason: str | None = Field(default=None)
    # Complete geometric matching evidence (additive, all nullable: rows
    # written before this column set existed remain valid statistics but
    # carry no reusable geometry, so they are recomputed rather than reused).
    relative_rotation: list[Any] | None = Field(
        default=None, sa_column=Column(JSON)
    )
    detector: str | None = Field(default=None)
    rotation_disagreement_deg: float | None = Field(default=None)
    a_checksum_sha256: str | None = Field(default=None)
    b_checksum_sha256: str | None = Field(default=None)
    a_geometry_sha256: str | None = Field(default=None)
    b_geometry_sha256: str | None = Field(default=None)
    match_config_sha256: str | None = Field(default=None)
    plan_geometry_sha256: str | None = Field(default=None)
    updated_at: datetime = Field(default_factory=_utcnow)


class PanoramaJob(SQLModel, table=True):
    __tablename__ = "panorama_jobs"
    __table_args__ = _FYP_SCHEMA

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    session_id: uuid.UUID = Field(foreign_key="fyp.capture_sessions.id")
    status: str = Field(default="queued")
    output_storage_path: str | None = Field(default=None)
    error_message: str | None = Field(default=None)
    progress: int = Field(default=0)
    processing_stage: str | None = Field(default=None)
    retry_count: int = Field(default=0)
    # Claim lease for the durable worker: a stale claim (worker crash, backend
    # restart) is reclaimed; the lease columns make the recovery observable.
    claimed_at: datetime | None = Field(default=None)
    claimed_by: str | None = Field(default=None)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class Panorama(SQLModel, table=True):
    __tablename__ = "panoramas"
    __table_args__ = _FYP_SCHEMA

    panorama_id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    session_id: uuid.UUID = Field(
        foreign_key="fyp.capture_sessions.id", unique=True
    )
    property_id: str = Field(index=True)
    # The Storage object path, never an expiring signed URL.
    storage_path: str = Field()
    format: str = Field(default="equirectangular_2_1")
    width: int = Field()
    height: int = Field()
    verification_status: str = Field(default="pending")
    published_at: datetime | None = Field(default=None)
    # Administrative review evidence (revision 0013_panorama_review): who
    # decided, when, and the rejection reason. Publication remains
    # ``published_at``; review metadata never implies publication.
    reviewed_by: uuid.UUID | None = Field(default=None)
    reviewed_at: datetime | None = Field(default=None)
    review_reason: str | None = Field(default=None)
    coverage_report: dict[str, Any] | None = Field(
        default=None, sa_column=Column(JSON)
    )
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
