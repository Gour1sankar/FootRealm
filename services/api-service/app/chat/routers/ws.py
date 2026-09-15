"""`WS /ws/chat/{room_id}` — CLAUDE.md §3: "JWT via `?token=`, verified on
connect". Bidirectional: incoming text frames from the client are posted
as new messages (persisted + broadcast); the connection also receives
every message posted to the room (including its own, echoed back) via the
`chat:room:{id}` Redis pub/sub channel — the same fan-out mechanism a
second chat-service replica would use (CLAUDE.md §3)."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from footrealm_shared.jwt import verify_token

from app.chat.chat_ops import is_member, post_message, serialize_message, to_object_id
from app.chat.db import messages, rooms
from app.chat.redis_client import redis_client

logger = logging.getLogger(__name__)
router = APIRouter()


async def _recent_history(room_id: str, limit: int = 20) -> list[str]:
    cursor = messages.find({"room_id": room_id}).sort("_id", -1).limit(limit)
    docs = [doc async for doc in cursor]
    docs.reverse()
    return [serialize_message(doc).model_dump_json() for doc in docs]


async def _forward_redis_to_ws(websocket: WebSocket, room_id: str) -> None:
    channel = f"chat:room:{room_id}"
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)
    try:
        for frame in await _recent_history(room_id):
            await websocket.send_text(frame)

        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            await websocket.send_text(message["data"])
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.close()


async def _receive_and_post(websocket: WebSocket, room_id: str, user_id: str) -> None:
    while True:
        text = await websocket.receive_text()
        content = text.strip()
        if not content:
            continue
        try:
            payload = json.loads(content)
            content = payload.get("content", "")
        except json.JSONDecodeError:
            pass  # allow plain-text frames too, not just {"content": "..."}
        if content:
            await post_message(room_id, user_id, content)


@router.websocket("/ws/chat/{room_id}")
async def chat_ws(websocket: WebSocket, room_id: str, token: str = Query(...)) -> None:
    try:
        claims = await verify_token(token)
    except Exception:
        await websocket.close(code=4401)
        return

    object_id = to_object_id(room_id)
    room = await rooms.find_one({"_id": object_id}) if object_id else None
    if room is None:
        await websocket.close(code=4404)
        return

    if room["type"] != "match" and not await is_member(room_id, claims.sub):
        await websocket.close(code=4403)
        return

    await websocket.accept()

    forward_task = asyncio.create_task(_forward_redis_to_ws(websocket, room_id))
    receive_task = asyncio.create_task(_receive_and_post(websocket, room_id, claims.sub))

    try:
        _, pending = await asyncio.wait({forward_task, receive_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    except WebSocketDisconnect:
        forward_task.cancel()
        receive_task.cancel()
