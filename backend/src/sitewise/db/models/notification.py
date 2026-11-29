"""Persistent in-app notifications addressed to canonical SiteWise identities."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import UniqueConstraint, Index
from sqlmodel import Field, SQLModel


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint(
            "event_reference", "recipient_user_id",
            name="uq_notifications_event_recipient",
        ),
        Index("ix_notifications_recipient_created", "recipient_user_id", "created_at"),
        Index("ix_notifications_recipient_unread", "recipient_user_id", "is_read"),
        {"schema": "fyp"},
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    recipient_user_id: uuid.UUID = Field(
        foreign_key="public.users.user_id", nullable=False
    )
    property_id: int | None = Field(
        default=None, foreign_key="fyp.rental_properties.id"
    )
    # agent_listing_assignment has listing_id as its canonical key, so this
    # stores that integer only when the event came from an assignment.
    assignment_id: int | None = Field(default=None)
    event_type: str = Field(max_length=80, nullable=False)
    event_reference: uuid.UUID = Field(nullable=False)
    title: str = Field(max_length=180, nullable=False)
    message: str = Field(max_length=2000, nullable=False)
    rejected_component: str | None = Field(default=None, max_length=40)
    action_type: str = Field(max_length=60, nullable=False)
    is_read: bool = Field(default=False, nullable=False)
    read_at: datetime | None = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC), nullable=False)
