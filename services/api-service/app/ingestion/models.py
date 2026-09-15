"""Owned table — CLAUDE.md §3 ingestion-service row: `raw_event_log`
(a durable record of every event this service has published, for
debugging/replay). `sync_state` is deferred until a real polling provider
needs incremental-sync bookkeeping — the mock provider has no use for it."""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.ingestion.db import Base


class RawEventLog(Base):
    __tablename__ = "raw_event_log"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    match_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
