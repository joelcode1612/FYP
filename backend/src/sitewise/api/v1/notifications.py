"""Authenticated persistent notification inbox."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlmodel import Session

from sitewise.core.exceptions import NotFoundError
from sitewise.db.session import get_db
from sitewise.dependencies import ActiveUser
from sitewise.repositories.notification_repository import NotificationRepository

router = APIRouter()
Db = Annotated[Session, Depends(get_db)]


@router.get("")
def list_notifications(
    session: Db, user: ActiveUser,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
) -> dict:
    repository = NotificationRepository(session)
    return {"notifications": repository.list_for_user(user.user_id, limit=limit, offset=offset),
            "unread_count": repository.unread_count(user.user_id)}


@router.get("/unread-count")
def unread_count(session: Db, user: ActiveUser) -> dict:
    return {"unread_count": NotificationRepository(session).unread_count(user.user_id)}


@router.post("/read-all")
def mark_all_read(session: Db, user: ActiveUser) -> dict:
    count = NotificationRepository(session).mark_all_read(user.user_id)
    session.commit()
    return {"marked_read": count, "unread_count": 0}


@router.post("/{notification_id}/read")
def mark_read(notification_id: uuid.UUID, session: Db, user: ActiveUser) -> dict:
    repository = NotificationRepository(session)
    repository.mark_read(notification_id, user.user_id)
    session.commit()
    row = session.execute(text(
        "SELECT id FROM fyp.notifications WHERE id=:id AND recipient_user_id=:user_id"
    ), {"id": notification_id, "user_id": user.user_id}).first()
    if row is None:
        raise NotFoundError("Notification not found.")
    return {"id": str(notification_id), "is_read": True,
            "unread_count": repository.unread_count(user.user_id)}
