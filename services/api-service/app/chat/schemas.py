from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

RoomType = Literal["dm", "club", "match"]


class RoomCreate(BaseModel):
    type: Literal["dm", "club"]  # "match" rooms are only ever auto-created
    other_user_id: str | None = None  # required for type="dm"
    club_id: str | None = None  # required for type="club"
    name: str | None = None


class RoomResponse(BaseModel):
    id: str
    type: RoomType
    ref_id: str | None
    name: str | None
    created_at: datetime
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    unread_count: int = 0


class MessageResponse(BaseModel):
    id: str
    room_id: str
    user_id: str | None  # None for system messages (CLAUDE.md §3 auto-posted match events)
    content: str
    is_system: bool
    created_at: datetime


class OutgoingMessage(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
