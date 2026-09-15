"""
CLAUDE.md §3 chat-service REST surface: `GET/POST /chat/rooms`,
`GET /chat/rooms/{id}/messages?before=`. Sending a message happens over
the WS connection (`app/routers/ws.py`), not REST — see chat_ops.py.

Per-service business authorization (CLAUDE.md §2): match rooms are public
to any authenticated user; dm/club rooms require actual membership,
checked here via chat-service's own `room_members` collection.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from footrealm_shared.jwt import UserClaims, get_current_user

from app.chat.chat_ops import (
    get_last_messages,
    get_unread_counts,
    is_member,
    mark_room_read,
    serialize_message,
    serialize_room,
    to_object_id,
)
from app.chat.db import messages, room_members, rooms
from app.chat.schemas import MessageResponse, RoomCreate, RoomResponse

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/rooms", response_model=list[RoomResponse])
async def list_rooms(claims: UserClaims = Depends(get_current_user)) -> list[RoomResponse]:
    member_docs = [doc async for doc in room_members.find({"user_id": claims.sub})]
    object_ids = [oid for doc in member_docs if (oid := to_object_id(doc["room_id"])) is not None]

    cursor = rooms.find({"$or": [{"type": "match"}, {"_id": {"$in": object_ids}}]}).sort("created_at", -1)
    room_docs = [doc async for doc in cursor]
    last_messages = await get_last_messages([str(doc["_id"]) for doc in room_docs])
    unread_counts = await get_unread_counts(claims.sub, member_docs)
    return [
        serialize_room(doc, last_messages.get(str(doc["_id"])), unread_counts.get(str(doc["_id"]), 0))
        for doc in room_docs
    ]


@router.post("/rooms/{room_id}/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(room_id: str, claims: UserClaims = Depends(get_current_user)) -> None:
    object_id = to_object_id(room_id)
    if object_id is None or await rooms.find_one({"_id": object_id}) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")
    if not await is_member(room_id, claims.sub):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of this room")
    await mark_room_read(room_id, claims.sub)


@router.post("/rooms", response_model=RoomResponse, status_code=status.HTTP_201_CREATED)
async def create_room(
    payload: RoomCreate, claims: UserClaims = Depends(get_current_user)
) -> RoomResponse:
    if payload.type == "dm":
        if not payload.other_user_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "other_user_id is required for a dm room")
        participants = sorted([claims.sub, payload.other_user_id])
        existing = await rooms.find_one({"type": "dm", "ref_id": ":".join(participants)})
        if existing is not None:
            return serialize_room(existing)

        doc = {
            "type": "dm",
            "ref_id": ":".join(participants),
            "name": payload.name,
            "created_at": datetime.now(timezone.utc),
        }
        result = await rooms.insert_one(doc)
        doc["_id"] = result.inserted_id
        for user_id in participants:
            await room_members.insert_one(
                {"room_id": str(doc["_id"]), "user_id": user_id, "last_read_at": None}
            )
        return serialize_room(doc)

    # type == "club"
    if not payload.club_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "club_id is required for a club room")

    doc = {
        "type": "club",
        "ref_id": payload.club_id,
        "name": payload.name or f"Club {payload.club_id}",
        "created_at": datetime.now(timezone.utc),
    }
    result = await rooms.insert_one(doc)
    doc["_id"] = result.inserted_id
    await room_members.insert_one({"room_id": str(doc["_id"]), "user_id": claims.sub, "last_read_at": None})
    return serialize_room(doc)


@router.get("/rooms/{room_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    room_id: str,
    before: str | None = None,
    limit: int = 50,
    claims: UserClaims = Depends(get_current_user),
) -> list[MessageResponse]:
    object_id = to_object_id(room_id)
    if object_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")

    room = await rooms.find_one({"_id": object_id})
    if room is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Room not found")

    if room["type"] != "match" and not await is_member(room_id, claims.sub):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not a member of this room")

    query: dict = {"room_id": room_id}
    if before:
        before_id = to_object_id(before)
        if before_id is not None:
            query["_id"] = {"$lt": before_id}

    cursor = messages.find(query).sort("_id", -1).limit(min(limit, 200))
    docs = [doc async for doc in cursor]
    docs.reverse()
    return [serialize_message(doc) for doc in docs]
