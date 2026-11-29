"""Add persistent role-addressed notifications.

Revision ID: 0020_notifications
Revises: 0019_capture_alignment
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_notifications"
down_revision = "0019_capture_alignment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if not sa.inspect(bind).has_table("notifications", schema="fyp"):
        op.create_table(
            "notifications",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("recipient_user_id", sa.Uuid(), sa.ForeignKey("public.users.user_id"), nullable=False),
            sa.Column("property_id", sa.Integer(), sa.ForeignKey("fyp.rental_properties.id")),
            sa.Column("assignment_id", sa.Integer()),
            sa.Column("event_type", sa.String(80), nullable=False),
            sa.Column("event_reference", sa.Uuid(), nullable=False),
            sa.Column("title", sa.String(180), nullable=False),
            sa.Column("message", sa.String(2000), nullable=False),
            sa.Column("rejected_component", sa.String(40)),
            sa.Column("action_type", sa.String(60), nullable=False),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("read_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("event_reference", "recipient_user_id", name="uq_notifications_event_recipient"),
            schema="fyp",
        )
    inspector = sa.inspect(bind)
    indexes = {i["name"] for i in inspector.get_indexes("notifications", schema="fyp")}
    if "ix_notifications_recipient_created" not in indexes:
        op.create_index("ix_notifications_recipient_created", "notifications", ["recipient_user_id", "created_at"], schema="fyp")
    if "ix_notifications_recipient_unread" not in indexes:
        op.create_index("ix_notifications_recipient_unread", "notifications", ["recipient_user_id", "is_read"], schema="fyp")


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("notifications", schema="fyp"):
        op.drop_table("notifications", schema="fyp")
