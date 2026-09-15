"""`WS /ws/matches/{id}` — CLAUDE.md §3/§10: relays `match:{id}:state`, and
also relays `winprob:{match_id}` on the same socket "to avoid a second
connection" (CLAUDE.md §10). Each frame is tagged {"type": ..., "data": ...}
so the frontend can tell the two apart. On connect, sends whatever cached
snapshots already exist for both (so a client isn't blank until the next
event), then forwards every subsequent update."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.match.redis_client import redis_client

router = APIRouter()


async def _forward_redis_to_ws(websocket: WebSocket, match_id: str) -> None:
    match_channel = f"match:{match_id}:state"
    winprob_channel = f"winprob:{match_id}"
    winprob_cache_key = f"winprob:{match_id}:current"

    pubsub = redis_client.pubsub()
    await pubsub.subscribe(match_channel, winprob_channel)
    try:
        cached_match = await redis_client.get(match_channel)
        if cached_match is not None:
            await websocket.send_text(json.dumps({"type": "match_state", "data": json.loads(cached_match)}))

        cached_winprob = await redis_client.get(winprob_cache_key)
        if cached_winprob is not None:
            await websocket.send_text(json.dumps({"type": "winprob", "data": json.loads(cached_winprob)}))

        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            msg_type = "match_state" if message["channel"] == match_channel else "winprob"
            await websocket.send_text(json.dumps({"type": msg_type, "data": json.loads(message["data"])}))
    finally:
        await pubsub.unsubscribe(match_channel, winprob_channel)
        await pubsub.close()


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    while True:
        await websocket.receive_text()


@router.websocket("/ws/matches/{match_id}")
async def match_state_ws(websocket: WebSocket, match_id: str) -> None:
    await websocket.accept()

    forward_task = asyncio.create_task(_forward_redis_to_ws(websocket, match_id))
    disconnect_task = asyncio.create_task(_wait_for_disconnect(websocket))

    try:
        _, pending = await asyncio.wait({forward_task, disconnect_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
    except WebSocketDisconnect:
        forward_task.cancel()
        disconnect_task.cancel()
