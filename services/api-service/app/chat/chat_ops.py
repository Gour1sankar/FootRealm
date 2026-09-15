"""Shared room/message operations — used by the REST routers, the WS
handler, and the `stream:match-events` consumer alike, so all three post
messages through the exact same persist+publish path."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

from app.chat.db import messages, room_members, rooms
from app.chat.redis_client import redis_client
from app.chat.schemas import MessageResponse, RoomResponse


def _room_channel(room_id: str) -> str:
    return f"chat:room:{room_id}"


def serialize_room(doc: dict, last_message: dict | None = None, unread_count: int = 0) -> RoomResponse:
    return RoomResponse(
        id=str(doc["_id"]),
        type=doc["type"],
        ref_id=doc.get("ref_id"),
        name=doc.get("name"),
        created_at=doc["created_at"],
        last_message_preview=last_message["content"] if last_message else None,
        last_message_at=last_message["created_at"] if last_message else None,
        unread_count=unread_count,
    )


def serialize_message(doc: dict) -> MessageResponse:
    return MessageResponse(
        id=str(doc["_id"]),
        room_id=doc["room_id"],
        user_id=doc.get("user_id"),
        content=doc["content"],
        is_system=doc.get("is_system", False),
        created_at=doc["created_at"],
    )


async def get_match_room(match_id: str) -> dict | None:
    return await rooms.find_one({"type": "match", "ref_id": match_id})


async def get_or_create_match_room(
    match_id: str, home_team: str | None = None, away_team: str | None = None
) -> dict:
    """CLAUDE.md §3: chat-service "auto-creates/updates type=match rooms
    on kickoff/goal/half/full-time" — idempotent, `match.scheduled` (which
    carries team names) creates the room; later events reuse it. Team
    names are stored on the room doc since only `match.scheduled` carries
    them — a goal event's payload has no team names to fall back on."""
    existing = await get_match_room(match_id)
    if existing is not None:
        return existing

    name = f"{home_team} vs {away_team}" if home_team and away_team else match_id
    doc = {
        "type": "match",
        "ref_id": match_id,
        "name": name,
        "home_team": home_team,
        "away_team": away_team,
        "created_at": datetime.now(timezone.utc),
    }
    result = await rooms.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


async def get_last_messages(room_ids: list[str]) -> dict[str, dict]:
    """One most-recent message per room, for the room-list preview
    (GET /chat/rooms) — a single query scanned newest-first, stopping once
    every room has one, rather than N+1 per-room queries."""
    if not room_ids:
        return {}
    wanted = set(room_ids)
    result: dict[str, dict] = {}
    cursor = messages.find({"room_id": {"$in": room_ids}}).sort("_id", -1)
    async for doc in cursor:
        rid = doc["room_id"]
        if rid not in result:
            result[rid] = doc
        if len(result) == len(wanted):
            break
    return result


async def is_member(room_id: str, user_id: str) -> bool:
    member = await room_members.find_one({"room_id": room_id, "user_id": user_id})
    return member is not None


async def get_unread_counts(user_id: str, member_docs: list[dict]) -> dict[str, int]:
    """Unread count per dm/club room the user belongs to — last_read_at
    lives on the room_members row (set via POST /chat/rooms/{id}/read).
    Match rooms have no membership row and are intentionally out of scope:
    they're public (CLAUDE.md §3), closer to a live event feed than a
    conversation with a meaningful "unread" state."""

    async def _count(doc: dict) -> tuple[str, int]:
        query: dict = {"room_id": doc["room_id"], "user_id": {"$ne": user_id}}
        if doc.get("last_read_at") is not None:
            query["created_at"] = {"$gt": doc["last_read_at"]}
        return doc["room_id"], await messages.count_documents(query)

    if not member_docs:
        return {}
    pairs = await asyncio.gather(*(_count(doc) for doc in member_docs))
    return dict(pairs)


async def mark_room_read(room_id: str, user_id: str) -> None:
    await room_members.update_one(
        {"room_id": room_id, "user_id": user_id},
        {"$set": {"last_read_at": datetime.now(timezone.utc)}},
    )


async def post_message(room_id: str, user_id: str | None, content: str, is_system: bool = False) -> dict:
    doc = {
        "room_id": room_id,
        "user_id": user_id,
        "content": content,
        "is_system": is_system,
        "created_at": datetime.now(timezone.utc),
    }
    result = await messages.insert_one(doc)
    doc["_id"] = result.inserted_id

    payload = serialize_message(doc).model_dump(mode="json")
    await redis_client.publish(_room_channel(room_id), json.dumps(payload))
    return doc


def to_object_id(room_id: str) -> ObjectId | None:
    try:
        return ObjectId(room_id)
    except Exception:
        return None
