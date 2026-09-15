"""Writes every event to the durable Redis Stream — CLAUDE.md §4 — and logs
it to `raw_event_log` for debugging/replay."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from footrealm_shared.events import STREAM_MATCH_EVENTS, MatchEventEnvelope, MatchEventType

from app.ingestion.db import async_session
from app.ingestion.models import RawEventLog
from app.ingestion.redis_client import redis_client


class EventPublisher:
    async def publish(self, event_type: MatchEventType, match_id: str, data: dict) -> MatchEventEnvelope:
        envelope = MatchEventEnvelope(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            match_id=match_id,
            occurred_at=datetime.now(timezone.utc),
            data=data,
        )

        await redis_client.xadd(STREAM_MATCH_EVENTS, {"payload": envelope.model_dump_json()})

        async with async_session() as session:
            session.add(
                RawEventLog(
                    event_type=envelope.event_type,
                    match_id=envelope.match_id,
                    payload=envelope.model_dump(mode="json"),
                )
            )
            await session.commit()

        return envelope
