import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ClubCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    team_affiliation: str | None = None


class ClubResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    team_affiliation: str | None
    owner_id: uuid.UUID
    member_count: int
    created_at: datetime


class ClubPostCreate(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class ClubPostResponse(BaseModel):
    id: uuid.UUID
    club_id: uuid.UUID
    user_id: uuid.UUID
    content: str
    created_at: datetime
