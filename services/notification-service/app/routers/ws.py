"""`WS /ws/notifications` — CLAUDE.md §3. JWT via `?token=` (same pattern
as chat-service's WS — browsers can't set custom headers on a WebSocket
handshake). Subscribes to both this user's personal channel and the
broadcast channel (match events — see app/notify.py)."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from footrealm_shared.jwt import verify_token
from sqlalchemy import or_, select

from app.db import async_session
from app.models import Notification
from app.redis_client import redis_client
from app.schemas import NotificationResponse

router = APIRouter()


async def _recent_notifications(user_id: str, limit: int = 20) -> list[str]:
    async with async_session() as session:
        import uuid as _uuid

        result = await session.execute(
            select(Notification)
            .where(or_(Notification.user_id == _uuid.UUID(user_id), Notification.user_id.is_(None)))
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
        notifications = list(result.scalars().all())

    notifications.reverse()
    return [
        NotificationResponse(
            id=n.id, user_id=n.user_id, type=n.type, payload=n.payload, read_at=n.read_at, created_at=n.created_at
        ).model_dump_json()
        for n in notifications
    ]


async def _forward_redis_to_ws(websocket: WebSocket, user_id: str) -> None:
    personal_channel = f"notif:user:{user_id}"
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(personal_channel, "notif:broadcast")
    try:
        for frame in await _recent_notifications(user_id):
            await websocket.send_text(frame)

        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            await websocket.send_text(message["data"])
    finally:
        await pubsub.unsubscribe(personal_channel, "notif:broadcast")
        await pubsub.close()


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    while True:
        await websocket.receive_text()


@router.websocket("/ws/notifications")
async def notifications_ws(websocket: WebSocket, token: str = Query(...)) -> None:
    try:
        claims = await verify_token(token)
    except Exception:
        await websocket.close(code=4401)
        return

    await websocket.accept()

    forward_task = asyncio.create_task(_forward_redis_to_ws(websocket, claims.sub))
    disconnect_task = asyncio.create_task(_wait_for_disconnect(websocket))

    try:
        _, pending = await asyncio.wait({forward_task, disconnect_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    except WebSocketDisconnect:
        forward_task.cancel()
        disconnect_task.cancel()
