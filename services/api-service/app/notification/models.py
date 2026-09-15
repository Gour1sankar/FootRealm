"""Owned tables — CLAUDE.md §3 notification-service row: `notifications`,
`notification_preferences`."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.notification.db import Base


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # NULL = broadcast (e.g. a match goal — no per-match subscriber list
    # exists yet, see app/consumer.py). Non-null = targeted at one user,
    # derived straight from an event's own payload (e.g. a friend
    # request's addressee_id) — never a cross-service lookup.
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, index=True)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kickoff_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    goal_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    social_alerts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
