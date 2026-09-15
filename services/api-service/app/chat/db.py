"""Owned collections — CLAUDE.md §3 chat-service row: `rooms`, `messages`,
`room_members`, in MongoDB `chatdb` (the one service not on Postgres)."""
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.chat.config import settings

_client: AsyncIOMotorClient = AsyncIOMotorClient(settings.mongo_url)
db: AsyncIOMotorDatabase = _client.get_default_database()

rooms = db["rooms"]
messages = db["messages"]
room_members = db["room_members"]


async def ensure_indexes() -> None:
    await rooms.create_index([("type", 1), ("ref_id", 1)])
    await messages.create_index([("room_id", 1), ("created_at", 1)])
    await room_members.create_index([("room_id", 1), ("user_id", 1)], unique=True)
