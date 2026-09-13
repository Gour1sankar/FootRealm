import uuid
from datetime import datetime

from pydantic import BaseModel


class FollowResponse(BaseModel):
    user_id: uuid.UUID
    created_at: datetime


class FriendRequestCreate(BaseModel):
    addressee_id: uuid.UUID


class FriendRequestResponse(BaseModel):
    id: uuid.UUID
    requester_id: uuid.UUID
    addressee_id: uuid.UUID
    status: str
    created_at: datetime
    responded_at: datetime | None


class FriendshipResponse(BaseModel):
    id: uuid.UUID
    friend_id: uuid.UUID
    created_at: datetime


class BlockResponse(BaseModel):
    user_id: uuid.UUID
    created_at: datetime
