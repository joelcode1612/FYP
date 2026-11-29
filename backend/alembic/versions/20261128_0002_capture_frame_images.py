"""PostgreSQL-first frame photograph storage (BYTEA) + cloud sync state.

Revision ID: 0021_capture_frame_images
Revises: 0020_notifications

Additive and non-destructive:

* ``fyp.capture_frame_images`` — one BYTEA row per confirmed frame, keyed
  1:1 by ``capture_frames.id``. This becomes the PRIMARY source of the
  original photograph bytes for panorama processing; Supabase Storage stays
  the secondary exact-bytes copy and recovery mechanism. There is
  deliberately NO index on ``image_data``: metadata queries never touch this
  table, and binary retrieval is always a bounded per-frame primary-key
  read.
* ``fyp.capture_frames.cloud_sync_status`` / ``cloud_synced_at`` /
  ``cloud_sync_error`` — the Supabase sync state machine, separate from
  local persistence. Existing rows keep NULL (= 'unknown'), resolved on
  demand from Storage; nothing is backfilled in bulk.

The migration is idempotent (guarded) and is applied manually by the
operator against the live ``Final_Location_Analysis`` database.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0021_capture_frame_images"
down_revision = "0020_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("capture_frame_images", schema="fyp"):
        op.create_table(
            "capture_frame_images",
            sa.Column("frame_id", sa.Uuid(), primary_key=True),
            sa.Column("image_data", sa.LargeBinary(), nullable=False),
            sa.Column("checksum_sha256", sa.String(64), nullable=False),
            sa.Column(
                "content_type",
                sa.String(80),
                nullable=False,
                server_default="image/jpeg",
            ),
            sa.Column("size_bytes", sa.BigInteger(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.ForeignKeyConstraint(
                ["frame_id"],
                ["fyp.capture_frames.id"],
                ondelete="CASCADE",
                name="fk_capture_frame_images_frame",
            ),
            schema="fyp",
        )
    inspector = sa.inspect(bind)
    frame_columns = {
        c["name"] for c in inspector.get_columns("capture_frames", schema="fyp")
    }
    if "cloud_sync_status" not in frame_columns:
        op.add_column(
            "capture_frames",
            sa.Column("cloud_sync_status", sa.String(20), nullable=True),
            schema="fyp",
        )
    if "cloud_synced_at" not in frame_columns:
        op.add_column(
            "capture_frames",
            sa.Column("cloud_synced_at", sa.DateTime(timezone=True), nullable=True),
            schema="fyp",
        )
    if "cloud_sync_error" not in frame_columns:
        op.add_column(
            "capture_frames",
            sa.Column("cloud_sync_error", sa.String(500), nullable=True),
            schema="fyp",
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    frame_columns = {
        c["name"] for c in inspector.get_columns("capture_frames", schema="fyp")
    }
    if "cloud_sync_error" in frame_columns:
        op.drop_column("capture_frames", "cloud_sync_error", schema="fyp")
    if "cloud_synced_at" in frame_columns:
        op.drop_column("capture_frames", "cloud_synced_at", schema="fyp")
    if "cloud_sync_status" in frame_columns:
        op.drop_column("capture_frames", "cloud_sync_status", schema="fyp")
    if sa.inspect(bind).has_table("capture_frame_images", schema="fyp"):
        op.drop_table("capture_frame_images", schema="fyp")
