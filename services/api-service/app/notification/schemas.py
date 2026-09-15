import uuid
from datetime import datetime

from pydantic import BaseModel


class NotificationResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    type: str
    payload: dict
    read_at: datetime | None
    created_at: datetime


class UnreadCountResponse(BaseModel):
    unread_count: int


class PreferencesResponse(BaseModel):
    kickoff_alerts: bool
    goal_alerts: bool
    social_alerts: bool


class PreferencesUpdate(BaseModel):
    kickoff_alerts: bool | None = None
    goal_alerts: bool | None = None
    social_alerts: bool | None = None


class PresenceEntry(BaseModel):
    online: bool
    last_seen: datetime | None
