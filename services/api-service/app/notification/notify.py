"""Shared create+publish path for notifications — CLAUDE.md §3: publishes
`notif:user:{id}` (targeted) or `notif:broadcast` (no known audience,
e.g. a match goal with no per-match subscriber list — see app/consumer.py)."""
from __future__ import annotations

import uuid

from app.notification.db import async_session
from app.notification.models import Notification
from app.notification.redis_client import redis_client
from app.notification.schemas import NotificationResponse


def _channel(user_id: uuid.UUID | None) -> str:
    return f"notif:user:{user_id}" if user_id is not None else "notif:broadcast"


async def create_notification(user_id: uuid.UUID | None, notif_type: str, payload: dict) -> Notification:
    async with async_session() as session:
        notification = Notification(user_id=user_id, type=notif_type, payload=payload)
        session.add(notification)
        await session.commit()
        await session.refresh(notification)

    response = NotificationResponse(
        id=notification.id,
        user_id=notification.user_id,
        type=notification.type,
        payload=notification.payload,
        read_at=notification.read_at,
        created_at=notification.created_at,
    )
    await redis_client.publish(_channel(user_id), response.model_dump_json())
    return notification
