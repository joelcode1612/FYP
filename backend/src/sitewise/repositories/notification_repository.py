"""Persistence operations for authenticated users' in-app notifications."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlmodel import Session


class NotificationRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(
        self, *, recipient_user_id: Any, property_id: int | None,
        assignment_id: int | None, event_type: str, event_reference: Any,
        title: str, message: str, rejected_component: str | None,
        action_type: str,
    ) -> None:
        self.session.execute(text("""
            INSERT INTO fyp.notifications
              (id, recipient_user_id, property_id, assignment_id, event_type,
               event_reference, title, message, rejected_component, action_type,
               is_read, created_at)
            VALUES (:id, :recipient, :property, :assignment, :event_type,
                    :event_reference, :title, :message, :component, :action,
                    FALSE, now())
            ON CONFLICT (event_reference, recipient_user_id) DO NOTHING
        """), {
            "id": uuid.uuid4(), "recipient": recipient_user_id,
            "property": property_id, "assignment": assignment_id,
            "event_type": event_type, "event_reference": event_reference,
            "title": title, "message": message,
            "component": rejected_component, "action": action_type,
        })

    def list_for_user(self, user_id: Any, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = self.session.execute(text("""
            SELECT n.id, n.property_id, n.assignment_id, n.event_type,
                   n.event_reference, n.title, n.message,
                   n.rejected_component, n.action_type, n.is_read,
                   n.read_at, n.created_at, p.name AS property_name
              FROM fyp.notifications n
              LEFT JOIN fyp.rental_properties p ON p.id=n.property_id
             WHERE n.recipient_user_id=:user_id
             ORDER BY n.created_at DESC, n.id DESC
             LIMIT :limit OFFSET :offset
        """), {"user_id": user_id, "limit": limit, "offset": offset}).mappings().all()
        return [self._serialize(row) for row in rows]

    def unread_count(self, user_id: Any) -> int:
        return int(self.session.execute(text("""
            SELECT count(*) FROM fyp.notifications
             WHERE recipient_user_id=:user_id AND is_read IS FALSE
        """), {"user_id": user_id}).scalar_one())

    def mark_read(self, notification_id: uuid.UUID, user_id: Any) -> bool:
        result = self.session.execute(text("""
            UPDATE fyp.notifications SET is_read=TRUE, read_at=:now
             WHERE id=:id AND recipient_user_id=:user_id AND is_read IS FALSE
        """), {"id": notification_id, "user_id": user_id, "now": datetime.now(UTC)})
        return result.rowcount > 0

    def mark_all_read(self, user_id: Any) -> int:
        result = self.session.execute(text("""
            UPDATE fyp.notifications SET is_read=TRUE, read_at=:now
             WHERE recipient_user_id=:user_id AND is_read IS FALSE
        """), {"user_id": user_id, "now": datetime.now(UTC)})
        return int(result.rowcount or 0)

    @staticmethod
    def _serialize(row) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "property_id": row["property_id"],
            "assignment_id": row["assignment_id"],
            "event_type": row["event_type"],
            "event_reference": str(row["event_reference"]),
            "title": row["title"],
            "message": row["message"],
            "rejected_component": row["rejected_component"],
            "action_type": row["action_type"],
            "is_read": bool(row["is_read"]),
            "read_at": row["read_at"].isoformat() if row["read_at"] else None,
            "created_at": row["created_at"].isoformat(),
            "property_name": row["property_name"],
        }
